"""Model loading. Models are loaded once, before the frame loop."""
from .detector import Detector
from .recognition import Embedder
from .runtime import new_session, set_threads


def load_models(cfg):
    """Both models, each with one session for the whole run (see `runtime.new_session`).

    `num_threads` (0 = every logical core) sets the OpenCV thread count and the ONNX Runtime intra-op
    threads for both models.
    """
    n = set_threads(cfg["num_threads"])
    detector = Detector(new_session(cfg["models"]["detector"], n), cfg["det_input_size"], cfg["det_conf"])
    embedder = Embedder(new_session(cfg["models"]["recognizer"], n))
    return detector, embedder
