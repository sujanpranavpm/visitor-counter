"""Optional local status dashboard, independent of the pipeline.

    python dashboard.py --out out/final --baseline benchmarks/baseline_190324.json
    # open http://127.0.0.1:8765

It reads the output directory the counter wrote (`scorecard.json`, `metrics.json`, `visitors.db`,
`events.log`) and the host's CPU and memory, and renders one page that refreshes itself. Nothing is
imported from `vcount`, so a problem here cannot affect a run, and nothing here can change the output:
the files are opened read-only.

Privacy: it shows aggregate counts and recent ERROR lines only -- no crops, no embeddings, no
    per-visitor movement history. An ERROR line can name a numeric face_id (never a name or a face).
"""
import argparse
import json
import sqlite3
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import psutil
except ImportError:  # the dashboard still works, it just cannot show host CPU/memory
    psutil = None

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Visitor counter — status</title>
<style>
  :root { color-scheme: dark; }
  body { margin: 0; padding: 24px 32px; font: 15px/1.5 ui-sans-serif, system-ui, sans-serif;
         background: #0f1115; color: #e6e8ee; }
  h1 { font-size: 19px; margin: 0 0 4px; font-weight: 600; }
  .sub { color: #8b93a7; font-size: 13px; margin-bottom: 20px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }
  .card { background: #171a21; border: 1px solid #242a36; border-radius: 10px; padding: 14px 16px; }
  .card h2 { font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: #8b93a7;
             margin: 0 0 8px; font-weight: 600; }
  .big { font-size: 26px; font-weight: 650; font-variant-numeric: tabular-nums; }
  .note { color: #8b93a7; font-size: 12px; }
  table { border-collapse: collapse; width: 100%; margin-top: 8px; font-variant-numeric: tabular-nums; }
  th, td { text-align: left; padding: 7px 10px; border-bottom: 1px solid #242a36; font-size: 14px; }
  th { color: #8b93a7; font-weight: 500; font-size: 12px; }
  .ok { color: #4ade80; } .bad { color: #f87171; } .warn { color: #fbbf24; }
  pre { background: #12151c; border: 1px solid #242a36; border-radius: 8px; padding: 12px;
        overflow: auto; max-height: 220px; font-size: 12px; color: #b8c0d4; }
</style></head><body>
<h1>Visitor counter — status</h1>
<div class="sub" id="sub">loading…</div>
<div class="grid" id="cards"></div>
<div class="card" style="margin-top:12px"><h2>Baseline vs final</h2><div id="cmp"></div></div>
<div class="card" style="margin-top:12px"><h2>Recent errors in events.log</h2><pre id="errs">none</pre></div>
<script>
const fmt = (v, d = 2) => (v === null || v === undefined) ? "n/a" : Number(v).toFixed(d);
function card(label, value, note) {
  return `<div class="card"><h2>${label}</h2><div class="big">${value}</div>
          <div class="note">${note || ""}</div></div>`;
}
async function tick() {
  const r = await fetch("/api/status");
  const s = await r.json();
  document.getElementById("sub").textContent =
    `${s.out}  ·  refreshed ${s.now}  ·  ${s.source || "no scorecard yet"}`;
  const cards = [];
  cards.push(card("Application", s.running ? "<span class=ok>running</span>" : "<span class=warn>idle</span>",
                  s.metrics ? `${s.metrics.frames_processed} frames` : "no metrics.json"));
  cards.push(card("Throughput", fmt(s.scorecard && s.scorecard.speed.fps) + " fps",
                  s.scorecard ? fmt(s.scorecard.speed.x_real_time) + "× real time" : "run eval.py"));
  cards.push(card("CPU", fmt(s.host.cpu_pct, 0) + " %",
                  s.host.cores ? `${s.host.cores} logical cores` : "psutil unavailable"));
  const peak = s.scorecard && s.scorecard.memory_mb ? s.scorecard.memory_mb.peak : null;
  cards.push(card("Peak RSS", peak === null ? "n/a" : fmt(peak, 0) + " MB",
                  s.host.mem_used_pct === null ? "" : `system: ${fmt(s.host.mem_used_pct, 0)}% of RAM in use`));
  cards.push(card("Database", s.db.ok ? "<span class=ok>connected</span>" : "<span class=bad>error</span>",
                  s.db.ok ? `${s.db.faces} visitors · ${s.db.events} events` : s.db.error));
  cards.push(card("Output check", s.check_ok ? "<span class=ok>PASS</span>" : "<span class=bad>FAIL</span>",
                  s.problems && s.problems.length ? s.problems[0] : "events, crops, db and log agree"));
  document.getElementById("cards").innerHTML = cards.join("");
  const c = s.compare;
  document.getElementById("cmp").innerHTML = c ? `<table>
    <tr><th>Metric</th><th>Original</th><th>Final</th><th>Change</th></tr>
    ${c.rows.map(r => `<tr><td>${r[0]}</td><td>${r[1]}</td><td>${r[2]}</td><td>${r[3]}</td></tr>`).join("")}
    </table>` : `<div class="note">pass --baseline with a saved baseline to compare</div>`;
  document.getElementById("errs").textContent = (s.errors || []).join("\\n") || "none";
}
tick(); setInterval(tick, 2000);
</script></body></html>
"""


def _read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _db_summary(out):
    path = Path(out) / "visitors.db"
    if not path.exists():
        return {"ok": False, "error": "visitors.db not found"}
    try:
        db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=2)
        try:
            return {"ok": True,
                    "faces": db.execute("SELECT COUNT(*) FROM faces").fetchone()[0],
                    "events": db.execute("SELECT COUNT(*) FROM events").fetchone()[0]}
        finally:
            db.close()
    except sqlite3.Error as err:
        return {"ok": False, "error": str(err)}


def _errors(out, limit=8):
    """The last few ERROR lines from events.log. Messages only: no crops, no face ids."""
    path = Path(out) / "events.log"
    if not path.exists():
        return []
    lines = [ln.rstrip() for ln in path.read_text(encoding="utf-8", errors="replace").splitlines()]
    return [ln for ln in lines if " ERROR " in ln or "Traceback" in ln or "dropping event" in ln][-limit:]


def _compare(baseline, final):
    """Baseline vs final rows, from two scorecard files (or a saved --save-baseline wrapper)."""
    def card(doc):
        return doc["scorecard"] if doc and "scorecard" in doc else doc

    b, f = card(baseline), card(final)
    if not b or not f:
        return None

    def row(label, x, y, lower_is_better=False, unit=""):
        if x in (None, 0) or y is None:
            return [label, f"{x}{unit}" if x is not None else "n/a", f"{y}{unit}" if y is not None else "n/a", "n/a"]
        change = 100 * (y / x - 1)
        better = change < 0 if lower_is_better else change > 0
        return [label, f"{x}{unit}", f"{y}{unit}",
                f'<span class="{"ok" if better else "bad"}">{change:+.0f}%</span>']

    bf, ff = b["speed"]["fps"], f["speed"]["fps"]
    return {"rows": [
        row("Throughput (fps)", bf, ff),
        row("CPU-seconds", b["cpu"]["cpu_s"], f["cpu"]["cpu_s"], lower_is_better=True),
        row("Peak RSS (MB)", b["memory_mb"]["peak"], f["memory_mb"]["peak"], lower_is_better=True),
        row("p95 latency (ms)", b["latency_ms"]["p95"], f["latency_ms"]["p95"], lower_is_better=True),
        ["Output check", "PASS" if b["output_check"]["passed"] else "FAIL",
         "PASS" if f["output_check"]["passed"] else "FAIL", ""],
    ]}


def status(out, baseline_path, started):
    scorecard = _read_json(Path(out) / "scorecard.json")
    metrics = _read_json(Path(out) / "metrics.json")
    problems = (scorecard or {}).get("output_check", {}).get("problems", [])
    host = {"cpu_pct": None, "cores": None, "mem_used_pct": None}
    if psutil is not None:
        host["cores"] = psutil.cpu_count()
        host["cpu_pct"] = psutil.cpu_percent(interval=None)
        host["mem_used_pct"] = psutil.virtual_memory().percent
    newest = max((p.stat().st_mtime for p in [Path(out) / "events.log", Path(out) / "visitors.db"]
                  if p.exists()), default=0)
    return {
        "out": str(Path(out).resolve()),
        "now": datetime.now().strftime("%H:%M:%S"),
        "source": (scorecard or {}).get("source"),
        "running": time.time() - newest < 5 and newest > 0,
        "scorecard": scorecard, "metrics": metrics,
        "check_ok": bool(scorecard) and not problems,
        "problems": problems,
        "db": _db_summary(out),
        "host": host,
        "errors": _errors(out),
        "compare": _compare(_read_json(baseline_path) if baseline_path else None, scorecard),
        "uptime_s": round(time.time() - started),
    }


class Handler(BaseHTTPRequestHandler):
    out = "out"
    baseline = None
    started = time.time()

    def do_GET(self):
        if self.path.startswith("/api/status"):
            body = json.dumps(status(self.out, self.baseline, self.started)).encode()
            ctype = "application/json"
        elif self.path in ("/", "/index.html"):
            body = PAGE.encode()
            ctype = "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # keep the console quiet
        pass


def main():
    ap = argparse.ArgumentParser(description="Local status dashboard for a visitor-counter output directory.")
    ap.add_argument("--out", default="out", help="output directory of a run (read-only)")
    ap.add_argument("--baseline", help="a --save-baseline file or a baseline scorecard.json to compare with")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    if not Path(args.out).is_dir():
        sys.exit(f"no such output directory: {args.out}")
    Handler.out, Handler.baseline = args.out, args.baseline
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"dashboard: http://{args.host}:{args.port}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
