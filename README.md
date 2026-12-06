# Visitor Counter

Counts unique visitors in a video file or a live RTSP stream by their faces, and logs when each one
enters and leaves.

**Demonstration video (4:45):** <https://youtu.be/8F9VOPOidlA> — the pipeline running,
the baseline and final scorecards, the crash test and the dashboard.

Each frame goes through: face detection (YOLOv8n-face, with 5 landmarks) → tracking → ArcFace
embedding (InsightFace `w600k_mbf`) → matching against known faces, or registering a new one → entry
and exit events. Everything runs on the CPU with ONNX Runtime and OpenCV.

The model weights, the commands, the output format and the event semantics are unchanged from the
original repository. What changed is the pipeline around them: on the reference video the submitted
build runs at **13.9–25.4 fps — 0.55x to 1.02x real time** on this 15 W laptop — against the original's
1.49–4.08 fps, with the same events (all 6 matched within 0.25 s), ~93% less CPU time and ~29% less
peak memory in the submitted build. The
best run is 25.45 fps (1.02x) from a cold start; 16.5–18.7 fps (0.66–0.75x) is what the same build settles
at once the package has throttled, and 13.88 fps (0.55x) is the worst run measured. The range is the
honest figure: the remaining cost is the detector, and the machine's clock state — consistent with
thermal/power throttling, though that is a hypothesis rather than a controlled measurement — accounts
for the rest.

The speedup is **4.6x–8.6x, not one number**, and [RESULTS.md](RESULTS.md) says why: the original
is dominated by per-call session construction and single-core graph work that tracks the machine's
effective clock speed, while the new pipeline is bound by parallel inference, so the ratio between
them moves with the clock/thermal state. Both pairings are committed, and the events matched the
baseline in every one.

## Problem addressed

The received implementation was correct but unusably slow: **1.49 fps — 17 minutes of compute for
one minute of video**, 6.5 of 12 cores busy and 908 MB of RAM. It rebuilt the ONNX session inside
every `detect()` call, buffered 48 full-resolution frames, and wrote a 12 MB PNG per event that the
output format never asked for. The task is to make it fast and light **without changing the models,
the CLI, the output schema or the event semantics** — every number below is measured on the same
machine, video and evaluator as the original.

## Architecture

```
run.py  (CLI, signals, metrics.json, exit codes)
  └── vcount/config.py      load + validate config.json, resolve model paths
  └── vcount/source.py      VideoSource (file, PTS) | LiveSource (RTSP, latest frame, reconnect)
  └── vcount/store.py       visitors.db, events.jsonl, events.log, crops; reconciliation on start
  └── vcount/models.py      builds the detector and recogniser once
       ├── vcount/runtime.py      ONNX Runtime session factory (threads, execution mode)
       ├── vcount/detector.py     YOLOv8n-face: letterbox, forward, DFL decode, NMS
       ├── vcount/pool.py         N detector sessions running cycles concurrently, in order
       ├── vcount/tracker.py      IoU association, track lifetime in video seconds
       ├── vcount/align.py        Umeyama alignment to the ArcFace template, crop quality
       ├── vcount/recognition.py  ArcFace embedding + gallery (cosine, match/register)
       └── vcount/visits.py       entry/exit state machine (exit_grace_s)
  └── vcount/pipeline.py    Prefetcher (reader thread) → process(frame, t) → finish()
eval.py                    the organisers' scorecard (one post-kill check repaired; see RESULTS.md)
dashboard.py               optional read-only status page, imports nothing from vcount
```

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
python scripts/download_models.py    # optional: re-checks models/, downloads only if missing
```

Both ONNX files are **committed in `models/`** (26 MB), because the task requires the weights to
stay in the repository. `scripts/download_models.py` verifies them: it skips a file that already
exists and otherwise downloads it and checks its sha256.

**What "unchanged" means here, precisely.** No weight value was modified and no model was swapped,
quantised or retrained. The two files are exactly what the original repository produces:

| File | sha256 | Relation to the upstream download |
| --- | --- | --- |
| `w600k_mbf.onnx` | `9cc6e4a7…9eb4f` | extracted unmodified from `buffalo_s.zip`; equals the pinned member hash |
| `yolov8n-face.onnx` | `8978e3cf…5e1b` | **not** byte-identical to the upstream file (`d22820ff…afeb5`): the original download script rewrites the ONNX graph's input/output dimensions to dynamic so `det_input_size` keeps working. Shape metadata only; every tensor value is the upstream one. |

So "the model file is not the upstream bytes" and "no weight changed" are both true: the difference
is a metadata edit the original code performs, not a different detector.

### Assumptions

- The supplied videos are readable by OpenCV with their timestamps intact; a file is processed whole,
  a live stream runs until it is stopped.
- One camera is one scene: `face_id` is a visitor within one output directory, matched by cosine
  similarity on ArcFace embeddings, not a global identity.
- The clock state of a 15 W laptop changes throughput run to run, so results are reported as ranges
  and a single best run is never presented as the expected number.
- The evaluator's own video, machine and thresholds are unknown; nothing here is tuned to a specific
  file, and no accuracy figure is claimed beyond the event match on the videos in `data/`.

## Videos

Open https://drive.google.com/drive/folders/1ItGjsE9Txn2nJzQ8VAMUNOMkwaDMzCw8 and download the 23 videos in its **Video Datasets** folder (22 `record_20250620_*.mp4` recordings and `video_sample1.mp4`) into `data/`. Use whichever you like. Video files are git-ignored.

## Run

```bash
python run.py --source data/record_20250620_190324.mp4 --config config.json --out out/
```

`--source` takes a video file, an `rtsp://` URL, or a camera device (`0`, `2`, `camera:0`); `--out` is the output directory. For the in-person live round — config, pre-flight and fallbacks — see [docs/LIVE_ROUND.md](docs/LIVE_ROUND.md).

- A file is processed to the end, then the program exits with code 0.
- A live stream runs until Ctrl+C or SIGTERM.
- If a live stream drops, it is reconnected.
- A camera is read by the same latest-frame reader as RTSP: a slow pipeline skips frames instead of
  falling behind, wall-clock lag stays at one frame, and its timestamps come from the monotonic
  clock, because a camera's `CAP_PROP_POS_MSEC` is not reliable. A missing, busy or
  permission-blocked device fails immediately with `error: cannot open camera 0: …` and exit code 1.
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
| Session options: sequential execution, 1 inter-op thread, thread spinning off | Both models are one linear graph, so the parallel executor only added hand-offs; idle workers burned CPU between frames. Detection went 311 ms → 85 ms and CPU per detection dropped from 0.68 s to 0.52 s (RESULTS.md, session-options table). |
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

![Crash recovery test](docs/screenshots/crash_recovery.png)

*A forced process kill, the rerun into the same output directory, and the consistency check that
follows. Exit code 0 with every entry matched to its exit.*

Optional dashboard (never imports `vcount`, opens files read-only, shows aggregate counts and recent error lines — no crops, embeddings or per-visitor history):

```bash
python dashboard.py --out out/ --baseline benchmarks/baseline_190324.json
# http://127.0.0.1:8765
```

![Status dashboard](docs/screenshots/dashboard.png)

*The optional dashboard reading the committed sample run: 22.70 fps, 644 MB peak, the output check
PASS, and the same baseline-versus-final table as RESULTS.md. Aggregate counts only.*

## Benchmark methodology

- **Same machine, same video, same evaluator, same weights**; one change at a time. Full scorecards
  and the verbatim evaluator output are committed in `benchmarks/`.
- `eval.py` runs `run.py` as a **separate process** and samples CPU time and RSS of the process tree
  from outside every 200 ms, so instrumentation is not part of what is measured. Latency comes from
  the run's own `metrics.json` (frame read → frame finished).
- The original was captured from `git c1831b6` **before the first edit** with `--save-baseline`; the
  4K original was run from a clean `git worktree` of the same commit. Every later run compares
  against that file: event type, order and time within 0.25 s, plus counts and per-event artefacts.
- **One run per configuration** (each is a whole 60 s video). A 15 W laptop moves ±20–25% run to run
  with clock state, so repeats are reported where they exist (the worker sweep) and a single run is
  never presented as a stable number. The headline is a range for that reason.
- The evaluator's `vs baseline:` line compares against the *stored* 2026-11-27 baseline, so runs from
  later sessions print 13–17×; those cross-session ratios are not used in the summary. Same-session
  pairings are 4.6×–8.6×.
- **`eval.py` has one repaired function**, in its post-kill check only; every scorecard here except
  the two kill tests came from the unmodified checker. The pristine evaluator is
  `benchmarks/eval_original.py`, the diff `benchmarks/eval_repair.diff`, and the reasoning is in
  [RESULTS.md](RESULTS.md). No measurement path was changed.

## Benchmark summary

Two videos, same machine, same evaluator, before and after (full scorecards in
`benchmarks/*.log`; a run's own `scorecard.json` lives in its `out/` directory, which is git-ignored):

| Video | Metric | Original | **Build C — intermediate, 1 detector session** | Change |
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

### Intermediate build C — single detector session (superseded)

The table above is **build C**, the single-session build, measured on two videos. It is kept because
it produced the recorded 8.6× pairing and the 4K / second-video numbers; it is **not** the submitted
build, and its figures are not quoted as the final result.

### Final submitted build — four detector sessions (`config.json`)

The submitted build adds four concurrent detector sessions on top of build C. It was measured on the
reference video only, so the 4K and third-video rows above are *not* claimed for it:

| Metric | Original | Submitted build (4 workers) | Change |
| --- | --- | --- | --- |
| Throughput | 1.49 fps | **13.88–25.45 fps (best 25.45)** | 9.3×–17.1× vs the stored baseline; **4.6×–8.6×** same-session |
| CPU-seconds | 6671.9 | 428.8–696.1 | **−90% to −94%** |
| Peak RAM | 908 MB | 639–645 MB | **−29%** (build C was −52%) |
| p95 latency | 50 282 ms | 879–1 652 ms | **−97% to −98%** |
| Output check | PASS, 6/3 | PASS, 6/3, **6/6 matched** | unchanged |

Four workers reached **25.45 fps at a cold start (1.02x real time)**, p95 879 ms — and measured
13.88–18.7 fps (0.55–0.75x) once the machine was hot, in the same session or the next. The
original, run in the same session, measured 4.08 and 2.25 fps, i.e. a **4.6x–6.2x** speedup on that
day rather than 8.6x — the ratio moves with the machine's clock state. One caution about reading the
raw logs: `eval.py`'s `vs baseline:` line compares against the stored 2026-11-27 baseline, so later
runs print 13–17×; that number crosses sessions. [RESULTS.md](RESULTS.md) has both pairings, the
worker sweep with its repeats, and the authoritative final table.

![Original baseline scorecard](docs/screenshots/baseline_scorecard.png)

*The unmodified code on the reference video, from `benchmarks/baseline_190324.log`: 1.49 fps, 0.06×
real time, 6671.9 CPU-seconds, 908 MB peak. This is the run every later scorecard is compared with.*

![Same-session pairings](docs/screenshots/benchmark_comparison.png)

*The three same-session pairings behind the 4.6×–8.6× range. Read the ratio from its row: the 8.6×
row is build C (one session), the other two are the final four-session build in a hot session.*

## Known limitations

- **Throughput still falls during a run** (14.35 → 10.69 fps over the 60 s video, −26%). That is
  thermal: this is a 15 W laptop at 1.7 GHz base, and the trend is the same in the original code. On
  a desktop CPU the absolute numbers will differ; the ratio between before and after is what the
  engineering targets.
- **`mirror_every: 2` is a small behavioural change**, kept because it matched the original's events
  on three videos (6/6, 12/12, 2/2 within 0.25 s) — evidence, not a guarantee for unseen footage. A
  face that the direct pass misses on a given cycle is now retried on the next one (≤ 0.08 s later at
  25 fps and `detection_frame_skip: 2`), which is far inside `track_max_age_s` (1.0 s), `exit_grace_s`
  (2.0 s) and the evaluator's 0.25 s comparison tolerance. Setting it back to `1` restores the
  original retry schedule; it is the one intentional behaviour change in this build.
- **0.55×–1.02× real time on this laptop, depending on how hot it is**: 1.02× (25.4 fps) from a cold
  start, 0.66–0.75× (16.5–18.7 fps) after 15 minutes of continuous benchmarking as the 15 W package
  throttles, 0.55× (13.9 fps) in the worst run measured. The remaining cost is the detector itself,
  unchanged weights and unchanged input size. Quote the range, not the best run.
- **Concurrent detector sessions help, but less than the core count suggests.** `detector_workers: 4`
  gave 25.45 fps against 20.64 for one session (+23%); four sessions already saturate this package's
  power budget, which is why 8 was not tried beyond the sweep in RESULTS.md. Each session is narrower
  (12 threads split four ways), so the gain is throughput, not latency: p50 latency is unchanged.
- **Durability is verified for a forced process kill, not for an OS crash or a power cut.**
  `PRAGMA synchronous=NORMAL` plus the commit order means a `SIGKILL`/`TerminateProcess` leaves no
  row without its crop and no `events.jsonl` line without its row; the next start reconciles. Graceful
  shutdown (Ctrl+C/SIGTERM) is also tested. An OS crash or power loss mid-write is **not tested** and
  could require restoring `visitors.db` from backup. This is documented in `vcount/store.py`.
- **On a live stream the prefetcher still holds `prefetch_frames` frames** (8), which at 25 fps
  arriving and 13 fps processed is ~0.3 s of avoidable lag in p95. `prefetch_frames: 1` is the knob
  for a latency-critical camera; the shipped value is the file path's, because one config serves both.
- **Detection recall is unchanged but not improved**: small or side-on faces are still missed exactly
  as before, and the quality gate still refuses to register blurry crops.
- The 60 s comparison uses the video the original README documents; the organisers' unseen videos,
  cameras and hardware may shift the absolute numbers.

## Sample output

`samples/` is the output of one real run on the reference video, and it is complete as the task
requires: `events.jsonl`, `events.log`, `metrics.json`, `scorecard.json`, `visitors.db` **and the six
face crops** under `samples/logs/entries|exits/2026-11-29/`, each matching the `crop` path of its
event. The script that regenerated it is in [samples/README.md](samples/README.md).

## Privacy and data handling

- The dataset videos are **git-ignored** (`data/.gitignore`) and are not redistributed here.
- **The six sample face crops are committed on purpose**, because the task requires "sample output
  from one of the videos: logs, face crops and database entries", and the owners of the footage
  confirm that the people appearing in it consent to its use and publication. They are six
  low-resolution frames from one video and exist only to demonstrate that every event writes its crop
  (`logs/entries|exits/YYYY-MM-DD/`). No other crops are committed, and none of the 23 supplied videos
  is.
- The `embedding` column in `samples/visitors.db` is replaced by a 74-byte explanatory placeholder,
  not a biometric template — this is true in **every revision of that file in Git history** (checked).
  The task asks for database *entries*, not biometric templates, so the rows are real and the vectors
  are not.
- The dashboard shows aggregate counts and recent error lines (which may include a numeric
  `face_id`), never crops, embeddings or a per-visitor movement history, and opens files read-only.
- Benchmark logs contain no paths, user names, crops or face data — only scorecards and counters.
- If the organisers ask for the crops to be withdrawn, delete `samples/logs/`; the `crop` paths in
  `events.jsonl` stay correct and regenerate byte-for-byte with the command in `samples/README.md`.

## Model licences

- `w600k_mbf.onnx` (InsightFace `buffalo_s`): InsightFace's pretrained models are available for **non-commercial research purposes only**. See https://github.com/deepinsight/insightface#license.
- `yolov8n-face.onnx`: YOLOv8-face by derronqi (https://github.com/derronqi/yolov8-face), GPL-3.0, built on Ultralytics YOLOv8 (AGPL-3.0). The ONNX export comes from https://github.com/hpc203/yolov8-face-landmarks-opencv-dnn.

This project is a part of a hackathon run by https://katomaran.com
