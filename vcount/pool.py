"""Detection on a few threads, so one cycle's inference overlaps the next cycle's start.

An ONNX Runtime session is not safe to `Run` from two threads at once, so every worker owns a
session and its own preprocessing buffers. A job borrows a detector, uses it and gives it back, so
whichever thread runs it reuses the same canvas and blob.
"""
import queue
from concurrent.futures import ThreadPoolExecutor

import numpy as np


class DetectorPool:
    """`workers` detectors behind a thread pool. `submit` returns a future of the detections."""

    def __init__(self, detectors):
        self._detectors = list(detectors)
        if not self._detectors:
            raise ValueError("a detector pool needs at least one detector")
        self._free = queue.Queue()
        for detector in self._detectors:
            self._free.put(detector)
        self._exec = ThreadPoolExecutor(max_workers=len(self._detectors), thread_name_prefix="detect")

    @property
    def workers(self):
        return len(self._detectors)

    def submit(self, frame, mirror=False):
        """Start detecting `frame` (`mirror=True`: its mirror image) and return the future."""
        return self._exec.submit(self._run, frame, mirror)

    def _run(self, frame, mirror):
        detector = self._free.get()
        try:
            if mirror:
                frame = np.ascontiguousarray(frame[:, ::-1])
            return detector.detect(frame)
        finally:
            self._free.put(detector)

    def close(self):
        self._exec.shutdown(wait=True)
