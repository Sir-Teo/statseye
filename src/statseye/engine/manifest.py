"""What an archive held when something was worked out from it, and whether it still does.

    made = Manifest.of("nba", ".data/nba", ["schedule-2026.parquet", ...], source="...", covers="...")
    made.verify(".data/nba")          # [] while every byte is as it was

A manifest names files and their digests. It holds none of the data. A
pattern such as ``games/*.json`` stands for many files at once and pins
their number, their names and their contents together, so one file more
is a difference too.

Files that still grow have no place in one. Pin them once they are done.
"""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from ..core import canonical, digest

FORMAT = 1


@dataclass(frozen=True, slots=True)
class Pin:
    """One file, or every file of one pattern."""

    path: str
    files: int
    size: int
    sha256: str


def _hash(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _pin(root: Path, path: str) -> Pin:
    if not any(c in path for c in "*?["):
        file = root / path
        if not file.is_file():
            raise FileNotFoundError(f"{root} holds no {path}")
        return Pin(path, 1, file.stat().st_size, _hash(file))
    found = sorted(p for p in root.glob(path) if p.is_file())
    if not found:
        raise FileNotFoundError(f"{root} holds nothing like {path}")
    names = [[p.relative_to(root).as_posix(), _hash(p)] for p in found]
    return Pin(path, len(found), sum(p.stat().st_size for p in found), digest(canonical(names)))


@dataclass(frozen=True)
class Manifest:
    """One archive: where it came from, what it covers and what its files were."""

    name: str
    source: str
    """Who made the data, and where it is from."""
    covers: str
    pins: tuple[Pin, ...]

    @classmethod
    def of(cls, name: str, root, paths: Iterable[str], *, source: str, covers: str) -> "Manifest":
        root = Path(root)
        return cls(name, source, covers, tuple(_pin(root, p) for p in sorted(set(paths))))

    @property
    def id(self) -> str:
        """Names the contents, wherever they are kept and whatever is said of them."""
        return digest(canonical([FORMAT, *([p.path, p.files, p.sha256] for p in self.pins)]))

    def verify(self, root) -> list[str]:
        """Every file that is missing or not what it was. Best empty."""
        wrong, root = [], Path(root)
        for pin in self.pins:
            try:
                now = _pin(root, pin.path)
            except FileNotFoundError as why:
                wrong.append(str(why))
                continue
            if now.files != pin.files:
                wrong.append(f"{pin.path} has {now.files} files, and had {pin.files}")
            elif now.sha256 != pin.sha256:
                wrong.append(f"{pin.path} has changed")
        return wrong

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "source": self.source,
            "covers": self.covers,
            "id": self.id,
            "pins": [asdict(p) for p in self.pins],
        }

    @classmethod
    def read(cls, body: dict) -> "Manifest":
        pins = tuple(Pin(**p) for p in body["pins"])
        made = cls(body["name"], body["source"], body["covers"], pins)
        if made.id != body["id"]:
            raise ValueError(f"the manifest of {made.name} was altered: its ID is not its own")
        return made


def save(manifests: Iterable[Manifest], path) -> None:
    body = {"format": FORMAT, "archives": [m.to_dict() for m in manifests]}
    Path(path).write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def load(path) -> dict[str, Manifest]:
    body = json.loads(Path(path).read_text(encoding="utf-8"))
    if body.get("format") != FORMAT:
        raise ValueError(f"{path} is not a manifest of format {FORMAT}")
    return {m["name"]: Manifest.read(m) for m in body["archives"]}


__all__ = ["Manifest", "Pin", "load", "save"]
