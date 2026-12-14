"""Separate pair histories from current identity-specific forecasts."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.participation.fit import panel

from .features import HERE, ROOT, boxes, responses, save, teams
from .fit import rolling
from .score import comparison, distributions, load


def shuffle(n, rng):
    ids = np.tile(np.arange(n), (n, 1))
    if n > 2:
        mask = ~np.eye(n, dtype=bool)
        peers = ids[mask].reshape(n, n - 1)
        shifts = rng.integers(1, n - 1, size=(n, 1))
        ids[mask] = np.take_along_axis(peers, (np.arange(n - 1) + shifts) % (n - 1), axis=1).ravel()
    return ids


def variants(data, base):
    d = panel()
    raw = boxes(d)
    position = np.full(len(d["pg"]), -1)
    position[data["index"]] = np.arange(len(data["index"]))
    rng = np.random.default_rng(20261213)
    a = np.full((len(base), 34), np.nan)
    b = a.copy()
    with np.load(ROOT / "panel.npz") as f:
        pair = f["pairs"]
    for _, _, i, _, _, past, _ in teams(d, raw):
        ix = position[i]
        require(ix.min() >= 0, "row mismatch")
        z = base[ix]
        p = data["play"][ix]
        require(np.array_equal(responses(past, z, p), pair[ix]), "pair reconstruction failure")
        a[ix] = responses(past, z, p, control="history")
        b[ix] = responses(past, z, p, control=shuffle(len(ix), rng))
    return dict(history=a, shuffle=b, separate=np.column_stack((a, pair - a)))


def run():
    d, orig = load()
    forecasts = {"W4": orig["W4"]}
    inputs = variants(d, orig["W4"])
    with np.load(ROOT / "panel.npz") as f:
        z = np.column_stack((f["individual"], f["team"]))
    for key, v in inputs.items():
        forecasts[key], log = rolling(
            d["cut"], d["ready"], np.column_stack((z, v)), orig["W4"], d["y"]
        )
        require(log == json.loads((HERE / "fit.json").read_text())["windows"], "control clock")
    scores = distributions(d, forecasts)
    require(
        checksum(ROOT / "rps.npz") == json.loads((HERE / "scores.json").read_text())["file"],
        "RPS drift",
    )
    with np.load(ROOT / "rps.npz") as f:
        require(np.array_equal(f["W4"], scores.pop("W4"), equal_nan=True), "control RPS")
        scores.update(team=f["team"], pairs=f["pairs"])
    y = d["year"]
    out = {}
    for name, group in dict(
        primary=(y >= 2025) & (y < 2027),
        prior=y == 2025,
        later=y == 2026,
        partial=y == 2027,
        changed=(y >= 2025) & (y < 2027) & d["changed"],
    ).items():
        m = group & (d["y"][:, 0] > 0)
        out[name] = {
            k: comparison(d, scores, m, k, True) for k in ("team", "pairs", "history", "shuffle")
        }
        print(name, {k: round(v["delta"] * 100, 4) for k, v in out[name]["team"]["pairs"].items()})
    save("controls", dict(results=out, plan=checksum(HERE / "controls.md")))


if __name__ == "__main__":
    run()
