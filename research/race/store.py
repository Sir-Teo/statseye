"""Separate append-only trial log. Each insert contains every competing prediction."""

import json
import sqlite3
import zlib
from datetime import timedelta

from research.arena.data import require
from statseye.core import canonical, digest, instant, stamp


class Store:
    def __init__(self, path, trial):
        self.trial = trial
        self.db = sqlite3.connect(path, isolation_level=None, timeout=10)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS decisions (
          id INTEGER PRIMARY KEY,trial TEXT NOT NULL,event TEXT NOT NULL,starts TEXT NOT NULL,
          issued TEXT NOT NULL,hash TEXT UNIQUE NOT NULL,payload BLOB NOT NULL,
          UNIQUE(trial,event,issued));
        CREATE INDEX IF NOT EXISTS by_window ON decisions(trial,event,starts,issued);
        CREATE TRIGGER IF NOT EXISTS immutable BEFORE UPDATE ON decisions
          BEGIN SELECT RAISE(ABORT,'immutable decision'); END;
        CREATE TRIGGER IF NOT EXISTS retain BEFORE DELETE ON decisions
          BEGIN SELECT RAISE(ABORT,'immutable decision'); END;
        """)

    def close(self):
        self.db.close()

    def append(self, row):
        require(
            instant(row["cutoff"]) <= instant(row["finished"]) < instant(row["starts"]),
            "late decision",
        )
        require(
            all(instant(x["expires"]) > instant(row["finished"]) for x in row["lines"]),
            "expired line",
        )
        latest = self.last_time(row["event"])
        require(latest is None or instant(row["finished"]) > latest, "clock regression")
        text = canonical(row)
        self.db.execute(
            "INSERT INTO decisions(trial,event,starts,issued,hash,payload) VALUES (?,?,?,?,?,?)",
            (
                self.trial,
                row["event"],
                row["starts"],
                row["finished"],
                digest(text),
                zlib.compress(text.encode(), 2),
            ),
        )

    def last_time(self, event):
        value = self.db.execute(
            "SELECT max(issued) FROM decisions WHERE trial=? AND event=?", (self.trial, event)
        ).fetchone()[0]
        return instant(value) if value else None

    def first(self):
        row = self.db.execute(
            "SELECT issued FROM decisions WHERE trial=? ORDER BY id LIMIT 1", (self.trial,)
        ).fetchone()
        return instant(row[0]) if row else None

    def rows(self, clause="", params=()):
        sql = "SELECT event,starts,issued,hash,payload FROM decisions WHERE trial=? " + clause
        for event, starts, issued, key, payload in self.db.execute(sql, (self.trial, *params)):
            text = zlib.decompress(payload).decode()
            row = json.loads(text)
            require(
                digest(text) == key
                and (row["event"], row["starts"], row["finished"]) == (event, starts, issued),
                "decision integrity failure",
            )
            yield row

    def select(self, event, starts, deadline):
        return next(
            self.rows(
                "AND event=? AND starts=? AND issued BETWEEN ? AND ? ORDER BY issued DESC LIMIT 1",
                (event, stamp(starts), stamp(deadline - timedelta(seconds=180)), stamp(deadline)),
            ),
            None,
        )

    def latest(self, event):
        return next(self.rows("AND event=? ORDER BY id DESC LIMIT 1", (event,)), None)
