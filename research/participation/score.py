"""Participation and unconditional minutes on paired player-game observations."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import binary, intervals, losses
from research.frontier.counts import get

from .data import HERE, LEADS, ROOT, save
from .fit import panel, reference


def paired(r, y, models, mask, base, fn):
    scores = {k: fn(v[mask], y[mask]) for k, v in models.items()}
    return intervals(r["year"][mask], r["cut"][mask], scores.pop(base), scores)


def evaluate(r, p, mask):
    y = (r["minutes"] > 0).astype(float)
    return dict(
        n=int(mask.sum()),
        games=len(np.unique(r["event"][mask])),
        rate=y[mask].mean(),
        scores={k: binary(v[mask], y[mask]) for k, v in p.items()},
        vs_B1=paired(r, y, p, mask, "B1", lambda a, b: (a - b) ** 2),
        vs_B1_log=paired(r, y, p, mask, "B1", losses),
    )


def gate(r, p, base):
    y = (r["minutes"] > 0).astype(float)
    result = {}
    for name in ("primary", "2025", "2026", "2027"):
        m = r["year"] < 2027 if name == "primary" else r["year"] == int(name)
        result[name] = paired(r, y, p, m, base, lambda a, b: (a - b) ** 2)["pairs"]
    return {
        k: dict(
            primary=v,
            earlier=result["2025"][k]["delta"],
            later=result["2026"][k]["delta"],
            partial=result["2027"][k]["delta"],
            passes=v["delta"] <= -0.002
            and v["simultaneous"][1] < 0
            and all(result[s][k]["delta"] < 0 for s in ("2025", "2026"))
            and result["2027"][k]["delta"] <= 0.002,
        )
        for k, v in result["primary"].items()
    }


def duration(r, d, ix, probs):
    file = ROOT.parent / "rotation/means.npz"
    pin = json.loads((HERE.parent / "rotation/fit.json").read_text())
    require(checksum(file) == pin["means"], "W4 drift")
    estimates = np.load(file)["stack"][-len(d["px"]) :, 0][ix]
    require(np.isfinite(estimates).all(), "missing conditional minutes")
    expected = {k: v * estimates for k, v in probs.items()}
    expected["original_B1"] = r["min_specialist"]
    z = r["minutes"]
    results = {}
    for name, m in (("primary", r["year"] < 2027), ("partial", r["year"] == 2027)):
        results[name] = dict(
            scores={
                k: dict(mae=np.abs(v[m] - z[m]).mean(), rmse=np.sqrt(((v[m] - z[m]) ** 2).mean()))
                for k, v in expected.items()
            },
            vs_B1=paired(r, z, expected, m, "B1", lambda a, b: np.abs(a - b)),
            vs_original=paired(r, z, expected, m, "original_B1", lambda a, b: np.abs(a - b)),
        )
    return results


def cohorts(d, ix, r):
    x = d["px"][ix]
    main = r["year"] < 2027
    changed = (d["paths"][LEADS.index(90), ix, 1:6] != d["paths"][LEADS.index(30), ix, 1:6]).any(
        axis=1
    )
    uncertain = (get(x, "questionable") + get(x, "doubtful") + get(x, "probable")) > 0
    return dict(
        primary=main,
        partial=~main,
        year2025=r["year"] == 2025,
        year2026=r["year"] == 2026,
        missing=main & r["missing"],
        reported=main & ~r["missing"],
        uncertain=main & uncertain,
        uncertain_partial=~main & uncertain,
        major=main & (get(x, "role_min") >= 25),
        changed=main & changed,
        questionable=main & (get(x, "questionable") == 1),
    )


def curves(r, paths):
    data = {}
    y = r["minutes"] > 0
    for period, mask in (("primary", r["year"] < 2027), ("partial", r["year"] == 2027)):
        values = {}
        for lead in (*map(str, LEADS), "outage"):
            p = {k: paths[lead + "_" + k] for k in ("B1", "full", "history", "rule")}
            values[lead] = dict(
                scores={k: binary(v[mask], y[mask]) for k, v in p.items()},
                updated=paired(
                    r,
                    y,
                    dict(current=p["full"], original=paths["30_full"]),
                    mask,
                    "original",
                    lambda a, b: (a - b) ** 2,
                )["pairs"]["current"],
            )
        data[period] = values
    return data


def run():
    d = panel()
    ix, r = reference(d)
    pin = json.loads((HERE / "fit.json").read_text())
    require(checksum(ROOT / "forecasts.npz") == pin["file"], "different participation fit")
    with np.load(ROOT / "forecasts.npz") as f:
        paths = {k: f[k][ix] for k in f}
    p = {k: paths["30_" + k] for k in ("B1", "rule", "full", "history", "memory")}
    p.update(control=r["play_base"], blend=0.5 * (p["full"] + p["B1"]))
    results = dict(
        input=pin["file"],
        accuracy={k: evaluate(r, p, v) for k, v in cohorts(d, ix, r).items()},
        vs_B1=gate(r, p, "B1"),
        vs_control=gate(r, p, "control"),
        minutes=duration(r, d, ix, p),
        leads=curves(r, paths),
    )
    save("scores", results)
    for k, v in results["accuracy"].items():
        print(
            k,
            v["n"],
            {name: round(float(values["brier"]), 6) for name, values in v["scores"].items()},
        )


if __name__ == "__main__":
    run()
