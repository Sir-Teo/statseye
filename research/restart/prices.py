"""W574–578. Paired revision and delayed execution tests at fixed issue times."""

import json
import sys

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS
from research.combinations.source import write
from research.edge.execution import intents
from research.intermission import execution, market
from research.linked.data import interval, resample
from research.realtime.grade import revise
from research.stages.paired import compare
from research.walkforward.clock import monday
from research.workload.calendar import sample

from .archive import HERE, HORIZONS, PLAN, ROOT, universe
from .fit import ARMS, RUNS, check, load


def collect(group, d, at, primary):
    require(group in ("primary", "rest", "combined"), "unknown group")
    select = (at > 0) & ({"primary": primary, "rest": ~primary, "combined": True}[group])
    full = np.full((len(at), 15, 5), np.nan)
    filled = np.zeros(len(at), bool)
    sources = {}
    for name in ("primary", "rest") if group == "combined" else (group,):
        path = ROOT / (name + ".npz")
        ref = json.loads((HERE / (name + ".json")).read_text())
        require(
            ref["plan"] == PLAN
            and ref["clocks"] == checksum(ROOT / "clocks.json")
            and ref["inputs"] == checksum(market.HERE / "archive.json")
            and ref["file"] == checksum(path)
            and ref["sources"] == checksum(ROOT / (name + "-sources.json")),
            "book drift",
        )
        sources[name] = checksum(HERE / (name + ".json"))
        with np.load(path) as f:
            loc = f["loc"]
            np.testing.assert_array_equal(
                loc, np.flatnonzero((at > 0) & (primary if name == "primary" else ~primary))
            )
            np.testing.assert_array_equal(f["cuts"], at[loc])
            np.testing.assert_array_equal(f["tickers"], d["ticker"][loc])
            filled[loc] = True
            full[loc] = f["table"]
    np.testing.assert_array_equal(filled, select)
    return {k: v[select] for k, v in d.items()}, at[select], full[select], sources


def predictions(d, q, h):
    pos = d["participant"]
    np.testing.assert_array_equal(d["event"], q["event"][pos])
    np.testing.assert_array_equal(d["pid"], q["pid"][pos])
    out = {mode: {"market": d["market"]} for mode in RUNS}
    for k in STATS:
        f = load("recent", h, k, q)
        np.testing.assert_array_equal(f["participant"], np.arange(len(q["event"])))
        np.testing.assert_array_equal(f["cut"][pos], d["cut"])
        ix = np.flatnonzero(d["stat"] == k)
        for mode in RUNS:
            for arm in ARMS:
                tail = f[mode + "_" + arm][:, ::-1].cumsum(1)[:, ::-1]
                p = tail[pos[ix], d["strike"][ix]]
                if arm == "frozen":
                    np.testing.assert_allclose(
                        p, d["role" if mode == "normal" else "delay"][ix], atol=1e-12, rtol=0
                    )
                out[mode].setdefault(arm, np.full(len(pos), np.nan))[ix] = revise(
                    p, d["market"][ix], 0.25
                )
    return out


def paper(d, bars, mask, p):
    frame = {k: d[k][mask] for k in ("event", "cut")}
    take, side, edge = intents(p, bars[:, 3, :2], mask)
    use = market.choose(d, take, -edge, player=True)
    require(len(set(d["participant"][use])) == use.sum(), "duplicate position")
    out = {}
    for h in execution.DELAYS:
        r, net = execution.outcomes(d, bars, use, side, h)
        out[str(h)] = r
        frame[str(h)] = net[mask]
    for group, draws, n in resample(frame, lambda tab: (tab[k] for k in out)):
        for j, r in enumerate(out.values()):
            r[group] = dict(n=n, interval=interval(draws[:, j], 18))
    for r in out.values():
        r["passed"] = bool(
            r["close"]["games"] >= 20
            and r["week"]["n"] >= 4
            and min(r[k]["interval"][0] for k in ("game", "week")) > 0
            and min(r["close"][k] for k in ("first", "last", "without_best")) > 0
            and min(r[k]["net"] for k in ("worst", "limit")) > 0
        )
    return out


def grade(d, bars, mask, pred, *, policy="team", contrasts=None, family=36):
    report = accuracy(d, mask, pred, contrasts, family)
    report["paper"] = paper(d, bars, mask, pred["normal"][policy])
    return report


def accuracy(d, mask, pred, contrasts, family):
    frame = {k: d[k][mask] for k in ("event", "cut", "first")}
    n = int(mask.sum())
    games = len(set(frame["event"]))
    weeks = len(set(monday(frame["cut"])))
    require(
        games >= 20 and weeks >= 4 and frame["first"].any() and not frame["first"].all(),
        "sparse cohort",
    )
    scores = {
        mode: {
            k + "_" + m: v
            for k, p in arms.items()
            for m, v in market.losses(d["paid"][mask], p[mask]).items()
        }
        for mode, arms in pred.items()
    }
    if contrasts is None:
        contrasts = [("team", k) for k in ("market", "frozen", "counts")]
    pairs = [(a + "_" + m, b + "_" + m) for a, b in contrasts for m in ("brier", "log")]
    tests = compare(frame, np.ones(n, bool), scores, pairs, family)
    means = {mode: {k: float(v.mean()) for k, v in row.items()} for mode, row in scores.items()}
    return dict(
        n=n,
        games=games,
        weeks=weeks,
        conflicts=int((d["paid"][mask] != d["actual"][mask]).sum()),
        means=means,
        tests=tests,
    )


def prepare(d, q):
    clocks = json.loads((ROOT / "clocks.json").read_text())
    d["after"] = np.array([clocks[e]["after"] for e in d["event"]])
    d["first"] = q["early"][d["participant"]]


def issue(d, at, table, h):
    require(h in HORIZONS, "unknown issue")
    bars = np.full((len(at), 9, 5), np.nan)
    bars[:, 3:] = table[:, h : h + 6]
    ask = bars[:, 3, :2]
    d["cut"] = at + 60 * h
    d["market"] = (1 + ask[:, 0] - ask[:, 1]) / 2
    d["width"] = ask.sum(1) - 1
    return bars


def run(group, q, source):
    d, at, table, sources = collect(group, *source)
    prepare(d, q)
    report = dict(fit=checksum(HERE / "fit.json"), sources=sources, n=len(at))
    for h in HORIZONS:
        bars = issue(d, at, table, h)
        pred = predictions(d, q, h)
        masks = market.pools(d)
        report[str(h)] = {}
        for cohort in ("book", "tight"):
            r = grade(d, bars, masks[cohort], pred)
            report[str(h)][cohort] = r
            print(
                group,
                h,
                cohort,
                r["n"],
                [k for k, v in r["tests"].items() if v["passed"]],
                [round(v["close"]["net"], 2) for v in r["paper"].values()],
                flush=True,
            )
    write(ROOT / ("prices-" + group + ".json"), report)


if __name__ == "__main__":
    check()
    source = universe()
    q, _ = sample("recent")
    for group in sys.argv[1:] or ("primary", "rest", "combined"):
        run(group, q, source)
