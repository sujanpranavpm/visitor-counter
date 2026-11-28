"""Model loading. Models are loaded once, before the frame loop."""
from .detector import Detector
from .pool import DetectorPool
from .recognition import Embedder
from .runtime import new_session, set_threads


def load_models(cfg):
    """A detector pool and the recogniser, every session built once for the whole run.

    `num_threads` (0 = every logical core) sets the OpenCV thread count and the total ONNX Runtime
    intra-op threads. `detector_workers` sessions share that total: a single session already uses the
    whole machine, so two of them at full width would fight over the same cores instead of working
    on the cores the frame loop leaves idle.
    """
    n = set_threads(cfg["num_threads"])
    workers = max(1, int(cfg["detector_workers"]))
    per_worker = max(1, n // workers)
    detectors = [
        Detector(new_session(cfg["models"]["detector"], per_worker), cfg["det_input_size"], cfg["det_conf"])
        for _ in range(workers)
    ]
    embedder = Embedder(new_session(cfg["models"]["recognizer"], n))
    return DetectorPool(detectors), embedder
