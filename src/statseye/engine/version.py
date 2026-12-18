"""Which code is running: for a program that is left running, so its records say what made them.

    running()   # {"code": "…", "commit": "…", "changed": False}

``code`` names every Python file of the package by its bytes, so it
changes with any change to them, committed or not. ``commit`` and
``changed`` are what git says of the folder the package is in, where
there is one, and None where there is not.
"""

import hashlib
import subprocess
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
"""The package's own folder."""


@cache
def code() -> str:
    """A name for the package's own code: every source file of it, by its bytes."""
    hashed = hashlib.sha256()
    for path in sorted(ROOT.rglob("*.py")):
        hashed.update(str(path.relative_to(ROOT)).encode() + b"\0")
        hashed.update(hashlib.sha256(path.read_bytes()).digest())
    return hashed.hexdigest()


def _git(*asked: str) -> str | None:
    try:
        done = subprocess.run(  # noqa: S603 - a fixed command, run in the package's own folder
            ["git", "-C", str(ROOT), *asked],
            capture_output=True,
            text=True,
            timeout=10,  # noqa: S607
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def running() -> dict:
    """The code, and the commit it was made from with whether anything tracked has changed since."""
    commit = _git("rev-parse", "HEAD")
    changed = None
    if commit is not None:
        said = _git("status", "--porcelain", "--untracked-files=no", "--", ".")
        changed = None if said is None else bool(said)
    return {"code": code(), "commit": commit, "changed": changed}


__all__ = ["ROOT", "code", "running"]
