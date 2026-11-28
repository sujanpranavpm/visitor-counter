# Demo transcript — one verified run, 2026-11-28

The beats in [DEMO.md](DEMO.md) run end to end in one session, in order, on the reference video with the
submitted `config.json`. The machine had already been benchmarking for hours, so the figures are the
warm end of the range the README states — 0.66x and 0.74x real time here, 1.02x from a cold start.

Verbatim, apart from the scorecard paths (`Full scorecard: out/...` instead of a local absolute path).
Nothing was reordered or edited. Use it to rehearse: every line below is what these commands print.

```
### 1. file run: python run.py --source data/record_20250620_190324.mp4 --config config.json --out out/demo
1502 frames at 16.06 fps, 3 unique visitors
exit=0

### 2. cat out/demo/events.jsonl
{"face_id": 1, "event": "entry", "video_time_s": 8.31, "bbox": [1742, 44, 1782, 95], "crop": "logs/entries/2026-11-28/1_entry_8.31.jpg"}
{"face_id": 2, "event": "entry", "video_time_s": 8.07, "bbox": [1508, 0, 1553, 36], "crop": "logs/entries/2026-11-28/2_entry_8.07.jpg"}
{"face_id": 1, "event": "exit", "video_time_s": 14.38, "bbox": [2650, 959, 2687, 1092], "crop": "logs/exits/2026-11-28/1_exit_14.38.jpg"}
{"face_id": 2, "event": "exit", "video_time_s": 15.02, "bbox": [2390, 1376, 2560, 1520], "crop": "logs/exits/2026-11-28/2_exit_15.02.jpg"}
{"face_id": 3, "event": "entry", "video_time_s": 41.46, "bbox": [432, 51, 468, 95], "crop": "logs/entries/2026-11-28/3_entry_41.46.jpg"}
{"face_id": 3, "event": "exit", "video_time_s": 49.45, "bbox": [0, 729, 40, 852], "crop": "logs/exits/2026-11-28/3_exit_49.45.jpg"}

### 3. ls out/demo/logs/entries/*/
1_entry_8.31.jpg
2_entry_8.07.jpg
3_entry_41.46.jpg

### 4. sqlite: SELECT * FROM events
(2, 'entry', 8.07, 'logs/entries/2026-11-28/2_entry_8.07.jpg')
(1, 'entry', 8.31, 'logs/entries/2026-11-28/1_entry_8.31.jpg')
(1, 'exit', 14.38, 'logs/exits/2026-11-28/1_exit_14.38.jpg')
(2, 'exit', 15.02, 'logs/exits/2026-11-28/2_exit_15.02.jpg')
(3, 'entry', 41.46, 'logs/entries/2026-11-28/3_entry_41.46.jpg')
(3, 'exit', 49.45, 'logs/exits/2026-11-28/3_exit_49.45.jpg')
faces: 3

### 5. scorecard vs the original: eval.py --baseline benchmarks/baseline_190324.json
1502 frames at 16.51 fps, 3 unique visitors

Scorecard: record_20250620_190324.mp4 (1502 frames, 60.0 s of video)
  Speed         16.51 fps, 0.66x real time (video is 25.03 fps); over the run: first tenth 17.2 fps, last tenth 15.54 fps (-10%)
                vs baseline: 11.08x the baseline's 1.49 fps
  Latency       per frame: typical (p50) 725.9 ms, p95 1380.7 ms, worst 1550.1 ms
  CPU           641.0 CPU-seconds, 6.78 cores busy on average (56.5% of 12 logical cores)
  Memory        peak 644 MB, growth during the run +0.7 MB (+0.60 MB per minute)
  Output check  PASS: 6 events, 3 visitors - every entry has an exit; every event has its crop, database row and log line
                vs baseline: 6 of 6 baseline events matched (within 0.25 s), 6 events now; output unchanged

Full scorecard: out/demo_scorecard\scorecard.json
exit=0

### 6. reliability: eval.py --kill-after 20
1502 frames at 18.53 fps, 3 unique visitors

Scorecard: record_20250620_190324.mp4 (1502 frames, 60.0 s of video)
  Speed         18.53 fps, 0.74x real time (video is 25.03 fps); over the run: first tenth 17.73 fps, last tenth 16.65 fps (-6%)
  Latency       per frame: typical (p50) 648.8 ms, p95 1210.6 ms, worst 1578.5 ms
  CPU           581.0 CPU-seconds, 6.92 cores busy on average (57.7% of 12 logical cores)
  Memory        peak 643 MB, growth during the run +3.5 MB (+3.57 MB per minute)
  Output check  PASS: 8 events, 3 visitors - every entry has an exit; every event has its crop, database row and log line
                kill test: killed right after a database write; output checked, then rerun into the same --out

Full scorecard: out/demo_kill\scorecard.json
exit=0
```

## What this shows, and what it does not

- The file run produces 6 events for 3 visitors, 3 entry crops, 6 database rows, and one `events.log`
  line per event, in the exact schema `eval.py` checks.
- The scorecard against the original (`--baseline benchmarks/baseline_190324.json`) reports **6 of 6
  baseline events matched within 0.25 s — output unchanged**, at 16.51 fps / 0.66x real time on a hot
  machine, with 641 CPU-seconds and 644 MB peak.
- The kill test kills the run at a database write, checks the output, reruns into the same directory
  and passes: 8 events — 6 from the rerun plus the two entries that a rerun of an interrupted visit
  necessarily repeats — every entry with its exit, every event with its crop, row and log line.
- It does **not** show the RTSP round (that needs a camera or a local server; `DEMO.md` has the
  commands and `benchmarks/rtsp_2026-11-28.log` the measured run), and it is not a substitute for the
  video: someone still has to record it.
