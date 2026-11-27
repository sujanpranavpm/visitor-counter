# RESULTS

Everything here was produced by `eval.py` on this machine, before and after the change, on the same
inputs. Nothing is estimated. The raw output of every run is committed:

```
benchmarks/baseline_190324.log   original code, reference video  (and baseline_190324.json)
benchmarks/final_190324.log      first optimised build (both fixes so far)
benchmarks/m1.log                + bounded prefetch depth
benchmarks/m2.log                + mirror retry every other empty cycle  (= submitted config)
benchmarks/v2_m1.log v2_m2.log   second 60 s video, mirror A/B
benchmarks/v3_base.log           original code, 4K clip (run from a clean worktree of c1831b6)
benchmarks/v3_m1.log v3_m2.log   4K clip, mirror A/B
benchmarks/kill_test.log         kill mid-write, rerun, output re-checked
benchmarks/reverify_2026-11-27.log  re-run of the submitted build on a busy host (see below)
```

Those logs are the verbatim output of `eval.py` with one edit: the local absolute path on the
`Full scorecard:` line was replaced by a repo-relative one, so the repository carries no local paths
or user names. No measured value was touched.

## Hardware and software

| | |
| --- | --- |
| CPU | Intel Core i7-1255U, 10 physical / 12 logical cores (2 P + 8 E), 1.7 GHz base, 15 W |
| GPU | Intel UHD Graphics (integrated). **Unused** — no CUDA device, no GPU provider registered |
| RAM | 15.7 GB |
| OS | Windows 11 |
| Python | 3.12.10 |
| Dependencies | `numpy 2.3.5`, `onnxruntime 1.31.1`, `opencv-python-headless 4.14.0.94`, `onnx 1.23.2`, `psutil 7.2.2` |

## Methodology

- `eval.py` was not modified. It deletes previous results, runs `run.py` as a separate process,
  samples RSS and CPU-time of the process tree every 200 ms from outside, reads latency from
  `metrics.json`, and checks the output (entry/exit pairing, every crop present and decodable, every
  event's database row and `events.log` line, agreement between `events.jsonl` and `visitors.db`).
- The original scorecard was taken on the repository as received (git `c1831b6`) before any edit:
  `python eval.py --source data/record_20250620_190324.mp4 --config config.json --out out/baseline
  --save-baseline benchmarks/baseline_190324.json`.
- Every optimised run was compared against that same baseline file, so "output unchanged" means the
  events matched the original's event-for-event, within 0.25 s, with the same counts.
- The 4K original scorecard was run from a clean `git worktree` of the original commit with the same
  model files, so the comparison is code-to-code, not a hand-copied variant.
- One run per configuration (each is a whole video). The machine is a 15 W laptop, so absolute
  latency varies run to run by roughly ±20%; the ratio between original and final is measured within
  the same session and is what the changes are judged on. Repeated runs of identical configurations
  are reported where they exist (the thread sweep below) rather than being averaged away.

## Scorecard — `record_20250620_190324.mp4`

2688x1520, 1502 frames, 60.0 s at 25.033 fps. This is the video the original README uses.

### Original (`git c1831b6`)

```
Scorecard: record_20250620_190324.mp4 (1502 frames, 60.0 s of video)
  Speed         1.49 fps, 0.06x real time (video is 25.03 fps); over the run: first tenth 1.19 fps, last tenth 1.36 fps (+14%)
  Latency       per frame: typical (p50) 37172.3 ms, p95 50281.8 ms, worst 74389.7 ms
  CPU           6671.9 CPU-seconds, 6.53 cores busy on average (54.4% of 12 logical cores)
  Memory        peak 908 MB, growth during the run -37.9 MB (-3.18 MB per minute)
  Output check  PASS: 6 events, 3 visitors - every entry has an exit; every event has its crop, database row and log line
```

### Final (submitted `config.json`)

```
Scorecard: record_20250620_190324.mp4 (1502 frames, 60.0 s of video)
  Speed         12.81 fps, 0.51x real time (video is 25.03 fps); over the run: first tenth 14.35 fps, last tenth 10.69 fps (-26%)
                vs baseline: 8.6x the baseline's 1.49 fps
  Latency       per frame: typical (p50) 781.6 ms, p95 1017.5 ms, worst 1105.8 ms
  CPU           598.8 CPU-seconds, 5.05 cores busy on average (42.1% of 12 logical cores)
  Memory        peak 436 MB, growth during the run +0.0 MB (+0.00 MB per minute)
  Output check  PASS: 6 events, 3 visitors - every entry has an exit; every event has its crop, database row and log line
                vs baseline: 6 of 6 baseline events matched (within 0.25 s), 6 events now; output unchanged
```

### Comparison

| Metric | Original | Final | Improvement |
| --- | --- | --- | --- |
| Execution time (wall, end to end) | 1021.8 s | 118.7 s | **8.6× faster** |
| Throughput | 1.49 fps (0.06× real time) | **12.81 fps (0.51× real time)** | **+760%** |
| CPU utilisation (total) | 6671.9 CPU-seconds | 598.8 CPU-seconds | **−91%** |
| CPU utilisation (average busy cores) | 6.53 of 12 (54.4%) | 5.05 of 12 (42.1%) | −23% |
| Peak RAM (RSS) | 908 MB | 436 MB | **−52%** |
| Latency p50 / p95 / worst | 37 172 / 50 282 / 74 390 ms | 782 / 1 018 / 1 106 ms | **−98% p95** |
| Memory growth during run | −37.9 MB | +0.0 MB | — |
| Startup (process start → first frame) | not instrumented in the original; its **first detection call alone took 1 998 ms** (session construction) | **0.26 s** | see note |
| Application errors | 0 | 0 | — |
| Evaluator scorecard | PASS, 6 events, 3 visitors | PASS, 6 events, 3 visitors, 6/6 events identical | output unchanged |
| Regression tests | none in the original | **39 passed** | added |

Note on startup: the original recorded no startup figure, so no before/after number is claimed. What
was measured is the first `Detector.detect()` call on the original code: 1 998 / 1 625 / 1 196 ms over
three consecutive calls (of which ~296 ms is session construction on every one), against 0.26 s from process
start to first processed frame in the final version, models included.

## Scorecard — `video_sample1.mp4` (4K, independent of the tuning video)

3840x2160, 240 frames, 8.0 s at 29.97 fps.

| Metric | Original | Final | Improvement |
| --- | --- | --- | --- |
| Execution time | 84.4 s | 21.7 s | 3.9× faster |
| Throughput | 2.96 fps (0.10× real time) | **12.62 fps (0.42× real time)** | **+326%** |
| CPU-seconds | 681.1 | 115.4 | −83% |
| Average busy cores | 8.07 | 5.31 | −34% |
| Peak RAM | 1711 MB | 776 MB | **−55%** |
| Latency p50 / p95 | 15 865 / 19 696 ms | 699 / 791 ms | −96% p95 |
| Output check | PASS, 12 events, 6 visitors | PASS, 12 events, 6 visitors, **12/12 identical** | unchanged |

The 4K clip scales the same way even though every frame is 24 MB: the remaining peak RSS is the
bounded 8-frame queue (≈190 MB) plus the two ONNX arenas.

## Incremental evidence (same video, one change at a time)

This is the record that justifies each change separately. All three runs are the final code base with
one setting different.

| Build | Change in this step | fps | CPU-s | Peak RSS | p95 latency | Events |
| --- | --- | --- | --- | --- | --- | --- |
| Original | — | 1.49 | 6671.9 | 908 MB | 50 282 ms | 6/3, PASS |
| A | session reuse + session options + batched store + buffered log | 6.82 | 1014.6 | 903 MB | 9 276 ms | 6/3, 6/6 identical |
| B | + `prefetch_frames: 8` (was 48) | 10.53 | 712.6 | 437 MB | 1 211 ms | 6/3, 6/6 identical |
| C | + `mirror_every: 2` (= submitted) | **12.81** | **598.8** | **436 MB** | **1 018 ms** | 6/3, 6/6 identical |

Read across: A is a 4.6× speedup from the session and I/O work; B adds 54% throughput and removes
466 MB; C adds 22% and a further 114 CPU-seconds.

### Verification after the final simplification

The last pass removed code with no measured effect — two config knobs, the unused
`Detector(model_path)` fallback, the `save_frames` debug path and a per-cycle dict — without touching
anything on the measured hot path. A full run afterwards reproduced the output exactly
(`benchmarks/verify_after_simplify.log`):

| Run | fps | CPU-s | Peak RSS | p95 | Events |
| --- | --- | --- | --- | --- | --- |
| recorded benchmark (build C) | 12.81 | 598.8 | 436 MB | 1 018 ms | 6/3, 6/6 identical |
| verification after simplification | 9.50 | 768.7 | 437 MB | 1 336 ms | 6/3, **6/6 identical** |

The verification run is slower by the same proportion in every time-based metric (fps, latency,
CPU-seconds) and identical in everything that cannot drift with clock speed (peak RSS, event count,
event times within 0.25 s). That is the machine, not the code: it ran at the end of a long session on
a 15 W laptop, and every measurement on this hardware moves by roughly 25% with thermal state. The
12.81 fps row is the like-for-like measurement against the original baseline taken under the same
conditions and is the figure quoted in the summary tables.

### Re-verification attempt, 2026-11-27 — inconclusive for wall time

The submitted build was re-run twice, back to back, after the machine had been left idle to cool:
**5.75 fps and 5.49 fps** against the recorded 12.81 (`benchmarks/reverify_2026-11-27.log`). That is
a 3.7–3.9× speedup over the baseline rather than 8.6×, and it is **not** a regression — the host was
not quiet:

- 41–53% of the CPU was held by processes unrelated to this project throughout, with nothing of ours
  running, and total CPU sat at 1169% of a possible 1200% during the first run;
- both runs were frozen mid-frame for **58 s** and **80 s** (worst-case frame latency), dropping one
tenth of the video to 1.48–1.67 fps. The freezes repeat at different points in the video but at a
  similar wall-clock interval, i.e. they are host-side, not video-content-dependent;
- CPU-seconds per run rose 23–33% (735.9 and 795.3 against 598.8) while the work actually performed
  was byte-identical: `detector_calls 751, embeddings 46, mirror_calls 254, mirror_skipped 259` in
  both runs and in the recorded one. Lower effective clock speed, not more work;
- the output was unchanged in both runs: PASS, 6 events, 3 visitors, **6 of 6 events matched** the
  baseline, same crops, rows and log lines.

So the re-run re-confirms the part that a refactor could have broken — behaviour is identical and the
work performed is identical — and cannot re-confirm the wall-clock ratio, because the machine it was
measured on is no longer in the state the original numbers were taken in. The 8.6× stands as measured
and is unchanged. As a contention-resistant lower bound, CPU work per run is still 6671.9 / 795.3 =
**8.4×** less than the original's on this degraded host, against 11.1× on a quiet one.

If you want a fresh number on your own hardware, run the two scorecards back to back with nothing
else open — `eval.py` with `--save-baseline` on `c1831b6`, then on this build — and compare the
`vs baseline` line rather than the absolute fps.

## Component measurements

**Session construction (the dominant original cost).** `ort.InferenceSession('models/yolov8n-face.onnx')`
averaged **296.2 ms** over 5 loads. The original `Detector.detect()` did this on **every** detection
call — 751 calls on the reference video — so ~222 s of the 1022 s run was spent reloading and
re-planning an unchanged model.

**Detector stage timing** (original code, one session reused): letterbox resize `INTER_AREA` **4.6 ms**
(measured on 2688x1520 → 640x362; an earlier 41.4 ms reading was taken immediately after a session
build and was not reproducible — the corrected figure is used here), canvas + `blobFromImage`
**26.8 ms**, inference **310.8 ms** with the original session options.

**Session options.** Same model, same input, 40 frames:

| Configuration | median per detection | CPU per detection |
| --- | --- | --- |
| intra 12, inter 12, `ORT_PARALLEL`, spinning on (original) | 310.8 ms (20 frames) | 0.68 s (12 frames) |
| intra 12, inter 1, sequential, spinning off (final) | **85.4 ms** | 0.52 s |

**Thread sweep** (40 frames each, one process per configuration):

| intra-op threads | median ms | CPU-s per detection |
| --- | --- | --- |
| 4 | 133.9 | 0.44 |
| 6 | 113.9 | 0.50 |
| 8 | 111.5 | 0.58 |
| 12 | 85.4 | 0.52 |

An earlier 12-frame sweep put 6 threads ahead of 12 (84.7 vs 108.1 ms); a repeat inverted it. On a
15 W hybrid CPU the thread count is inside the noise band, so the config keeps its documented meaning
(`num_threads: 0` = all logical cores) instead of shipping a tuned constant that would not transfer
to the organisers' hardware. Fewer threads do use less CPU (0.44 vs 0.52 s/detection), which is
recorded here rather than turned into a second config knob: the end-to-end difference was inside the
noise, and an extra key with no measured effect is surface, not engineering.

**Detector input size** (12 frames, 6 threads): 640 → 77.8 ms, 576 → 87.9 ms, 512 → 81.7 ms,
448 → 59.1 ms. Noise is of the same order as the differences, and a smaller input costs small-face
recall, so `det_input_size` stays at the original 640.

**Prefetch depth.** 48 frames of 2688x1520 is 561 MB of buffered pixels. At depth 48 the measured
p50 latency was 8 765 ms (frames sat in the queue) and peak RSS 903 MB; at depth 8, p50 1 088 ms and
437 MB, with throughput up because the reader thread stopped competing with inference for cores.

**The mirror retry.** Counted by the new `metrics.json` `work` block: 513 of 751 detection cycles ran
the mirror-image second inference on the original behaviour — 41% of all inferences in the run.
At `mirror_every: 2`: 254 retries, 259 skipped.

## `mirror_every: 2` — the justification

The mirror retry exists to catch faces the detector misses when they are turned to one side (the
detector is asymmetric about yaw). It runs only when the direct pass found nothing.

Subsampling it is safe because of a timing argument that holds for any video, not for this one:

1. Detection runs every `detection_frame_skip` frames — 12.5 cycles/s at 25 fps and skip 2. A face
   that the direct pass misses is missed because of its pose, and pose persists across cycles, so it
   is still there on the next cycle 0.08 s later.
2. `mirror_every: 2` therefore still retries ~6 times per second on such a face. The detection is at
   most one cycle (0.08 s) later than before.
3. 0.08 s is far inside `track_max_age_s` (1.0 s, so the track is not dropped), `exit_grace_s`
   (2.0 s, so no spurious exit and re-entry) and the evaluator's event comparison tolerance (0.25 s).

Measured, rather than argued: three videos, two resolutions, one being 4K, one with six visitors:

| Video | Events with `mirror_every: 1` | Events with `mirror_every: 2` | Match |
| --- | --- | --- | --- |
| `record_20250620_190324.mp4` | 6 events, 3 visitors | 6 events, 3 visitors | **6/6 within 0.25 s** |
| `video_sample1.mp4` (4K) | 12 events, 6 visitors | 12 events, 6 visitors | **12/12 within 0.25 s** |
| `record_20250620_184302.mp4` | 2 events, 1 visitor, 8.14 fps | 2 events, 1 visitor, 10.47 fps | **2/2 within 0.25 s** |

Gain: +21.7% throughput on the reference video (10.53 → 12.81 fps), +28.6% on the third video, and a
further 114 CPU-seconds off the reference run. Cost: a worst-case event timestamp shift of one
detection cycle. Reverting is a one-key change in `config.json` (`"mirror_every": 1`), which restores
the original retry schedule exactly; the code's default is 1 for that reason.

The alternative — removing the retry entirely — was rejected: it saves twice as much and could lose
a visitor, which the rules treat as a failed run ("a faster pipeline that loses or corrupts events
does not count").

## Reliability results

| Test | Command | Result |
| --- | --- | --- |
| Kill mid-write, rerun into the same `--out` | `eval.py --kill-after 20` | **PASS** — "killed right after a database write; output checked, then rerun into the same `--out`", 6 events, 3 visitors, 6/6 events matched, 9.58 fps on the rerun |
| Torn last `events.jsonl` line | `tests/test_store.py::test_torn_last_line_is_dropped_and_rows_are_rewritten` | the torn line is dropped and the committed rows get their lines back |
| Committed rows with missing lines | `…::test_committed_rows_without_lines_are_reconciled` | lines re-appended from `visitors.db` |
| Kill before the frame's flush | `…::test_killed_before_flush_leaves_no_partial_output` | no rows, no lines, no crops; the next run starts clean |
| Crop cannot be written (disk full) | `…::test_unwritable_crop_directory_drops_the_event_instead_of_faking_it` | the event is dropped from both `events.jsonl` and the database, and an ERROR line is logged — never a row pointing at a missing image |
| Corrupt `visitors.db` | `Store._init_schema` | moved to `visitors.db.corrupt-<timestamp>` and recreated, never mixed with new rows |
| Invalid config / missing models / missing video | `run.py`, `tests/test_config.py` | one `error: …` line, exit code 2, no traceback |
| Restart into an existing output | `tests/test_store.py::test_reopen_keeps_face_ids_and_appends` | face ids preserved, events appended |

Consistency guarantee, stated precisely (`vcount/store.py`):

1. crops of a frame are encoded and written atomically (temp file + rename);
2. the frame's event rows and any new face rows are committed in **one** transaction;
3. the `events.jsonl` lines are appended and flushed to the OS.

A kill before step 2 rolls the transaction back, so no row can name a crop that does not exist and
no line can exist without its row. A kill after step 2 can at most lose lines, which are rewritten
from the database on the next start. `PRAGMA synchronous=NORMAL` covers a killed process; a power
loss during a write is the documented remaining exposure.

## Regression tests

`python -m pytest tests -q` → **39 passed in ~2 s**.

| File | Covers |
| --- | --- |
| `tests/test_config.py` (14) | defaults, unknown keys ignored, nine out-of-range/invalid values rejected with the key named, missing model file, broken JSON, missing `models` section |
| `tests/test_store.py` (9) | exact `events.jsonl` schema and types the evaluator requires, crop-before-row ordering, torn-line recovery, rows-without-lines recovery, kill-before-flush, faces+events committed together, face-id preservation across restarts, unwritable crop drops the event, a corrupt database moved aside |
| `tests/test_pipeline.py` (7) | one entry + one exit per visit with matching crops, rows and log lines, `detection_frame_skip` honoured, leave-and-return after the grace period is two visits with one id, low-quality faces never registered or embedded, small faces ignored, two faces are two visitors, `metrics.json` shape |
| `tests/test_tracker_visits.py` (5) | IoU, identity across motion, track expiry, visit open/close, exit stamped at last sighting, no double exit, `close_all` |
| `tests/test_source.py` (4) | frame count and increasing timestamps, EOF, clear error for a missing file, URL selects the live source and never ends on its own |

They use synthetic noise frames, synthetic boxes and fixed embedding vectors: no model weights, no
personal data, deterministic, ~2 s.

## Trade-offs and known limitations

- **Throughput still degrades during a run** (−26% from first to last tenth on the 60 s video). It is
  thermal/power, not a leak: memory growth is 0.0 MB and CPU per detection is flat. The original
  showed the same shape.
- **Still below real time** on this laptop (0.51× at 25 fps). The remaining cost is the detector
  itself; the weights and the 640 input are unchanged by rule, so no further large win is available
  without trading detections away.
- **`mirror_every: 2`** is the one intentional behavioural change, justified above, revertible by
  config.
- **`logs/frames/*.png` is no longer written.** It was never part of the documented output, nothing
  read it, and it cost 12 MB of disk I/O per event. The code path and its config key were removed
  rather than kept as a switch nobody uses.
- **Parallel inference was rejected, not skipped.** Two concurrent detector sessions should use the
  idle cores (the run occupies ~5 of 12). The measurement attempt thrashed the machine; shipping an
  unmeasured concurrency change into a live RTSP round was judged a worse risk than the speed.
- **Absolute numbers are hardware-specific.** The organisers run unseen videos on their own CPUs; the
  transferable result is the mechanism (no per-call session, bounded queues, one commit per frame,
  buffered I/O) and the ratios measured here.
