# PROGRESS — engineering log

Status: **complete**. Final numbers are in [RESULTS.md](RESULTS.md); the defence of each change is in
[INTERVIEW.md](INTERVIEW.md); usage, config and limitations are in [README.md](README.md).

Machine: Intel Core i7-1255U (2 P-cores + 8 E-cores, 12 logical), 15.7 GB RAM, Intel UHD Graphics
(no CUDA — CPU only), Windows 11, Python 3.12.10, and the pins in `requirements.txt` installed exactly
(`numpy 2.3.5`, `onnxruntime 1.31.1`, `opencv-python-headless 4.14.0.94`, `onnx 1.23.2`,
`psutil 7.2.2`).

Original repository checkpoint: git commit `c1831b6` "Original unmodified visitor counter (hackathon
baseline checkpoint)". `git diff c1831b6 --stat` is the complete change set.

## Phase 1 — analysis and baseline

### Architecture (unchanged by this work)

```
run.py ── CLI, signals, metrics.json
  ├─ vcount/config.py      config.json load + validation                  (added)
  ├─ vcount/store.py       visitors.db, events.jsonl, events.log, crops
  ├─ vcount/models.py      builds detector + recogniser sessions
  │   ├─ vcount/runtime.py     ONNX Runtime session factory + threads     (added)
  │   ├─ vcount/detector.py    YOLOv8n-face, DFL decode, NMS
  │   ├─ vcount/align.py       Umeyama alignment + crop quality
  │   ├─ vcount/recognition.py ArcFace w600k_mbf + gallery
  │   ├─ vcount/tracker.py     IoU tracker
  │   ├─ vcount/visits.py      entry/exit state machine
  │   └─ vcount/pipeline.py    per-frame loop, detection skip, mirror retry, prefetcher
  └─ vcount/source.py      video file / RTSP with reconnect
eval.py                    external scorecard (one post-kill check repaired; RESULTS.md)
```

### Verified bottlenecks (measured before changing anything)

| # | Finding | Evidence | Impact |
|---|---|---|---|
| 1 | `Detector.detect()` built a **new `ort.InferenceSession` on every call** | 296.2 ms per session build (mean of 5); `detect()` measured 1 198–1 998 ms | dominant (~222 s of the 1 022 s run) |
| 2 | 12 intra-op threads, inter-op 12, `ORT_PARALLEL`, spinning on | 310.8 ms/detection, 0.68 CPU-s/detection | large |
| 3 | Prefetch queue held 48 full-resolution frames | 48 x 12.2 MB = 561 MB; peak RSS 903 MB, p50 latency 8.8 s | large (memory + latency) |
| 4 | Mirror retry ran a second full inference on 68% of cycles | 513 of 751 cycles, counted by the new `work` counters | large (41% of inferences) |
| 5 | Full-frame PNG per event (undocumented in the output format) | 12 MB per event of I/O | moderate |
| 6 | One commit + one `fsync` per event, per face, and again per frame | `add_face()`/`add_event()`/`flush()` all committed | moderate |
| 7 | `logging.FileHandler` flushed per record | several write syscalls per frame | small |
| 8 | Crops written *after* the DB commit and the jsonl line | a kill in that window leaves a row/line without its image | correctness |
| 9 | No config validation; a bad key failed mid-run as `KeyError` | code inspection | reliability |
| 10 | `crop_face()` computed twice per track per cycle | `process()` + `visits.seen()` | small |

Measured stage costs, one detection on 2688x1520: letterbox `INTER_AREA` 4.6 ms, canvas + blob
26.8 ms, inference 310.8 ms (original session options), plus 296 ms of session construction per call.
(An earlier 41.4 ms resize reading was polluted by a preceding session build and is not used.)

### Baseline scorecard

`eval.py --save-baseline benchmarks/baseline_190324.json` on
`data/record_20250620_190324.mp4` (1502 frames, 60.0 s, 2688x1520 @ 25.033 fps):

**1.49 fps (0.06x real time), 6 671.9 CPU-seconds, 6.53 cores busy, 908 MB peak RSS,
p50/p95 latency 37 172/50 282 ms, PASS (6 events, 3 visitors).**

## Phase 2 — implementation (all measured, one change at a time)

| Step | Change | fps | CPU-s | Peak RSS | p95 | Events |
|---|---|---|---|---|---|---|
| — | original | 1.49 | 6 671.9 | 908 MB | 50 282 ms | 6/3 PASS |
| A | one session per model + session options + batched store + buffered log | 6.82 | 1 014.6 | 903 MB | 9 276 ms | 6/6 identical |
| B | + `prefetch_frames: 8` (was 48) | 10.53 | 712.6 | 437 MB | 1 211 ms | 6/6 identical |
| C | + `mirror_every: 2` (= submitted) | **12.81** | **598.8** | **436 MB** | **1 018 ms** | 6/6 identical |

Files modified: `vcount/detector.py`, `vcount/models.py`, `vcount/pipeline.py`, `vcount/store.py`,
`run.py`, `config.json`, `.gitignore`.
Files added: `vcount/runtime.py`, `vcount/pool.py`, `vcount/config.py`, `tests/` (41 tests), `scripts/bench_detect.py`,
`dashboard.py`, `docs/DEMO.md`, `README.md`, `RESULTS.md`, `INTERVIEW.md`, `PROGRESS.md`,
`benchmarks/`, `samples/`.

Validation on other inputs: `video_sample1.mp4` (4K) 2.96 → 12.62 fps with 12/12 events identical;
`record_20250620_184302.mp4` 8.14 → 10.47 fps with 2/2 events identical.

Rejected, with reasons recorded: thread-count tuning (inside the noise band), smaller detector input
(costs small-face recall), removing the mirror retry (could lose a visitor). Concurrent detector
sessions were rejected once as unmeasured and later shipped after a proper sweep on 2026-11-28
(`detector_workers: 4`, +23%; RESULTS.md).

## Phase 3 — final benchmark, docs, submission

- Final scorecard re-run against the saved baseline: **8.60x**, output unchanged (build C, one
detector session). The submitted build adds four sessions: 13.88–25.45 fps over its runs, 6/6 events
matched every time.
- Kill test (`--kill-after 20`): killed at a database write, output checked, rerun into the same
  `--out`, full check passes (6 events, 6/6 baseline events still matched).
- `python -m pytest tests -q`: 41 passed.
- Dashboard verified by starting it and exercising `/`, `/api/status` and a 404 path.
- Documentation complete: README (setup, architecture, config, output, testing, benchmarks,
  limitations), RESULTS (scorecards, methodology, per-change evidence, reliability, trade-offs),
  INTERVIEW (defence and Q&A), `docs/DEMO.md` (3–5 minute demonstration script and commands),
  `samples/` (real run output without personal images).

## Still open

- The demonstration video itself has to be recorded by a human (script and commands are ready in
  `docs/DEMO.md`).
- Absolute figures are for this 15 W laptop; the organisers' hardware will differ.
- Throughput still falls ~26% across a 60 s run (thermal), in the original code as well.
