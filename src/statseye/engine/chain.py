"""A log that is only added to, each line bound to the one before, so that a change to it shows.

It shows accidents and edits, not a forger: whoever can write the file
can write all of it again.
"""

import os
from collections.abc import Mapping
from pathlib import Path

from ..core import canonical, digest, parse_json


def read(path: str | Path) -> tuple[list[dict], int]:
    """The whole lines of a log, checked, and how many bytes they take. Nothing is changed."""
    path = Path(path)
    if not path.exists():
        return [], 0
    raw = path.read_bytes()
    raw = raw[: raw.rfind(b"\n") + 1]  # One cut short by a crash was never said.
    found, last = [], ""
    for n, text in enumerate(raw.decode().splitlines(), 1):
        line = parse_json(text)
        body = {k: v for k, v in line.items() if k != "sum"}
        if line.get("after") != last or line.get("sum") != digest(canonical(body)):
            raise ValueError(f"line {n} of {path} is not what was written")
        last = line["sum"]
        found.append(line)
    return found, len(raw)


class Chain:
    """A log opened to be added to, by one program at a time."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.lines, whole = read(self.path)
        if self.path.exists() and whole != self.path.stat().st_size:
            with self.path.open("r+b") as file:
                file.truncate(whole)
        self._size, self._torn = whole, False

    def add(self, entry: Mapping) -> dict:
        body = {**entry, "after": self.lines[-1]["sum"] if self.lines else ""}
        line = {**body, "sum": digest(canonical(body))}
        raw = (canonical(line) + "\n").encode()
        if self._torn:
            # What an earlier write left here before it failed was never said.
            os.truncate(self.path, self._size)
            self._torn = False
        with self.path.open("ab") as file:
            if file.tell() != self._size:
                raise RuntimeError(f"something else wrote to {self.path}. Open it again")
            self._torn = True
            file.write(raw)
            file.flush()
            os.fsync(file.fileno())
        self._torn = False
        self._size += len(raw)
        self.lines.append(line)
        return line


__all__ = ["Chain", "read"]
