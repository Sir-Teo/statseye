"""W399. Personalization and the stronger feasible allocation control."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.universal.tour import TOURS
from statseye.conversion import conversion_joint
from statseye.counts import balanced_subset

from . import data, grade, tennis
from .data import HERE, PANELS, ROOT


def candidates(a, b, primary, pooled):
    control = grade.balanced(a, b, weighted=True)
    np.testing.assert_allclose(
        control[0], balanced_subset(a[0], b[0], weighted=True), rtol=0, atol=1e-12
    )
    yield "weighted", control
    yield "primary", conversion_joint(a, primary)
    yield "pooled", conversion_joint(a, pooled)


def evaluate(name):
    external = name in TOURS
    module = tennis if external else data
    raw, _ = module.load(name)
    d = {k: v[raw["test"]] for k, v in raw.items()}
    ref = json.loads((HERE / ("tennis-fit.json" if external else "fit.json")).read_text())
    path = ROOT / (name + "-fit.npz")
    require(
        ref[name]["file"] == checksum(path)
        and ref["source"] == checksum(HERE / ("tours.json" if external else "data.json")),
        "changed fit",
    )
    original = json.loads((HERE / ("tennis.json" if external else "grade.json")).read_text())[
        "panels"
    ][name]["results"]
    with np.load(path) as f:
        early = f["early"]

        def evaluate_at(prefix):
            return grade.grade(
                d, {k: f[prefix + k] for k in ("a", "b", "primary", "pooled")}, build=candidates
            )[0]

        base = evaluate_at("")
        delay = evaluate_at("lag_")
    result = {}
    for m, v in base.items():
        for k in ("primary", "pooled"):
            np.testing.assert_allclose(v[k].mean(), original[m]["means"][k], rtol=0, atol=1e-14)
        result[m] = grade.differences(
            d, v, delay[m], early, [("primary", "weighted"), ("primary", "pooled")]
        )
    print(
        name,
        result["joint"]["means"],
        [v["passed"] for v in result["joint"]["tests"].values()],
        flush=True,
    )
    return result


if __name__ == "__main__":
    require(checksum(HERE / "transfer.md") == tennis.PLAN, "protocol changed")
    out = {name: evaluate(name) for name in (*PANELS, *TOURS)}
    write(
        ROOT / "controls.json",
        dict(
            plan=tennis.PLAN,
            source=checksum(HERE / "grade.json"),
            tennis=checksum(HERE / "tennis.json"),
            panels=out,
        ),
    )
