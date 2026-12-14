"""W302. Reconstruct changes at three clocks and learn on prior releases."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.walkforward.clock import blocks, monday
from statseye.finish import Finish

from .data import CLOCKS, HERE, PLAN, ROOT, load

LIMIT = 48
CAP = 12
SHIFT = np.arange(-LIMIT, LIMIT + 1)


def forecasts(d, j, lag, swap=None):
    model = Finish(LIMIT, CAP)
    n = len(d["cut"])
    out = {k: np.zeros((n, 2 * LIMIT + 1)) for k in ("base", "lead", "base_total", "lead_total")}
    out["direct"] = np.zeros(n)
    ready = d["ready"] + lag * 3600
    lead = d["lead"][:, j]
    add = d["last"][:, j].copy()
    if swap is not None:
        add[ready > swap] = [11, 2]
    for t, rows, past in blocks(monday(d["cut"]), ready):
        past = past[d["valid"][past]]
        if len(past):
            require(ready[past].max() <= t, "late scores")
            model.update(lead[past], *add[past].T)
        rows = rows[(d["year"][rows] >= 2025) & d["valid"][rows]]
        if not len(rows):
            continue
        for key in ("base", "lead"):
            margin, total, direct = model.distributions(lead[rows], conditional=key == "lead")
            out[key][rows] = margin
            out[key + "_total"][rows] = total
            out["direct"][rows] = direct
    return out


def grade(d, j, v, mask):
    m = d["lead"][mask, j]
    a, b = d["last"][mask, j].T
    actual = np.sign(m + a - b)
    tied = actual == 0
    np.testing.assert_array_equal(tied, d["ot"][mask] > 0)
    final = m[:, None] + SHIFT
    f = {k: d[k][mask] for k in ("event", "cut")}
    losses = {}
    tests = []
    rate = dict(observed=tied.mean())
    for k in ("base", "lead"):
        p = v[k][mask]
        total = v[k + "_total"][mask]
        assigned = (p * (np.sign(final) == actual[:, None])).sum(1)
        ot = (p * (final == 0)).sum(1)
        rate[k] = ot.mean()
        losses[k + "_state"] = -np.log(assigned)
        losses[k + "_ot"] = (ot - tied) ** 2
        losses[k + "_margin"] = ((p.cumsum(1) - (SHIFT >= (a - b)[:, None])) ** 2).sum(1)
        losses[k + "_total"] = (
            (total.cumsum(1) - (np.arange(total.shape[1]) >= (a + b)[:, None])) ** 2
        ).sum(1)
    rate["direct"] = v["direct"][mask].mean()
    losses["direct_ot"] = (v["direct"][mask] - tied) ** 2
    tests = [("lead_" + k, "base_" + k) for k in ("state", "ot", "margin", "total")] + [
        ("lead_ot", "direct_ot")
    ]
    return dict(
        n=len(m),
        means={k: x.mean() for k, x in losses.items()},
        rate=rate,
        tests=paired(f, losses, tests),
    )


def run():
    d = load()
    results = {}
    pivot = np.median(d["cut"][d["year"] == 2026])
    for j, clock in enumerate(CLOCKS):
        for delay in (0, 48):
            v = forecasts(d, j, delay)
            fake = forecasts(d, j, delay, pivot)
            early = d["cut"] <= pivot
            for k in v:
                np.testing.assert_array_equal(v[k][early], fake[k][early])
            require((v["lead"] != fake["lead"]).any(), "ineffective mutation")
            for year in (2025, 2026, 2027):
                r = grade(d, j, v, (d["year"] == year) & d["valid"])
                results[f"{clock}_{delay}_{year}"] = r
                if not delay:
                    print(clock, year, r["means"], flush=True)
    write(ROOT / "clock.json", dict(data=checksum(HERE / "data.json"), plan=PLAN, results=results))


if __name__ == "__main__":
    run()
