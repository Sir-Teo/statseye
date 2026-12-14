"""W179. Paired evaluation while each target price is hidden."""

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import losses
from research.combinations.source import write
from research.lateprops.balance import weights
from research.lateprops.grade import influence, paired
from research.lateprops.quotes import LEADS, decision, inputs

from .forecast import HERE, KINDS, MODELS, ROOT, load


def evaluate(d, models, counts):
    q = d["midpoint"]
    y = d["actual"]
    valid = d["played"]
    pred = dict(midpoint=q, W24=d["W24"], **models)
    loss = {k: (x - y) ** 2 for k, x in pred.items()}
    pairs = [(k, b) for k in MODELS for b in ("midpoint", "W24")] + [
        (k + "_all", k + "_sibling") for k in KINDS
    ]
    require(np.array_equal(np.isfinite(y), valid), "grading mask")
    halves = np.median(np.unique(d["cut"]))
    groups = dict(
        primary=valid,
        first=valid & (d["cut"] <= halves),
        second=valid & (d["cut"] > halves),
        fresh=valid & (d["age"] == 0),
        carried=valid & (d["age"] > 0),
        no_siblings=valid & (counts["sibling"] == 0),
        siblings=valid & (counts["sibling"] > 0),
        mate=valid & d["mate"],
        own=valid & d["own"],
    )
    groups.update({k: valid & (d["stat"] == k) for k in np.unique(d["stat"])})
    summary = {}
    for k, use in groups.items():
        if not use.any():
            continue
        _, w, _ = weights({key: d[key][use] for key in ("cut", "event", "stat", "pid")})
        summary[k] = dict(
            n=int(use.sum()),
            games=len(set(d["event"][use])),
            brier={k: value[use].mean() for k, value in loss.items()},
            equal={k: np.average(value[use], weights=w) for k, value in loss.items()},
            log_loss={
                k: losses(np.clip(x[use], 0.001, 0.999), y[use]).mean() for k, x in pred.items()
            },
            midpoint_mae={k: abs(x[use] - q[use]).mean() for k, x in pred.items()},
        )
    return dict(
        summary=summary,
        tests=paired(d, loss, pairs),
        impact={k: influence(d, loss[k] - loss["W24"]) for k in models},
    )


def run():
    tab, a, bars = inputs()
    results = {}
    for h in LEADS:
        d, _ = decision(a, tab, bars, h)
        p, c = load(d, h)
        out = evaluate(d, p, c)
        results[str(h)] = out
        print(h, out["summary"]["primary"]["brier"])
    write(ROOT / "score.json", dict(forecast=checksum(HERE / "forecast.json"), results=results))


if __name__ == "__main__":
    run()
