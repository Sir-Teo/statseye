"""Snapshot local observations and pilot stores. Never copy a live SQLite file directly."""

import argparse
import hashlib
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from statseye.ledger import Ledger


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def selected(rel):
    if rel.parts[0] in {"arena-env", "pythons"} or rel.name.endswith(
        ("-wal", "-shm", "-journal", ".lock", ".tmp")
    ):
        return False
    return (
        rel.parts[0]
        in {
            "live",
            "nba",
            "arena",
            "models",
            "race",
            "next",
            "edge",
            "retention",
            "flow",
            "lineups",
            "starters",
            "fixtures",
            "signals",
        }
        or rel.suffix in {".sqlite", ".db", ".jsonl", ".ndjson", ".plist"}
        or rel.name in {"status.json", "current.json"}
        or any(part.startswith(("dec1", "202612")) for part in rel.parts[:-1])
    )


def verify(root):
    manifest = json.loads((root / "manifest.json").read_text())
    for rel, h in manifest["sha256"].items():
        path = root / rel
        if not path.resolve().is_relative_to(root.resolve()) or digest(path) != h:
            raise ValueError(f"backup mismatch: {rel}")
    return manifest


def copy_stream(src, dst):
    # Cut an append-only stream at its initial size, dropping an unfinished record.
    with src.open("rb") as f, dst.open("xb") as out:
        remaining = os.fstat(f.fileno()).st_size
        while remaining:
            chunk = f.read(min(1 << 20, remaining))
            if not chunk:
                raise ValueError(f"file shrank: {src}")
            out.write(chunk)
            remaining -= len(chunk)
    if src.suffix in {".jsonl", ".ndjson"} and dst.stat().st_size:
        with dst.open("rb+") as f:
            size = f.seek(0, 2)
            while size:
                start = max(0, size - 65536)
                f.seek(start)
                offset = f.read(size - start).rfind(b"\n")
                if offset >= 0:
                    f.truncate(start + offset + 1)
                    break
                size = start
            else:
                f.truncate(0)


def snapshot(source, parent):
    source, parent = source.resolve(), parent.resolve()
    if parent.is_relative_to(source):
        raise ValueError("destination must be outside the source")
    live = source / "live/observations.sqlite"
    if not live.is_file() or live.is_symlink() or not live.stat().st_size:
        raise ValueError("missing live ledger")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    started = datetime.now(UTC)
    target = parent / started.strftime("%Y%m%dT%H%M%S.%fZ")
    with tempfile.TemporaryDirectory(dir=parent, prefix=".pending-") as folder:
        root = Path(folder)
        dest = root / live.relative_to(source)
        dest.parent.mkdir()
        with Ledger(live) as ledger:
            watermark = ledger.backup(dest)
        print("verified ledger watermark", watermark, flush=True)
        files = [
            p
            for p in source.rglob("*")
            if not p.is_symlink() and selected(p.relative_to(source)) and p.is_file() and p != live
        ]
        dbs = 1
        for src in sorted(files, key=lambda p: p.suffix not in {".sqlite", ".db"}):
            dst = root / src.relative_to(source)
            dst.parent.mkdir(exist_ok=True, parents=True)
            if src.suffix in {".sqlite", ".db"}:
                with (
                    closing(sqlite3.connect(src.as_uri() + "?mode=ro", uri=True)) as db,
                    closing(sqlite3.connect(dst)) as copy,
                ):
                    db.backup(copy, pages=256)
                    if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                        raise ValueError(f"bad snapshot: {src}")
                dbs += 1
            else:
                copy_stream(src, dst)
        hashes = {
            str(p.relative_to(root)): digest(p) for p in sorted(root.rglob("*")) if p.is_file()
        }
        manifest = dict(
            started=started.isoformat(),
            finished=datetime.now(UTC).isoformat(),
            watermark=watermark,
            databases=dbs,
            sha256=hashes,
        )
        (root / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
        verify(root)
        root.rename(target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(".data"))
    parser.add_argument("--destination", type=Path, default=Path.home() / "StatsEye-backups")
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    target = args.verify or snapshot(args.source, args.destination)
    report = verify(target)
    print(target, len(report["sha256"]), "files", report["databases"], "databases")
