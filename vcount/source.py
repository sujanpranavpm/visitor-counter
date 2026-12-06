"""Video input. Every frame comes with its video time in seconds."""
import threading
import time

import cv2


def camera_index(src):
    """The device index if `src` names a camera (`0`, `2`, `camera:0`), else None."""
    text = str(src).strip()
    if text.isdigit():
        return int(text)
    prefix, sep, rest = text.partition(":")
    if sep and prefix.lower() == "camera" and rest.isdigit():
        return int(rest)
    return None


def open_source(src):
    index = camera_index(src)
    if index is not None:
        # A camera has no trustworthy PTS -- some backends report a constant 0, others a wall clock
        # -- so live time comes from the monotonic clock. Same latest-frame reader as RTSP.
        return LiveSource(
            str(src),
            open_capture=lambda _url: open_camera(index),
            first_capture=open_camera(index),
            clock=time.monotonic,
        )
    return LiveSource(src) if "://" in src else VideoSource(src)


def open_stream(url, timeout_ms=5000):
    params = [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, timeout_ms, cv2.CAP_PROP_READ_TIMEOUT_MSEC, timeout_ms]
    return cv2.VideoCapture(url, cv2.CAP_FFMPEG, params)


def open_camera(index):
    """A local capture device, by index. Fails immediately and clearly: a missing or busy camera
    would otherwise retry forever inside the reader thread with no error at all."""
    cap = cv2.VideoCapture(int(index))
    if not cap.isOpened():
        cap.release()
        raise RuntimeError(
            f"cannot open camera {index}: no device at that index, it is in use by another program, "
            "or the OS camera permission is off (Windows: Settings > Privacy > Camera)"
        )
    return cap


class VideoSource:
    """Reads every frame of a video in order."""

    def __init__(self, path):
        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            raise RuntimeError(f"cannot open video {path}")
        self.frames_read = 0
        self.ended = False

    def read(self, timeout=None):
        """(frame, video_time_s, read_time) or None at the end of the file. Video time is the frame's PTS."""
        ok, frame = self.cap.read()
        if not ok:
            self.ended = True
            return None
        self.frames_read += 1
        return frame, self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0, time.perf_counter()

    def close(self):
        self.cap.release()


class LiveSource:
    """RTSP (or any live URL), or a camera. A reader thread decodes continuously and keeps only the
    latest frame, so a slow pipeline skips frames instead of falling behind. Reconnects when the
    stream drops; a camera that is closed or errors is reopened the same way."""

    def __init__(self, url, open_capture=open_stream, reconnect_s=1.0, first_capture=None, clock=None):
        self.url = url
        self.open_capture = open_capture
        self.reconnect_s = reconnect_s
        self.clock = clock  # None: stream PTS. A camera: time.monotonic (its PTS is not usable).
        self._first = first_capture  # already-open capture, e.g. the camera probed by open_source
        self.frames_read = 0
        self.ended = False  # a live stream never ends on its own
        self._latest = None
        self._cond = threading.Condition()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def _take_capture(self):
        """The pre-opened capture once, then a fresh open per connection."""
        if self._first is not None:
            cap, self._first = self._first, None
            return cap
        return self.open_capture(self.url)

    def _reader(self):
        offset = 0.0  # keeps video time increasing across reconnects
        last_t = 0.0
        while not self._stop.is_set():
            try:
                cap = self._take_capture()
            except RuntimeError:  # a camera that cannot be reopened: retry, like a dropped stream
                self._stop.wait(self.reconnect_s)
                continue
            first_pts = None
            started = None
            while not self._stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    break
                if self.clock is not None:
                    started = self.clock() if started is None else started
                    last_t = offset + (self.clock() - started)
                else:
                    pts = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
                    if first_pts is None:
                        first_pts = pts
                    last_t = offset + pts - first_pts
                with self._cond:
                    self._latest = (frame, last_t, time.perf_counter())
                    self.frames_read += 1
                    self._cond.notify()
            cap.release()
            offset = last_t + 1e-3
            self._stop.wait(self.reconnect_s)

    def read(self, timeout=0.5):
        """Latest frame not yet returned, or None if none arrived within timeout."""
        with self._cond:
            if self._latest is None:
                self._cond.wait(timeout)
            item, self._latest = self._latest, None
            return item

    def close(self):
        self._stop.set()
        self._thread.join(timeout=5)
        if self._first is not None:  # closed before the reader ever took it
            self._first.release()
            self._first = None
