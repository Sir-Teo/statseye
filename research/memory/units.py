"""W214. Separate player and team-specific histories on both snap units."""

import json

import numpy as np

from research.allocation import nfl, snap_models
from research.arena.data import checksum, require
from research.arena.metrics import weeks
from research.combinations.source import write

from .data import HERE, ROOT
from .snaps import adjusted, grade, signals


def evaluate(d, ref):
    baseline = snap_models.forecast(d, ref)[0]["allocated"]
    features = signals(d)
    player, club = np.split(features, 2, axis=1)
    full = adjusted(d, ref, features)
    models = dict(
        player=adjusted(d, ref, player), club=adjusted(d, ref, club), half=(full + baseline) / 2
    )
    test = d["year"] >= 2022
    group, w = weeks(d["year"][test], d["cut"][test])
    n = w @ np.bincount(group)
    results = {}
    for k, pred in models.items():
        r = grade(d, baseline, pred)
        delta = ((pred - d["y"]) ** 2 - (baseline - d["y"]) ** 2)[test]
        draws = (w @ np.bincount(group, weights=delta)) / n
        r["interval"] = np.quantile(draws, [0.025 / 12, 1 - 0.025 / 12]).tolist()
        r["passed"] = bool(
            r["interval"][1] < 0 and all(v["delta"] < 0 for v in r["years"].values())
        )
        results[k] = r
    return results, grade(d, baseline, full)["primary"]


def run():
    data = nfl.load()
    pin = json.loads((HERE / "snaps.json").read_text())
    results = {}
    for u, name in enumerate(nfl.UNITS):
        for lag in (48, 96):
            key = name + str(lag)
            d = nfl.panel(data, u, lag)
            ref, _ = nfl.predict(d)
            r, primary = evaluate(d, ref)
            require(primary == pin["results"][key]["primary"], "W210 mismatch")
            results[key] = r
            print(key, [(k, v["primary"]["delta"], v["passed"]) for k, v in r.items()], flush=True)
    passed = {k: all(r[k]["passed"] for r in results.values()) for k in ("player", "club", "half")}
    write(
        ROOT / "units.json",
        dict(
            plan=checksum(HERE / "followup.md"),
            snaps=checksum(HERE / "snaps.json"),
            results=results,
            passed=passed,
        ),
    )


if __name__ == "__main__":
    run()
