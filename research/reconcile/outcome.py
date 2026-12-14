"""W456–460. Test the incremental outcome and paper value of shot history."""

from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.linked.data import interval, resample
from research.reconcile.form import RelativeForm
from research.stages.paired import compare
from research.trust.margins import anchors
from statseye.residual import residual_replay

from .fixtures import load
from .source import HERE, ROOT
from .transfer import windows

MODELS = ("market", "goals", "shots", "both")
PAIRS = [(k, "market") for k in MODELS[1:]] + [("both", "goals")]


def valid(v):
    return np.isfinite(v).all(1) & (v > 1).all(1)


def history(d, base, lag):
    form = RelativeForm(3)
    cut = d["cut"]
    ready = d["ready"] + lag
    order = np.argsort(ready, kind="stable")
    order = order[d["valid"][order]]
    change = d["shots"][:, 0] - d["shots"][:, 1]
    scaled = np.column_stack((d["goal"], change)) / [2, 10, 4]
    surprise = scaled - (base[:, 2] - base[:, 0])[:, None]
    x = np.empty_like(surprise)

    def stamp(t):
        return datetime.fromtimestamp(int(t), UTC)

    cursor = 0
    for i in np.argsort(cut, kind="stable"):
        t = cut[i]
        while cursor < len(order) and ready[order[cursor]] <= t:
            j = order[cursor]
            form.observe(
                d["home"][j],
                d["away"][j],
                surprise[j],
                issued_at=stamp(cut[j]),
                available_at=stamp(ready[j]),
            )
            cursor += 1
        x[i] = form.difference(d["home"][i], d["away"][i], at=stamp(t))
    return x


def forecasts(d, base, lag):
    x = history(d, base, lag)
    pred = {"market": base}
    prior = (base[:, 2] - base[:, 0]) / 2
    target = (d["y"] - 1) / 2
    for k, design in (("goals", x[:, :1]), ("shots", x[:, 1:]), ("both", x)):
        move = np.zeros(len(prior))
        for batch in residual_replay(
            design, d["cut"], d["ready"] + lag, prior, target, penalty=100, max_change=0.03
        ):
            ix = batch.indices
            move[ix] = batch.forecast - prior[ix]
        move = np.clip(move, -base[:, 2] + 1e-12, base[:, 0] - 1e-12)
        p = base + move[:, None] * np.array([-1, 0, 1])
        require((p > 0).all(), "non-positive probabilities")
        np.testing.assert_allclose(p.sum(1), 1, rtol=0, atol=1e-12)
        pred[k] = p
    return pred, x


def losses(p, y):
    return {
        "brier": 0.5 * ((p - np.eye(3)[y]) ** 2).sum(1),
        "log": -np.log(p[np.arange(len(y)), y]),
    }


def execution(d, p):
    initial, closed = d["B365"], d["B365C"]
    ix = np.arange(len(p))
    ev = np.where(valid(initial)[:, None], p * initial, 0)
    side = ev.argmax(1)
    take = ev.max(1) > 1.03
    hit = side == d["y"]
    price = initial[ix, side]
    later = closed[ix, side]
    paired = take & np.isfinite(later) & (later > 1)

    def net(ok, odds):
        return np.where(ok, np.where(hit, 0.98 * (odds - 1), -1), 0.0)

    return dict(
        take=take,
        paired=paired,
        initial=net(take, price),
        worse=net(paired, np.minimum(price, later)),
    )


def paper(d, mask, pred):
    tab = {k: d[k][mask] for k in ("event", "cut")}
    report = {}
    for name, p in pred.items():
        r = execution(d, p)
        for key, count in (("initial", "take"), ("worse", "paired")):
            k = name + "_" + key
            pnl = tab[k] = r[key][mask]
            years = d["year"][mask]
            report[k] = dict(
                signals=int(r["take"][mask].sum()),
                matches=int(r[count][mask].sum()),
                net=pnl.sum(),
                without_best=pnl.sum() - pnl.max(),
                seasons={str(y): pnl[years == y].sum() for y in np.unique(years)},
            )
    for group, draws, n in resample(tab, lambda f: (f[k] for k in report)):
        for j, row in enumerate(report.values()):
            row[group] = dict(n=n, interval=interval(draws[:, j], len(report)))
    for row in report.values():
        row["passed"] = bool(
            min(row["seasons"].values()) > 0
            and min(row[k]["interval"][0] for k in ("game", "week")) > 0
        )
    return report


def run():
    raw, _ = load()
    d = {k: v[valid(raw["Avg"])] for k, v in raw.items()}
    base = anchors(d["Avg"])["average"]
    pred, x = forecasts(d, base, 0)
    delayed, _ = forecasts(d, base, 172800)
    pivot = int(np.median(d["cut"][d["year"] >= 2024]))
    pending = d["ready"] > pivot
    alt = dict(
        d,
        y=np.where(pending, (d["y"] + 1) % 3, d["y"]),
        goal=np.where(pending, 3, d["goal"]),
        shots=np.where(pending[:, None, None], np.array([[18, 10], [1, 0]]), d["shots"]),
    )
    altered, z = forecasts(alt, base, 0)
    early = d["cut"] <= pivot
    np.testing.assert_array_equal(x[early], z[early])
    for k in MODELS[1:]:
        np.testing.assert_array_equal(pred[k][early], altered[k][early])
        require((pred[k][~early] != altered[k][~early]).any(), "ineffective intervention")

    def grade(arm):
        return {k + "_" + m: v for k, p in arm.items() for m, v in losses(p, d["y"]).items()}

    values = dict(normal=grade(pred), delay=grade(delayed))
    pairs = [(k + "_" + m, b + "_" + m) for k, b in PAIRS for m in ("brier", "log")]
    report = {}
    for name, mask, frame in windows(d):
        seen = mask & valid(d["AvgC"])
        close = anchors(d["AvgC"][seen])["average"]
        close_grade = losses(close, d["y"][seen])
        scores = {k: v[mask].mean() for k, v in values["normal"].items()}
        tests = compare(frame, mask, values, pairs, 8)
        pnl = paper(d, mask, pred)
        report[name] = dict(
            n=int(mask.sum()),
            missing=int((mask & ~d["valid"]).sum()),
            scores=scores,
            tests=tests,
            closing=dict(
                n=int(seen.sum()),
                scores={k: v.mean() for k, v in close_grade.items()},
                matched={k: v[seen].mean() for k, v in values["normal"].items()},
            ),
            paper=pnl,
        )
        print(
            name,
            report[name]["n"],
            scores,
            [k for k, v in tests.items() if v["passed"]],
            flush=True,
        )
    write(
        ROOT / "outcome.json",
        dict(
            source=checksum(HERE / "fixtures.json"),
            early=int(early.sum()),
            pending=int((early & pending).sum()),
            results=report,
        ),
    )


if __name__ == "__main__":
    run()
