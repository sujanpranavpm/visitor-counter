"""Model loading. Models are loaded once, before the frame loop."""
from .detector import Detector
from .recognition import Embedder
from .runtime import new_session, set_threads

__all__ = ["load_models", "new_session", "set_threads"]


def load_models(cfg):
    """Build the detector and the recogniser, each with its own session.

    `num_threads` (0 = every logical core) sets the OpenCV thread count and the default ONNX Runtime
    intra-op threads. `detection_threads` / `recognition_threads` optionally override that per model:
    the detector's convolutions scale with cores, while the 112x112 recogniser is faster with fewer.
    """
    n = set_threads(cfg["num_threads"])
    det_threads = int(cfg.get("detection_threads", 0)) or n
    rec_threads = int(cfg.get("recognition_threads", 0)) or n
    detector = Detector(
        cfg["models"]["detector"],
        cfg["det_input_size"],
        cfg["det_conf"],
        session=new_session(cfg["models"]["detector"], det_threads),
        num_threads=det_threads,
    )
    embedder = Embedder(new_session(cfg["models"]["recognizer"], rec_threads))
    return detector, embedder
