"""W267. Freeze and evaluate odds corrections under incomplete coverage."""

import json
from dataclasses import asdict

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from statseye.offset import OddsUpdate

from .data import HERE, ROOT, listing, load
from .models import grade, metadata

FREEZE = 1797012000
SCENARIOS = ("blind", "30")


def fit(a, mask):
    models = {}
    for h in SCENARIOS:
        p, arms, _ = metadata(a, h)
        models[h] = {
            k: asdict(OddsUpdate.fit(p[mask], x[mask], a["minutes"][mask] > 0))
            for k, x in arms.items()
        }
    return models


def predict(a, models, h):
    p, arms, uncertain = metadata(a, h)
    present = arms["listed"][:, 0]
    complete = np.isin(a["event"], a["event"][present])
    out = dict(W9=p)
    for k, x in arms.items():
        v = OddsUpdate(**models[h][k]).predict(p, x)
        out[k] = v if k == "sports" else np.where(complete, v, p)
    return out, uncertain


def run():
    a = load()
    previous = a["year"] == 2026
    use = ~previous
    require(a["ready"][previous].max() < a["cut"][use].min(), "season overlap")
    models = fit(a, previous)
    d = {k: v[use] for k, v in a.items()}
    tab = load("contracts")
    delayed = listing(a, tab, 150)[use]
    partial = listing(a, {k: v[tab["stat"] != 0] for k, v in tab.items()}, 30)[use]
    missing = np.zeros_like(delayed)
    results = {}
    for name, tab in (
        ("original", d["listing30"]),
        ("lag2h", delayed),
        ("missing", missing),
        ("silent_points_loss", partial),
    ):
        frame = dict(d, listing30=tab)
        results[name] = {}
        for h in SCENARIOS:
            p, uncertain = predict(frame, models, h)
            if name == "missing":
                for k in ("combined", "listed"):
                    np.testing.assert_array_equal(p[k], p["W9"])
            results[name][h] = grade(frame, 30, p, uncertain)["2027"]
            print(name, h, results[name][h]["all"]["means"], flush=True)
    eligible = a["ready"] <= FREEZE
    path = ROOT / "model.json"
    write(
        path,
        dict(
            models=fit(a, eligible),
            n=int(eligible.sum()),
            through=int(a["ready"][eligible].max()),
            cutoff=FREEZE,
            source=checksum(HERE / "data.json"),
            plan=checksum(HERE / "transfer.md"),
        ),
    )
    write(ROOT / "transfer.json", dict(model=checksum(path), results=results))


def frozen():
    pin = json.loads((HERE / "transfer.json").read_text())
    path = HERE / "model.json"
    bundle = json.loads(path.read_text())
    require(
        checksum(path) == pin["model"]
        and bundle["plan"] == checksum(HERE / "transfer.md")
        and bundle["source"] == checksum(HERE / "data.json")
        and bundle["through"] <= bundle["cutoff"] == FREEZE,
        "different frozen model",
    )
    return bundle["models"]


if __name__ == "__main__":
    run()
