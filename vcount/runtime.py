"""ONNX Runtime session factory and CPU thread settings, shared by the detector and the recogniser.

Sessions are built once per process: creating one loads the ONNX graph, constant-folds it and plans
its kernels -- on this machine that costs roughly 300 ms, more than a whole detection pass. The
original detector built a fresh session inside every `detect()` call, which dominated the run.
"""
import os

import cv2
import onnxruntime as ort


def set_threads(num_threads):
    """OpenCV thread count. Returns the value used; 0 in the config means all logical cores."""
    n = num_threads if num_threads > 0 else os.cpu_count()
    cv2.setNumThreads(n)
    return n


def new_session(path, num_threads, spinning=False):
    """A CPU ONNX Runtime session with the graph optimised at load time.

    inter_op threads are pinned to 1 and the execution mode to sequential: both models are a single
    linear graph, so ORT's parallel executor only adds hand-offs between threads. Thread spinning is
    off by default, so idle worker threads park between frames instead of burning CPU -- that is
    visible directly in the CPU-seconds the scorecard measures.
    """
    so = ort.SessionOptions()
    so.intra_op_num_threads = max(1, int(num_threads))
    so.inter_op_num_threads = 1
    so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    so.enable_mem_pattern = True
    so.enable_cpu_mem_arena = True
    if not spinning:
        so.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(path), sess_options=so, providers=["CPUExecutionProvider"])
