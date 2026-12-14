"""W203. Keep conditional lines and realized settlement comparisons separate."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.conditional.adaptive import adaptive
from research.lateprops.execution import simulate
from research.lateprops.grade import paired
from research.lateprops.quotes import LEADS, decision, execution_data, inputs
from research.possessions.market import tail

from .data import HERE, ROOT, load


def evaluate(d, p, bars, h):
    q = d["midpoint"]
    y = d["paid"]
    driver = dict(normal_all=p["late"])
    p["learned"], w = adaptive(d, driver)
    delayed, _ = adaptive(d, driver, lag=48 * 3600)
    pivot = np.median(np.unique(d["cut"]))
    early = d["cut"] <= pivot
    altered = dict(d, paid=np.where(d["ready"] > pivot, 1 - y, y))
    other, _ = adaptive(altered, driver)
    np.testing.assert_array_equal(p["learned"][early], other[early])
    changed = int((p["learned"] != other).sum())
    require(changed > 0, "inactive perturbation")
    pairs = [(k, "midpoint") for k in p] + [("late", k) for k in ("raw", "team", "minutes")]
    models = dict(midpoint=q, **p)
    loss = {k: (v - y) ** 2 for k, v in models.items()}
    conditional = {k: (v - d["actual"]) ** 2 for k, v in models.items()}
    tests = paired(d, loss, pairs)
    return dict(
        n=len(y),
        played=int(d["played"].sum()),
        payout=tests,
        conditional=paired(d, conditional, pairs),
        weight=w.mean(),
        changed=changed,
        unchanged=int(early.sum()),
        delayed=((delayed - y) ** 2).mean(),
        execution=simulate(d, execution_data(d, bars, h), p, tests, audit=True),
    )


def run():
    tab, a, bars = inputs()
    _, d, _ = load()
    pin = json.loads((HERE / "players.json").read_text())
    path = ROOT / "recent.npz"
    require(
        checksum(path) == pin["file"] and checksum(HERE / "games.json") == pin["games"],
        "input drift",
    )
    with np.load(path) as f:
        masses = dict(f)
    recent = d["year"] == 2027
    for k in ("event", "pid"):
        np.testing.assert_array_equal(masses.pop(k), d[k][recent])
    np.testing.assert_array_equal(masses.pop("availability"), masses["raw"])
    lookup = {v: i for i, v in enumerate(zip(d["event"][recent], d["pid"][recent], strict=True))}
    results = {}
    for h in LEADS:
        frame, _ = decision(a, tab, bars, h)
        pos = np.array(
            [lookup.get(key, -1) for key in zip(frame["event"], frame["pid"], strict=True)]
        )
        use = (pos >= 0) & (frame["stat"] == "pts")
        a1 = {k: v[use] for k, v in frame.items()}
        ids = pos[use]
        np.testing.assert_array_equal(d["cut"][recent][ids] + (30 - h) * 60, a1["cut"])
        require((a1["cut"] >= d["cut"][recent][ids] + 900).all(), "forecast unavailable")
        p = {k: tail(v[ids], a1["strike"]) for k, v in masses.items()}
        np.testing.assert_array_equal(p["raw"], a1["W24"])
        r = results[str(h)] = evaluate(a1, p, bars, h)
        print(
            h,
            r["n"],
            r["payout"]["late_vs_midpoint"]["delta"],
            r["execution"]["passed"],
            flush=True,
        )
    write(ROOT / "market.json", dict(players=checksum(HERE / "players.json"), results=results))


if __name__ == "__main__":
    run()
