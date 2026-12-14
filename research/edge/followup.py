"""Fixed blend validation, with matched-intent fee and selection decomposition."""

import json
import os
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.tight.fetch import previous

from .capture import ROOT, epoch
from .execution import intents, report
from .live import payouts
from .selection import build, extra
from .validate import extra_rows

SPEC = Path(__file__).with_name("frozen.json")


def weight():
    spec = json.loads(SPEC.read_text())
    return spec["independent_weight"]


def test_day():
    offline = os.getenv("STATSEYE_OFFLINE", "0")
    quotes, idx, models = extra_rows()
    os.environ["STATSEYE_OFFLINE"] = offline
    eligible = [r for r in quotes if (r[0], r[1]) in idx and r[7] <= 0.01 + 1e-10 and r[8] <= 120]
    p = np.array(
        [
            mid + weight() * (models[s][idx[e, p], k:].sum() - mid)
            for e, p, s, k, key, t, q, w, age, mid in eligible
        ]
    )
    offers, hashes = extra(eligible)
    values = payouts([dict(key=r[4]) for r in eligible])
    return dict(
        hashes=hashes,
        **measure(
            eligible,
            p,
            np.array([offers.get(r[4], np.full((5, 2), np.nan)) for r in eligible]),
            np.array([values[r[4]] for r in eligible]),
        ),
    )


def measure(rows, p, future, actual):
    a = np.array([[r[9] + r[7] / 2, 1 - r[9] + r[7] / 2] for r in rows])
    e = np.array([r[0] for r in rows])
    t = np.array([r[5] for r in rows])
    valid = np.ones(len(rows), bool)
    cent, s, _ = intents(p, a, valid)
    fine, v, _ = intents(p, a, valid, unit=10000)
    require(np.all(~cent | fine) and np.array_equal(v[cent], s[cent]), "non-nested fees")

    def score(use, unit, delay=0):
        return report(
            use,
            v,
            e,
            t,
            a,
            future[:, delay],
            actual,
            np.full(len(e), np.nan),
            unit=unit,
            detail=True,
        )

    return dict(
        n=len(rows),
        games=len(set(e)),
        cent=score(cent, 100),
        fine=score(fine, 10000),
        fine_at_cent=score(fine, 100),
        extra=score(fine & ~cent, 10000),
        same=score(cent, 10000),
        three=score(fine, 10000, 1),
        five=score(fine, 10000, 2),
    )


def run():
    d = previous()
    spec = json.loads(SPEC.read_text())
    mask = d["cut"] + 45000 <= epoch(spec["train_before"])
    z = (d["opportunity"] - d["midpoint"])[mask]
    require(
        mask.sum() == spec["training_rows"]
        and abs(z @ (d["y"] - d["midpoint"])[mask] / (z @ z + 1) - weight()) < 1e-10,
        "freeze changed",
    )
    rows, future, p, actual, _ = build()
    return dict(
        frozen=checksum(SPEC), development=measure(rows, p[:, 1], future, actual), dec12=test_day()
    )


if __name__ == "__main__":
    result = run()
    (ROOT / "followup.json").write_text(
        json.dumps(result, allow_nan=False, sort_keys=True, indent=2) + "\n"
    )
    print(result["dec12"]["fine"])
