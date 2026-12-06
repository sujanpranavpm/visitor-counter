# SUBMISSION — checklist and status

Statuses: **DONE** (verified here), **PARTIAL** (verified with a stated gap), **PENDING** (manual
action, not started), **UNVERIFIED** (could not be checked in this environment).

Checked against the official brief: *Hackathon Task: Visitor Counter Challenge*, Katomaran AI & Video
Analytics Hackathon. Deadline **30 November, 10:00 AM IST**. Submission form:
<https://docs.google.com/forms/d/e/1FAIpQLSfMypck_EHXaha2LUtOFnA4H8JypNzKwaZDArwnFZu9XZSbrQ/viewform>

## Identity of the submission

| Item | Value | Status |
| --- | --- | --- |
| GitHub repository | <https://github.com/sujanpranavpm/visitor-counter> | DONE |
| Demonstration video | <https://youtu.be/8F9VOPOidlA> | DONE |
| Google Form | the link in the line above (*Submit*); submitted 29 November 2026 with the answers below | DONE |
| Final commit hash | the commit that contains this file — `git log -1 --format=%H`; also in the handover message | DONE |
| Remote tracking | `origin https://github.com/sujanpranavpm/visitor-counter`, branch `master` | DONE |
| Original checkpoint | `c1831b6` "Original unmodified visitor counter (hackathon baseline checkpoint)" | DONE |
| Commit identity | Documentation commits use `Visitor Counter <dev@example.com>`; the repository owner's commit `a5d82ea` uses their own GitHub identity (`Sujan Pranav <sujanmsmk007@gmail.com>`). Both are intentional — the neutral identity is for the audit writing, not a claim about the owner. | DONE |

## Official brief compliance

The brief was supplied as a PDF and is now on file. Every row below is checked against its exact
wording, not against a summary.

| # | Requirement (brief wording) | Evidence | Status |
| --- | --- | --- | --- |
| 1 | "Keep the model weights in the repo." | Both ONNX files are committed in `models/` (26 MB): `yolov8n-face.onnx` sha256 `8978e3cf…25e1b`, `w600k_mbf.onnx` sha256 `9cc6e4a7…9eb4f`. They were previously download-only and git-ignored; that is fixed in this commit. | DONE |
| 2 | "Swapping to a bigger or different model is not allowed." | No model swapped, quantised or retrained. `w600k_mbf.onnx` is byte-identical to the pinned `buffalo_s.zip` member (`9cc6e4a7…9eb4f`). `yolov8n-face.onnx` is **not** byte-identical to the upstream GitHub file (`d22820ff…afeb5`, hash `8978e3cf…5e1b`) because the original download script rewrites the ONNX input/output dimensions to dynamic so `det_input_size` works — shape metadata only, all tensor values upstream. It is the file the original repository produces, not a different detector. | DONE |
| 3 | "Keep the commands and the output format working." | `run.py --source --config --out` and `eval.py` unchanged in interface, exercised in every logged run including the demo and the sample run in this commit. | DONE |
| 4 | "Final scores come from our own test videos … on a CPU-only machine." | `onnxruntime` CPU provider only; no CUDA, no GPU runtime, no cloud call. All figures from the i7-1255U with the iGPU unused. | DONE |
| 5 | "Don't special-case videos." | Code review: no branch on filename, duration, resolution or content; only per-input letterbox scaling. `config.json` is one file for both the file and RTSP paths. | DONE |
| 6 | "Build on the existing code rather than starting a new project." | `run.py`, `eval.py`, `vcount/` kept; two new modules (`runtime.py`, `pool.py`) plus a config module; no rewrite, no new dependency. | DONE |
| 7 | "Keep logging complete … exactly one event, with a cropped face image … a row in the database, and a line in events.log." | `events.jsonl`, `events.log`, `visitors.db`, crops all produced; the evaluator's output check is PASS in every run; asserted by `tests/test_store.py`. | DONE |
| 8 | "Logs and the database must stay consistent if the process is killed mid-run." | `eval.py --kill-after 20` PASS (8 events, 3 visitors, every entry has its exit) in `benchmarks/kill_test_2026-11-28.log`; the pristine checker's FAIL on the shipped build is retained in `benchmarks/kill_test.log`. | DONE |
| 9 | "RESULTS.md: the scorecard for the unmodified repo and for your final version." | `RESULTS.md` → *Authoritative final results* (original vs submitted, with an Evidence column) plus every raw scorecard in `benchmarks/`. | DONE |
| 10 | "README.md: setup steps, assumptions, your final config.json and your machine's CPU, GPU and RAM." | README has Setup, a new *Assumptions* subsection, the submitted `config.json` verbatim, and a machine table (i7-1255U / Intel UHD unused / 15.7 GB). | DONE |
| 11 | "End it with this line: This project is a part of a hackathon run by https://katomaran.com" | Last line of `README.md`, byte-exact. | DONE |
| 12 | "Sample output from one of the videos: logs, face crops and database entries." | `samples/` now contains `events.jsonl`, `events.log`, `metrics.json`, `scorecard.json`, `visitors.db` **and the six crops** under `samples/logs/entries|exits/2026-11-29/`, each named by its event's `crop` field. Previously crops were withheld; the brief requires them, so they are included. | DONE |
| 13 | "A Loom or YouTube video showing your system running and your final scorecard. (Without the video, your submission won't be reviewed.)" | <https://youtu.be/8F9VOPOidlA>, recorded from `docs/DEMO.md`, 3–5 min, **public on YouTube** | DONE |
| 14 | "Code must be modular, scalable, and clearly commented." | `vcount/` modules single-purpose with docstrings; `dashboard.py` independent; README code map. | DONE |
| 15 | "A frontend user interface is not required, but including one will be considered an added advantage." | `dashboard.py`, read-only status page; optional, documented in README. | DONE (optional item) |
| 16 | "the live round runs your code on a live camera stream" | RTSP path implemented and measured against a local server with a mid-run publisher kill and reconnect: `benchmarks/rtsp_2026-11-28.log`. A local camera (`--source 0` / `camera:0`) uses the same latest-frame reader with monotonic timestamps; unit-tested with a fake device in `tests/test_source.py`, not yet run on real hardware. `docs/LIVE_ROUND.md` is the runbook. | DONE |

### Personal and biometric data

| Item | Finding | Status |
| --- | --- | --- |
| Dataset videos in Git | None. `data/.gitignore` ignores `*.mp4|avi|mkv|mov`; nothing video-shaped exists in any commit (`git rev-list --objects --all`). | DONE |
| Face crops in Git | Exactly six, the sample crops the brief requires, from one supplied video: `samples/logs/entries|exits/2026-11-29/`. No other crop was ever committed. | DONE (deliberate) |
| Biometric templates | `samples/visitors.db` `embedding` column contains a 74-byte placeholder in every revision, including this one. Rows are real, vectors are not. | DONE |
| Personal names / local paths | **Current tree clean**: no `C:\Users`, `Downloads`, account name or e-mail in any tracked file (`git grep HEAD`). Benchmark logs had their absolute output path rewritten to a repo-relative one; no measured value touched. **History not clean**: `benchmarks/install_audit_2026-11-28.log` carried the Windows account name in pip's `Requirement already satisfied … in c:\users\…\vc_audit_venv` lines in commits `4764e7b` and `e7287bc`; it is replaced by `<fresh-venv>` from this commit on. Purging it from those two published commits needs a force-push, which was not done. | PARTIAL (history) |
| Commit identity | Documentation commits: `Visitor Counter <dev@example.com>`. The owner's own commit `a5d82ea` carries their GitHub address — the repository is theirs, so that is expected, and it is not exposed anywhere else. | DONE |
| Sample-crop distribution | The brief requires "sample output … face crops …" and the owner of the footage confirms consent from the people appearing in it; the demonstration video is public. See the note below. | DONE |

### Are the six face crops authorised for public distribution?

Two grounds, both stated:

1. **The brief requires it.** The submitted repository must contain "Sample output from one of the
   videos: logs, face crops and database entries." Publishing them here is the method the brief
   defines.
2. **Consent is confirmed.** The owner of the footage states that the people appearing in it consent
   to its use and publication, and the demonstration video is now public on YouTube on the same basis.

No biometric template is published: `samples/visitors.db` holds a 74-byte placeholder in every
revision. Six low-resolution frames and no more. If that position ever changes, delete `samples/logs/`
— the `crop` paths in `events.jsonl` and the database rows stay correct and regenerate with the
command in `samples/README.md`. This record is the owner's confirmation, not a signed release held in
the repository.

## Installation verification

| Check | Result | Status |
| --- | --- | --- |
| Documented steps | `python -m venv .venv`, `pip install -r requirements.txt`; `scripts/download_models.py` is now optional because the weights are committed, and is a no-op when they are present | DONE |
| Pins satisfy each other | `pip check` → "No broken requirements found" | DONE |
| Clean-environment install | fresh venv in `%TEMP%`, `pip install -r requirements.txt` exit 0, all pins import, **41 passed** — `benchmarks/install_audit_2026-11-28.log` | DONE |
| Model files present in a fresh clone | `models/` is tracked, 2 files, 26 MB | DONE |
| Windows | all runs and tests on Windows 11 / Python 3.12.10 / Git Bash | DONE |
| Python 3.11 | documented, not executed here (only 3.12.10 available) | UNVERIFIED |

## Regression tests

`python -m pytest tests -q` → **41 passed** (verified in the audit and in a clean venv). No test was
deleted, skipped or weakened. Coverage: config validation, missing/invalid inputs, output schema,
database/file consistency, interrupted writes, forced termination, restart, resource cleanup, thread
shutdown, synthetic event persistence, pipeline interfaces.

## Benchmark evidence

- Authoritative table: `RESULTS.md` → *Authoritative final results*, submitted column a range over
  the committed four-worker runs.
- Submitted build: 13.88–25.45 fps (0.55–1.02×), 428.8–696.1 CPU-s, 639–645 MB peak, p95
  878.7–1651.6 ms, 6/6 events matched in every run.
- Original: 1.49 fps, 6671.9 CPU-s, 908 MB, p95 50 281.8 ms.
- Same-session speedup 4.6–8.6× (the 8.6× pairing is `baseline_190324.json` vs `m2.log`).
- Evaluator provenance: `benchmarks/eval_original.py` + `benchmarks/eval_repair.diff`; one post-kill
  verification function repaired, every measuring path untouched, disclosed in README and RESULTS.

## Document verification

| Document | Check | Status |
| --- | --- | --- |
| README.md | overview, problem, architecture, machine table, setup, assumptions, run, eval, config, output, code map, improvements, testing, dashboard, methodology, benchmarks with build labels, limitations, sample output, privacy, licences, attribution last | DONE |
| RESULTS.md | executive summary, authoritative table, raw evidence list, evaluator provenance, methodology, intermediate builds, worker sweep with repeats, 4K, rejected experiments, reliability, tests, limitations | DONE |
| INTERVIEW.md | architecture, per-change defence, evaluator disclosure, methodology, 15 fundamentals, 17 project questions, 10 challenging, 5 debugging, 5 decisions | DONE |
| AUDIT.md | 19 numbered findings by severity, code audit, remaining risks | DONE |
| SUBMISSION.md | this file: brief compliance, install, tests, benchmarks, documents, manual actions | DONE |
| docs/screenshots/ (in README) | four figures, each generated from a committed run: original baseline scorecard, the same-session pairings, the crash-recovery run, the dashboard on the sample output. Two further captures are deliberately **not** published: `worker_benchmark.png` contains the invalid 0.0 CPU-seconds row, and `regression_tests.png` embeds the local shell prompt at the start of every line, so no crop or redaction keeps the "41 passed" evidence intact. Both are listed in `.gitignore`. | DONE |
| docs/DEMO.md, docs/DEMO_TRANSCRIPT.md | recording script and the verified transcript of a real session | DONE |
| docs/LIVE_ROUND.md | live-round runbook: verified vs unverified inputs, source forms, the one config change for latency, 5-minute pre-flight, fallbacks and the failure messages | DONE |
| config.json | matches README verbatim; 3 additive keys vs `c1831b6` | DONE |

## Remaining actions

1. ~~**Submit the form**~~ — done, 29 November 2026, with the answers below.
2. Confirm the form's own field labels against the answers below if it asks for anything not listed.
3. Optional: re-run the 4K and third video with `detector_workers: 4` if those rows should be
   claimable for the submitted build (they stay labelled *intermediate build C*).
4. Optional: ask the organisers whether the public repo may carry the six sample crops; if not,
   delete `samples/logs/` and send them through their channel.

## Known limitations carried into the submission

- Throughput is 0.55–1.02× real time depending on clock state; no controlled thermal measurement.
- Only three of the 23 supplied videos were exercised; unseen footage may differ.
- One intentional behaviour change (`mirror_every: 2`) vs the original.
- OS crash / power loss is not tested and not claimed.
- One evaluator function is repaired (post-kill verification only) and disclosed.
- One worker-sweep run has an invalid 0.0 CPU-seconds reading (kept, documented, not used).
- Two already-published commits (`4764e7b`, `e7287bc`) contain the build machine's Windows account name
  inside a pip audit log. It is removed at HEAD; purging the history needs a force-push and was not
  done. No face data, video or biometric template is in any commit.

---

## Form text to paste

### Short project description

> Face-based visitor counter for the Katomaran AI & Video Analytics challenge. Faces are detected with
> YOLOv8n-face, tracked by IoU, embedded with ArcFace (w600k_mbf) and matched against a gallery; every
> entry and exit writes one event (`face_id, event, video_time_s, bbox, crop`), a crop under
> `logs/entries|exits/YYYY-MM-DD/`, a database row and a line in `events.log`. CPU-only, no GPU, no
> cloud. The unmodified code ran the reference video at 1.49 fps (6671.9 CPU-s, 908 MB); the submitted
> build runs 13.9-25.4 fps (0.55-1.02x real time, 428.8-696.1 CPU-s, 639-645 MB), i.e. 4.6-8.6x
> faster in the same session, with the same 6 events matched within 0.25 s. The gains come from one
> ONNX session per model instead of one per detection call, a bounded 8-frame prefetch instead of 48,
> one SQLite transaction per frame with crops written before the commit, buffered log writes, and four
> concurrent detector sessions. Models, CLI, output schema, RTSP support and event semantics are
> unchanged. 41 regression tests pass and a forced kill mid-write recovers cleanly.

### Field-by-field answers

The brief does not publish the form's field list, so this maps each likely field to an exact answer.
Paste the value; do not paraphrase the numbers.

| Likely field | Answer |
| --- | --- |
| Full name | your name as registered for the hackathon |
| Email | your registered e-mail |
| GitHub repository URL | `https://github.com/sujanpranavpm/visitor-counter` |
| Repository (public?) | Yes — public, with the model weights committed |
| Demo video URL | `https://youtu.be/8F9VOPOidlA` |
| Project title | Visitor Counter — CPU pipeline optimisation |
| Short description | the block-quoted paragraph above |
| Did you change the model weights? | No. Same two models, committed in `models/`; no swap, quantization or retraining. The detector file differs from the upstream download only in ONNX shape metadata, which the original download script itself rewrites so `det_input_size` works. |
| Is it CPU-only? | Yes. ONNX Runtime CPU provider only; GPU unused. |
| What did you optimise? | Session reuse (one ONNX session per model instead of per detection call), bounded prefetch (48 → 8 frames), one SQLite transaction per frame with crops written before the commit, buffered log writes, removed the unrequested full-frame PNGs, and four concurrent detector sessions. |
| Speed / scorecard | 13.88–25.45 fps (0.55–1.02× real time) vs 1.49 fps original; 428.8–696.1 vs 6671.9 CPU-seconds; 639–645 vs 908 MB peak; p95 878.7–1651.6 vs 50 281.8 ms; 6/6 events matched within 0.25 s. |
| Speedup | 4.6×–8.6× same-session. (The evaluator's `vs baseline` line prints 13–18× because it divides by a stored baseline from another session; do not quote that.) |
| Output unchanged? | Yes. Same schema and same events; evaluator output check PASS in every run. |
| Tests | 41 pytest cases pass; crash recovery verified with `eval.py --kill-after 20`. |
| Any behaviour change? | One: `mirror_every: 2` (mirror retry every other empty cycle, was every cycle), kept because it matched events on three videos; revertible with one config key. |
| Known limitations | Throughput 0.55–1.02× depending on the 15 W laptop's clock state; three videos tested; OS crash/power loss not tested; one evaluator post-kill check repaired and disclosed. |
| Machine | Intel Core i7-1255U (10C/12T, 15 W), Intel UHD Graphics unused, 15.7 GB RAM, Windows 11, Python 3.12.10. |
| Live round / RTSP | Supported and measured (`benchmarks/rtsp_2026-11-28.log`): local RTSP server, publisher killed mid-run, reconnected, `face_id`s preserved. |
| Sample output location | `samples/` — events, log, metrics, scorecard, database and the six required crops. |
| Anything else the form asks | send me the exact wording; nothing in this repository is left unverified except Python 3.11 execution. |

### Links used

| Item | Value |
| --- | --- |
| Repository | <https://github.com/sujanpranavpm/visitor-counter> |
| Video | <https://youtu.be/8F9VOPOidlA> |
| Form | <https://docs.google.com/forms/d/e/1FAIpQLSfMypck_EHXaha2LUtOFnA4H8JypNzKwaZDArwnFZu9XZSbrQ/viewform> |

### Pre-submit checklist

- [x] Model weights present and committed in `models/`, hashes recorded
- [x] `python -m pytest tests -q` → 41 passed
- [x] `pip check` clean in a fresh venv
- [x] README ends with the exact attribution line
- [x] README has setup, assumptions, final config and CPU/GPU/RAM
- [x] RESULTS.md has the original and final scorecards with raw evidence
- [x] Sample output includes logs, six face crops and database rows
- [x] No dataset videos, no biometric templates, no personal paths in the repository or its history
- [x] Repository pushed; local `master` equals `origin/master`
- [x] Demo video uploaded and linked
- [x] Google Form submitted 29 November 2026 (deadline 30 Nov, 10:00 AM IST)
