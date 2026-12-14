"""SQLite log with version-ordered, point-in-time reads and pinned high-water marks."""

import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import TracebackType
from typing import Self

from .core import Fact, Scope, Snapshot, canonical, digest, identifier, instant, parse_json, stamp

_SCHEMA = 1
_DDL = [
    """CREATE TABLE batches (
        id INTEGER PRIMARY KEY, created TEXT NOT NULL, provenance TEXT NOT NULL
    )""",
    """CREATE TABLE facts (
        scope TEXT NOT NULL, event TEXT NOT NULL, source TEXT NOT NULL, kind TEXT NOT NULL,
        subject TEXT NOT NULL, revision INTEGER NOT NULL, available TEXT NOT NULL, basis TEXT NOT NULL,
        batch INTEGER NOT NULL REFERENCES batches(id), hash TEXT NOT NULL, body TEXT NOT NULL,
        UNIQUE(scope,event,source,kind,subject,revision)
    )""",
    """CREATE INDEX by_time ON facts(scope,available,event,source,kind,subject,revision DESC)""",
    """CREATE INDEX by_batch ON facts(batch)""",
    *[
        f"""CREATE TRIGGER prevent_{action}_{table} BEFORE {action} ON {table}
    BEGIN SELECT RAISE(ABORT, 'append-only'); END"""
        for action in ("UPDATE", "DELETE")
        for table in ("facts", "batches")
    ],
]


class Conflict(ValueError):
    """A producer reused the same logical revision with different contents."""


@dataclass(frozen=True, slots=True)
class Receipt:
    watermark: int
    inserted: int
    duplicates: int


def _fields(fact: Fact):
    text = canonical(fact.to_dict())
    return (
        fact.scope.key,
        *fact.key,
        fact.revision,
        stamp(fact.available_at),
        fact.basis,
        digest(text),
        text,
    )


class Ledger:
    """One connection per worker. SQLite serializes writers across processes."""

    def __init__(self, path: str | Path):
        self._db = db = sqlite3.connect(path, isolation_level=None, timeout=15)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                db.execute("BEGIN IMMEDIATE")
                if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                    if db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                        raise ValueError("refusing to initialize a nonempty database")
                    for ddl in _DDL:
                        db.execute(ddl)
                    db.execute(f"PRAGMA user_version={_SCHEMA}")
                db.commit()
            if db.execute("PRAGMA user_version").fetchone()[0] != _SCHEMA:
                raise ValueError("unsupported ledger schema")
            db.execute("SELECT scope,body,hash FROM facts LIMIT 0")
            db.execute("PRAGMA journal_mode=WAL")
        except BaseException:
            db.close()
            raise

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ):
        self.close()

    def close(self):
        self._db.close()

    @property
    def watermark(self) -> int:
        return self._db.execute("SELECT coalesce(max(id),0) FROM batches").fetchone()[0]

    def append(self, items: Iterable[Fact], *, provenance: dict | None = None) -> Receipt:
        """Commit one batch atomically, including validation of lazily produced rows."""
        db = self._db
        db.execute("BEGIN IMMEDIATE")
        try:
            old = self.watermark
            batch = old + 1
            db.execute(
                "INSERT INTO batches VALUES(?,?,?)",
                (batch, stamp(datetime.now(UTC)), canonical(provenance or {})),
            )
            added = duplicates = 0
            for item in items:
                if not isinstance(item, Fact):
                    raise ValueError("expected a Fact")
                fields = _fields(item)
                cur = db.execute(
                    """INSERT INTO facts
                    (scope,event,source,kind,subject,revision,available,basis,hash,body,batch)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(scope,event,source,kind,subject,revision) DO NOTHING""",
                    (*fields, batch),
                )
                if cur.rowcount:
                    added += 1
                    continue
                original = db.execute(
                    """SELECT hash FROM facts WHERE scope=? AND event=?
                    AND source=? AND kind=? AND subject=? AND revision=?""",
                    fields[:6],
                ).fetchone()
                if original[0] != fields[-2]:
                    raise Conflict(
                        f"conflicting revision {item.revision} for {item.scope} {item.key}"
                    )
                duplicates += 1
            if not added:
                db.rollback()
                return Receipt(old, 0, duplicates)
            db.commit()
            return Receipt(batch, added, duplicates)
        except BaseException:
            db.rollback()
            raise

    def view(self, scope: Scope, *, mode: str = "recorded", watermark: int | None = None) -> "View":
        if self._db.in_transaction:
            raise RuntimeError("cannot pin an uncommitted batch")
        current = self.watermark
        return View(self, scope, mode, current if watermark is None else watermark)

    def batches(self) -> Iterator[dict]:
        for n, created, metadata, count in self._db.execute("""
                SELECT b.id,b.created,b.provenance,count(*) FROM batches b
                JOIN facts f ON b.id=f.batch GROUP BY b.id ORDER BY b.id"""):
            yield {
                "watermark": n,
                "created_at": created,
                "provenance": parse_json(metadata),
                "rows": count,
            }

    def backup(self, destination: str | Path) -> int:
        """Publish a consistent verified SQLite snapshot without overwriting a file."""
        if self._db.in_transaction:
            raise RuntimeError("cannot back up an uncommitted batch")
        target = Path(destination)
        if target.exists():
            raise FileExistsError(f"backup already exists: {target}")
        with TemporaryDirectory(dir=target.parent) as tmp:
            path = Path(tmp) / "backup.sqlite"
            with closing(sqlite3.connect(path)) as other:
                self._db.backup(other, pages=256)
            with Ledger(path) as copy:
                copy.verify()
                pin = copy.watermark
            target.hardlink_to(path)
        return pin

    def verify(self) -> int:
        if (
            self._db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or self._db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("ledger integrity check failed")
        count = 0
        for row in self._db.execute("""SELECT scope,event,source,kind,subject,revision,
            available,basis,hash,body FROM facts"""):
            if _fields(Fact.from_dict(parse_json(row[-1]))) != row:
                raise ValueError(f"observation integrity check failed: {row[:6]}")
            count += 1
        return count


@dataclass(frozen=True, slots=True)
class View:
    ledger: Ledger
    scope: Scope
    mode: str
    watermark: int

    def __post_init__(self):
        if self.mode not in ("recorded", "historical"):
            raise ValueError("mode must be recorded or historical")
        if type(self.watermark) is not int or not 0 <= self.watermark <= self.ledger.watermark:
            raise ValueError("invalid or uncommitted watermark")

    def _rows(self, until, *, event=None, changes=False, kind=None, inputs_only=False):
        # For a single event, exclude available from index selection with SQLite's unary +.
        # Otherwise the planner can scan every earlier event on by_time at every deadline.
        clock = "+f.available" if event is not None else "f.available"
        tests = ["f.scope=:scope", "f.batch<=:pin", f"{clock}<=:until"]
        params = {"scope": self.scope.key, "pin": self.watermark, "until": stamp(until)}
        for name, value in (("event", event), ("kind", kind)):
            if value is not None:
                tests.append(f"f.{name}=:{name}")
                params[name] = identifier(value)
        if inputs_only:
            tests.append("f.kind!='prediction'")
        recorded = self.mode == "recorded"
        if recorded:
            tests.append("f.basis='recorded'")
        where = " AND ".join(tests)
        if changes:
            # One index-ordered pass. Retain only a revision number per key. Highest
            # revision wins when several versions are released at the same instant.
            highest: dict[tuple, int] = {}
            sql = f"""SELECT event, source, kind, subject, revision, body FROM facts f
                WHERE {where}
                ORDER BY available, event, source, kind, subject, revision DESC"""
            for row in self.ledger._db.execute(sql, params):
                key, revision = row[:4], row[4]
                if revision > highest.get(key, -1):
                    highest[key] = revision
                    yield Fact.from_dict(parse_json(row[5]))
            return

        # Rank only versions already visible to this view. Filter withdrawals AFTER ranking.
        # CROSS JOIN fixes the tiny set of winners on the outer side of the index lookup.
        sql = f"""WITH latest AS (
                SELECT event,source,kind,subject,max(revision) AS revision FROM facts f
                WHERE {where} GROUP BY event,source,kind,subject
            )
            SELECT body FROM latest CROSS JOIN facts USING(event,source,kind,subject,revision)
            WHERE scope=:scope ORDER BY event,source,kind,subject"""
        for (body,) in self.ledger._db.execute(sql, params):
            fact = Fact.from_dict(parse_json(body))
            if not fact.withdrawn:
                yield fact

    def at(self, cutoff: datetime, *, kind: str | None = None) -> Iterator[Fact]:
        """Current scope-wide state, streamed in deterministic key order."""
        return self._rows(cutoff, kind=kind)

    def snapshot(self, event_id: str, cutoff: datetime, *, inputs_only: bool = False) -> Snapshot:
        return Snapshot(
            self.scope,
            identifier(event_id),
            instant(cutoff),
            self.mode,
            self.watermark,
            tuple(self._rows(cutoff, event=event_id, inputs_only=inputs_only)),
        )

    def changes(
        self, until: datetime, *, kind: str | None = None, event_id: str | None = None
    ) -> Iterator[Fact]:
        """Accepted changes including withdrawals. One final update per key per instant.

        Name an event to read only its changes.
        """
        return self._rows(until, changes=True, kind=kind, event=event_id)
