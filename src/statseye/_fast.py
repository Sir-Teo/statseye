"""The loop inside :func:`statseye.adapt.fit`, compiled. It saves time and changes no result.

    python -m statseye._fast

builds it once, with the C compiler of this computer, into the folder of this package. Nothing is
built unless asked for, and without it, or with ``STATSEYE_PLAIN=1``, the same is done with numpy.
A library is only read if it was built from the source as it is now.
"""

import ctypes
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = Path(__file__).with_name("_rerun.c")
FLAGS = ("-O3", "-std=c11", "-shared", "-fPIC", "-ffp-contract=off")


def place(folder: Path = SOURCE.parent) -> Path:
    """Where the library for this source and this computer belongs."""
    told = hashlib.sha256(SOURCE.read_bytes() + " ".join(FLAGS).encode()).hexdigest()[:12]
    return folder / (f"_rerun-{told}-{sys.platform}-{platform.machine()}.so")


def build(folder: Path = SOURCE.parent) -> Path:
    """Build it, whole or not at all, and take away what an older source left."""
    where = place(folder)
    with tempfile.TemporaryDirectory(dir=where.parent) as own:
        made = Path(own) / "made.so"
        subprocess.run([os.environ.get("CC", "cc"), *FLAGS, "-o", str(made), str(SOURCE), "-lm"], check=True)
        made.replace(where)
    for old in where.parent.glob("_rerun-*.so"):
        if old != where:
            old.unlink()
    return where


def load(folder: Path = SOURCE.parent, name: str = "statseye_loss"):
    """What was built, or None: the loop for sides alone, or ``statseye_parts`` for any parts."""
    if os.environ.get("STATSEYE_PLAIN") or not SOURCE.exists() or not (where := place(folder)).exists():
        return None
    try:
        call = getattr(ctypes.CDLL(str(where)), name)
    except (OSError, AttributeError):
        return None
    many, one = ctypes.c_void_p, ctypes.c_int
    if name == "statseye_parts":
        call.restype, call.argtypes = one, (one, *[many] * 11, one, one, *[many] * 5)
    else:
        call.restype, call.argtypes = ctypes.c_double, (one, many, many, many, many, many, one, many, one, many, many)
    return call


MANY = 1000
"""From so many games on it is worth a word that the loop is missing."""


def missing(games: int) -> str | None:
    """What to say to somebody who waited for this many games, and could wait less. None where nothing can be done."""
    folder = SOURCE.parent
    if kernel and parts or games < MANY or os.environ.get("STATSEYE_PLAIN") or not SOURCE.exists() \
            or not shutil.which(os.environ.get("CC", "cc")) or not os.access(folder, os.W_OK):
        return None
    return "This can be several times quicker on this computer, with the same numbers. Run once: python -m statseye._fast"


kernel, parts = load(), load(name="statseye_parts")

if __name__ == "__main__":
    print(build())
