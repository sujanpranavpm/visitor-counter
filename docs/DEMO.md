# Demonstration video — script, commands and recording checklist

Target length **4–5 minutes**, one continuous screen recording (Loom, OBS or the built-in recorder),
1080p, terminal font large enough to read at 720p. The video has **not** been recorded or uploaded:
this file is the script, and `docs/DEMO_TRANSCRIPT.md` is the verbatim output of the session below.

Everything here is reproducible on a CPU-only machine. Read the numbers **from the scorecard on
screen**, not from this file; if a number on screen differs from a number below, say what is on
screen.

---

## 0. Preparation before you press record

```bash
cd <the repository>
.venv/Scripts/python.exe -V          # Python 3.12.10 on the recording machine
.venv/Scripts/python.exe -m pytest tests -q     # confirm 41 passed before recording
```

Have these open or ready in a second tab: `README.md` (top), `RESULTS.md` (top),
`docs/DEMO_TRANSCRIPT.md`, `benchmarks/baseline_190324.log`, `benchmarks/workers_2026-11-28.log`.

Pre-run the baseline scorecard once offline so the original's 17-minute run is never on camera: its
finished output is already committed as `benchmarks/baseline_190324.log`.

Clear `out/demo`, `out/kill` before recording so the commands are honest.

---

## 0:00–0:30 — Challenge and objective

Say:

> "This is a face-based visitor counter for the Katomaran hackathon. It reads a video file or an RTSP
> stream, detects faces with YOLOv8n-face, tracks them, embeds each one with ArcFace, and emits one
> entry and one exit per visit — a database row, a JSONL line, a log line and a face crop per event.
> The catch: on this 15-watt laptop the original ran at **1.49 frames per second** — seventeen minutes
> of compute for one minute of video. The task is to make it fast without changing the models, the
> commands, the output schema or the event semantics."

Show: `README.md` first screen.

**Do not claim**: "real time" without the range, "GPU", or any accuracy score.

---

## 0:30–1:00 — Original architecture and the three measured problems

Open `README.md` → *Architecture* diagram, then `vcount/pipeline.py` → `detect()` path, then
`benchmarks/baseline_190324.log`.

Say:

> "One frame loop: read, detect every second frame, track by IoU, align, embed, match or register,
> emit events. Three things dominated, and all three were measured before anything was changed.
> First: `Detector.detect()` constructed a new ONNX Runtime session on **every** detection call —
> 296 milliseconds of graph load and kernel planning each time, 751 calls on this video.
> Second: the prefetch queue held **48 full-resolution frames** — 561 megabytes — so frames queued for
> eight seconds and memory peaked at 908 MB.
> Third: a mirror-image retry ran a second full inference on 41% of all inferences, and every event
> wrote a 12 MB full-frame PNG that the output format never asked for."

Show: the baseline scorecard — 1.49 fps, 6671.9 CPU-seconds, 908 MB, p95 50 seconds.

---

## 1:00–2:00 — The engineering changes that were verified

```bash
git diff c1831b6 --stat
```

Open `vcount/runtime.py`, `vcount/detector.py`, `vcount/pipeline.py`, `vcount/store.py`,
`vcount/pool.py`, and `vcount/config.py`. Say, pointing at each:

> "One ONNX session per model, built once, with sequential execution, one inter-op thread and
> spinning off: detection went from 311 milliseconds to 85, and CPU per detection from 0.68 to 0.52
> seconds. A bounded prefetch queue of 8 frames instead of 48: peak memory 561 MB of buffers down to
> 98. One SQLite transaction per frame, with crops written atomically **before** the commit, so a
> killed process can never leave a row pointing at a missing image. Buffered log writes.
> And four detector sessions running concurrently with their cycles still applied in frame order,
> which is worth about 23% more throughput.
> Every step was measured against the previous one; the log is in `RESULTS.md`."

Then show the incremental table in `RESULTS.md` (original → A → B → C).

**Do not claim**: that any of these changed recognition results; say "the events matched the
baseline, 6 of 6 within 0.25 seconds".

---

## 2:00–3:00 — Working application and real results

```bash
.venv/Scripts/python.exe run.py --source data/record_20250620_190324.mp4 --config config.json --out out/demo
```

While it runs, show the live `events.log` tail. Then:

```bash
cat out/demo/events.jsonl
ls out/demo/logs/entries/*/
```

Say:

> "Six events, three visitors, each with its crop, its database row and its log line."

Then the scorecard against the stored baseline:

```bash
.venv/Scripts/python.exe eval.py --source data/record_20250620_190324.mp4 --config config.json --out out/final --baseline benchmarks/baseline_190324.json
```

Read from screen: fps, `vs baseline` (note: that line compares against the **stored** baseline and
crosses sessions — 13–17× — so quote the same-session figure instead), CPU-seconds, peak RSS, p95,
and `6 of 6 baseline events matched`.

Say:

> "In the same session as the original, the speedup is between four-point-six and eight-point-six
> times. The submitted build runs at **13.9 to 25.4 frames per second** on this laptop — 0.55 to 1.02
> times real time — best from a cold start at 25.45, 16.5 to 18.7 once the package has throttled, and
> 13.9 in the worst run. CPU work is 90 to 94 percent lower, peak memory 29 percent lower, p95 latency
> about 97 to 98 percent lower. I quote the range, not the best run: a single number here is a claim
> about the fan."

Show `benchmarks/workers_2026-11-28.log` for the four-worker evidence, including the repeats.

---

## 3:00–3:45 — Tests and crash recovery

```bash
.venv/Scripts/python.exe -m pytest tests -q
.venv/Scripts/python.exe eval.py --source data/record_20250620_190324.mp4 --config config.json --out out/kill --kill-after 20
```

Say:

> "Forty-one regression tests, about two seconds, no model weights and no personal data: the exact
> schema the evaluator checks, crash recovery, config validation, the tracker and visit state machine,
> and the pipeline end to end with a fake detector and fake embedder.
> The second command is the real reliability test: the evaluator kills the process the instant it next
> writes to the database, with no chance to clean up, inspects the output, reruns into the same
> directory and checks it again. It passes: every entry has its exit, every event has its crop, row
> and log line."

State the limits out loud: this covers a **forced process kill** and graceful Ctrl+C; an OS crash or
power cut is not tested and not claimed.

---

## 3:45–4:15 — System-health dashboard (optional component)

```bash
.venv/Scripts/python.exe dashboard.py --out out/final --baseline benchmarks/baseline_190324.json
# then open http://127.0.0.1:8765
```

Say:

> "An optional, independent status page. It imports nothing from the counter, opens the output
> read-only, and cannot change a run. It shows throughput, peak RSS, CPU, database counts, the output
> check, the baseline comparison and recent errors — aggregate counts only, no crops, no embeddings,
> no per-visitor history."

Show the page for a few seconds. If port 8765 is busy, pass `--port 8766`.

---

## 4:15–4:45 — Trade-offs, limitations, conclusion

Say:

> "What did not change: the models, the thresholds, the detection frame skip, the input size, the
> gallery, the alignment, the tracker, the event semantics, the schema and the CLI. One setting is a
> deliberate behaviour change — the mirror retry every other empty cycle — kept because it matched the
> events on three videos and revertible with one config key. I also tried a third frame skip and an
> ROI-crop detector pass; both are measured and rejected in `RESULTS.md`, because they moved or split
> events.
> Known limits: throughput still falls about a quarter across a run, which is consistent with thermal
> throttling but not proven with a temperature measurement; the absolute numbers are this laptop's;
> and the evaluator checks consistency and speed, not identity accuracy.
> Conclusion: eight-point-six times faster in the recorded pairing, four-point-six to eight-point-six
> in the same session, ninety-three percent less CPU work, twenty-nine percent less peak memory, the
> same six events, and a crash test that passes."

End on `README.md`'s attribution line.

---

## Claims to avoid (they are not supported)

- "Real time" or "25 fps" as the expected result — it is 0.55–1.02× depending on clock state.
- "Identical output" / "byte-identical events" — the evaluator matches type, order and time within
  0.25 s, plus counts and artefacts.
- "Thermal throttling proven" — evidence points to it; no temperature/power measurement exists.
- "The evaluator is unmodified" — one post-kill verification function is repaired; say so if asked.
- Any accuracy, recognition-quality or unseen-video guarantee. Three videos were tested.
- "Zero-copy", "lock-free", "GPU", "quantised" or any optimisation not in the repository.
- Peak memory −52%: that is the single-session build; the submitted four-session build is −29%.

---

## Recording checklist

- [ ] `python -m pytest tests -q` shows **41 passed** immediately before recording.
- [ ] `out/demo`, `out/final`, `out/kill` cleared, so the commands run from scratch.
- [ ] Terminal font ≥ 14 pt; window ≥ 100 columns; no personal paths or user name visible in the
      prompt (use a neutral prompt or blur it; the repo contains no local paths).
- [ ] No other heavy process running; the machine's state is stated aloud if it is hot.
- [ ] Numbers read from the scorecard on screen, not from this script.
- [ ] The range (13.9–25.4 fps, 0.55–1.02×) is stated, with the cold-start figure named as the best.
- [ ] The crash test is shown passing.
- [ ] The dashboard is shown (or the segment is cut and the video is still ≥ 3 minutes).
- [ ] Trade-offs and limitations stated, including the mirror-retry decision.
- [ ] README attribution line visible at the end.
- [ ] Video is 3–5 minutes, audio is audible, no copyrighted music.
- [ ] Uploaded as **unlisted** YouTube or Loom; link pasted into `SUBMISSION.md` and the Google Form.
- [ ] Recorded file kept locally (do not commit it; videos are large and may contain personal data).

---

## Commands cheat sheet

```bash
.venv/Scripts/python.exe -m pytest tests -q
.venv/Scripts/python.exe run.py    --source data/record_20250620_190324.mp4 --config config.json --out out/demo
.venv/Scripts/python.exe eval.py   --source data/record_20250620_190324.mp4 --config config.json --out out/final \
                                   --baseline benchmarks/baseline_190324.json
.venv/Scripts/python.exe eval.py   --source data/record_20250620_190324.mp4 --config config.json --out out/kill \
                                   --kill-after 20
.venv/Scripts/python.exe dashboard.py --out out/final --baseline benchmarks/baseline_190324.json
```

On Linux/macOS use `python` instead of `.venv/Scripts/python.exe`.
