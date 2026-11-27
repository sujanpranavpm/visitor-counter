"""Everything written to --out: visitors.db, events.jsonl, events.log and the face crops.

Durability and consistency
--------------------------
One frame's work is flushed in a fixed order, so that a process killed at any point leaves output the
next run can finish or reconcile:

1. every crop of the frame is encoded and written atomically (temp file + rename);
2. the frame's event rows and any new face rows are committed in one SQLite transaction;
3. their `events.jsonl` lines are appended and flushed to the OS.

A kill before (2) rolls the rows back, so the database never names a crop that was not written and
never holds a row whose `events.jsonl` line is missing -- on the next start `_reconcile_jsonl()`
re-appends lines for committed rows. A kill after (2) can at most lose lines the next start rewrites.
`PRAGMA synchronous=NORMAL` keeps all of this true for a killed process; it does not protect against
an operating-system crash or power loss during a write (a torn page in visitors.db then needs the
database to be restored from a backup).
"""
import json
import logging
import os
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS faces(face_id INTEGER PRIMARY KEY, created_video_s REAL, created_at TEXT, embedding BLOB);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, face_id INTEGER, event TEXT, video_time_s REAL,
    x1 INTEGER, y1 INTEGER, x2 INTEGER, y2 INTEGER, crop TEXT, created_at TEXT);
"""


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


class _FrameBufferedFile(logging.Handler):
    """A log handler that keeps records in memory and writes them in one call per frame.

    `logging.FileHandler` flushes on every record, which is one write syscall per line; a busy frame
    emits several. The handler keeps the exact same format and flushes with the frame's events.
    """

    def __init__(self, path):
        super().__init__()
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(self.path, "a", encoding="utf-8")
        self._buffer = []

    def emit(self, record):
        try:
            self._buffer.append(self.format(record))
        except Exception:  # a logging failure must never take the pipeline down
            self.handleError(record)

    def sync(self):
        if self._file.closed:
            self._buffer = []
            return
        if self._buffer:
            self._file.write("\n".join(self._buffer) + "\n")
            self._buffer = []
        self._file.flush()

    def close(self):
        try:
            self.sync()
            if not self._file.closed:
                self._file.close()
        finally:
            super().close()


class Store:
    def __init__(self, out_dir, save_frames=False):
        self.out = Path(out_dir)
        self.out.mkdir(parents=True, exist_ok=True)
        if not self.out.is_dir():
            raise RuntimeError(f"output path is not a directory: {self.out}")
        self.save_frames = save_frames
        self.db = sqlite3.connect(self.out / "visitors.db", timeout=30.0)
        self.db.execute("PRAGMA busy_timeout=30000")
        # Commits do not fsync: safe for a killed process (the OS still holds the data), which is the
        # failure mode that matters here, and it removes a disk flush from every frame.
        self.db.execute("PRAGMA synchronous=NORMAL")
        self._init_schema()
        self._reconcile_jsonl()
        self.jsonl = open(self.out / "events.jsonl", "a", encoding="utf-8")
        self.pending = []  # [(crop path, db row tuple, jsonl dict, crop array)]
        self._closed = False

        self.log = logging.getLogger(f"vcount.{self.out.resolve()}")
        self.log.setLevel(logging.INFO)
        self.log.propagate = False
        for h in list(self.log.handlers):  # one handler per output directory, even across runs
            self.log.removeHandler(h)
            h.close()
        self._handler = _FrameBufferedFile(self.out / "events.log")
        self._handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        self.log.addHandler(self._handler)

    def _init_schema(self):
        try:
            self.db.executescript(SCHEMA)
        except sqlite3.DatabaseError as err:
            # A corrupt database file is moved aside instead of silently mixed with new rows.
            self.db.close()
            bad = self.out / f"visitors.db.corrupt-{datetime.now():%Y%m%d-%H%M%S}"
            os.replace(self.out / "visitors.db", bad)
            self.db = sqlite3.connect(self.out / "visitors.db", timeout=30.0)
            self.db.execute("PRAGMA synchronous=NORMAL")
            self.db.executescript(SCHEMA)
            logging.getLogger("vcount").warning("visitors.db was unreadable (%s); moved to %s", err, bad.name)

    def _reconcile_jsonl(self):
        """After a crash: drop a torn last line, then re-append lines for committed rows that missed theirs.
        (Rows are committed before their line is written, so the database is never behind events.jsonl.)"""
        path = self.out / "events.jsonl"
        if not path.exists():
            return
        lines = []
        for raw in path.read_text(encoding="utf-8").splitlines(keepends=True):
            if not raw.endswith("\n"):
                continue
            try:
                lines.append((raw, json.loads(raw)))
            except json.JSONDecodeError:
                continue
        have = Counter((d["face_id"], d["event"], d["video_time_s"]) for _, d in lines)
        missing = []
        rows = self.db.execute("SELECT face_id, event, video_time_s, x1, y1, x2, y2, crop FROM events ORDER BY id")
        for face_id, event, t, x1, y1, x2, y2, crop in rows:
            if have[(face_id, event, t)] > 0:
                have[(face_id, event, t)] -= 1
            else:
                line = {"face_id": face_id, "event": event, "video_time_s": t, "bbox": [x1, y1, x2, y2], "crop": crop}
                missing.append(json.dumps(line) + "\n")
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("".join(raw for raw, _ in lines) + "".join(missing))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def load_faces(self):
        rows = self.db.execute("SELECT face_id, embedding FROM faces ORDER BY face_id").fetchall()
        return [(fid, np.frombuffer(blob, dtype=np.float32).copy()) for fid, blob in rows]

    def add_face(self, emb, video_s):
        """Insert a face. Committed with its first events in `flush()`, so the two cannot disagree."""
        cur = self.db.execute(
            "INSERT INTO faces(created_video_s, created_at, embedding) VALUES (?, ?, ?)",
            (round(video_s, 2), now_iso(), emb.astype(np.float32).tobytes()),
        )
        return cur.lastrowid

    def add_event(self, ev):
        """Queue an event: its crop, its database row and its events.jsonl line are written by `flush()`."""
        t = round(float(ev.video_time_s), 2)
        bbox = [int(round(v)) for v in ev.bbox]
        folder = "entries" if ev.event == "entry" else "exits"
        rel = f"logs/{folder}/{datetime.now():%Y-%m-%d}/{ev.face_id}_{ev.event}_{t:.2f}.jpg"
        row = (ev.face_id, ev.event, t, *bbox, rel, now_iso())
        line = {"face_id": ev.face_id, "event": ev.event, "video_time_s": t, "bbox": bbox, "crop": rel}
        self.pending.append((rel, row, line, ev.crop))
        self.log.info("t=%.2f %s face_id=%d bbox=%s crop=%s", t, ev.event, ev.face_id, bbox, rel)

    def _write_crop(self, rel, crop):
        """Encode and write one crop atomically: a reader never sees a half-written JPEG."""
        path = self.out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if not ok:
            raise OSError(f"could not encode crop {rel}")
        tmp = path.with_name(path.name + ".part")
        buf.tofile(str(tmp))
        os.replace(tmp, path)

    def flush(self):
        """Persist this frame: crops, then one database commit, then the events.jsonl lines."""
        if not self.pending and not self.db.in_transaction:
            self._handler.sync()
            return
        kept = []
        for rel, row, line, crop in self.pending:
            try:
                self._write_crop(rel, crop)
            except OSError as err:  # a full or unwritable disk must not fake an event
                self.log.error("dropping event %s face_id=%d: %s", row[1], row[0], err)
                continue
            kept.append((row, line))
        self.pending = []

        if kept or self.db.in_transaction:
            try:
                for row, _ in kept:
                    self.db.execute(
                        "INSERT INTO events(face_id, event, video_time_s, x1, y1, x2, y2, crop, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row,
                    )
                self.db.commit()  # rows first: the database is never behind events.jsonl
            except sqlite3.Error:
                self.db.rollback()
                self.log.exception("database commit failed; dropping %d events", len(kept))
                self._handler.sync()
                raise
        if kept:
            self.jsonl.write("".join(json.dumps(line) + "\n" for _, line in kept))
            self.jsonl.flush()
        self._handler.sync()

    def close(self):
        if self._closed:
            return
        self._closed = True
        self.flush()
        self.db.close()
        self.jsonl.flush()
        os.fsync(self.jsonl.fileno())
        self.jsonl.close()
        self.log.removeHandler(self._handler)
        self._handler.close()

    def save_frame(self, frame, ev):
        """Optional full-frame PNG per event, for debugging (`save_frames` in config.json, off by default).
        It is not part of the documented output and each one is several MB, so it is not written unless asked."""
        if not self.save_frames:
            return
        path = self.out / f"logs/frames/{datetime.now():%Y-%m-%d}/{ev.face_id}_{ev.event}_{ev.video_time_s:.2f}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        ok, buf = cv2.imencode(".png", frame)
        if ok:
            buf.tofile(str(path))
