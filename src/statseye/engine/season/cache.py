"""Work kept on disk between runs, under the code and the files it was made from.

    kept = Kept(".cache/statseye")
    found, law = kept.get("law", asked)
    if not found:
        law = kept.put("law", asked, worked_out())

An entry is found only by everything it was made from: the kind of work,
what it was asked with, and the engine's own code. A change to any of
them misses rather than returns something made another way. Files are
named by their bytes, not by their names or times (``files``). Each entry
carries the SHA-256 of its bytes, and one that is not what it says is
removed and missed. One that cannot be written holds nothing up.

The entries in the folder, counted by the bytes they take in their
files, never come to more than ``most``: room is made before an entry is
written, those used longest ago going first, and an entry larger than
the whole folder is not kept. That holds for one program. Several
writing to one folder each keep to it as far as they have looked, and
between looks it may hold what the others wrote since.

What is kept is Python's own pickle. A folder of entries is code this
program will run, so keep it where only you can write.
"""

import contextlib
import hashlib
import io
import os
import pickle
import types
from collections.abc import Iterable
from pathlib import Path

from ...core import canonical, digest
from ..version import code

MOST = 512 * 2**20
"""The most bytes a cache folder keeps."""
_HEAD = 64
_SPARE = 16
"""A full folder is cleared until one part in so many is free. Looking over every entry of it takes
long, and each new one would need that if no more room were made than it takes."""


def _proxy(held: dict) -> types.MappingProxyType:
    return types.MappingProxyType(held)


class _Pickler(pickle.Pickler):
    """Pickle, with the read-only mappings the engine's records hold."""

    def reducer_override(self, value):
        if isinstance(value, types.MappingProxyType):
            return _proxy, (dict(value),)
        return NotImplemented


def files(paths: Iterable) -> list[list[str]]:
    """Each file, and each file in each folder, by its name there and the SHA-256 of its bytes."""
    found = []
    for given in paths:
        given = Path(given)
        inside = sorted(p for p in given.rglob("*") if p.is_file()) if given.is_dir() else [given]
        for path in inside:
            name = str(path.relative_to(given)) if given.is_dir() else path.name
            with path.open("rb") as file:
                found.append(
                    [str(given.name), name, hashlib.file_digest(file, "sha256").hexdigest()]
                )
    return found


class Kept:
    """A folder of work kept between runs."""

    def __init__(self, folder, *, most: int = MOST):
        if most < 1:
            raise ValueError("keep at least a byte")
        self.folder, self.most = Path(folder), most
        self.found = self.missed = 0
        self._sizes: dict[Path, int] | None = None
        """Each entry's bytes on disk, as last looked. None until something is kept."""

    def _path(self, kind: str, asked) -> Path:
        name = digest(canonical([kind, code(), asked]))
        return self.folder / kind / f"{name}.pickle"

    def get(self, kind: str, asked) -> tuple[bool, object]:
        """Whether this work was kept, and what it came to."""
        path = self._path(kind, asked)
        try:
            body = path.read_bytes()
        except OSError:
            self.missed += 1
            return False, None
        said, rest = body[:_HEAD].decode(errors="replace"), body[_HEAD:]
        try:
            if said != hashlib.sha256(rest).hexdigest():
                raise ValueError("it is not what it says")
            value = pickle.loads(rest)  # noqa: S301 - written by this program, see above
            os.utime(path)
        except Exception:  # noqa: BLE001 - whatever is wrong with it, it is made again
            path.unlink(missing_ok=True)
            if self._sizes is not None:
                self._sizes.pop(path, None)
            self.missed += 1
            return False, None
        self.found += 1
        return True, value

    def put(self, kind: str, asked, value):
        """Keep what some work came to, and give it back."""
        path = self._path(kind, asked)
        held = io.BytesIO()
        _Pickler(held, protocol=5).dump(value)
        body = hashlib.sha256(held.getvalue()).hexdigest().encode() + held.getvalue()
        if len(body) > self.most:
            return value
        part = path.with_name(f"{path.name}.{os.getpid()}.part")
        try:
            self._room(len(body), path)
            path.parent.mkdir(parents=True, exist_ok=True)
            part.write_bytes(body)
            part.replace(path)
            self._sizes[path] = len(body)
        except OSError:
            with contextlib.suppress(OSError):
                part.unlink(missing_ok=True)
        return value

    def _room(self, size: int, path: Path) -> None:
        """Make room for an entry of ``size`` bytes, taking out those used longest ago."""
        if self._sizes is not None:
            self._sizes.pop(path, None)
            if sum(self._sizes.values()) + size <= self.most:
                return
        # Looked at afresh, since another program may have kept or taken out entries.
        entries = []
        for found in self.folder.glob("*/*.pickle"):
            with contextlib.suppress(OSError):
                told = found.stat()
                entries.append((told.st_mtime_ns, str(found), told.st_size, found))
        self._sizes = {found: size for *_, size, found in entries if found != path}
        held = sum(self._sizes.values())
        if held + size <= self.most:
            return
        for *_, old, found in sorted(entries):
            if held + size <= self.most - self.most // _SPARE:
                break
            if found == path:
                continue
            found.unlink(missing_ok=True)
            self._sizes.pop(found, None)
            held -= old


__all__ = ["MOST", "Kept", "code", "files"]
