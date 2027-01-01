"""W122–123. Respect simultaneous predictions and close one block before the next."""

from dataclasses import asdict
from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import mid
from statseye_lab.sequence import ScoreSequence

from .hurdle import forecasts
from .source import HERE, ROOT, panel


def clock(t):
    return datetime.fromtimestamp(float(t), UTC)


def compare(d, use, ref, p, payout):
    seq = ScoreSequence(rho=1e-5, alpha=0.05 / 4)
    target = d["paid"] if payout else mid(d["future"][:, 4])
    released = 0
    dates = set()
    trace = []
    for t in np.unique(d["cut"][use]):
        i = np.flatnonzero(use & (d["cut"] == t))
        day = d["date"][i[0]]
        if t < released or (payout and day in dates):
            continue
        dates.add(day)
        ids = d["ticker"][i].tolist()
        require(len(set(ids)) == len(i), "duplicate ticker")
        seq.issue(clock(t), dict(zip(ids, ref[i], strict=True)), dict(zip(ids, p[i], strict=True)))
        released = d["ready"][i].max() if payout else t + 360
        values = {
            k: float(x) if np.isfinite(x) else None for k, x in zip(ids, target[i], strict=True)
        }
        e = seq.resolve(clock(released), values)
        trace.append(dict(cut=int(t), release=float(released), **asdict(e)))
    return dict(
        final=trace[-1],
        dates=len(dates),
        max_lower=max(r["lower"] for r in trace),
        min_upper=min(r["upper"] for r in trace),
    ), trace


def run():
    d = panel()
    p = forecasts(d)
    results = {}
    timeline = {}
    for task in ("payout", "movement"):
        for name, m in (("all", np.ones(len(d["cut"]), bool)), ("outside", d["outside"])):
            for ref, q in (("carry", d["midpoint"]), ("price", p["price"])):
                k = "/".join((task, name, ref))
                results[k], timeline[k] = compare(d, m, q, p["sports"], task == "payout")
                print(k, results[k]["final"])
    path = ROOT / "timeline.json"
    write(path, timeline)
    write(
        ROOT / "sequence.json",
        dict(
            results=results,
            source=checksum(HERE / "hurdle.json"),
            plan=checksum(HERE / "sequence.md"),
            timeline=checksum(path),
        ),
    )


if __name__ == "__main__":
    run()
