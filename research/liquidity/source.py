"""W117. Read-only public transactions for W102. Preserve inactive questions."""

import hashlib
import os
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.passive.archive import Cache, trades
from research.passive.evaluate import offers
from research.signals.transfer import load as panel

ROOT = Path(".data/liquidity")
HERE = Path(__file__).parent
SIGNALS = HERE.parent / "signals"


def selection(d):
    valid = offers(d["future"][:, 0])[0] | offers(d["future"][:, 2])[0]
    volume = d["volume"][:, 1:]
    require((volume[np.isfinite(volume)] >= 0).all(), "negative volume")
    active = (volume > 0).any(1)
    inactive = np.flatnonzero(valid & ~active)
    controls = sorted(inactive, key=lambda i: hashlib.sha256(d["ticker"][i].encode()).digest())[
        :128
    ]
    return valid, active, np.array(controls, dtype=int)


def cache():
    c = Cache(os.getenv("STATSEYE_OFFLINE") == "0")
    c.folder = ROOT / "raw"
    c.folder.mkdir(parents=True, exist_ok=True)
    return c


def boundary(c):
    return datetime.fromisoformat(c.get("historical/cutoff")["trades_created_ts"]).timestamp()


def run():
    d = panel()
    valid, active, controls = selection(d)
    c = cache()
    limit = boundary(c)
    indices = np.r_[controls, np.flatnonzero(valid & active)]
    total = 0
    for j, i in enumerate(indices, 1):
        total += sum(1 for _ in trades(c, str(d["ticker"][i]), int(d["cut"][i]), limit))
        if j % 100 == 0 or j == len(indices):
            print(j, len(indices), len(c.hashes), total, flush=True)
    pin = dict(
        plan=checksum(HERE / "plan.md"),
        source=checksum(SIGNALS / "expanded.json"),
        valid=int(valid.sum()),
        selected=len(indices),
        controls=len(controls),
        boundary=limit,
        records=total,
        pages=len(c.hashes) - 1,
    )
    write(ROOT / "source.json", dict(pin, raw=c.hashes))
    print(pin)


if __name__ == "__main__":
    run()
