# Sample output

Output of one real run of the final code on the reference video
(`data/record_20250620_190324.mp4`, 2688x1520, 60 s, submitted `config.json`), taken with the
organisers' own evaluator:

```
events.jsonl                         one JSON object per event, exactly the schema eval.py reads
events.log                           the human-readable log: tracking, embedding, recognition,
                                     registration, entry, exit
visitors.db                          SQLite: the faces and events tables of that run
metrics.json                         speed figures and the work counters for that run
scorecard.json                       eval.py's scorecard for that run (PASS, 6 events, 3 visitors)
logs/entries/2026-11-29/*.jpg        the three entry crops
logs/exits/2026-11-29/*.jpg          the three exit crops
```

3 visitors, 3 entries, 3 exits — every entry has its exit, and every event has its crop, its database
row and its `events.log` line, which is exactly what `eval.py` checks. The `crop` value of each
`events.jsonl` line names the file in `logs/` above; the six files are committed because the task asks
for sample logs, face crops and database entries.

The run measured **22.7 fps (0.91× real time), 452.4 CPU-seconds, 644 MB peak, p95 1089.2 ms**, with
`6 of 6 baseline events matched (within 0.25 s)`.

`scorecard.json` was taken with `--baseline benchmarks/baseline_190324.json`, so its
`"speedup": 15.23` divides today's run by the **stored** baseline from a different session. That
cross-session ratio is not the 4.6×–8.6× quoted in [RESULTS.md](../RESULTS.md); read the fps, CPU and
memory rows instead.

## What is real here and what is not

- **Real and unchanged:** events, log lines, metrics, scorecard, database rows, crop images.
- **Withheld:** the `embedding` column of the `faces` table. Each value is a 74-byte explanatory
  placeholder, not a 512-float biometric template. The task asks for database *entries*, not
  biometric templates, so the rows stay and the vectors do not. This is true in every revision of
  this file in Git history.

## Regenerate the full sample

```bash
python scripts/download_models.py   # no-op when models/ is already present
python run.py --source data/record_20250620_190324.mp4 --config config.json --out out/sample
ls out/sample/logs/entries/*/ out/sample/logs/exits/*/
cat out/sample/events.jsonl
python -c "import sqlite3;c=sqlite3.connect('out/sample/visitors.db');print(*c.execute('SELECT face_id,event,video_time_s,crop FROM events ORDER BY id'),sep='\n')"
```

`out/` is git-ignored, so a local run never ends up in a commit.
