"""W342. Score whole-game player counts on the same known first-half participants."""

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS, score
from research.combinations.source import write
from research.linked.data import interval, resample
from research.walkforward.clock import monday

from .archive import HERE, ROOT
from .model import MODELS, forecasts
from .plays import load

PAIRS = [("role", k) for k in ("half", "history", "bayes", "prior", "minutes")] + [
    ("minutes", "history"),
    ("delay", "half"),
]


def current():
    d = load()
    return {k: v[d["year"] == 2027] for k, v in d.items()}


def measure(d, reader=forecasts):
    result = {}
    for j, k in enumerate(STATS, 1):
        pred = reader(d, k)
        y = d["y"][:, j].astype(int)
        losses = {}
        for key, p in pred.items():
            losses[key] = score(p, y)
            losses[key]["mae"] = abs(p @ np.arange(p.shape[1]) - y)
        losses["double"] = dict(mae=abs(2 * d[k] - y))
        result[k] = losses
    return result


def split(t):
    w = monday(t)
    weeks = np.unique(w)
    require(len(weeks) == 8, "unexpected evaluation weeks")
    return w < weeks[4]


def compare(d, loss, metric, *, pairs=PAIRS, calendar=split):
    frame = dict(event=d["event"], cut=d["at"])
    for name in MODELS:
        for k in STATS:
            frame[name + k] = loss[k][name][metric]

    def metrics(part):
        yield np.ones(len(part["event"]))
        for name in MODELS:
            for k in STATS:
                yield part[name + k]

    def contrast(a, b):
        return (a / b - 1 if metric == "rps" else a - b).mean(-1)

    out = {}
    first = calendar(d["at"])
    for model, ref in pairs:
        a, b = [np.column_stack([frame[name + k] for k in STATS]) for name in (model, ref)]
        out[model + "_vs_" + ref] = dict(
            delta=float(contrast(a.mean(0), b.mean(0))),
            early=float(contrast(a[first].mean(0), b[first].mean(0))),
            late=float(contrast(a[~first].mean(0), b[~first].mean(0))),
            better=int((a.mean(0) < b.mean(0)).sum()),
        )
    for group, draws, n in resample(frame, metrics):
        estimates = (draws[:, 1:] / draws[:, :1]).reshape(len(draws), len(MODELS), len(STATS))
        for model, ref in pairs:
            changes = contrast(estimates[:, MODELS.index(model)], estimates[:, MODELS.index(ref)])
            out[model + "_vs_" + ref][group] = dict(n=n, interval=interval(changes, len(pairs)))
    return out


def run():
    d = current()
    loss = measure(d)
    checks = {metric: compare(d, loss, metric) for metric in ("rps", "exact")}
    passed = {
        k: all(
            r[k]["early"] < 0
            and r[k]["late"] < 0
            and r[k]["better"] >= 4
            and all(r[k][g]["interval"][1] < 0 for g in ("game", "week"))
            for r in checks.values()
        )
        for k in checks["rps"]
    }
    summaries = {}
    masks = dict(
        all=np.ones(len(d["event"]), bool),
        early=split(d["at"]),
        late=~split(d["at"]),
        clean=d["broken"] == 0,
        foul=d["foul"] >= 3,
        blowout=abs(d["lead"]) >= 15,
        small=d["minutes"] < 6,
    )
    for name, mask in masks.items():
        summaries[name] = dict(
            n=int(mask.sum()),
            games=len(set(d["event"][mask])),
            stats={
                k: {v: {m: a[mask].mean() for m, a in z.items()} for v, z in losses.items()}
                for k, losses in loss.items()
            },
        )
    for m, data in checks.items():
        print(m, data["role_vs_half"], flush=True)
    print(passed, flush=True)
    write(
        ROOT / "sports.json",
        dict(model=checksum(HERE / "model.json"), checks=checks, passed=passed, results=summaries),
    )


if __name__ == "__main__":
    run()
