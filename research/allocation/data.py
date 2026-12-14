"""Chronological player panel with frozen participation estimates at multiple leads."""

import json
from pathlib import Path

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, require
from research.arena.games import no_report
from research.combinations.source import write
from research.frontier.counts import get
from research.participation import fit as w9
from research.stints import score as w12

HERE = Path(__file__).parent
ROOT = Path(".data/allocation")
LEADS = (30, 15, 5)


def probability(model, features):
    pred = np.full(len(features), model["bias"], dtype=float)
    for tree in model["trees"]:
        nodes = np.array([row if len(row) > 1 else [0.0, 0.0, 0.0, 0.0] for row in tree])
        leaves = np.array([len(row) == 1 for row in tree])
        values = np.array([row[0] for row in tree])
        pos = np.zeros(len(pred), int)
        for _ in range(len(tree)):
            i = np.flatnonzero(~leaves[pos])
            if not len(i):
                break
            col, split, left, right = nodes[pos[i]].T
            pos[i] = np.where(features[i, col.astype(int)] <= split, left, right)
        require(leaves[pos].all(), "invalid tree")
        pred += values[pos]
    return expit(pred)


def generate():
    raw = w9.panel()
    d, means, _, _ = w12.load()
    ix = d["index"]
    pg = raw["pg"][ix]
    np.testing.assert_array_equal(raw["event"][pg], d["event"])
    np.testing.assert_array_equal(raw["pids"][ix], d["pid"])
    pin = json.loads((w9.HERE / "fit.json").read_text())
    require(checksum(w9.ROOT / "forecasts.npz") == pin["file"], "participation drift")
    pred = {}
    audit = {}
    club = 2 * raw["pg"] + get(raw["px"], "home").astype(int)
    with np.load(w9.ROOT / "forecasts.npz") as original:
        for label, x, status in w9.variants(raw):
            if label not in {"30", "15", "5"}:
                continue
            lead = int(label)
            p = original[f"{lead}_full"][ix].copy()
            h = raw["history"]
            for year in range(2023, 2028):
                path = w9.ROOT / f"forest-{year}.json"
                fit = pin["fits"][str(year)]
                m = d["year"] == year
                _, te = w9.fold_indices(raw, year)
                allrows = te[raw["pg"]]
                lookup = np.searchsorted(np.flatnonzero(allrows), ix[m])
                require(allrows[ix[m]].all(), "missing row")
                require(
                    fit["model"] == checksum(path) and fit["latest"] < d["cut"][m].min(),
                    "wrong training clock",
                )
                tree = json.loads(path.read_text())
                missing = get(x[allrows], "team_report") == 0
                blind = w9.history(no_report(x[allrows]), h[allrows])
                z = w9.roster(x[allrows], h[allrows], status[allrows], club[allrows])
                v = np.where(
                    missing, probability(tree["blind"], blind), probability(tree["full"], z)
                )[lookup]
                if year >= 2025 or lead == 30:
                    np.testing.assert_allclose(v, p[m], rtol=0, atol=1e-12)
                else:
                    require(np.isnan(p[m]).all(), "unexpected lead forecast")
                    p[m] = v
            require(np.isfinite(p).all(), "missing probability")
            pred[str(lead)] = p
            pred[f"status{lead}"] = status[ix, 1:6]
            audit[str(lead)] = dict(
                n=len(p), reproduced=int(np.isfinite(original[f"{lead}_full"][ix]).sum())
            )
    np.testing.assert_array_equal(d["play"], pred["30"])
    pred["base"] = means["slots"]
    return pred, audit


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    pred, audit = generate()
    path = ROOT / "inputs.npz"
    np.savez_compressed(path, **pred)
    write(
        ROOT / "data.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            file=checksum(path),
            audit=audit,
            W9=checksum(w9.HERE / "fit.json"),
            W12=checksum(w12.HERE / "fit.json"),
        ),
    )
    print(audit)


def load():
    ref = json.loads((HERE / "data.json").read_text())
    path = ROOT / "inputs.npz"
    require(
        ref["plan"] == checksum(HERE / "plan.md")
        and ref["file"] == checksum(path)
        and ref["W9"] == checksum(w9.HERE / "fit.json")
        and ref["W12"] == checksum(w12.HERE / "fit.json"),
        "input drift",
    )
    d, means, w4, _ = w12.load()
    with np.load(path) as f:
        d.update(f)
    np.testing.assert_array_equal(d["base"], means["slots"])
    np.testing.assert_array_equal(d["play"], d["30"])
    return d, w4


if __name__ == "__main__":
    run()
