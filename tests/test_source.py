"""Video input: frames, timestamps, end of file and a clear error for a missing file.

A camera is covered without a camera: `cv2.VideoCapture` is replaced by a fake device that yields a
few frames, so the device-index parsing, the latest-frame reader and the monotonic timestamps are all
exercised on any machine.
"""
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from vcount.source import LiveSource, VideoSource, camera_index, open_source


@pytest.fixture(scope="module")
def small_video(tmp_path_factory):
    path = Path(tmp_path_factory.mktemp("video")) / "clip.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (64, 48))
    assert writer.isOpened(), "the OpenCV build has no MJPG writer"
    for i in range(12):
        writer.write(np.full((48, 64, 3), i * 20, np.uint8))
    writer.release()
    return path


def test_reads_every_frame_with_increasing_time(small_video):
    src = open_source(str(small_video))
    times = []
    try:
        while True:
            item = src.read()
            if item is None:
                break
            frame, t, read_at = item
            assert frame.shape == (48, 64, 3)
            times.append(t)
    finally:
        src.close()
    assert len(times) == 12
    assert src.ended and src.frames_read == 12
    assert times == sorted(times)


def test_missing_file_is_a_clear_error(tmp_path):
    with pytest.raises(RuntimeError) as err:
        VideoSource(str(tmp_path / "nope.mp4"))
    assert "cannot open video" in str(err.value)


class UnreachableCapture:
    """Stands in for a camera that cannot be opened: no sockets, no waiting."""

    def read(self):
        return False, None

    def release(self):
        pass


@pytest.mark.parametrize("url", ["rtsp://example.invalid/stream", "http://example.invalid/stream.mjpg"])
def test_url_selects_the_live_source(url, monkeypatch):
    from vcount import source as source_mod

    monkeypatch.setattr(source_mod, "open_stream", lambda u, timeout_ms=5000: UnreachableCapture())
    src = source_mod.open_source(url)
    try:
        assert isinstance(src, source_mod.LiveSource)
        assert src.read(timeout=0.05) is None  # nothing arrives, and it does not raise
        assert src.ended is False  # a live stream never ends on its own
    finally:
        src.close()


# --- camera input -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "src, index",
    [("0", 0), ("2", 2), ("camera:0", 0), ("CAMERA:3", 3), (" camera:1 ", 1),
     ("rtsp://example.invalid/stream", None), ("data/clip.mp4", None), ("camera:x", None)],
)
def test_camera_index_parsing(src, index):
    assert camera_index(src) == index


class FakeCamera:
    """A device that yields `frames` grey frames, then behaves like a camera that stopped."""

    def __init__(self, frames=0, shape=(48, 64, 3), delay=0.0):
        self.left = frames
        self.shape = shape
        self.delay = delay  # a real device paces its frames; without this the reader overwrites them all
        self.released = False

    def read(self):
        if self.left <= 0:
            return False, None
        self.left -= 1
        if self.delay:
            time.sleep(self.delay)
        return True, np.zeros(self.shape, np.uint8)

    def release(self):
        self.released = True

    def get(self, prop):  # a camera PTS is not trustworthy; the fake reports a constant 0
        return 0.0

    def isOpened(self):
        return True


def test_camera_reads_through_the_latest_frame_reader(monkeypatch):
    from vcount import source as source_mod

    devices = []

    def fake_capture(arg, api=None, params=None):
        assert arg == 5, "the device index must reach VideoCapture as an int"
        assert not params, "camera opens must not use the RTSP parameter list"
        devices.append(FakeCamera(frames=3, delay=0.05))
        return devices[0]

    monkeypatch.setattr(source_mod.cv2, "VideoCapture", fake_capture)
    src = source_mod.open_source("camera:5")
    try:
        assert isinstance(src, LiveSource)  # same reader as RTSP, not VideoSource
        assert src.clock is time.monotonic  # timestamps come from the clock, not the device PTS
        got = [src.read(timeout=2.0) for _ in range(3)]
        assert all(item is not None for item in got)
        expect = np.zeros((48, 64, 3), np.uint8)
        for frame, t, read_at in got:
            assert frame.shape == expect.shape
            assert isinstance(t, float) and isinstance(read_at, float)
        assert src.frames_read == 3
    finally:
        src.close()
    assert devices[0].released  # the reader let the device go


def test_camera_time_comes_from_the_monotonic_clock(monkeypatch):
    ticks = iter([100.0 + 0.1 * i for i in range(1000)])
    src = LiveSource(
        "camera:0", open_capture=lambda _u: FakeCamera(frames=0),
        first_capture=FakeCamera(frames=4, delay=0.05), clock=lambda: next(ticks), reconnect_s=0.01,
    )
    try:
        got = [src.read(timeout=2.0) for _ in range(4)]
    finally:
        src.close()
    times = [t for _f, t, _r in got if t is not None]
    assert len(times) == 4
    assert times == sorted(times) and len(set(times)) == 4  # strictly increasing
    assert all(b - a == pytest.approx(0.1) for a, b in zip(times, times[1:]))


def test_missing_camera_is_a_clear_error(monkeypatch):
    from vcount import source as source_mod

    class Closed(FakeCamera):
        def isOpened(self):
            return False

    monkeypatch.setattr(source_mod.cv2, "VideoCapture", lambda arg: Closed())
    with pytest.raises(RuntimeError) as err:
        source_mod.open_source("0")
    assert "cannot open camera 0" in str(err.value)
