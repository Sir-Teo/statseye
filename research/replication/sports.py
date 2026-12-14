"""W354. Rebuild all forecasts inside 2025–26 before joining prices."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission import model, sports
from research.intermission.plays import load
from research.walkforward.clock import monday

from .archive import HERE, PLAN, ROOT, START, eligible

PAIRS = [("role", k) for k in ("half", "history", "minutes", "bayes")] + [("delay", "half")]


def cohort():
    d = load()
    return {k: v[d["year"] == 2026] for k, v in d.items()}


def split(at):
    w = monday(at)
    weeks = np.unique(w)
    require(len(weeks) > 1, "insufficient weeks")
    return w < weeks[len(weeks) // 2]


def fit():
    d = cohort()
    require(checksum(HERE / "design.md") == PLAN and np.all(d["year"] == 2026), "replication scope")
    train = d["ready"] + 172800 < START
    test = eligible(d)
    require(d["at"][test].min() >= START and d["at"][train].max() < START, "overlap")
    report = model.fit(d, train, test, ROOT)
    report.update(
        plan=PLAN,
        warm=int(train.sum()),
        warm_games=len(set(d["event"][train])),
        last_train=int(d["ready"][train].max()),
    )
    write(ROOT / "model.json", report)


def forecasts(d, stat):
    return model.forecasts(d, stat, folder=ROOT, reference=HERE)


def grade():
    ref = json.loads((HERE / "model.json").read_text())
    require(
        checksum(HERE / "design.md") == ref["plan"] == PLAN and ref["last_train"] + 172800 < START,
        "fit drift",
    )
    d = cohort()
    d = {k: v[eligible(d)] for k, v in d.items()}
    loss = sports.measure(d, forecasts)
    checks = {m: sports.compare(d, loss, m, pairs=PAIRS, calendar=split) for m in ("rps", "exact")}
    passed = {
        k: all(
            terms[k]["better"] >= 4
            and max(terms[k][g]["interval"][1] for g in ("game", "week")) < 0
            and max(terms[k]["early"], terms[k]["late"]) < 0
            for terms in checks.values()
        )
        for k in checks["rps"]
    }
    w = monday(d["at"])
    early = split(d["at"])
    spans = dict(all=np.ones(len(w), bool), early=early, late=~early)
    results = {}
    for key, ix in spans.items():
        results[key] = dict(
            n=int(ix.sum()),
            games=len(set(d["event"][ix])),
            weeks=len(set(w[ix])),
            first=int(w[ix].min()),
            last=int(w[ix].max()),
            stats={
                s: {k: {m: v[ix].mean() for m, v in row.items()} for k, row in group.items()}
                for s, group in loss.items()
            },
        )
    write(
        ROOT / "sports.json",
        dict(model=checksum(HERE / "model.json"), checks=checks, passed=passed, results=results),
    )
    for m, terms in checks.items():
        print(m, terms["role_vs_half"])
    print(passed)


if __name__ == "__main__":
    import sys

    {"fit": fit, "grade": grade}[sys.argv[1]]()
