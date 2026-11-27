"""Tracking and the entry/exit state machine, which is what the event log is built on."""
import numpy as np

from vcount.tracker import Tracker, iou
from vcount.visits import Visits


def det(box):
    return type("D", (), {"bbox": np.array(box, float)})()


def test_iou_identical_and_disjoint():
    a = np.array([[0, 0, 10, 10]])
    assert iou(a, a)[0, 0] > 0.999
    assert iou(a, np.array([[20, 20, 30, 30]]))[0, 0] == 0.0


def test_track_keeps_identity_across_small_motion():
    tr = Tracker(max_age_s=1.0)
    matched, new, removed = tr.update([det((0, 0, 10, 10))], 0.0)
    assert len(new) == 1 and not matched
    first = new[0]
    matched, new, removed = tr.update([det((1, 0, 11, 10))], 0.5)
    assert matched == [first] and not new and not removed


def test_track_expires_after_max_age():
    tr = Tracker(max_age_s=1.0)
    _, new, _ = tr.update([det((0, 0, 10, 10))], 0.0)
    tr.update([], 0.5)
    _, _, removed = tr.update([], 1.5)
    assert removed == new


def test_visits_open_once_and_close_after_grace():
    v = Visits(exit_grace_s=2.0)
    crop = np.zeros((4, 4, 3), np.uint8)
    e1 = v.seen(1, 10.0, np.array([0, 0, 10, 10.0]), crop, 10.0, np.array([0, 0, 10, 10.0]), crop)
    assert e1 is not None and e1.event == "entry" and e1.video_time_s == 10.0
    assert v.seen(1, 11.0, np.array([1, 1, 11, 11.0]), crop, 10.0, np.array([0, 0, 10, 10.0]), crop) is None
    assert v.expire(12.5) == []           # still inside the grace period
    gone = v.expire(13.5)                 # 2.5 s since the last sighting
    assert len(gone) == 1 and gone[0].event == "exit"
    assert gone[0].video_time_s == 11.0   # stamped at the last sighting, not at expiry
    assert v.expire(20.0) == []           # closing twice must never emit a second exit


def test_close_all_emits_one_exit_each():
    v = Visits(exit_grace_s=2.0)
    crop = np.zeros((4, 4, 3), np.uint8)
    at = np.array([0, 0, 10, 10.0])
    for fid in (1, 2):
        v.seen(fid, 0.0, at, crop, 0.0, at, crop)
    out = v.close_all()
    assert sorted(e.face_id for e in out) == [1, 2]
    assert all(e.event == "exit" for e in out)
    assert v.close_all() == []
