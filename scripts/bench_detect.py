"""Measure the detector alone: milliseconds and CPU-seconds per call, for a given thread count and input size.

    python scripts/bench_detect.py --source data/record_20250620_190324.mp4 --frames 20
    python scripts/bench_detect.py --source data/record_20250620_190324.mp4 --threads 6 --size 512 --spinning

This is the measurement behind the thread settings in `vcount/runtime.py`. It calls the real detector
on real frames from a video, so the numbers include letterboxing and decoding of the model output.
Each configuration runs in its own process (`--sweep` starts them one at a time), so one run's thread
pool never warms the next one's measurement.
"""
import argparse
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import cv2

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from vcount.config import load_config  # noqa: E402
from vcount.detector import Detector  # noqa: E402
from vcount.runtime import new_session, set_threads  # noqa: E402


def frames_from(source, n):
    cap = cv2.VideoCapture(str(source))
    if not cap.isOpened():
        sys.exit(f"cannot open {source}")
    out, i = [], 0
    while len(out) < n:
        ok, frame = cap.read()
        if not ok:
            break
        if i % max(1, (int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) // n or 1)) == 0:  # spread over the video
            out.append(frame)
        i += 1
    cap.release()
    return out or [None]


def run(args):
    cfg = load_config(args.config)
    set_threads(args.threads if args.threads is not None else cfg["num_threads"])
    session = new_session(cfg["models"]["detector"], args.threads or os.cpu_count(), spinning=args.spinning)
    det = Detector(cfg["models"]["detector"], args.size, cfg["det_conf"], session=session)
    frames = [f for f in frames_from(args.source, args.frames) if f is not None]
    det.detect(frames[0])  # warm-up: first call allocates the arenas and faults in the weights
    times, cpu0 = [], time.process_time()
    for frame in frames:
        t = time.perf_counter()
        det.detect(frame)
        times.append((time.perf_counter() - t) * 1000)
    cpu = time.process_time() - cpu0
    size = f"{frames[0].shape[1]}x{frames[0].shape[0]}"
    print(f"threads={args.threads or os.cpu_count():2d} size={args.size:4d} spinning={int(args.spinning)} "
          f"source={size} n={len(frames):3d}  median={statistics.median(times):7.1f} ms  "
          f"mean={statistics.mean(times):7.1f} ms  cpu/detection={cpu / len(frames):6.2f} s")


def sweep(args):
    for size in args.sweep_size:
        for threads in args.sweep_threads:
            cmd = [sys.executable, __file__, "--source", args.source, "--config", args.config,
                   "--frames", str(args.frames), "--threads", str(threads), "--size", str(size)]
            subprocess.run(cmd, check=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True)
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--frames", type=int, default=20)
    ap.add_argument("--threads", type=int, default=None, help="ONNX Runtime intra-op threads (default: config)")
    ap.add_argument("--size", type=int, default=640, help="detector input size (multiple of 32)")
    ap.add_argument("--spinning", action="store_true", help="let ORT worker threads spin between calls")
    ap.add_argument("--sweep", action="store_true", help="run the grid below, one process each")
    ap.add_argument("--sweep-threads", type=int, nargs="+", default=[2, 4, 6, 8, 10, 12])
    ap.add_argument("--sweep-size", type=int, nargs="+", default=[640])
    args = ap.parse_args()
    if "://" in args.source:
        sys.exit("bench_detect.py needs a video file")
    sweep(args) if args.sweep else run(args)


if __name__ == "__main__":
    main()
