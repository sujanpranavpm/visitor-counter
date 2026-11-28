# SUBMISSION — checklist and status

Statuses: **DONE** (verified here), **PARTIAL** (verified with a stated gap), **PENDING** (manual
action, not started), **UNVERIFIED** (could not be checked in this environment).

## Identity of the submission

| Item | Value | Status |
| --- | --- | --- |
| GitHub repository URL | **not configured** — `git remote -v` is empty; nothing has been pushed | PENDING |
| Final commit hash | the commit that contains this file (`git log -1 --format=%H`); recorded in the handover message | DONE |
| Original checkpoint | `c1831b6` "Original unmodified visitor counter (hackathon baseline checkpoint)" | DONE |
| Working tree | clean at commit time | DONE |
| Commit identity | `Visitor Counter <dev@example.com>` on every commit | DONE |
| Google Form link | not present in this workspace | PENDING |
| Demonstration video link | not recorded | PENDING |

## Official problem-statement compliance

Derived from the brief as given in this task, the original repository and the evaluator. **The
official PDF was not available in the workspace**, so items 10–12 must be re-checked against it.

| # | Requirement | Evidence | Status |
| --- | --- | --- | --- |
| 1 | Original model weights unchanged | `models/` is git-ignored and downloaded by the original's own `scripts/download_models.py` (unchanged since `c1831b6`; sha256-verified). Recogniser hash matches the pinned member hash. Detector file hash differs from the download hash **because the original script marks its input dims dynamic** — no weight is altered. | DONE |
| 2 | Existing commands remain functional | `run.py --source --config --out` and `eval.py` unchanged in interface; exercised in every logged run, including the demo session | DONE |
| 3 | CPU-only execution | `onnxruntime` CPU provider only; no CUDA, no GPU code path; all numbers produced on the i7-1255U iGPU-unused machine | DONE |
| 4 | Output schema compatible | `events.jsonl` keys `face_id,event,video_time_s,bbox,crop`; evaluator's output check PASS in every run; schema asserted in `tests/test_store.py` | DONE |
| 5 | No video-specific hardcoding | code review: no branch on filename, duration, resolution or content; only per-input letterbox scale | DONE |
| 6 | Existing application structure preserved | `run.py`, `eval.py`, `vcount/` modules kept; two new modules (`runtime.py`, `pool.py`) and one config module; no rewrite | DONE |
| 7 | Required logs and database outputs | `events.jsonl`, `events.log`, `visitors.db` (faces, events), `metrics.json`, crops — all produced and checked | DONE |
| 8 | Configuration documented accurately | README table matches `vcount/config.py`; `config.json` copied verbatim into README; only 3 additive keys vs `c1831b6` | DONE |
| 9 | Benchmark results genuine | every figure traced to a committed log in RESULTS.md; ranges used instead of best runs; worker sweep reproduced with repeats | DONE |
| 10 | Mandatory sample output | `samples/` holds events, log, metrics, scorecard and database of a real run; crops and embeddings withheld (personal data). Whether the organisers require the crops themselves is defined only in the PDF | PARTIAL |
| 11 | Mandatory demonstration video | script ready (`docs/DEMO.md`), verified transcript (`docs/DEMO_TRANSCRIPT.md`), **not recorded or uploaded** | PENDING |
| 12 | README attribution | last line is exactly `This project is a part of a hackathon run by https://katomaran.com` | DONE |
| 13 | Personal data handled appropriately | videos git-ignored; no crops committed; embedding placeholder in every historical revision of `samples/visitors.db`; no faces in logs or dashboard | DONE |

## Installation verification

| Check | Result | Status |
| --- | --- | --- |
| Documented steps match the repository | `python -m venv .venv`, `pip install -r requirements.txt`, `python scripts/download_models.py` | DONE |
| Existing environment satisfies pins | `pip check` → "No broken requirements found"; numpy 2.3.5, onnxruntime 1.31.1, cv2 4.14.0 import | DONE |
| Clean-environment install | fresh venv in `%TEMP%` (nothing inherited), `pip install -r requirements.txt` exit 0, all six pins import, `pytest` **41 passed in 3.82 s** — `benchmarks/install_audit_2026-11-28.log` | DONE |
| Model download + hash | `scripts/download_models.py` verifies sha256 of the download (recogniser matches the local file; detector is re-written with dynamic input dims, as in the original) | DONE |
| Directories created automatically | `--out`, `--out/logs/entries|exits` are created by the store; a missing `models/` is a clear exit-2 error | DONE |
| Windows compatibility | all runs and the test suite on Windows 11 / Python 3.12.10 / Git Bash | DONE |
| Python 3.11 compatibility | documented, **not executed** here (only 3.12.10 available) | UNVERIFIED |
| Dashboard dependencies | standard library + psutil (already a requirement); degrades gracefully without psutil | DONE |

## Regression tests

`python -m pytest tests -q` → **41 passed in 2.59 s** (2026-11-28, this audit). Coverage: config
validation, missing/invalid inputs, output schema, database and file consistency, interrupted writes,
forced process termination, restart, resource cleanup, thread shutdown, synthetic event persistence,
pipeline interfaces. No test was deleted, skipped or weakened in this pass.

Crash-recovery evidence: `eval.py --kill-after 20` PASS (8 events, 3 visitors, every entry with its
exit) with the repaired post-kill check; the same test with the pristine checker and the shipped build
is in `benchmarks/kill_test.log` (original FAIL, retained).

## Benchmark evidence

- Authoritative table: RESULTS.md → *Authoritative final results* (submitted column is a range over
  four-worker runs, with an Evidence column).
- Submitted build: 13.88–25.45 fps (0.55–1.02×), 428.8–696.1 CPU-s, 639–645 MB peak, p95 878.7–1651.6 ms,
  6/6 events matched in every run.
- Original: 1.49 fps, 6671.9 CPU-s, 908 MB, p95 50 281.8 ms.
- Same-session speedup 4.6–8.6× (the 8.6× pairing is `baseline_190324.json` vs `m2.log`).
- Evaluator provenance: `benchmarks/eval_original.py` + `benchmarks/eval_repair.diff`.

## Document verification

| Document | Check | Status |
| --- | --- | --- |
| README.md | overview, problem, architecture diagram, hardware, install, run, eval, config, output, code map, improvements, testing, dashboard, methodology, benchmarks (build-labelled), limitations, privacy, attribution last | DONE |
| RESULTS.md | executive summary, authoritative table, raw evidence list, evaluator provenance, methodology, original/intermediate/final, worker sweep with repeats, 4K, rejected experiments, reliability, tests, limitations | DONE |
| INTERVIEW.md | architecture, per-change defence, evaluator disclosure, methodology, consistency principles, CPU/memory, testing, trade-offs, 14+3 project questions, 15 fundamentals, 10 challenging, 5 debugging, 5 decisions | DONE |
| DEMO.md | 3–5 min beats incl. dashboard, exact commands, narration, claims to avoid, recording checklist | DONE |
| AUDIT.md | findings by severity, corrections, code audit, risks | DONE |
| config.json | matches README; only 3 additive keys vs original | DONE |

## Outstanding manual actions

1. **Record and upload the demonstration video** (script: `docs/DEMO.md`), unlisted YouTube/Loom,
   3–5 minutes.
2. **Create/push the GitHub repository** and confirm the pushed tree equals this commit.
3. **Paste the video link and repository URL** into the Google Form, and into the table above.
4. **Check the official PDF** for the sample-artefact channel (crops) and any field not covered here.
5. Optional: run the 4K and third video once with `detector_workers: 4` so those rows can be claimed
   for the submitted build (currently labelled build C only).

## Known limitations carried into the submission

- Throughput is 0.55–1.02× real time depending on clock state; no controlled thermal measurement.
- Only three videos were exercised; unseen footage may differ.
- One intentional behaviour change (`mirror_every: 2`) vs the original.
- OS crash / power loss is not tested and not claimed.
- One evaluator function is repaired (post-kill verification only) and disclosed.
- A single worker-sweep run has an invalid 0.0 CPU-seconds reading (documented, not used).
