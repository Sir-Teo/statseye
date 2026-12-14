"""W444. Rebuild the six workload curves and pin their source forecasts."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.conversion import data, tennis
from research.stages.efficiency import HERE as STAGES
from research.stages.efficiency import predict
from research.universal.tour import TOURS
from research.walkforward.clock import monday

HERE = Path(__file__).parent
ROOT = Path(".data/reconcile")
PLAN = "50817a5c5c477c46f368899781d908ca21f853261849da67c1eace432d96bfc0"
PANELS = (*data.PANELS, *TOURS)


def original(name):
    require(checksum(HERE / "plan.md") == PLAN, "plan drift")
    raw, _ = (tennis if name in TOURS else data).load(name)
    d = {k: v[raw["test"]] for k, v in raw.items()}
    ref = json.loads((STAGES / "efficiency.json").read_text())["results"][name]
    path = data.ROOT / (name + "-fit.npz")
    require(checksum(path) == ref["source"] and len(d["a"]) == ref["n"], "changed forecasts")
    with np.load(path) as f:
        return dict(d, first=f["early"]), dict(f), ref


def build(name):
    d, f, ref = original(name)
    week = monday(d["cut"])
    out = {}
    for key, lag in (("", 0), ("lag_", 172800)):
        inputs = [f[key + k] for k in ("a", "b", "primary")]
        out[key + "curve"] = predict(*inputs, week, d["ready"] + lag, d["a"], d["b"])["workload"]
    dest = ROOT / (name + ".npz")
    np.savez_compressed(dest, **out)
    print(name, len(week), flush=True)
    return dict(forecast=ref["source"], file=checksum(dest))


def load(name):
    d, f, ref = original(name)
    pin = json.loads((HERE / "source.json").read_text())
    path = ROOT / (name + ".npz")
    require(
        pin["plan"] == PLAN
        and pin["source"] == checksum(STAGES / "efficiency.json")
        and pin["panels"][name]["file"] == checksum(path),
        "curve drift",
    )
    with np.load(path) as curves:
        return d, dict(f, **curves), ref


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    write(
        ROOT / "source.json",
        dict(
            plan=PLAN,
            source=checksum(STAGES / "efficiency.json"),
            panels={name: build(name) for name in PANELS},
        ),
    )
