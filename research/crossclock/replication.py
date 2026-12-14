"""Replay the frozen two-sport study on a third league."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write

from .archive import HERE, ROOT
from .hockey import verify
from .totals import MODELS, analyze, audit_future, data, features, forecasts


def run():
    verify()
    pin = json.loads((HERE / "hockey.json").read_text())
    file = ROOT / "hockey.npz"
    require(
        pin["plan"] == checksum(HERE / "hockey.md") and pin["panel"] == checksum(file), "NHL drift"
    )
    raw = data()
    with np.load(file) as f:
        raw["nhl"] = dict(f)
    first = max(d["cut"].min() + 1800 for d in raw.values())
    results = {}
    for delay in (0, 1):
        panels = {s: features(d, delay) for s, d in raw.items()}
        p, training = forecasts(panels, first)
        control = audit_future(raw, panels, p, delay, first)
        rows = analyze(raw["nhl"], panels["nhl"], p["nhl"])
        print(delay, rows["all"]["n"], rows["all"]["mse"], flush=True)
        results[str(delay)] = dict(training=training, control=control, sports=dict(nhl=rows))
    passed = {
        k: all(
            result["sports"]["nhl"]["all"]["tests"][k + "_vs_" + ref][group]["interval"][1] < 0
            for result in results.values()
            for ref in ("own", "carry")
            for group in ("week", "game")
        )
        for k in MODELS
    }
    print(passed, flush=True)
    write(
        ROOT / "replication.json",
        dict(
            plan=checksum(HERE / "hockey.md"),
            source=checksum(HERE / "totals.json"),
            nhl=checksum(HERE / "hockey.json"),
            passed=passed,
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
