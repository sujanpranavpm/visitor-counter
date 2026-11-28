# Demonstration video — script and exact commands

Target length 3–5 minutes, one continuous screen recording (Loom or YouTube). Record at 1080p with
the terminal font large enough to read. Pre-record the long baseline run and show its finished
scorecard, so the video is not spent waiting.

Everything below is reproducible on a CPU-only machine. Numbers in the narration should be read from
the scorecard on screen, not from this file.

---

## 0. Setup shown once, fast-forwarded (0:00–0:25)

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/download_models.py    # sha256-verified weights, unchanged from the original repo
```

Say: *"Same models, same commands, same output format. Only the pipeline around them changed."*

---

## 1. Problem statement (0:25–0:50)

> "A visitor counter: YOLO face detection, ArcFace embeddings, tracking, entry and exit events,
> a database row and a cropped image for each event. It works, but it is slow and heavy: on this
> laptop it managed **1.49 fps — 17 minutes for one minute of video**, using 6.5 cores and 908 MB.
> The task is to make it fast and light without changing what it outputs."

---

## 2. Original architecture (0:50–1:20)

Show `README.md` code map, then `run.py` → `vcount/pipeline.py` → `detector.py`.

> "One frame loop: read a frame, detect on every second frame, track by IoU, align each face to the
> ArcFace template, embed it, match or register it, then emit entry/exit events. Events are written
> to `visitors.db`, `events.jsonl`, `events.log` and a JPEG crop."

---

## 3. Verified bottlenecks (1:20–2:00)

```bash
git log --oneline                       # c1831b6 original checkpoint
cat benchmarks/baseline_190324.log       # the unmodified scorecard
```

> "Three things dominated, all measured before changing anything:
> first, the detector constructed a new ONNX Runtime session on **every** detection call — that is a
> full graph load and kernel plan, 296 ms each;
> second, the prefetch queue held 48 full-resolution frames — 560 MB of resident memory and eight
> seconds of queueing latency;
> third, a mirror-image retry ran a second full inference on 68% of detection cycles, and every
> event wrote a 12 MB full-frame PNG that the output format never asked for."

Show `python scripts/bench_detect.py --source data/<video>.mp4 --frames 40` for the per-detection cost.

---

## 4. Implemented improvements (2:00–2:50)

Walk `git diff c1831b6 --stat`, then these files:

| File | Change | Why |
| --- | --- | --- |
| `vcount/runtime.py` (new) | one session factory: sequential execution, 1 inter-op thread, spinning off | session creation and thread thrash were the top costs |
| `vcount/detector.py` | session built once, reused canvas and blob buffers | 296 ms per call removed |
| `vcount/pipeline.py` | prefetch depth 8, `mirror_every`, one crop per track per cycle | 560 MB and ~40% of inferences |
| `vcount/store.py` | one transaction per frame, crops written before commit, atomic crop writes, buffered log | fewer fsyncs, and a kill cannot leave a row without its crop |
| `vcount/config.py` (new) | validated config with defaults | a bad config now fails in milliseconds with a clear message |
| `run.py` | source opened before models, metrics always written, clean exit codes | startup and failure behaviour |

---

## 5. Working application (2:50–3:30)

```bash
python run.py --source data/record_20250620_190324.mp4 --config config.json --out out/demo
cat out/demo/events.jsonl
ls out/demo/logs/entries/*/
sqlite3 out/demo/visitors.db "SELECT * FROM events"
```

Show the crops and the log lines. Then the RTSP path (live round). Measured on 2026-11-28 against a
local server: 13.3 fps on a 25 fps H.265 stream, publisher killed and restarted mid-run, reconnected,
same `face_id`s after the restart (`benchmarks/rtsp_2026-11-28.log`). With no camera to hand, replay a
video into mediamtx and point `--source` at it:

```bash
ffmpeg -re -i data/record_20250620_190324.mp4 -c copy -f rtsp rtsp://127.0.0.1:8554/cam
```

then:

```bash
python run.py --source rtsp://<camera-url> --config config.json --out out/live
# Ctrl+C to stop: open visits are closed, metrics.json is written
```

Every command on this page was run end to end on 2026-11-28; [DEMO_TRANSCRIPT.md](DEMO_TRANSCRIPT.md) has the verbatim output, including the kill test.

---

## 6. Original vs final scorecard (3:30–4:10)

```bash
python eval.py --source data/record_20250620_190324.mp4 --config config.json --out out/final \
  --baseline benchmarks/baseline_190324.json
```

Read from the screen: fps, speedup, CPU-seconds, peak RSS, latency, and
`6 of 6 baseline events matched … output unchanged`.

---

## 7. Reliability testing (4:10–4:40)

```bash
python -m pytest tests -q                     # 41 tests: schema, crash recovery, config, pipeline
python eval.py --source data/record_20250620_190324.mp4 --config config.json --out out/kill \
  --kill-after 20                              # killed mid-write, then rerun into the same --out
```

> "The run is killed the instant it next writes to the database, with no chance to clean up. The
> rerun finishes into the same directory and the output check still passes: every event has its
> crop, its row and its log line."

---

## 8. Results and limitations (4:40–5:00)

> "Every gain here is measured: same machine, same video, same evaluator, before and after.
> What I did not change: the models, the thresholds, the event semantics and the output schema.
> Known limits: the scorecard speed still falls about 25% across a run on this 15 W laptop, which is
> thermal, and the mirror retry is a recall aid I subsample rather than remove."

---

## Commands cheat sheet

```bash
pip install -r requirements.txt
python scripts/download_models.py
python scripts/bench_detect.py --source data/<video>.mp4 --frames 40 --sweep
python run.py --source data/<video>.mp4 --config config.json --out out/run
python eval.py  --source data/<video>.mp4 --config config.json --out out/eval
python eval.py  --source data/<video>.mp4 --config config.json --out out/eval \
                --baseline benchmarks/baseline_190324.json --kill-after 20
python -m pytest tests -q
python dashboard.py --out out/eval            # optional local status dashboard
```
