# AUDIT — submission review, 2026-11-28

Scope: README.md, RESULTS.md, INTERVIEW.md, PROGRESS.md, `config.json`, `eval.py` (and its diff against
`c1831b6`), every file in `benchmarks/`, the test suite, the dashboard, Git history and the working
tree. Each finding below was checked against the raw logs or the code, not against another document.

**Availability note.** The official Katomaran hackathon PDF was not present in this workspace (no
`.pdf` anywhere under the project folder), so the compliance checklist in `SUBMISSION.md` is derived
from the brief quoted in this task, the original repository README and the evaluator's own checks.
Requirements that only the PDF defines must be re-checked against it by hand before submission.

---

## 1. Critical

### C1 — INTERVIEW.md said the evaluator was not modified

`INTERVIEW.md` §3 read "`eval.py` is the organisers' evaluator and was **not modified**", and §2.7
listed `eval.py` among things deliberately not changed. `RESULTS.md` disclosed a repair in the
post-kill check, and `git diff c1831b6 -- eval.py` shows a real, 14-line change. A judge reading both
files would find a direct contradiction, and the contradiction was in the direction of concealing a
modification.

**Verified facts.** One function gained a parameter: `db_events(out, writable=False)`, and
`check_after_kill()` calls it with `writable=True`. Nothing else changed (see
`benchmarks/eval_repair.diff`, 32 lines). No measurement path — process launch, kill, 200 ms CPU/RSS
sampling, wall time, latency, `check_output`, baseline comparison — is touched.

**Correction.** INTERVIEW now states the modification, its exact scope, why it was needed, that it is
in verification rather than measurement, and which results came from which version. The pristine
evaluator is committed as `benchmarks/eval_original.py` (sha256
`cb256c44a9ac5895202e8b998a749eddb1fa7dd5e68f8335e6f3c0cbefcf1908`, byte-identical to
`git show c1831b6:eval.py`), with the diff beside it, and RESULTS has an *Evaluator provenance*
section.

**Which figures are affected.** None of the performance figures: the repair only runs under
`--kill-after`, and every scorecard in RESULTS used no kill test. The two kill-test runs use the
repaired checker; the earlier failing one is retained as evidence.

---

## 2. High

### H1 — Build C was presented as the submitted build

README's summary table labelled 12.81 fps / 598.8 CPU-s / 436 MB as "Final", and the headline claimed
"~91% less CPU time and ~52% less peak memory" and "an identical event list". Those are the
**single-session** build's numbers (2026-11-27), not the submitted `config.json`, which runs four
detector sessions. Against the submitted build the same metrics are −93% CPU and **−29%** peak memory
(639–645 MB), and events *match within 0.25 s*, they are not byte-identical.

**Correction.** README labels that table "Final, single session (build C)", adds a submitted-build
table with its own numbers, and states that the 4K and third video were **not** re-run with four
workers. RESULTS opens with an executive summary, an authoritative final table with an Evidence
column, and explicit build labels (original / intermediate A–C / submitted).

### H2 — Worker-sweep table did not match the raw log

`benchmarks/workers_2026-11-28.log` contains ten runs. The RESULTS table matched only some of them:
the 2-worker row showed 408.9 CPU-seconds where the log says **414.3**, and the 4-worker row showed
25.45 fps / 443.3 CPU-s — the third 4-worker run — while the *first* 4-worker run was **23.35 fps /
451.2 CPU-s**. Presenting only the best 4-worker run, without the others, is a cherry-pick even if
unintentional.

**Correction.** The table now lists every run in log order with its own numbers, and the choice is
argued on medians: 4 workers 23.35 / 25.45 / 25.45 (median 25.45), 3 workers 26.87 / 21.95 / 22.68
(median 22.68). The paragraph no longer implies 25.45 was the only 4-worker result.

### H3 — "CPU-seconds are machine-independent"

RESULTS stated CPU-seconds "are machine-independent for the same work". They are not: they depend on
instruction efficiency, threading overhead and effective clock, which is exactly why the original
needed 6671.9 CPU-s on 2026-11-27 and 3038.2 on 2026-11-28 for identical work. The *direction* of the
argument is still sound (CPU work is far less sensitive to clock state than wall time), so the claim
is narrowed rather than deleted.

### H4 — Thermal throttling stated as proven

README/RESULTS said throughput decay "is thermal" and that clock state "decides" the variation. No
temperature or package-power measurement exists. What exists: memory growth ~0, CPU per detection
flat, the same decay shape in the original, and CPU-seconds rising when wall time does. That is
evidence for a hypothesis, not proof.

**Correction.** All three documents now say "consistent with thermal/power throttling … not proven
with a controlled measurement", and keep the observed numbers unchanged.

### H5 — PNG logging: "removed" vs "opt-in"

RESULTS said the full-frame PNG path was removed; INTERVIEW §4 said `logs/frames/*.png` "is opt-in".
Only one can be true. Code check: no `save_frames`, no `imwrite`, no such key in `config.json` —
**removed**. INTERVIEW corrected.

---

## 3. Medium

| # | Issue | Correction |
| --- | --- | --- |
| M1 | README claimed "an identical event list" and "identical baseline events" | The evaluator matches type, order and time **within 0.25 s** plus counts and artefacts; all text now says "matched within 0.25 s" and does not claim byte-identical output |
| M2 | Three videos with matching events implied as general correctness | Reworded as evidence for this setting, explicitly not a guarantee on unseen footage |
| M3 | "Three successful videos" / accuracy implications | No accuracy claim is made anywhere now; the evaluator does not score identity accuracy, and README says so |
| M4 | README claimed CPU per detection fell 0.68 → **0.38 s** | 0.38 is a *real-time multiplier* from two other logs. Raw measurement is 0.68 → **0.52 s**; corrected |
| M5 | "Why it cannot change results" phrased as proof | Session reuse/session options still cannot change arithmetic, but the evidence is 3-video event matching; claims narrowed to "no arithmetic change; verified by matching events on three videos" |
| M6 | PROGRESS.md stale: "39 tests", `eval.py (unmodified)`, concurrent sessions listed as rejected | Updated to 41 tests, repaired-checker note, and the shipped sweep |
| M7 | Durability wording ("survive a SIGKILL") without the untested modes | Now separates graceful shutdown (tested), forced kill (tested), OS crash (not tested), power loss (not tested) |
| M8 | No architecture diagram in README, though the Phase-3 brief requires one | ASCII diagram added, matching `vcount/` module layout |
| M9 | No privacy section in README | Added, including the "sample crops must go through the organisers' channel" caveat |
| M10 | Dashboard docstring claimed error lines contain "no face ids" | `store.py` logs `dropping event … face_id=%d`; claim corrected (numeric id only, never a name or image) |

---

## 4. Low

| # | Issue | Disposition |
| --- | --- | --- |
| L1 | One worker-sweep run reports **0.0 CPU-seconds** at 22.68 fps — evaluator CPU sampling failed for that run | Documented in the table; the row is kept (deleting it would be dishonest) and its CPU figure is excluded from every claim |
| L2 | `eval.py` "vs baseline: 17.08x" on later runs mixes sessions | Documented; summary uses same-session 4.6×–8.6× |
| L3 | `samples/scorecard.json` records `speedup: 11.08` against the stored baseline | Left as the machine's record of that run; `samples/README.md` explains it is a cross-session figure |
| L4 | `out/` and `models/` are git-ignored, so `out/*/scorecard.json` cited by older text does not exist in a clone | README now says scorecards live in the run's `out/` and are not committed; committed logs carry the numbers |
| L5 | README said "two videos, same evaluator" while the 4K row used a worktree run of the original | Correct, verified in `benchmarks/v3_base.log`; clarified as a clean worktree of `c1831b6` |
| L6 | Original evaluator existed only outside the repository (`visitor-counter/orig_repo/eval.py`) | Committed byte-identical copy plus diff under `benchmarks/` |

---

## 5. What was checked and found correct

- **Model weights unchanged**: `models/*.onnx` are git-ignored and downloaded by
  `scripts/download_models.py` with sha256 verification; no weight file is tracked, so no modified
  weight can be submitted. Recorded hashes of the local copies:
  `yolov8n-face` `8978e3cf…`, `w600k_mbf` `9cc6e4a…`.
- **CLI unchanged**: `run.py --source/--config/--out` as in the original; `--source` accepts a file or
  `rtsp://`; exit codes 0/1/2 documented and tested.
- **Output schema unchanged**: `events.jsonl` keys `face_id, event, video_time_s, bbox, crop`; the
  evaluator's own schema check passes in every run.
- **No video-specific branching**: no code path reads the filename, duration or resolution for
  decisions; `config.json` is input-independent.
- **Config is the submitted one**: `detector_workers: 4`, `detection_frame_skip: 2`,
  `det_input_size: 640`, `mirror_every: 2`, `prefetch_frames: 8` — matches README's copy of it.
- **Regression suite**: `python -m pytest tests -q` → **41 passed in 2.59 s** (run for this audit).
- **No dependency drift**: `requirements.txt` is identical to `c1831b6`; no new dependency, no CUDA.
- **Repository hygiene**: 818 KiB of Git objects, largest tracked file 33 KB (RESULTS.md). No videos,
  models, `out/`, crops, `.venv`, caches or logs with local paths are tracked. `git grep` for
  `C:\Users`, `C:/Users`, `Downloads` across tracked md/py/json/log → no matches.
- **Biometric history**: both revisions of `samples/visitors.db` in history store a 74-byte
  placeholder in `faces.embedding` (`typeof = text`), never a 2048-byte template.
- **Commit identity**: the documentation commits are authored and committed by
  `Visitor Counter <dev@example.com>`. The repository owner's own commit `a5d82ea` uses their GitHub
  identity (`Sujan Pranav <sujanmsmk007@gmail.com>`), which is expected for the owner of the repo but
  means the earlier "every commit is neutral" statement no longer holds.
- **Evaluator provenance**: committed pristine copy hashes to the `c1831b6` blob exactly.

---

## 6. Code audit

Reviewed `run.py`, `vcount/*.py`, `dashboard.py`, `scripts/*.py`.

| Area | Result |
| --- | --- |
| Unused imports / dead code | none found in `vcount/`; the dead `Detector(model_path)` fallback and `save_frames` path were removed earlier (`fc62413`) |
| Duplicate infrastructure | none: one `runtime.py` factory used by both models and by `pool.py` |
| Hardcoded machine paths | none in code or config; model paths are relative to `config.json` |
| Exception handling | startup errors mapped to `error: …` + exit 2; per-frame infrastructure failures logged and the frame dropped rather than crashing; `except Exception` not used to swallow errors on the hot path |
| Resource leaks | ONNX sessions live for the process; DB connection closed in `Store.close()`; crop files use `with`; the dashboard closes its read-only connection in `finally` |
| Thread shutdown | reader thread is a daemon and stopped via sentinel + join in `finish()`; detector pool shut down in `finally`; test suite covers shutdown |
| Unclosed DB/files | `Store` owns one connection and commits per frame; `db_events`/`_db_summary` close in `finally` |
| Configuration consistency | every key documented in README exists in `config.py` with a range check; no undocumented keys remain |
| Missing/unnecessary dependencies | none: `requirements.txt` unchanged from the original |
| Debug statements | none (prints replaced by the logger; dashboard's one startup line is deliberate) |
| Naming / comments | consistent with the original module style; comments that described removed behaviour were corrected (INTERVIEW, PROGRESS) |

No code changes were needed for these; the only code edit in this pass is the dashboard docstring.

---

## 7. Remaining risks

1. **No controlled thermal measurement** — the decay explanation remains a hypothesis.
2. **One run per configuration** for everything except the worker sweep; absolute fps is not
   reproducible on demand (documented as a range).
3. **Only three videos** exercised end-to-end; unseen cameras/resolutions may shift results.
4. **OS crash / power loss** is not tested and not claimed.
5. **Evaluator repair** is defensible but is still a modification: a judge may ask why the organisers'
   file was touched at all. The answer (hot journal, read-only connection, verification-only) is in
   RESULTS and INTERVIEW, with the pristine copy beside it.
6. **The demo video is not recorded.** No tool here can record a screen; the script and a verified
   transcript exist, the recording is a manual action.
7. **The official PDF was unavailable**, so its exact mandatory items (video length, form fields,
   sample-artefact channel) could not be checked against the source.
