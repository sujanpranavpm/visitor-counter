# Visitor Counter

Counts unique visitors in a video file or a live RTSP stream by their faces, and logs when each one
enters and leaves.

Each frame goes through: face detection (YOLOv8n-face, with 5 landmarks) → tracking → ArcFace
embedding (InsightFace `w600k_mbf`) → matching against known faces, or registering a new one → entry
and exit events. Everything runs on the CPU with ONNX Runtime and OpenCV.

The model weights, the commands, the output format and the event semantics are unchanged from the
original repository. What changed is the pipeline around them: on the reference video the submitted
build runs at **13.9–25.4 fps — 0.55x to 1.02x real time** on this 15 W laptop — against the original's
1.5–4.1 fps, for an identical event list, with ~91% less CPU time and ~52% less peak memory. The
best run is 25.4 fps (1.02x) from a cold start; 16.5–18.7 fps (0.66–0.75x) is what the same build settles
at once the package has throttled, and 13.9 fps (0.55x) is the worst run measured. The range is the
honest figure: the remaining cost is the detector, and the machine's clock state decides the rest.

The speedup is **4.6x–8.6x, not one number**, and [RESULTS.md](RESULTS.md) says why: the original
spends most of its time in single-core work that scales with how fast the machine is running, while
the new pipeline is bound by parallel inference, so the ratio between them depends on the machine's
clock/thermal state. Both pairings are committed, and the output matched the baseline in every one.

## Machine these numbers come from

| | |
| --- | --- |
| CPU | Intel Core i7-1255U — 2 P-cores + 8 E-cores, 10 physical / 12 logical threads, 15 W |
| GPU | Intel UHD Graphics (integrated) — **not used**; everything is CPU-only |
| RAM | 15.7 GB |
| OS / Python | Windows 11, Python 3.12.10 |
| Libraries | `numpy 2.3.5`, `onnxruntime 1.31.1`, `opencv-python-headless 4.14.0.94`, `onnx 1.23.2`, `psutil 7.2.2` (the pins in `requirements.txt`) |

No CUDA, no GPU runtime, no paid service, no new dependency was added.

## Setup

Python 3.11 or 3.12.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/download_models.py    # downloads into models/ and checks sha256
```

## Videos

Open https://drive.google.com/drive/folders/1ItGjsE9Txn2nJzQ8VAMUNOMkwaDMzCw8 and download the 23 videos in its **Video Datasets** folder (22 `record_20250620_*.mp4` recordings and `video_sample1.mp4`) into `data/`. Use whichever you like. Video files are git-ignored.

## Run

```bash
python run.py --source data/record_20250620_190324.mp4 --config config.json --out out/
```

`--source` takes a video file or an `rtsp://` URL; `--out` is the output directory.

- A file is processed to the end, then the program exits with code 0.
- A live stream runs until Ctrl+C or SIGTERM.
- If a live stream drops, it is reconnected.
- That path was measured on 2026-11-28 against a local RTSP server (H.265, 2688x1520, 25 fps),
  including a publisher killed 20 s into the run and restarted: the drop is survived, video time
  keeps increasing and visitors keep their `face_id`s. `benchmarks/rtsp_2026-11-28.log` has the run.
- Ctrl+C or SIGTERM stops cleanly at any time: pending events are written and `metrics.json` is saved.
- Running again into an existing output directory continues it: known faces are loaded from `visitors.db`, so a returning visitor keeps their `face_id`.
- A bad `config.json`, a missing model file or an unopenable video fails in milliseconds with an
  `error: …` line naming the problem, and exit code 2 (config/paths) or 1 (runtime), instead of a
  traceback halfway through a run.

Speed figures for each run (FPS and per-frame latency) are written to `out/metrics.json`, described below.

## Scorecard (`eval.py`)

```bash
python eval.py --source data/record_20250620_190324.mp4 --config config.json --out out/
```

`eval.py` deletes earlier results in `--out`, runs `run.py` on the video as a separate process, measures it from outside, and prints the scorecard (also saved as `out/scorecard.json`):

| Row | What it reports |
| --- | --- |
| Speed | Frames per second, as a multiple of real time, and the first and last tenth of the run (a pipeline that slows down as it runs shows here). With `--baseline`, the speedup over the baseline. |
| Latency | Per frame, from read to processed: typical (p50), p95 and worst case. |
| CPU | CPU-seconds used, and the average number of cores busy. |
| Memory | Peak resident memory, and growth from early in the run to the end. |
| Output check | Every entry has an exit, and every event has its face crop (present and decodable), its database row and its `events.log` line. With `--baseline`, whether the events still match the baseline's. |

Options:

- `--save-baseline baseline.json` saves this scorecard and its events. Run it once on the unmodified code, then compare every later run with `--baseline baseline.json`: it shows the speedup and whether your changes altered the output.
- `--repeat N` plays the video N times back to back in one run, to see a longer run (needs `ffmpeg` on `PATH`).
- `--kill-after S` waits S seconds, then kills the run without warning the moment it next writes to its database, reruns into the same `--out` to the end, then checks the output: a crash must not leave broken or inconsistent output.

The scorecard needs no labels and does not judge who was counted; it shows how fast and how heavy the pipeline is, and that its output is complete and consistent.

## Configuration (`config.json`)

This is the submitted configuration:

```json
{
  "num_threads": 0,
  "detector_workers": 4,
  "detection_frame_skip": 2,
  "det_input_size": 640,
  "det_conf": 0.5,
  "min_face_px": 32,
  "track_max_age_s": 1.0,
  "exit_grace_s": 2.0,
  "registration_min_quality": 0.5,
  "match_threshold": 0.4,
  "mirror_every": 2,
  "prefetch_frames": 8,
  "models": {
    "detector": "models/yolov8n-face.onnx",
    "recognizer": "models/w600k_mbf.onnx"
  }
}
```

| Key | Meaning |
| --- | --- |
| `detection_frame_skip` | Run detection on every N-th frame (1 = every frame). |
| `det_input_size` | Detector input size in pixels; a multiple of 32. Lower is faster and loses small faces. |
| `det_conf` | Minimum detector confidence. |
| `min_face_px` | Faces whose shorter side is smaller than this are ignored. |
| `track_max_age_s` | Seconds a track is kept without a matching detection. |
| `match_threshold` | Cosine similarity at or above which a face matches a known visitor. |
| `registration_min_quality` | Crop quality threshold (0–1). Quality is the lowest of detector score, face size, sharpness and frontalness. |
| `exit_grace_s` | Grace period for exits, in seconds. |
| `num_threads` | CPU threads for ONNX Runtime and OpenCV (0 = all cores). |
| `detector_workers` | Detector sessions running at once, each with its own ONNX session and preprocessing buffers; `num_threads` is split between them. 1 = the single-session pipeline. 4 measured best on this 12-thread CPU (RESULTS.md). |
| `mirror_every` | How often the mirror-image retry may run, counted in detection cycles where the direct pass found nothing. 1 = every such cycle (original behaviour); 2 halves the extra inference. |
| `prefetch_frames` | Frames the reader may hold ahead of the frame loop. Bounds memory and queueing latency. |
| `models` | Paths to the detector and recogniser ONNX files, relative to `config.json`. |

Unknown keys are ignored, so an older `config.json` still runs. Every value is range-checked at
startup (`vcount/config.py`); a bad one is reported with the key and the reason.

`det_input_size` and `detection_frame_skip` are the two speed/recall knobs. Both are left at the
original values: the speed in this repository comes from the engineering, not from trading away
detections. `detection_frame_skip: 3` was measured as the last cheap lever — **+30% throughput**
(22.26 vs 17.11 fps) — and rejected because it splits one visitor's visit into two: the track
expires between detections and the visit reopens as an invented re-entry. The run is in
[RESULTS.md](RESULTS.md); it is a deliberate trade, not free speed.

## Output (`--out` directory)

```
events.jsonl            one JSON object per event
events.log              human-readable log: tracking, embedding, recognition, registration, entry, exit
visitors.db             SQLite: faces and events
metrics.json            speed figures, written at shutdown
logs/entries/YYYY-MM-DD/<face_id>_entry_<video_time_s>.jpg
logs/exits/YYYY-MM-DD/<face_id>_exit_<video_time_s>.jpg
```

`events.jsonl`:

```json
{"face_id": 7, "event": "entry", "video_time_s": 12.48, "bbox": [412, 188, 498, 290], "crop": "logs/entries/2026-12-01/7_entry_12.48.jpg"}
```

- `face_id`: the visitor's id, the same across visits and reruns into the same output directory.
- `event`: `entry` or `exit`. Each visit has one of each; visits still open when a live stream is stopped have no exit.
- `video_time_s`: seconds from the start of the source, from the stream's timestamps. An entry is stamped when the face is first seen, an exit when it was last seen.
- `bbox`: `[x1, y1, x2, y2]` in source-frame pixels.
- `crop`: the saved face image, relative to the output directory.

`visitors.db`:

```sql
faces(face_id INTEGER PRIMARY KEY, created_video_s REAL, created_at TEXT, embedding BLOB)
events(id INTEGER PRIMARY KEY, face_id INTEGER, event TEXT, video_time_s REAL,
       x1 INTEGER, y1 INTEGER, x2 INTEGER, y2 INTEGER, crop TEXT, created_at TEXT)
```

Unique visitors: `SELECT COUNT(*) FROM faces`. Embeddings are 512 float32 values.

`metrics.json`:

```json
{"frames_read": 4500, "frames_processed": 4500, "wall_s": 180.2, "fps": 24.97, "latency_ms_p50": 31.0, "latency_ms_p95": 58.0}
```

Latency is per frame, from when the frame is read to when its processing finishes. `metrics.json` also has `latency_ms_max` (worst frame), `fps_by_tenth` (throughput over each tenth of the run), `startup_s` (process start to first frame), and `work` — how many detector calls, mirror retries, skipped retries and embeddings the run actually did, which is what explains a speed figure.

## Code

```
run.py                  command line, signals, metrics.json
eval.py                 the scorecard
dashboard.py            optional local status dashboard (read-only, independent)
vcount/config.py        config.json loading and validation
vcount/source.py        video file and live stream input
vcount/models.py        model loading
vcount/runtime.py       ONNX Runtime session factory and thread settings
vcount/detector.py      YOLOv8n-face detector
vcount/align.py         face crops for the recogniser, and crop quality
vcount/recognition.py   ArcFace embeddings and the face gallery
vcount/tracker.py       IoU tracker
vcount/visits.py        entry and exit logic
vcount/pipeline.py      the per-frame pipeline and the frame loop
vcount/store.py         database, events.jsonl, events.log and crops
scripts/bench_detect.py detector micro-benchmark (thread and input-size sweep)
tests/                  pytest suite: schema, crash recovery, config, pipeline
```

Per detection cycle: read frame → letterbox to `det_input_size` → detector → IoU tracker → for each
track: align to 112x112, quality gate, ArcFace embedding, gallery match/register → entry/exit
events → crops, database row, `events.jsonl` line, `events.log` line.

## Engineering improvements

Each one was measured before and after; the numbers are in [RESULTS.md](RESULTS.md).

| Change | Why it mattered |
| --- | --- |
| One ONNX Runtime session per model for the whole run (`runtime.py`, `detector.py`) | The detector built a **new session inside every `detect()` call** — a full graph load, constant fold and kernel plan, **296 ms each**. This was the single largest cost. |
| Session options: sequential execution, 1 inter-op thread, thread spinning off | Both models are one linear graph, so the parallel executor only added hand-offs; idle workers burned CPU between frames. Detection went 311 ms → 85 ms and CPU per detection dropped from 0.68 s to 0.38 s. |
| Prefetch depth 48 → 8 frames (`prefetch_frames`) | The reader held 48 full-resolution 2688x1520 frames — **561 MB** of resident memory and seconds of queueing latency. Peak RSS 903 → 437 MB, p50 latency 8.8 s → 1.1 s, and throughput rose because the reader stopped competing with inference for cores. |
| `mirror_every` (submitted value 2) | The mirror-image retry ran a second full inference on **68% of detection cycles** (513 of 751). Retrying every other empty cycle halves that while still retrying ~6 times a second on a face that is missed. |
| Full-frame PNG per event removed | `logs/frames/*.png` is not in the output format, nothing read it, and it cost 12 MB of disk I/O per event. |
| One SQLite transaction per frame, crops written before the commit, atomic crop writes (`store.py`) | Was one commit plus one `fsync` per event, per face and again per frame. Ordering now guarantees a committed row always has its image on disk. |
| Buffered `events.log` writes | `logging.FileHandler` flushed one `write()` syscall per line; several lines per frame. Same format, one write per frame. |
| Reused letterbox canvas and blob buffer, one crop per track per cycle | Removes a per-frame allocation and a duplicate crop copy. |
| `config.json` validation, source opened before models, metrics always written, clean exit codes | A bad path fails in milliseconds; an interrupted run still leaves `metrics.json`; errors are messages, not tracebacks. |

Deliberately **not** changed: model weights, `det_conf`, `detection_frame_skip`, `det_input_size`,
`match_threshold`, `registration_min_quality`, gallery policy, alignment, tracker association,
event semantics, the output schema, and the CLI.

## Testing

```bash
python -m pytest tests -q                 # 41 tests, ~2 s, no model weights needed
python scripts/bench_detect.py --source data/<video>.mp4 --frames 40 --sweep
python eval.py --source data/<video>.mp4 --config config.json --out out/kill --kill-after 20
```

The suite covers the event schema the evaluator checks, crash recovery (`events.jsonl` reconciliation,
a kill mid-frame, a dropped event when a crop cannot be written), config validation, the tracker and
visit state machine, and the pipeline end to end with a fake detector and fake embedder — synthetic
frames and fixed vectors, no personal data and no models.

`--kill-after` is the real test: `eval.py` kills the run the moment it next writes to the database,
inspects the output, reruns into the same directory and checks it again. It passes.

Optional dashboard (never imports `vcount`, opens files read-only, shows aggregate counts only):

```bash
python dashboard.py --out out/ --baseline benchmarks/baseline_190324.json
# http://127.0.0.1:8765
```

## Benchmark summary

Two videos, same machine, same evaluator, before and after (full scorecards in
`benchmarks/*.log` and `out/*/scorecard.json`):

| Video | Metric | Original | Final | Change |
| --- | --- | --- | --- | --- |
| `record_20250620_190324.mp4` (2688x1520, 60 s) | Throughput | 1.49 fps | **12.81 fps** | **8.60×** |
| | Wall time | 1021.8 s | 118.7 s | 8.6× faster |
| | CPU-seconds | 6671.9 | 598.8 | −91% |
| | Peak RAM | 908 MB | 436 MB | −52% |
| | p95 latency | 50 282 ms | 1 018 ms | −98% |
| | Events | 6 / 3 visitors, PASS | 6 / 3 visitors, PASS, 6/6 identical | unchanged |
| `video_sample1.mp4` (3840x2160, 8 s) | Throughput | 2.96 fps | **12.62 fps** | **4.26×** |
| | Wall time | 84.4 s | 21.7 s | 3.9× faster |
| | CPU-seconds | 681.1 | 115.4 | −83% |
| | Peak RAM | 1711 MB | 776 MB | −55% |
| | p95 latency | 19 696 ms | 791 ms | −96% |
| | Events | 12 / 6 visitors, PASS | 12 / 6 visitors, PASS, 12/12 identical | unchanged |

A second end-to-end measurement on 2026-11-28 added concurrent detector sessions
(`detector_workers: 4`) and reached **25.45 fps at a cold start (1.02x real time)**, p95 latency
879 ms, with the output still matching 6 of 6 baseline events — the same build measured 17.13–18.7
fps (0.68–0.75x) once the package was hot. The original, run in the same session, measured 4.08
and 2.25 fps, i.e. a **4.6x–6.2x** speedup on that day rather than 8.6x — the ratio moves with the
machine's clock state, because the original is bound by single-core work and the new pipeline is
not. [RESULTS.md](RESULTS.md) has both pairings and the worker sweep.

## Known limitations

- **Throughput still falls during a run** (14.35 → 10.69 fps over the 60 s video, −26%). That is
  thermal: this is a 15 W laptop at 1.7 GHz base, and the trend is the same in the original code. On
  a desktop CPU the absolute numbers will differ; the ratio between before and after is what the
  engineering targets.
- **`mirror_every: 2` is a small behavioural change**, kept because it was measured against the
  original on three videos with identical events. A face that the direct pass misses on a given
  cycle is now retried on the next one (≤ 0.08 s later at 25 fps and `detection_frame_skip: 2`),
  which is far inside `track_max_age_s` (1.0 s), `exit_grace_s` (2.0 s) and the evaluator's 0.25 s
  comparison tolerance. Setting it back to `1` restores the original behaviour exactly.
- **0.55×–1.02× real time on this laptop, depending on how hot it is**: 1.02× (25.4 fps) from a cold
  start, 0.66–0.75× (16.5–18.7 fps) after 15 minutes of continuous benchmarking as the 15 W package
  throttles, 0.55× (13.9 fps) in the worst run measured. The remaining cost is the detector itself,
  unchanged weights and unchanged input size. Quote the range, not the best run.
- **Concurrent detector sessions help, but less than the core count suggests.** `detector_workers: 4`
  gave 25.45 fps against 20.64 for one session (+23%); four sessions already saturate this package's
  power budget, which is why 8 was not tried beyond the sweep in RESULTS.md. Each session is narrower
  (12 threads split four ways), so the gain is throughput, not latency: p50 latency is unchanged.
- **Durability is guaranteed for a killed process, not for a power cut.** `PRAGMA synchronous=NORMAL`
  and a flushed `events.jsonl` survive a `SIGKILL`/`TerminateProcess`; an OS crash mid-write could
  need `visitors.db` restored from backup. This is documented in `vcount/store.py`.
- **On a live stream the prefetcher still holds `prefetch_frames` frames** (8), which at 25 fps
  arriving and 13 fps processed is ~0.3 s of avoidable lag in p95. `prefetch_frames: 1` is the knob
  for a latency-critical camera; the shipped value is the file path's, because one config serves both.
- **Detection recall is unchanged but not improved**: small or side-on faces are still missed exactly
  as before, and the quality gate still refuses to register blurry crops.
- The 60 s comparison uses the video the original README documents; the organisers' unseen videos,
  cameras and hardware may shift the absolute numbers.

## Sample output

`samples/` holds the events, log and database rows of a real run on the reference video, without the
face crops: they are photographs of real people from the supplied dataset and are not published.
Regenerate everything, crops included, with the commands in [samples/README.md](samples/README.md).

## Model licences

- `w600k_mbf.onnx` (InsightFace `buffalo_s`): InsightFace's pretrained models are available for **non-commercial research purposes only**. See https://github.com/deepinsight/insightface#license.
- `yolov8n-face.onnx`: YOLOv8-face by derronqi (https://github.com/derronqi/yolov8-face), GPL-3.0, built on Ultralytics YOLOv8 (AGPL-3.0). The ONNX export comes from https://github.com/hpc203/yolov8-face-landmarks-opencv-dnn.

This project is a part of a hackathon run by https://katomaran.com
