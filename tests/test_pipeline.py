"""The per-frame pipeline end to end, with a fake detector and embedder: no models, no real faces.

Checks the parts the evaluator verifies -- one entry per visit, one exit per visit, a crop, a database
row and an events.log line for each -- plus the detection-skip and quality gates.
"""
import json
import sqlite3
from pathlib import Path

import numpy as np

from vcount.detector import Detection
from vcount.pipeline import Pipeline
from vcount.store import Store

KPS = np.array([[140.0, 130.0], [180.0, 130.0], [160.0, 155.0], [145.0, 175.0], [175.0, 175.0]], np.float32)


def landmarks(box):
    """The template landmarks moved with the box, so two boxes are two different faces."""
    x1, y1 = box[0], box[1]
    return KPS + np.array([x1 - 100.0, y1 - 100.0], np.float32)


def config(**overrides):
    cfg = {
        "detection_frame_skip": 1,
        "det_conf": 0.5,
        "min_face_px": 32,
        "track_max_age_s": 0.5,
        "exit_grace_s": 1.0,
        "registration_min_quality": 0.5,
        "match_threshold": 0.4,
    }
    cfg.update(overrides)
    return cfg


class FakeDetector:
    """Returns the boxes it is told to, until `gone_after` seconds of video time."""

    def __init__(self, boxes=((100, 100, 200, 200),), gone_after=None, score=0.9):
        self.boxes = boxes
        self.gone_after = gone_after
        self.score = score
        self.calls = 0
        self.t = 0.0

    def detect(self, frame):
        self.calls += 1
        if self.gone_after is not None and self.t > self.gone_after:
            return []
        return [Detection(np.array(b, np.float32), self.score, landmarks(b)) for b in self.boxes]


class FakeEmbedder:
    """A stand-in ArcFace: an identical crop gives an identical one-hot vector, so the gallery sees
    the same face return and two different regions as two different people."""

    def __init__(self):
        self.calls = 0

    def embed(self, aligned):
        self.calls += 1
        v = np.zeros(512, np.float32)
        v[int(np.abs(aligned.astype(np.int64)).sum() // 1000) % 512] = 1.0
        return v


def frame(h=320, w=480, seed=0):
    rng = np.random.default_rng(seed)
    return rng.integers(0, 255, (h, w, 3), dtype=np.uint8)


def play(pipeline, detector, times):
    """Same frame every step: a track on one box then yields the same crop, as a real face would."""
    for t in times:
        detector.t = t
        pipeline.process(frame(), float(t))


def events(tmp_path):
    text = (Path(tmp_path) / "events.jsonl").read_text()
    return [json.loads(line) for line in text.splitlines()]


def test_one_entry_and_one_exit_per_visit(tmp_path):
    store = Store(tmp_path)
    det, emb = FakeDetector(), FakeEmbedder()
    pipe = Pipeline(config(), det, emb, store)
    try:
        play(pipe, det, [i / 10 for i in range(10)])
        pipe.finish()
    finally:
        store.close()

    evs = events(tmp_path)
    assert [e["event"] for e in evs] == ["entry", "exit"]
    assert evs[0]["video_time_s"] == 0.0
    assert evs[1]["video_time_s"] == 0.9
    for e in evs:
        assert (Path(tmp_path) / e["crop"]).is_file()
    db = sqlite3.connect(Path(tmp_path) / "visitors.db")
    try:
        assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM faces").fetchone()[0] == 1
    finally:
        db.close()
    assert (Path(tmp_path) / "events.log").read_text().count("crop=") == 2


def test_detection_frame_skip_runs_the_detector_less_often(tmp_path):
    store = Store(tmp_path)
    det = FakeDetector()
    pipe = Pipeline(config(detection_frame_skip=3), det, FakeEmbedder(), store)
    try:
        play(pipe, det, [i / 10 for i in range(9)])  # 9 frames, skip 3 -> frames 1, 4, 7
        assert det.calls == 3
        assert pipe.stats["detector_calls"] == 3
    finally:
        store.close()


def test_face_leaving_and_returning_after_grace_is_two_visits(tmp_path):
    store = Store(tmp_path)

    class Blinking(FakeDetector):
        def detect(self, frame):
            box = (100, 100, 200, 200)
            return [] if 0.5 <= self.t < 2.0 else [Detection(np.array(box, np.float32), 0.9, landmarks(box))]

    det = Blinking()
    pipe = Pipeline(config(), det, FakeEmbedder(), store)
    try:
        play(pipe, det, [i / 10 for i in range(30)])  # 0.0 .. 2.9 s
        pipe.finish()
    finally:
        store.close()
    evs = events(tmp_path)
    assert [e["event"] for e in evs] == ["entry", "exit", "entry", "exit"]
    assert len({e["face_id"] for e in evs}) == 1, "the same face must keep one id"


def test_low_quality_faces_are_never_registered(tmp_path):
    store = Store(tmp_path)
    det = FakeDetector(score=0.3)  # below registration_min_quality, however sharp the frame is
    emb = FakeEmbedder()
    pipe = Pipeline(config(), det, emb, store)
    try:
        play(pipe, det, [i / 10 for i in range(5)])
        pipe.finish()
    finally:
        store.close()
    assert events(tmp_path) == []
    assert emb.calls == 0, "a face that cannot be registered is not embedded at all"


def test_small_faces_are_ignored(tmp_path):
    store = Store(tmp_path)
    det = FakeDetector(boxes=((100, 100, 120, 120),))  # 20 px, under min_face_px
    pipe = Pipeline(config(), det, FakeEmbedder(), store)
    try:
        play(pipe, det, [0.0, 0.1])
        pipe.finish()
    finally:
        store.close()
    assert events(tmp_path) == []


def test_two_faces_are_two_visitors(tmp_path):
    store = Store(tmp_path)

    class TwoFaces(FakeDetector):
        def detect(self, frame):
            boxes = [(100, 100, 200, 200), (300, 100, 400, 200)]
            return [Detection(np.array(b, np.float32), 0.9, landmarks(b)) for b in boxes]

    det = TwoFaces()
    pipe = Pipeline(config(), det, FakeEmbedder(), store)
    try:
        play(pipe, det, [0.0, 0.1, 0.2])
        pipe.finish()
    finally:
        store.close()
    evs = events(tmp_path)
    assert len(evs) == 4
    assert len({e["face_id"] for e in evs}) == 2


class FrameDetector:
    """Stateless: the answer depends only on the frame, so it is safe to run on several threads."""

    def __init__(self, boxes=((100, 100, 200, 200),)):
        self.boxes = boxes
        self.calls = 0

    def detect(self, frame):
        self.calls += 1
        return [Detection(np.array(b, np.float32), 0.9, landmarks(b)) for b in self.boxes]


class ListSource:
    frames_read = 0
    ended = True

    def __init__(self, count, step=0.1):
        import time

        self.frames = iter([(frame(), i * step, time.perf_counter()) for i in range(count)])

    def read(self, timeout=None):
        try:
            item = next(self.frames)
            self.frames_read += 1
            return item
        except StopIteration:
            return None

    def close(self):
        pass


def test_two_detector_workers_change_nothing_in_the_output(tmp_path):
    """Overlapping the cycles may not change what is detected, when, or in which order it is applied."""
    from vcount.pipeline import run
    from vcount.pool import DetectorPool

    def scenario(directory, workers):
        import threading

        Path(directory).mkdir(parents=True, exist_ok=True)
        store = Store(directory)
        pipe = Pipeline(
            config(detection_frame_skip=2), DetectorPool([FrameDetector() for _ in range(workers)]), FakeEmbedder(), store
        )
        try:
            metrics = run(pipe, ListSource(13), threading.Event())
        finally:
            pipe.close()
            store.close()
        return events(directory), metrics

    one_events, one_metrics = scenario(tmp_path / "one", 1)
    two_events, two_metrics = scenario(tmp_path / "two", 2)

    assert one_events == two_events
    assert [e["event"] for e in two_events] == ["entry", "exit"]
    assert two_metrics["work"] == one_metrics["work"]
    assert two_metrics["frames_processed"] == one_metrics["frames_processed"] == 13


def test_metrics_shape(tmp_path):
    from vcount.pipeline import run

    class Source:
        frames_read = 0
        ended = True

        def __init__(self):
            self.frames = iter([(frame(), i / 10, __import__("time").perf_counter()) for i in range(4)])

        def read(self, timeout=None):
            try:
                item = next(self.frames)
                self.frames_read += 1
                return item
            except StopIteration:
                return None

        def close(self):
            pass

    store = Store(tmp_path)
    det = FakeDetector()
    pipe = Pipeline(config(), det, FakeEmbedder(), store)
    try:
        metrics = run(pipe, Source(), __import__("threading").Event())
    finally:
        store.close()
    for key in ("frames_read", "frames_processed", "wall_s", "fps", "latency_ms_p50",
                "latency_ms_p95", "latency_ms_max", "fps_by_tenth", "work"):
        assert key in metrics
    assert metrics["frames_processed"] == 4
    assert metrics["work"]["detector_calls"] == 4
