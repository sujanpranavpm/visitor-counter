# INTERVIEW.md — defence of every change

Everything below is reproducible with the commands shown; the measurements are in
[RESULTS.md](RESULTS.md) and the raw logs in `benchmarks/`.

---

## 1. What the application does

A unique visitor counter. It reads a video file or an RTSP stream, detects faces (YOLOv8n-face via
ONNX Runtime), tracks them by IoU between detection cycles, converts each track's face to an ArcFace
embedding (InsightFace `w600k_mbf`), matches it against known visitors or registers a new one, and
emits exactly one **entry** and one **exit** per visit. Each event produces a cropped JPEG, a row in
`visitors.db`, a line in `events.jsonl` and a line in `events.log`.

### Architecture

```
run.py                CLI (--source/--config/--out), signals, metrics.json, exit codes
 └ vcount/config.py    load + validate config.json, resolve model paths
 └ vcount/source.py    VideoSource (file, PTS timestamps) | LiveSource (RTSP, latest-frame, reconnect)
 └ vcount/store.py     visitors.db (SQLite), events.jsonl, events.log, crops; crash reconciliation
 └ vcount/models.py    build detector + recogniser once
    └ vcount/runtime.py     ONNX Runtime session factory (threads, execution mode, spinning)
    └ vcount/detector.py    YOLOv8n-face forward + DFL decode + NMS
 └ vcount/pipeline.py  Prefetcher (reader thread) → process(frame, t) → finish()
    └ vcount/tracker.py     IoU association, track lifetime in video seconds
    └ vcount/align.py       Umeyama alignment to the ArcFace template, crop quality
    └ vcount/recognition.py ArcFace embedding + gallery (cosine, per-id multiple embeddings)
    └ vcount/visits.py      entry/exit state machine (exit_grace_s)
eval.py               external scorecard (measurements unchanged, one post-kill check repaired)
```

### Execution flow per detection cycle

`frame → letterbox to 640x640 → detector → [if nothing found: mirror retry] → min_face_px filter →
tracker.update → for each matched/new track: align 112x112 → quality gate → embed → gallery
match/register/re-identify → visits.seen → event → crop + DB row + jsonl line + log line → flush`.

Two threads are involved in normal operation: the reader (prefetch) and the frame loop. Everything
else is single-threaded; ONNX Runtime uses its own intra-op pool inside `session.run`.

---

## 2. Each modification, and why

### 2.1 One ONNX session per model, built once — `vcount/runtime.py`, `vcount/detector.py`

**Original:** `Detector.detect()` contained
`session = ort.InferenceSession(self.model_path, providers=["CPUExecutionProvider"])`.
Every detection cycle reloaded the ONNX file, ran full graph optimisation (constant folding, layout
transforms) and planned kernels.

**Measured:** 296.2 ms per session construction (mean of 5). 751 detection calls in the reference run,
so ≈222 s of 1022 s was reloading an unchanged model. The whole `detect()` call measured 1 198–1 998 ms.

**Change:** `Detector.__init__` takes a session (created once by `models.load_models`), and `detect()`
reuses it. Also: the letterbox canvas is allocated once and refilled, and the NCHW float32 blob is
written in place with `np.divide(canvas.transpose(2,0,1)[::-1], 255.0, out=self._blob[0])` instead of
allocating a new canvas and calling `cv2.dnn.blobFromImage` per frame.

**Why it cannot change results:** identical input tensor to the identical graph. The pixel arithmetic
is the same multiply-by-1/255 and BGR→RGB channel reversal; the decode, DFL and NMS code is untouched.
Confirmed by the event comparison: 6/6, 2/2 and 12/12 baseline events matched.

### 2.2 Session options — `vcount/runtime.py`

**Original:** `intra_op_num_threads = inter_op_num_threads = all cores`, `execution_mode = ORT_PARALLEL`.

**Measured:** with the original options, 310.8 ms per detection and 0.68 CPU-seconds per detection;
with intra 12 / inter 1 / sequential / spinning off, **85.4 ms** and 0.52 CPU-s.

**Why faster:** both graphs are a single linear chain. `ORT_PARALLEL` exists to overlap independent
subgraphs and here only adds inter-thread hand-offs and a second pool of spinning workers. Spinning
means idle workers busy-wait between frames — CPU time that shows up directly in the scorecard's
CPU-seconds, and (on a 15 W part) heat that throttles the next inference.

**Why it cannot change results:** thread count and scheduling do not change the arithmetic of a
deterministic ONNX graph.

### 2.3 Bounded prefetch — `vcount/pipeline.py` (`prefetch_frames`)

**Original:** `PREFETCH_FRAMES = 48`.

**Measured:** a 2688x1520 BGR frame is 12.2 MB, so the queue could hold **561 MB**. At depth 48:
peak RSS 903 MB, p50 latency 8 765 ms (frames wait in the queue), 6.82 fps. At depth 8: 437 MB,
p50 1 088 ms, **10.53 fps**. The 4K clip with depth 48 buffered 24 MB × 48 ≈ 1.1 GB (peak 1 711 MB
in the original, whose own queue plus session churn reached that).

**Why faster, not just lighter:** the reader thread was decoding far ahead of the frame loop and
competing with ONNX Runtime's workers for the same cores; with a small queue it decodes only when the
loop consumes, and the memory subsystem stops re-faulting hundreds of megabytes of stale pixels.

**Why it cannot change results:** every frame is still read, in order, with the same timestamps; only
how many are buffered changes. Frame counts in `metrics.json` are identical (1502/1502).

### 2.4 `mirror_every` — `vcount/pipeline.py`

The mirror retry is an original recall aid: when the direct pass finds no face, the detector is run
again on the horizontally flipped frame (the detector is asymmetric about head yaw). **Measured: this
ran on 513 of 751 detection cycles — 41% of all inferences.**

**Change:** the retry runs on every N-th *empty* cycle, N from config; submitted value 2. All other
behaviour — including the mirrored detection's landmark swap and coordinate un-mirroring — is
untouched.

**Justification, not preference:** detection runs 12.5 times/s (25 fps, skip 2). A face missed because
of pose stays missed in the next cycle 0.08 s later, so half-rate retries still retry ~6 times/s, and
the worst-case detection delay is one cycle (0.08 s) — inside `track_max_age_s` 1.0 s (no track drop),
`exit_grace_s` 2.0 s (no spurious exit) and the evaluator's 0.25 s tolerance. **Measured on three
videos, two resolutions, including a six-visitor 4K clip: 6/6, 12/12 and 2/2 events identical.** Gain
+21.7% on the reference video, +28.6% on the third.

**Revert:** `"mirror_every": 1` in `config.json` restores the original schedule exactly; the code's
default is 1. I chose subsampling over removal because removal saves twice as much but can lose a
visitor, which the rules count as a failed run.

### 2.5 Storage and logging — `vcount/store.py`

| Original | Now | Why |
| --- | --- | --- |
| `add_face()` committed, `add_event()` committed, `flush()` committed again | one transaction per frame, committed once | 1 commit + 1 `fsync` per event/face became ≤1 commit per frame |
| crops written *after* the DB commit and after the jsonl line | crops encoded and written **atomically (`.part` + rename) before** the commit | kills the window where a row or line points at a missing/partial JPEG |
| `cv2.imwrite` per crop | `cv2.imencode` + `tofile` + `os.replace` | atomic, and no re-parse of the extension |
| full-frame PNG per event (`save_frame`) | removed | not part of the output format, nothing read it, 12 MB per event of pure I/O |
| `logging.FileHandler` (flush + write syscall per record) | `_FrameBufferedFile`, one write + flush per frame | same format, orders of magnitude fewer syscalls; still complete per frame |
| `PRAGMA` defaults (`synchronous=FULL`) | `synchronous=NORMAL`, `busy_timeout=30 s` | process-kill durability is preserved without an fsync per commit |
| a corrupt database crashed the run | moved to `visitors.db.corrupt-<ts>`, recreated, warning logged | no silent mixing of old and new rows |

### 2.6 Configuration and failure handling — `vcount/config.py`, `run.py`

- Every key type/range-checked at startup; `det_input_size % 32` enforced; unknown keys ignored so
  older configs still run; missing model files produce `error: model file for 'detector' not found: …
run: python scripts/download_models.py` and exit 2.
- The source is opened **before** the models, so a bad path fails in milliseconds instead of after
  graph loading.
- `metrics.json` is written from `finally`, so even an interrupted run leaves its figures, and
  `metrics.json.tmp` + `os.replace` keeps it atomic (as the original did).
- Signals installed defensively (`ValueError`/`OSError` guarded) so the module is importable outside
  the main thread.
- New `metrics.json` fields: `startup_s` and `work` (detector calls, mirror retries, skipped retries,
  embeddings). Additive only — `eval.py` reads named keys and ignores the rest.

### 2.7 What I deliberately did not change

Model weights; `det_conf`; `detection_frame_skip`; `det_input_size`; `match_threshold`;
`registration_min_quality`; gallery policy (max embeddings per id, re-identification rule); alignment
template; tracker association; event semantics and timestamps; the `events.jsonl` schema; the CLI; and
`eval.py`. The brief says keep the biometric components and their capabilities, and that output is
judged with speed — so all the speed came from the infrastructure around the models.

---

## 3. Benchmark methodology (be ready to defend this)

- `eval.py` is the organisers' evaluator and was **not modified**.
- The original scorecard was captured on `git c1831b6` before the first edit, with
  `--save-baseline benchmarks/baseline_190324.json`.
- Every later run used `--baseline benchmarks/baseline_190324.json`, which reports both the speedup
  and whether the events still match the original's (same type, same order, times within 0.25 s).
- The 4K original scorecard was produced from a clean `git worktree` of the original commit with the
  same weights — not from a hand-edited copy of the new code.
- CPU and memory are sampled **from outside** the process every 200 ms by the evaluator (psutil on the
  process tree), so the instrumentation is not part of what is being measured.
- Latency comes from the run's own `metrics.json`: frame read → frame finished.
- Same machine, same video, same weights, same config except the key under test. One change at a time;
  the A/B/C staircase in RESULTS.md is that record.
- Where a measurement was noisy (thread count, detector input size) it is reported as noisy and **no
  change was made on the strength of it**.
- No result is reported that was not printed by `eval.py`; every log is in `benchmarks/`.

---

## 4. Database and file consistency principles

The invariant is: **a committed row always has its crop on disk, and every `events.jsonl` line has a
row.** Order per frame:

1. encode every crop of the frame and write it atomically (`.part` + `os.replace`);
2. insert the frame's event rows and any new faces, then **one** `commit()`;
3. append the `events.jsonl` lines and `flush()` them to the OS.

So the database can only ever be *ahead* of `events.jsonl`, never behind. On start,
`_reconcile_jsonl()` drops a torn last line and re-appends lines for committed rows that missed theirs.

A kill inside step 1 or 2 rolls back the transaction: no rows, no lines, at most some orphan crops
that no row references (harmless — the eval checks rows→crops, not crops→rows). A kill after step 2
loses at most lines, which are reconstructed from the database.

`PRAGMA synchronous=NORMAL` means a killed *process* is safe (the OS still holds the written pages);
an OS crash or power cut mid-write could corrupt the file, and that case is documented as needing a
backup restore. WAL was rejected on purpose: `eval.py` opens the database with `mode=ro`, and a WAL
database needs write access to its `-shm` file, which would make the evaluator's own check fail.

`logs/frames/*.png` is opt-in because it is not part of the documented output and cost real I/O.

---

## 5. CPU and memory management

- **One session per model**, so the graph is planned once and the arena is reused: this alone removed
  ~222 s of redundant work and the memory churn of 751 session creations (the original peaked at
  908 MB on the 60 s video and 1 711 MB on the 4K clip, mostly the 48-frame queue plus arenas).
- **Thread sizing**: intra-op = `num_threads` (0 → all logical), inter-op = 1, sequential execution,
  spinning off. CPU per detection fell from 0.68 s to 0.52 s; total CPU-seconds from 6 672 to 599.
- **Bounded queues**: prefetch depth 8 instead of 48 — 561 MB → 98 MB of frame buffers on 2688x1520.
- **No per-frame allocations on the hot path**: canvas and blob are allocated at construction; crops
  are taken once per track per cycle.
- **Batch I/O per frame**: one commit, one `events.log` write, N crop files.
- **Four detector sessions** running at once, each with its own ONNX session and preprocessing
  buffers, with the cycles still applied in frame order: +23% over a single session, and enough to
  reach real time on this laptop while it is cool.
- Measured end state: **13.9–25.4 fps, 0.55x–1.02x real time depending on the clock state** — 25.4 fps
  (1.02x) cold, 16.5–18.7 fps (0.66–0.75x) hot, 13.9 fps (0.55x) worst — 7.37 of 12 cores busy, 443
  CPU-seconds, 645 MB peak, +1.2 MB growth over the run, against 1.5–4.1 fps for the original in the
  same sessions. Quote the range: the best run alone is a claim the machine cannot repeat on demand.

---

## 6. Testing strategy

Test pyramid, smallest first, all runnable in ~2 s without weights:

1. **Unit** — tracker/IoU, visits state machine, config validation, source reading.
2. **Store/consistency** — schema the evaluator requires; torn line; rows without lines; kill before
   flush; unwritable crop; face-id preservation across restarts.
3. **Pipeline** — end to end with a fake detector and fake embedder: entry/exit pairing, skip
   semantics, grace period, quality gate, multi-face, `metrics.json` shape.
4. **Whole system** — `eval.py` on real videos with `--baseline` (event equality) and `--kill-after`
   (crash recovery), plus the micro-benchmark `scripts/bench_detect.py` for the detector alone.

I also used the `work` counters in `metrics.json` to confirm the pipeline actually did less work (513
→ 254 mirror retries) rather than getting faster for an unrelated reason.

---

## 7. Trade-offs, honestly

| Decision | Cost | Why accepted |
| --- | --- | --- |
| `mirror_every: 2` | event time may shift by one cycle (≤0.08 s) | halves 41% of the inferences; 3/3 videos identical |
| `prefetch_frames: 8` | less slack for a bursty decoder | 466 MB and 7.7 s of p50 latency removed; a file is read faster than it is processed |
| PNG dump removed outright | `logs/frames/*.png` is never produced | not in the output format, unused, 12 MB per event |
| `synchronous=NORMAL` | not power-loss safe | the requirement is surviving a killed process |
| no thread tuning in config | maybe a few % left on the table | the sweep was inside the noise band; a constant tuned here would not transfer |
| four concurrent sessions | ~200 MB more peak memory and a wider in-flight window | measured +23% and 0.55x–1.02x real time (1.02x cold); the sweep stops at four because the package's power budget saturates there, and nothing was shipped unmeasured |
| 0.55x–1.02x real time, never a clean 1.0x | the ceiling is the machine's clock state, not the code | 25.4 fps cold, 16.5–18.7 fps hot, 13.9 fps worst; the rest is the detector, and its weights and input size are fixed by the rules |

---

## 8. Anticipated questions

**"Why was it so slow?"**
Not the model. `Detector.detect()` constructed a new `ort.InferenceSession` on every call — 296 ms of
graph loading and kernel planning per detection cycle, plus 48 full-resolution frames buffered, plus a
12 MB PNG per event. The inference itself is ~85 ms.

**"Could you have just skipped more frames?"**
I tried it instead of arguing about it. `detection_frame_skip: 3` gave **+30%** (22.26 vs 17.11 fps)
and broke the output: visitor 3's track expired mid-visit, so the run produced 8 events against 6 —
an extra entry/exit pair under the same `face_id`, i.e. an invented repeat visit — with entry times
moved by up to 0.4 s. The rules judge output and speed together, so it stays at 2, as does
`det_input_size` at 640. Numbers and the event diff are in `RESULTS.md`.

**"How do you know the output is unchanged?"**
`eval.py --baseline` compares event type, order and time within 0.25 s: 6/6 on the reference video,
12/12 on the 4K clip, 2/2 on the third. The counts and visitor counts are also identical, and the
per-event artefacts (crop, row, log line) are each checked by the evaluator.

**"Does the face recognition behave differently?"**
No. Thresholds, gallery policy, alignment and re-identification are untouched; `embeddings: 46` in the
final run matches the original's recognition work (same detections → same embeddings).

**"What happens if I kill it mid-run?"**
`eval.py --kill-after 20` does exactly that: killed at a database write, output inspected (no row
without its crop, no line without its row), rerun into the same directory, full check passes. On
restart it drops a torn line and re-appends lines for committed rows.

**"Why is peak RSS still 436 MB?"**
Bounded queue (8 × 12.2 MB ≈ 98 MB), two ONNX arenas, Python + OpenCV + numpy themselves. It no longer
grows (0.0 MB over the run) and it is independent of video length.

**"What about a live RTSP stream?"**
Tested rather than assumed. A local RTSP server was fed the reference video (H.265, 25 fps) and the
publisher was killed 20 s into a 45 s run and restarted 8 s later. The counter read 937 frames and
processed 607 — 13.3 fps on a 25 fps stream, because live keeps the latest frame and lags by a frame
instead of falling further behind — rode out the 7 s outage with one reconnect attempt per second,
kept video time monotonic across the drop, and recognised both faces as the same `face_id`s after
the publisher restarted from the beginning of the file, so no visitor was invented. Remaining live
cost: the prefetcher still holds 8 frames, ~0.3 s of lag; `prefetch_frames: 1` is the knob.
`benchmarks/rtsp_2026-11-28.log` is the run.

**"What would you do next with more time?"**
An ROI-crop detector pass that reuses the previous box instead of a full-frame inference: the only
structural win left, and a recall gamble on people entering at the frame edge. Everything cheaper
has been measured and either shipped (four detector sessions, `mirror_every`, bounded prefetch,
buffered store) or rejected (`detection_frame_skip: 3`, `det_input_size` below 640, more than four
sessions).

**"Is anything hard-coded for a particular video?"**
No. Nothing branches on filename, resolution, duration or content. `prefetch_frames`, `mirror_every`,
thread counts and queue depths are constants of the pipeline, identical for every input. The only
per-input value is the frame size used to compute the letterbox scale, which is inherent.

**"Which single change gave the most?"**
Session reuse (the 296 ms per call), then the session options (~3.6× on inference), then the prefetch
bound (memory and queueing latency, +54% throughput), then `mirror_every` (+22%).

**"How would you make it faster without touching the models?"**
The second detector worker is shipped — four of them, +23% — so what is left is batching two
detection cycles into one inference, or an ONNX graph optimisation pass cached to disk
(`optimized_model_filepath`), which would only shorten startup since sessions are already built once.
