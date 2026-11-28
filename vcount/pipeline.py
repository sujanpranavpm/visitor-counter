"""Per-frame processing: detect -> track -> recognise/register -> entry/exit events."""
import queue
import threading
import time
from collections import Counter, deque

import numpy as np

from .align import align_face, face_quality
from .detector import Detection
from .pool import DetectorPool
from .recognition import Gallery
from .tracker import Tracker
from .visits import Visits


def crop_face(frame, bbox, margin=0.25):
    x1, y1, x2, y2 = bbox
    mx, my = (x2 - x1) * margin, (y2 - y1) * margin
    h, w = frame.shape[:2]
    x1, y1 = int(max(0, x1 - mx)), int(max(0, y1 - my))
    x2, y2 = int(min(w, x2 + mx)), int(min(h, y2 + my))
    return frame[y1:y2, x1:x2].copy()


def unmirror(dets, width):
    """Detections found on a horizontally flipped frame, in the original frame's coordinates."""
    out = []
    for d in dets:
        x1, y1, x2, y2 = d.bbox
        kps = d.kps[[1, 0, 2, 4, 3]].copy()  # left and right swap in a mirror image
        kps[:, 0] = width - kps[:, 0]
        out.append(Detection(np.array([width - x2, y1, width - x1, y2], np.float32), d.score, kps))
    return out


class Pipeline:
    def __init__(self, cfg, detector, embedder, store):
        # `detector` comes from models.load_models as a DetectorPool; a single Detector is wrapped in
        # a one-worker pool so there is one code path, not two.
        self.pool = detector if isinstance(detector, DetectorPool) else DetectorPool([detector])
        self.embedder = embedder
        self.store = store
        self.log = store.log
        self.skip = max(1, int(cfg["detection_frame_skip"]))
        self.min_face_px = cfg["min_face_px"]
        self.registration_min_quality = cfg["registration_min_quality"]
        self.gallery = Gallery(cfg["match_threshold"])
        for face_id, emb in store.load_faces():
            self.gallery.add(face_id, emb)
        self.tracker = Tracker(cfg["track_max_age_s"])
        self.visits = Visits(cfg["exit_grace_s"])
        # How often the mirror fallback may run, counted in detection cycles in which the direct pass
        # found nothing. 1 = every such cycle (the original behaviour); 2 halves the extra inference
        # and still retries several times a second on a face that is missed for several cycles.
        self.mirror_every = max(1, int(cfg.get("mirror_every", 1)))
        self.empty_cycles = 0
        self.frame_idx = 0
        # Detection cycles held in flight. One worker has nothing to overlap, so its cycles are
        # applied immediately; with more, `workers + 1` are queued, which keeps the other worker busy
        # through a mirror retry instead of leaving it idle.
        self.window = 1 if self.pool.workers == 1 else self.pool.workers + 1
        self.cycles = deque()
        self.latencies = []  # ms from frame read to frame finished, in frame order
        self.finished = []  # perf_counter at which each frame finished, in frame order
        # Counters reported in metrics.json (the scorecard ignores unknown keys): they show how much
        # work the run actually did, which is what explains a speed figure.
        self.stats = Counter()
        self.log.info("start: %d known faces", len(self.gallery.embs))

    def process(self, frame, t, read_t=None):
        """Queue this frame; once the in-flight window is full, apply the oldest cycle."""
        if read_t is None:
            read_t = time.perf_counter()
        self.frame_idx += 1
        if (self.frame_idx - 1) % self.skip:
            self._finished(read_t)
            return  # detection runs on every `detection_frame_skip`-th frame
        self.cycles.append((frame, t, read_t, self.pool.submit(frame)))
        while len(self.cycles) >= self.window:
            self._apply()

    def _apply(self):
        """Resolve the oldest queued cycle, then track, recognise and store it.

        Applying a cycle a frame or two after its frame was read changes no output: every event is
        stamped with the frame's own video time and the cycles are applied in frame order.
        """
        frame, t, read_t, future = self.cycles.popleft()
        dets = future.result()
        self.stats["detector_calls"] += 1
        if not dets:
            # Nothing found: try the mirror image as well. The detector misses more faces turned to
            # one side than to the other, and mirroring swaps the sides. This is a second full
            # inference, and on an empty scene it is pure overhead, so it honours `mirror_every`.
            self.empty_cycles += 1
            if self.empty_cycles % self.mirror_every == 0:
                dets = unmirror(self.pool.submit(frame, mirror=True).result(), frame.shape[1])
                self.stats["mirror_calls"] += 1
            else:
                self.stats["mirror_skipped"] += 1
        else:
            self.empty_cycles = 0
        dets = [d for d in dets if d.size >= self.min_face_px]
        matched, new, removed = self.tracker.update(dets, t)

        for tr in new:
            self.log.info("t=%.2f tracking start track=%d bbox=%s", t, tr.track_id, tr.det.bbox.astype(int).tolist())
        for tr in removed:
            self.log.info("t=%.2f tracking lost track=%d face_id=%s", t, tr.track_id, tr.face_id)

        for tr in matched + new:
            crop = crop_face(frame, tr.det.bbox)  # taken once per track and shared by recognition
            if tr.first_crop is None:  # a track's entry crop is the one from its first cycle
                tr.first_crop = crop
            self._recognise(tr, frame, t, crop)
            if tr.face_id is None:
                continue
            ev = self.visits.seen(
                tr.face_id, t, tr.det.bbox.copy(), crop, tr.first_t, tr.first_bbox, tr.first_crop
            )
            if ev:
                self.store.add_event(ev)
        for ev in self.visits.expire(t):
            self.store.add_event(ev)
        self.store.flush()
        self._finished(read_t)

    def _finished(self, read_t):
        """Record one frame's read-to-finished latency, in frame order."""
        now = time.perf_counter()
        self.latencies.append((now - read_t) * 1000.0)
        self.finished.append(now)

    def close(self):
        self.pool.close()

    def _recognise(self, tr, frame, t, crop):
        """Embed this track's current face, then match, register or re-identify it.

        `crop` is the frame region of the track's box, already taken for the event path.
        """
        aligned = align_face(frame, tr.det)
        quality = face_quality(tr.det, aligned)
        if quality < self.registration_min_quality:
            return  # blurry, small or side-on: wait for a better crop
        emb = self.embedder.embed(aligned)
        self.stats["embeddings"] += 1
        best_id, sim = self.gallery.match(emb)
        self.log.info("t=%.2f embedding track=%d quality=%.2f best=%s sim=%.3f", t, tr.track_id, quality, best_id, sim)

        if tr.face_id is None:
            if best_id is not None:
                tr.face_id = best_id
                self.log.info("t=%.2f recognition track=%d face_id=%d sim=%.3f", t, tr.track_id, best_id, sim)
            else:
                tr.face_id = self.store.add_face(emb, t)
                self.gallery.add(tr.face_id, emb)
                self.log.info("t=%.2f registration face_id=%d track=%d quality=%.2f", t, tr.face_id, tr.track_id, quality)
            return

        own = self.gallery.similarity(tr.face_id, emb)
        if best_id is not None and best_id != tr.face_id and own < self.gallery.threshold:
            # The tracker followed the wrong face (people crossing): switch identity from here on.
            self.log.info("t=%.2f recognition track=%d face_id=%d->%d sim=%.3f", t, tr.track_id, tr.face_id, best_id, sim)
            tr.face_id = best_id
            tr.first_t, tr.first_bbox, tr.first_crop = t, tr.det.bbox.copy(), crop
        elif own >= self.gallery.threshold:
            self.gallery.add(tr.face_id, emb)

    def finish(self):
        """End of a file: apply the cycles still in flight, then close every open visit."""
        while self.cycles:
            self._apply()
        for ev in self.visits.close_all():
            self.store.add_event(ev)
        self.store.flush()


# Frames read ahead of the frame loop. Enough to keep the decoder off the critical path, and small
# enough that the queue is not a memory leak: a full-resolution 2688x1520 frame is 12 MB, so 48 of
# them (the original depth) was 560 MB of resident memory and several seconds of added latency.
PREFETCH_FRAMES = 8
END = object()


class Prefetcher:
    """Reads the source on a background thread, up to `depth` frames ahead of the frame loop."""

    def __init__(self, source, depth=PREFETCH_FRAMES):
        self.source = source
        self.queue = queue.Queue(maxsize=depth)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self):
        while not self._stop.is_set():
            item = self.source.read(timeout=0.5)
            if item is None and self.source.ended:
                item = END
            while not self._stop.is_set():
                try:
                    self.queue.put(item, timeout=0.5)
                    break
                except queue.Full:
                    pass
            if item is END:
                return

    def get(self, timeout=0.5):
        """Next (frame, video_time_s, read_time), END after the last frame, or None if nothing came in time."""
        try:
            return self.queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self):
        self._stop.set()
        self._thread.join(timeout=5)


def run(pipeline, source, stop, prefetch_frames=PREFETCH_FRAMES):
    """Frame loop. Returns the metrics.json dict."""
    frames = Prefetcher(source, depth=max(1, int(prefetch_frames)))
    ended = False
    start = time.perf_counter()
    try:
        while not stop.is_set():
            item = frames.get()
            if item is END:
                ended = True
                break
            if item is None:
                continue
            frame, video_t, read_t = item
            pipeline.process(frame, video_t, read_t)
    finally:
        frames.close()
    wall = time.perf_counter() - start
    if ended:
        pipeline.finish()

    # Recorded by the pipeline, because a cycle's work can finish a frame or two after the frame
    # that started it; timing it here would hide the latency that overlapping the cycles adds.
    lat = np.array(pipeline.latencies) if pipeline.latencies else np.zeros(1)
    done = [t - start for t in pipeline.finished]
    return {
        "frames_read": source.frames_read,
        "frames_processed": len(pipeline.latencies),
        "wall_s": round(wall, 2),
        "fps": round(len(pipeline.latencies) / wall, 2) if wall > 0 else 0.0,
        "latency_ms_p50": round(float(np.percentile(lat, 50)), 1),
        "latency_ms_p95": round(float(np.percentile(lat, 95)), 1),
        "latency_ms_max": round(float(lat.max()), 1),
        "fps_by_tenth": fps_by_tenth(done),
        "work": {k: int(v) for k, v in sorted(pipeline.stats.items())},
    }


def fps_by_tenth(done):
    """Throughput over each tenth of the run (equal frame counts): shows a pipeline that slows down as it runs."""
    if len(done) < 20:
        return []
    edges = np.linspace(0, len(done), 11).astype(int)
    t = np.concatenate([[0.0], done])
    return [round(float((b - a) / max(t[b] - t[a], 1e-9)), 2) for a, b in zip(edges[:-1], edges[1:])]
