"""A local, ordered journal for forecasts and delayed feedback."""

import sqlite3
import zlib
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .core import canonical, digest, identifier, parse_json


@dataclass(frozen=True, slots=True)
class Entry:
    sequence: int
    kind: str
    key: str
    payload: dict
    head: str


def _encode(previous, sequence, kind, key, payload):
    if not isinstance(payload, dict):
        raise ValueError("expected an object")
    text = canonical(payload)
    value = digest(canonical([previous, sequence, identifier(kind), identifier(key), digest(text)]))
    return text, value


class Journal:
    """One file per experiment. Use the last replayed head for each write.

    An ordered hash chain detects changes relative to a saved head. Store
    that head externally when truncation detection is required. There is
    no cryptographic signature or independent timestamping service.
    """

    def __init__(self, path, version: str, *, read_only=False):
        self.initial = digest(canonical(["journal-v1", identifier(version)]))
        if read_only:
            self._db = sqlite3.connect(
                Path(path).resolve().as_uri() + "?mode=ro", uri=True, isolation_level=None
            )
        else:
            self._db = sqlite3.connect(path, isolation_level=None)
        try:
            if not read_only:
                self._db.execute("PRAGMA journal_mode=WAL")
                self._db.execute("PRAGMA synchronous=FULL")
                self._db.executescript("""
                CREATE TABLE IF NOT EXISTS journal_header(
                  id INTEGER PRIMARY KEY CHECK(id=1), initial TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS journal_entries(
                  seq INTEGER PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL,
                  body BLOB NOT NULL, head TEXT NOT NULL UNIQUE, UNIQUE(kind,name));
                CREATE TRIGGER IF NOT EXISTS preserve_body BEFORE UPDATE ON journal_entries
                  BEGIN SELECT RAISE(ABORT,'immutable entry'); END;
                CREATE TRIGGER IF NOT EXISTS preserve_history BEFORE DELETE ON journal_entries
                  BEGIN SELECT RAISE(ABORT,'immutable entry'); END;
                CREATE TRIGGER IF NOT EXISTS no_replacement BEFORE INSERT ON journal_entries
                  WHEN EXISTS(SELECT 1 FROM journal_entries WHERE seq=NEW.seq OR
                    (kind=NEW.kind AND name=NEW.name) OR head=NEW.head)
                  BEGIN SELECT RAISE(ABORT,'duplicate entry'); END;
                """)
                self._db.execute(
                    "INSERT OR IGNORE INTO journal_header VALUES(1,?)", (self.initial,)
                )
            if self._db.execute("SELECT initial FROM journal_header").fetchall() != [
                (self.initial,)
            ]:
                raise ValueError("different experiment version")
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self._db.close()

    def replay(self):
        """Verify identity and order while streaming a consistent read snapshot."""
        previous = self.initial
        query = "SELECT seq,kind,name,body,head FROM journal_entries ORDER BY seq"
        with closing(self._db.execute(query)) as cursor:
            for i, (seq, kind, key, raw, head) in enumerate(cursor, 1):
                payload = parse_json(zlib.decompress(raw).decode())
                _, expected = _encode(previous, i, kind, key, payload)
                if seq != i or expected != head:
                    raise ValueError("invalid journal chain")
                yield Entry(seq, kind, key, payload, head)
                previous = head

    def append(self, kind, key, payload, *, after: str) -> str:
        self._db.execute("BEGIN IMMEDIATE")
        try:
            row = self._db.execute(
                "SELECT seq,head FROM journal_entries ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            seq, current = row or (0, self.initial)
            if after != current:
                raise ValueError("stale journal head")
            text, head = _encode(current, seq + 1, kind, key, payload)
            body = zlib.compress(text.encode(), 2)
            self._db.execute(
                "INSERT INTO journal_entries VALUES (?,?,?,?,?)", (seq + 1, kind, key, body, head)
            )
            self._db.commit()
            return head
        except BaseException:
            self._db.rollback()
            raise
