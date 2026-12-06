"""Unique visitor counter.

    python run.py --source <video file | rtsp://... | camera index> --config config.json --out <dir>
"""
import argparse
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path

from vcount.config import ConfigError, load_config
from vcount.models import load_models
from vcount.pipeline import Pipeline, run
from vcount.source import open_source
from vcount.store import Store


def _install_signals(stop):
    """Ctrl+C / SIGTERM set `stop`, so the frame loop ends at a frame boundary with the output flushed."""
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, lambda *_: stop.set())
        except (ValueError, OSError):  # not the main thread, or the platform lacks the signal
            pass


def main():
    started = time.perf_counter()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--source", required=True,
        help="video file, rtsp:// URL, or a camera device: 0, 2, or camera:0",
    )
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--out", required=True, help="output directory (rerunning into it continues it)")
    args = ap.parse_args()

    try:
        cfg = load_config(args.config)
    except ConfigError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2

    stop = threading.Event()
    _install_signals(stop)

    out = Path(args.out)
    try:
        out.mkdir(parents=True, exist_ok=True)
    except OSError as err:
        print(f"error: cannot create output directory {out}: {err}", file=sys.stderr)
        return 2

    store = source = pipeline = None
    metrics, visitors, error = {}, 0, None
    try:
        # The source is opened before the models, so a bad path fails in milliseconds rather than
        # after a second of ONNX graph loading.
        source = open_source(args.source)
        store = Store(out)
        detector, embedder = load_models(cfg)
        pipeline = Pipeline(cfg, detector, embedder, store)
        startup_s = time.perf_counter() - started
        metrics = run(pipeline, source, stop, prefetch_frames=cfg["prefetch_frames"])
        metrics["startup_s"] = round(startup_s, 2)
    except KeyboardInterrupt:  # SIGINT before the handler was in place
        stop.set()
    except (RuntimeError, OSError) as err:
        error = str(err)
    finally:
        if source is not None:
            try:
                source.close()
            except Exception:  # a capture that fails to close must not hide the real error
                pass
        if pipeline is not None:
            try:
                pipeline.close()
            except Exception:  # a pool that fails to stop must not hide the real error
                pass
        if store is not None:
            try:
                visitors = store.db.execute("SELECT COUNT(*) FROM faces").fetchone()[0]
            except Exception:
                visitors = 0
            store.close()
        if metrics:
            tmp = out / "metrics.json.tmp"
            tmp.write_text(json.dumps(metrics, indent=2))
            os.replace(tmp, out / "metrics.json")

    if error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if metrics:
        print(f"{metrics['frames_processed']} frames at {metrics['fps']} fps, {visitors} unique visitors")
    return 0


if __name__ == "__main__":
    sys.exit(main())
