"""Recalibrate from as-of feedback in blocks of simultaneous decisions."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.walkforward.clock import blocks
from statseye.calibration import RankCalibration

HERE = Path(__file__).parent
ROOT = Path(".data/calibration")


def save(key, **report):
    ROOT.mkdir(parents=True, exist_ok=True)
    report.update(plan=checksum(HERE / "plan.md"))
    (ROOT / f"{key}.json").write_text(
        json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


def replay(p, y, cut, ready):
    model = RankCalibration()
    out = np.empty_like(p, dtype=float)
    for _, current, past in blocks(cut, ready):
        if len(past):
            model.learn(p[past], y[past])
        out[current] = model.apply(p[current])
    require(np.isfinite(out).all() and np.array_equal(out == 0, p == 0), "invalid mass")
    return out, model.weights.tolist()


def audit(p, y, cut, ready, q):
    pivot = np.sort(cut)[len(p) // 2]
    replacement = p.argmax(1)
    alt, _ = replay(p, np.where(ready > pivot, replacement, y), cut, ready)
    early = cut <= pivot
    changed = (alt != q).any(1)
    require(
        not changed[early].any() and changed.any(), "future outcome leak or ineffective mutation"
    )
    return dict(
        unchanged=int(early.sum()),
        pending=int((early & (ready > pivot)).sum()),
        changed=int(changed.sum()),
    )
