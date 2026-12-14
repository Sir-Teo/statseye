"""Recheck the W312 decision sample against implausible halftime clocks."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.realtime import archive, grade

from .archive import HERE, ROOT, cuts


def run():
    marks = cuts()
    require(marks == json.loads((ROOT / "cuts.json").read_text()), "different clock reconstruction")
    report = {}
    for prefix in ("previous_", ""):
        q = archive.panel(prefix)
        p = grade.forecasts(prefix)
        out = []
        for e in q["event"]:
            r = marks[e]
            if not r.get("credible"):
                out.append(str(e))
        credible = ~np.isin(q["event"][q["index"]], out)
        primary = (q["lag"] == 5) & (q["window"] == 120)
        clean = dict(q, lag=np.where(credible, q["lag"], -1))
        raw = grade.evaluate(clean, p, 5, 120, prefix)
        seen = q["event"][q["index"][~credible & primary]]
        summary = dict(
            excluded=out,
            removed_states=int((~credible).sum()),
            removed_primary=seen.tolist(),
            priced=raw["panels"]["book"],
            tight=raw["panels"]["tight"],
        )
        report[prefix or "current"] = summary
        print(
            prefix,
            seen,
            len(out),
            summary["priced"]["n"],
            summary["priced"]["brier"]["means"],
            summary["priced"]["passed"],
        )
    write(
        ROOT / "clockcheck.json",
        dict(rules=checksum(HERE / "clocks.md"), cuts=checksum(ROOT / "cuts.json"), results=report),
    )


if __name__ == "__main__":
    run()
