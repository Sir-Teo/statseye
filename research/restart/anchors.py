"""W579–586. Hold out the primary strike and recover unquoted probabilities."""

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS, score
from research.combinations.source import write
from research.intermission import market
from research.realtime.grade import revise
from research.restart.tails import anchor_counts
from research.stages.paired import compare
from research.workload.calendar import sample

from .archive import HERE, HORIZONS, ROOT, universe
from .fit import RUNS, check, load
from .prices import collect, grade, issue, prepare

PLAN = "adc0021f462a7b783fd9a00b1131881a9a67581d39e93dc8e208a16e53cd66a6"
MODELS = ("sports", "mid", "fixed", "precision")
PAIRS = [(a, "sports") for a in MODELS[1:]] + [("precision", "mid"), ("precision", "fixed")]


def adjust(p, r, k, ask):
    mid = (1 + ask[:, 0] - ask[:, 1]) / 2
    width = ask.sum(1) - 1
    require((width >= -1e-9).all(), "crossed quote")
    base = p[:, ::-1].cumsum(1)[:, ::-1][r, k]
    fixed = revise(base, mid, 0.25)
    precision = base + 0.75 * (mid - base) / (1 + (width / 0.08) ** 2)
    return {
        "sports": p,
        **{
            key: anchor_counts(p, r, k, v, reserve=0.01)
            for key, v in (("mid", mid), ("fixed", fixed), ("precision", precision))
        },
    }


def evaluate(q, d, h, aux, other, at):
    n = len(q["event"])
    losses = {mode: {a: 0 for a in MODELS} for mode in RUNS}
    pred = {
        mode: {a: np.full(len(d["event"]), np.nan) for a in ("sports", "hidden")} for mode in RUNS
    }
    means = {}
    used = np.zeros(len(d["event"]), bool)
    available = np.isfinite(other).all(1)
    for j, stat in enumerate(STATS, 1):
        f = load("recent", h, stat, q)
        np.testing.assert_array_equal(f["participant"], np.arange(n))
        np.testing.assert_array_equal(f["cut"][aux["participant"]], at + 60 * h)
        np.testing.assert_array_equal(f["cut"][d["participant"]], d["cut"])
        use = available & (aux["stat"] == stat)
        r, k = aux["participant"][use], aux["strike"][use]
        ix = np.flatnonzero(d["stat"] == stat)
        pos, level = d["participant"][ix], d["strike"][ix]
        require(
            not set(zip(pos, level, strict=True)).intersection(zip(r, k, strict=True)),
            "target exposed",
        )
        used[ix] = np.isin(pos, r)
        y = q["y"][:, j].astype(int)
        means[stat] = dict(anchors=int(use.sum()), players=len(set(r)))
        for mode in RUNS:
            p = adjust(f[mode + "_team"], r, k, other[use])
            v = {a: score(z, y) for a, z in p.items()}
            means[stat][mode] = {
                a: {m: float(z.mean()) for m, z in pair.items()} for a, pair in v.items()
            }
            base = v["sports"]["rps"].mean()
            for a in MODELS:
                losses[mode][a] += v[a]["rps"] / base / len(STATS)
            for a, b in (("sports", "sports"), ("hidden", "precision")):
                pred[mode][a][ix] = p[b][:, ::-1].cumsum(1)[:, ::-1][pos, level]
    frame = dict(event=q["event"], cut=f["cut"], first=q["early"])
    tests = compare(frame, np.ones(n, bool), losses, PAIRS, 15)
    average = {mode: {k: float(x.mean()) for k, x in row.items()} for mode, row in losses.items()}
    for arms in pred.values():
        arms.update(
            market=d["market"],
            original=revise(arms["sports"], d["market"], 0.25),
            revised=revise(arms["hidden"], d["market"], 0.25),
        )
        np.testing.assert_array_equal(arms["sports"][~used], arms["hidden"][~used])
    return dict(tests=tests, average=average, means=means), pred, used


def run():
    check()
    require(checksum(HERE / "anchors.md") == PLAN, "anchor protocol drift")
    q, _ = sample("recent")
    source = universe()
    d, start, table, main = collect("primary", *source)
    aux, at, others, rest = collect("rest", *source)
    prepare(d, q)
    report = dict(fit=checksum(HERE / "fit.json"), sources={**main, **rest}, plan=PLAN)
    for h in HORIZONS:
        bars = issue(d, start, table, h)
        sports, pred, used = evaluate(q, d, h, aux, others[:, h, :2], at)
        print(
            h,
            sports["average"]["normal"],
            [k for k, v in sports["tests"].items() if v["passed"]],
            flush=True,
        )
        masks = market.pools(d)
        report[str(h)] = dict(sports=sports)
        for cohort in ("book", "tight"):
            mask = masks[cohort]
            r = grade(
                d,
                bars,
                mask,
                pred,
                policy="revised",
                family=48,
                contrasts=[
                    ("hidden", "sports"),
                    ("hidden", "market"),
                    ("revised", "market"),
                    ("revised", "original"),
                ],
            )
            r["used"] = int(used[mask].sum())
            print(
                h,
                cohort,
                [k for k, v in r["tests"].items() if v["passed"]],
                [round(v["close"]["net"], 2) for v in r["paper"].values()],
                flush=True,
            )
            report[str(h)][cohort] = r
    write(ROOT / "anchors.json", report)


if __name__ == "__main__":
    run()
