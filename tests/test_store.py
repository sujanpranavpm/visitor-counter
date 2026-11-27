"""Output consistency: events.jsonl, visitors.db, events.log and the crops must always agree,
including after a process is killed between a commit and the rest of the frame's output."""
import json
import sqlite3
from pathlib import Path

import cv2
import numpy as np

from vcount.store import Store
from vcount.visits import Event


def event(face_id=1, kind="entry", t=1.25, bbox=(10, 20, 110, 140), crop=None):
    if crop is None:
        crop = np.full((40, 40, 3), 128, np.uint8)
    return Event(face_id, kind, t, np.array(bbox, float), crop)


def read_events(out):
    text = (Path(out) / "events.jsonl").read_text()
    return [json.loads(line) for line in text.splitlines()]


def db_rows(out):
    db = sqlite3.connect(Path(out) / "visitors.db")
    try:
        return db.execute("SELECT face_id, event, video_time_s, x1, y1, x2, y2, crop FROM events").fetchall()
    finally:
        db.close()


def test_event_schema_matches_the_evaluator(tmp_path):
    store = Store(tmp_path)
    store.add_event(event())
    store.close()

    line = read_events(tmp_path)[0]
    assert set(line) == {"face_id", "event", "video_time_s", "bbox", "crop"}
    assert isinstance(line["face_id"], int)
    assert line["event"] in ("entry", "exit")
    assert isinstance(line["video_time_s"], float)
    assert isinstance(line["bbox"], list) and len(line["bbox"]) == 4
    assert all(isinstance(v, int) for v in line["bbox"])
    assert isinstance(line["crop"], str) and line["crop"].startswith("logs/entries/")
    assert cv2.imread(str(tmp_path / line["crop"])) is not None
    assert f"crop={line['crop']}" in (tmp_path / "events.log").read_text()


def test_crop_is_written_before_its_database_row(tmp_path):
    """The ordering that makes a killed run recoverable: no committed row without its crop."""
    store = Store(tmp_path)
    store.add_event(event())
    store.flush()
    rel = read_events(tmp_path)[0]["crop"]
    assert (tmp_path / rel).is_file()
    assert len(db_rows(tmp_path)) == 1
    store.close()


def test_torn_last_line_is_dropped_and_rows_are_rewritten(tmp_path):
    store = Store(tmp_path)
    store.add_event(event(face_id=1, t=1.0))
    store.add_event(event(face_id=2, kind="exit", t=2.0))
    store.close()

    path = tmp_path / "events.jsonl"
    lines = path.read_text().splitlines(keepends=True)
    path.write_text(lines[0] + lines[1].rstrip("\n")[:-10])  # cut the second line mid-way

    reopened = Store(tmp_path)
    reopened.close()
    events = read_events(tmp_path)
    assert len(events) == 2, "the committed row lost its line and must be re-appended"
    assert {e["face_id"] for e in events} == {1, 2}
    assert len(db_rows(tmp_path)) == 2


def test_committed_rows_without_lines_are_reconciled(tmp_path):
    store = Store(tmp_path)
    store.add_event(event(face_id=3, t=4.0))
    store.flush()
    store.close()
    (tmp_path / "events.jsonl").write_text("")  # simulate lines lost after the commit
    reopened = Store(tmp_path)
    reopened.close()
    assert [e["face_id"] for e in read_events(tmp_path)] == [3]


def test_killed_before_flush_leaves_no_partial_output(tmp_path):
    """A kill inside a frame: rows uncommitted, crops not written, no events.jsonl line."""
    store = Store(tmp_path)
    store.add_face(np.ones(512, np.float32) / np.sqrt(512), 0.0)
    store.add_event(event(face_id=1, t=5.0))
    # no flush(): this is the process dying here
    store.db.rollback()
    store.db.close()
    store.jsonl.close()
    store._handler.sync()
    store._handler.close()

    assert read_events(tmp_path) == []
    assert db_rows(tmp_path) == []
    reopened = Store(tmp_path)  # must start cleanly
    reopened.add_event(event(face_id=1, t=5.0))
    reopened.close()
    assert len(read_events(tmp_path)) == 1
    assert len(db_rows(tmp_path)) == 1


def test_faces_and_events_commit_together(tmp_path):
    store = Store(tmp_path)
    emb = np.zeros(512, np.float32)
    emb[0] = 1.0
    face_id = store.add_face(emb, 0.5)
    store.add_event(event(face_id=face_id, t=0.5))
    store.close()
    db = sqlite3.connect(tmp_path / "visitors.db")
    try:
        assert db.execute("SELECT COUNT(*) FROM faces").fetchone()[0] == 1
    finally:
        db.close()
    reopened = Store(tmp_path)
    faces = reopened.load_faces()
    reopened.close()
    assert len(faces) == 1 and faces[0][0] == face_id
    assert np.allclose(faces[0][1], emb, atol=1e-6)


def test_reopen_keeps_face_ids_and_appends(tmp_path):
    store = Store(tmp_path)
    emb = np.zeros(512, np.float32)
    emb[1] = 1.0
    fid = store.add_face(emb, 0.0)
    store.add_event(event(face_id=fid, t=0.0))
    store.close()

    again = Store(tmp_path)
    assert [f for f, _ in again.load_faces()] == [fid]
    again.add_event(event(face_id=fid, kind="exit", t=3.0))
    again.close()
    assert [e["event"] for e in read_events(tmp_path)] == ["entry", "exit"]


def test_unwritable_crop_directory_drops_the_event_instead_of_faking_it(tmp_path, monkeypatch):
    store = Store(tmp_path)
    store.add_event(event())

    def boom(rel, crop):
        raise OSError("disk full")

    monkeypatch.setattr(store, "_write_crop", boom)
    store.flush()
    store.close()
    assert read_events(tmp_path) == []
    assert db_rows(tmp_path) == []
    assert "dropping event" in (tmp_path / "events.log").read_text()


def test_corrupt_database_is_moved_aside(tmp_path):
    """A damaged visitors.db must not be mixed with new rows: it is kept, renamed, and the run goes on."""
    (tmp_path / "visitors.db").write_bytes(b"not a sqlite database at all")
    store = Store(tmp_path)
    try:
        store.add_event(event())
    finally:
        store.close()
    assert len(read_events(tmp_path)) == 1
    assert len(db_rows(tmp_path)) == 1
    assert list(tmp_path.glob("visitors.db.corrupt-*")), "the damaged file must be kept, not deleted"
