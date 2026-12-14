"""W168–169. Same-clock forecasts and release-gated payout regressions."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.linked.corrections import adjust
from research.linked.movement import interact

from .archive import HERE, ROOT
from .grade import influence, paired, summarize
from .pricing import MODELS
from .quotes import LEADS, decision, inputs

LEARNED = ("W24", "W12", "early", "late", "extended", "combined")
ARMS = (*LEARNED, "revision", "teammate")
PAIRS = (
    [(k, "midpoint") for k in ARMS]
    + [("late", "early")]
    + [(k, "W24") for k in ("late", "extended", "combined")]
)


def revisions(d):
    shift = np.nan_to_num(d["late"] - d["early"])
    participation = np.nan_to_num(d["p15"] - d["p30"])
    return shift, participation


def designs(d):
    delta, play = revisions(d)
    x = {k: interact(d["stat"], np.nan_to_num(d[k] - d["midpoint"])) for k in LEARNED[:4]}
    for name, control in (("extended", "late"), ("combined", "W24")):
        x[name] = np.column_stack((x[control], interact(d["stat"], delta, play)))
    return x


def predict(d, lag=0):
    q = d["midpoint"]
    p = {
        k: adjust(x, d["cut"], d["ready"] + lag, q, d["paid"], floor=0)
        for k, x in designs(d).items()
    }
    change = np.clip(revisions(d)[0], -0.08, 0.08)
    p["revision"] = np.clip(q + change, 0, 1)
    p["teammate"] = np.where(d["mate"], p["revision"], q)
    return p


def stress(d, p):
    pivot = np.median(d["cut"])
    earlier = d["cut"] <= pivot
    counter = predict(dict(d, paid=np.where(d["ready"] > pivot, 1 - d["paid"], d["paid"])))
    changed = {}
    for k, a in p.items():
        np.testing.assert_array_equal(counter[k][earlier], a[earlier])
        changed[k] = int((counter[k] != a).sum())
    require(all(changed[k] > 0 for k in LEARNED), "inert audit")
    return dict(earlier=int(earlier.sum()), later_changes=changed)


def conditional(d):
    q = d["midpoint"]
    v = {k: d[k] for k in MODELS}
    loss = {k: (x - d["actual"]) ** 2 for k, x in dict(midpoint=q, **v).items()}
    pairs = [(k, "midpoint") for k in MODELS] + [
        ("late", k) for k in ("early", "W12", "W24", "protect")
    ]
    return dict(
        summary=summarize(d, loss),
        tests=paired(d, loss, pairs),
        late_vs_early=influence(d, loss["late"] - loss["early"]),
    )


def payout(d, p):
    q = d["midpoint"]
    neutral = q + np.nan_to_num(d["p15"] * (d["late"] - q))
    loss = {k: (v - d["paid"]) ** 2 for k, v in dict(midpoint=q, neutral=neutral, **p).items()}
    delayed = predict(d, 48 * 3600)
    return dict(
        summary=summarize(d, loss),
        tests=paired(d, loss, PAIRS),
        impact={k: influence(d, loss[k] - loss["midpoint"]) for k in ARMS},
        delayed={k: ((v - d["paid"]) ** 2).mean() for k, v in delayed.items()},
    )


def run():
    tab, a, bars = inputs()
    results = {}
    for h in LEADS:
        d, x = decision(a, tab, bars, h)
        prior, z = decision(a, tab, bars[:, : 31 - h], h)
        np.testing.assert_array_equal(x, z)
        for k in d:
            np.testing.assert_array_equal(d[k], prior[k])
        p = predict(d)
        file = ROOT / f"pred{h}.npz"
        np.savez_compressed(file, ticker=d["ticker"], cut=d["cut"], midpoint=d["midpoint"], **p)
        r = results[str(h)] = dict(
            file=checksum(file),
            n=len(d["cut"]),
            audit=stress(d, p),
            conditional=conditional(d),
            payout=payout(d, p),
        )
        print(h, r["n"], r["payout"]["summary"]["all"], flush=True)
    write(
        ROOT / "payout.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            archive=checksum(HERE / "archive.json"),
            sports=checksum(HERE / "sports.json"),
            results=results,
        ),
    )


def saved(d, lead):
    pin = json.loads((HERE / "payout.json").read_text())
    file = ROOT / f"pred{lead}.npz"
    require(
        pin["results"][str(lead)]["file"] == checksum(file)
        and pin["plan"] == checksum(HERE / "plan.md")
        and pin["sports"] == checksum(HERE / "sports.json")
        and pin["archive"] == checksum(HERE / "archive.json"),
        "prediction drift",
    )
    with np.load(file) as f:
        for k in ("ticker", "cut", "midpoint"):
            np.testing.assert_array_equal(f[k], d[k])
        return {k: f[k] for k in ARMS}, pin["results"][str(lead)]["payout"]["tests"]


if __name__ == "__main__":
    run()
