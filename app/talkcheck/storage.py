"""Finished sessions on disk.

The JSON file per session (+ optional WAV) is the source of truth. SQLite (with FTS5 if
available) is only an index for listing and search, rebuilt from the files on every start.
"""

import json
import os
import re
import secrets
import sqlite3
import threading
import time
import wave
from datetime import UTC, datetime
from pathlib import Path

from .config import SR

ID_RE = re.compile(r"^[\w-]{1,80}$")


def transcript_text(r):
    return " ".join(s["text"] for s in r.get("segments", []))


def write_json(path: Path, data) -> None:
    """Atomically: a reader sees the old file or the new one, never a half-written one."""
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    os.replace(tmp, path)


class SearchIndex:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.db.executescript("""
            DROP TABLE IF EXISTS sessions;
            CREATE TABLE sessions(id TEXT PRIMARY KEY, started TEXT, mode TEXT, language TEXT,
                audio_s REAL, n_points INT, n_explained INT, has_audio INT, summary_state TEXT, name TEXT);""")
        try:
            self.db.executescript("""
                DROP TABLE IF EXISTS sessions_fts;
                CREATE VIRTUAL TABLE sessions_fts
                    USING fts5(id UNINDEXED, name, bullets, answers, transcript, summary);""")
            self.fts = True
        except sqlite3.OperationalError:
            self.fts = False

    def upsert(self, r):
        st = r.get("status", {}).values()
        row = (
            r["id"],
            r["started"],
            r["mode"],
            r.get("language"),
            r.get("audio_s", 0),
            len(r.get("bullets", [])),
            sum(v["status"] == "explained" for v in st),
            int(r.get("has_audio", False)),
            r.get("summary_state", "none"),
            r.get("name", ""),
        )
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?)", row)
            if self.fts:
                self.db.execute("DELETE FROM sessions_fts WHERE id=?", (r["id"],))
                self.db.execute(
                    "INSERT INTO sessions_fts VALUES (?,?,?,?,?,?)",
                    (
                        r["id"],
                        r.get("name", ""),
                        "\n".join(r.get("bullets", [])),
                        "\n".join(r.get("answers", {}).values()),
                        transcript_text(r),
                        r.get("summary") or "",
                    ),
                )

    def delete(self, sid):
        with self.lock:
            self.db.execute("DELETE FROM sessions WHERE id=?", (sid,))
            if self.fts:
                self.db.execute("DELETE FROM sessions_fts WHERE id=?", (sid,))

    def list(self, q=""):
        with self.lock:
            if q.strip() and self.fts:
                match = " ".join('"' + t.replace('"', '""') + '"' for t in q.split())
                rows = self.db.execute(
                    "SELECT s.*, snippet(sessions_fts, -1, '[', ']', '…', 12) AS snippet FROM sessions s "
                    "JOIN sessions_fts f ON f.id = s.id WHERE sessions_fts MATCH ? "
                    "ORDER BY s.started DESC LIMIT 500",
                    (match,),
                ).fetchall()
            else:
                rows = self.db.execute("SELECT * FROM sessions ORDER BY started DESC LIMIT 500").fetchall()
        return [dict(r) for r in rows]


class Reports:
    """Session reports as plain dicts (the JSON file's content plus `has_audio`)."""

    def __init__(self, sessions_dir: Path, db_path: Path):
        self.dir = sessions_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.index = SearchIndex(db_path)
        self._rebuild()

    @property
    def fts(self):
        return self.index.fts

    def json_path(self, sid):
        return self.dir / f"{sid}.json"

    def wav_path(self, sid):
        return self.dir / f"{sid}.wav"

    def _rebuild(self):
        for p in self.dir.glob(".*.pcm.part"):  # talks cut off by a restart: the browser has its copy
            p.unlink(missing_ok=True)
        for p in sorted(self.dir.glob("*.json")):
            try:
                r = self.load(p.stem)
            except (ValueError, OSError):
                continue
            if r and r["summary_state"] in ("running", "pending"):  # interrupted by a restart
                r["summary_state"] = "cancelled"
                write_json(p, r)
            if r:
                self.index.upsert(r)

    def load(self, sid):
        if not ID_RE.match(sid or ""):
            return None
        try:
            r = json.loads(self.json_path(sid).read_text())
        except FileNotFoundError:  # never existed, or deleted a moment ago
            return None
        # sessions saved before ids existed: name is <started>_<mode>
        r.setdefault("id", sid)
        r.setdefault("started", sid[:19])
        r.setdefault("mode", sid[20:] or "mic")
        r.setdefault("answers", {})  # since 0.4.0
        r.setdefault("name", "")  # since 0.5.0
        r.setdefault("summary", None)
        r.setdefault("summary_state", "none")
        r["has_audio"] = self.wav_path(sid).exists()
        return r

    def write(self, r):
        r["has_audio"] = self.wav_path(r["id"]).exists()
        write_json(self.json_path(r["id"]), r)
        self.index.upsert(r)

    def write_audio(self, sid, pcm: bytes):
        with wave.open(str(self.wav_path(sid)), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm)

    def write_audio_file(self, sid, pcm_path: Path):
        """WAV from a raw PCM spool file, copied in pieces (an hour is 110 MiB); removes it."""
        with wave.open(str(self.wav_path(sid)), "wb") as w, open(pcm_path, "rb") as f:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            while piece := f.read(1 << 20):
                w.writeframes(piece)
        pcm_path.unlink()

    def spool_path(self, sid):
        """Raw PCM of a running talk; hidden, so the index never sees it."""
        return self.dir / f".{sid}.pcm.part"

    def delete_audio(self, sid):
        self.wav_path(sid).unlink(missing_ok=True)

    def delete(self, sid):
        self.delete_audio(sid)
        self.json_path(sid).unlink(missing_ok=True)
        self.index.delete(sid)

    def list(self, q=""):
        return self.index.list(q)


class ListsError(Exception):
    """A change to the saved lists that cannot be done; `code` is an `ApiErrorCode`."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _same(a: dict, b: dict) -> bool:
    return a["name"].casefold() == b["name"].casefold() and a["points"] == b["points"]


class SavedLists:
    """The point lists everyone on this server saved, newest first, in one JSON file.

    The file is small (at most `max_lists` lists) and written atomically, so every change
    reads it, changes the list in memory and writes it back under a lock. Items are the
    cleaned `protocol.SavedListIn` fields plus `id` and `updated`.
    """

    def __init__(self, path: Path, max_lists: int):
        self.path, self.max = path, max_lists
        self.lock = threading.Lock()

    def _read(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text())
        except FileNotFoundError:
            return []
        except ValueError:  # never lose a damaged file to the next write: set it aside
            os.replace(self.path, self.path.with_name(f"{self.path.name}.bad-{int(time.time())}"))
            return []
        return [x for x in data.get("lists", []) if isinstance(x, dict) and "id" in x]

    def _write(self, items: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_json(self.path, {"version": 1, "lists": items})

    @staticmethod
    def _stamp(item: dict, lid: str | None = None) -> dict:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        return {"id": lid or secrets.token_hex(6), **item, "updated": now}

    def all(self) -> list[dict]:
        with self.lock:
            return self._read()

    def _taken(self, items: list[dict], name: str, but: str | None = None) -> bool:
        return any(x["name"].casefold() == name.casefold() and x["id"] != but for x in items)

    def create(self, item: dict) -> dict:
        with self.lock:
            items = self._read()
            if self._taken(items, item["name"]):
                raise ListsError("list_exists")
            if len(items) >= self.max:
                raise ListsError("too_many_lists")
            new = self._stamp(item)
            self._write([new, *items])
            return new

    def update(self, lid: str, item: dict) -> dict:
        """Change a list in place (its points, target or name)."""
        with self.lock:
            items = self._read()
            i = next((i for i, x in enumerate(items) if x["id"] == lid), None)
            if i is None:
                raise ListsError("list_not_found")
            if self._taken(items, item["name"], but=lid):
                raise ListsError("list_exists")
            items[i] = self._stamp(item, lid)
            self._write(items)
            return items[i]

    def delete(self, lid: str) -> None:
        with self.lock:
            items = self._read()
            rest = [x for x in items if x["id"] != lid]
            if len(rest) == len(items):
                raise ListsError("list_not_found")
            self._write(rest)

    def import_(self, incoming: list[dict], on_conflict: str = "replace") -> tuple[list[dict], int]:
        """Imported lists first, see `protocol.ListsImport`. Returns all lists and how many were added or changed."""
        with self.lock:
            items = self._read()
            front: list[dict] = []
            for new in incoming:
                if any(_same(x, new) for x in items + front):
                    continue
                old = next((x for x in items + front if x["name"].casefold() == new["name"].casefold()), None)
                if old and on_conflict == "replace":
                    if old in front:
                        front.remove(old)
                    else:
                        items.remove(old)
                    front.append(self._stamp(new, old["id"]))
                    continue
                if old:  # rename: "Name (2)", "Name (3)", ...
                    n = 2
                    while self._taken(items + front, name := f"{new['name'][:54]} ({n})"):
                        n += 1
                    new = {**new, "name": name}
                front.append(self._stamp(new))
            if len(front) + len(items) > self.max:
                raise ListsError("too_many_lists")
            if front:
                self._write(front + items)
            return front + items, len(front)
