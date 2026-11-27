"""YOLOv8n-face detector: boxes, scores and 5 landmarks (eyes, nose, mouth corners).

The ONNX session is created once, in `Detector.__init__`, and reused for every frame. Building a
session loads the graph, constant-folds it and plans its kernels (hundreds of milliseconds here), so
doing it per frame -- as the original code did -- dominated the whole pipeline's runtime.
"""
from dataclasses import dataclass

import cv2
import numpy as np

from .runtime import new_session

REG_MAX = 16
STRIDES = (8, 16, 32)
PAD_VALUE = 114  # letterbox padding colour the model was trained with


@dataclass
class Detection:
    bbox: np.ndarray  # [x1, y1, x2, y2] float, source-frame pixels
    score: float
    kps: np.ndarray  # (5, 2): left eye, right eye, nose, left mouth, right mouth (image left/right)

    @property
    def size(self):
        return min(self.bbox[2] - self.bbox[0], self.bbox[3] - self.bbox[1])


class Detector:
    def __init__(self, model_path, input_size, conf, nms_iou=0.45, session=None, num_threads=0):
        if input_size % 32:
            raise ValueError("det_input_size must be a multiple of 32")
        self.model_path = model_path
        self.size = input_size
        self.conf = conf
        self.nms_iou = nms_iou
        # One session for the whole run (see the module docstring).
        self.session = session if session is not None else new_session(model_path, num_threads)
        self.input_name = self.session.get_inputs()[0].name
        # The exported network has a fixed det_input_size x det_input_size input, so the anchor grids are
        # fixed too and are built once here.
        self.anchors = {}
        for s in STRIDES:
            n = input_size // s
            ys, xs = np.mgrid[0:n, 0:n]
            self.anchors[s] = np.stack([xs.ravel(), ys.ravel()], axis=1).astype(np.float32) + 0.5
        # Reused preprocessing buffers: the canvas is padded once and the blob is written in place, so a
        # detection allocates nothing but the resized frame.
        self._canvas = np.full((input_size, input_size, 3), PAD_VALUE, np.uint8)
        self._blob = np.empty((1, 3, input_size, input_size), np.float32)
        self._padded = None

    def _blob_from(self, frame):
        """Letterbox `frame` to the model input and return the reused NCHW RGB float32 blob."""
        h, w = frame.shape[:2]
        scale = self.size / max(h, w)
        # INTER_AREA averages every source pixel; plain bilinear skips most of them at a 4x shrink and
        # aliases fine detail, which costs the detector its smallest faces.
        resized = cv2.resize(frame, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
        rh, rw = resized.shape[:2]
        if (rh, rw) != self._padded:
            self._canvas[:] = PAD_VALUE  # a different frame size leaves stale pixels in the pad
            self._padded = (rh, rw)
        self._canvas[:rh, :rw] = resized
        # YOLO models are trained on RGB; the ::-1 reverses BGR to RGB. Equivalent to
        # cv2.dnn.blobFromImage(canvas, 1/255.0, swapRB=True) but writes into the buffer we already own.
        np.divide(self._canvas.transpose(2, 0, 1)[::-1], 255.0, out=self._blob[0], dtype=np.float32)
        return self._blob

    def detect(self, frame):
        h, w = frame.shape[:2]
        scale = self.size / max(h, w)
        blob = self._blob_from(frame)
        outputs = self.session.run(None, {self.input_name: blob})

        boxes, scores, kpss = [], [], []
        for out in outputs:
            stride = self.size // out.shape[2]
            p = out[0].reshape(out.shape[1], -1).T  # (cells, 64 + 1 + 15)
            score = 1 / (1 + np.exp(-p[:, 4 * REG_MAX]))
            keep = score >= self.conf
            if not keep.any():
                continue
            p, score, anchor = p[keep], score[keep], self.anchors[stride][keep]
            dfl = p[:, : 4 * REG_MAX].reshape(-1, 4, REG_MAX)
            dfl = np.exp(dfl - dfl.max(axis=2, keepdims=True))
            dist = (dfl / dfl.sum(axis=2, keepdims=True)) @ np.arange(REG_MAX, dtype=np.float32)
            box = np.concatenate([anchor - dist[:, :2], anchor + dist[:, 2:]], axis=1) * stride
            kps = p[:, 4 * REG_MAX + 1 :].reshape(-1, 5, 3)[:, :, :2]
            kps = (kps * 2.0 + (anchor[:, None, :] - 0.5)) * stride
            boxes.append(box)
            scores.append(score)
            kpss.append(kps)
        if not boxes:
            return []

        boxes = np.concatenate(boxes) / scale
        scores = np.concatenate(scores)
        kpss = np.concatenate(kpss) / scale
        boxes[:, [0, 2]] = boxes[:, [0, 2]].clip(0, w)
        boxes[:, [1, 3]] = boxes[:, [1, 3]].clip(0, h)
        xywh = np.concatenate([boxes[:, :2], boxes[:, 2:] - boxes[:, :2]], axis=1)
        idx = cv2.dnn.NMSBoxes(xywh.tolist(), scores.tolist(), self.conf, self.nms_iou)
        return [Detection(boxes[i], float(scores[i]), kpss[i]) for i in np.array(idx).ravel()]
