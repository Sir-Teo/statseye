"""W587–590. Separate spread and volume availability from forecast quality."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.workload.calendar import sample

from . import anchors
from .archive import HERE, ROOT, universe
from .fit import check
from .prices import accuracy, collect, issue, prepare

PLAN = "483bd15d5aa926040f1f28dcab9387cd901f7409465f9f79ec7904241545da2e"


def groups(d, volume):
    book = np.isfinite(d["market"])
    tight = book & (d["width"] <= 0.010000001)
    wide = book & (d["width"] > 0.050000001)
    active = book & (volume >= 1)
    return dict(
        tight=tight,
        medium=book & ~tight & ~wide,
        wide=wide,
        active=active,
        active_tight=active & tight,
    )


def run():
    check()
    require(
        checksum(HERE / "activity.md") == PLAN and checksum(HERE / "anchors.md") == anchors.PLAN,
        "changed protocol",
    )
    q, _ = sample("recent")
    source = universe()
    d, start, table, main = collect("primary", *source)
    aux, at, others, rest = collect("rest", *source)
    prepare(d, q)
    report = dict(plan=PLAN, anchors=checksum(HERE / "anchors.json"), sources={**main, **rest})
    contrasts = [("hidden", "market"), ("revised", "market"), ("hidden", "sports")]
    for h in (4, 9):
        bars = issue(d, start, table, h)
        _, fast, _ = anchors.evaluate(q, d, h, aux, others[:, h, :2], at)
        _, slow, _ = anchors.evaluate(q, d, h, aux, others[:, h - 1, :2], at)
        pred = dict(normal=fast["normal"], delay=slow["delay"])
        report[str(h)] = {}
        for name, mask in groups(d, bars[:, 3, 4]).items():
            r = accuracy(d, mask, pred, contrasts, 60)
            report[str(h)][name] = r
            print(
                h,
                name,
                r["n"],
                *[
                    round(r["means"]["normal"][a + "_brier"], 6)
                    for a in ("market", "sports", "hidden", "revised")
                ],
                [k for k, v in r["tests"].items() if v["passed"]],
                flush=True,
            )
    write(ROOT / "activity.json", report)


if __name__ == "__main__":
    run()
