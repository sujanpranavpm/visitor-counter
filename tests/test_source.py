"""Video input: frames, timestamps, end of file and a clear error for a missing file."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from vcount.source import VideoSource, open_source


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
