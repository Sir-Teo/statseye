"""Additional locked spread diagnostics. No changes to the primary method."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.frontier.archive import ROOT
from statseye.core import canonical

FILE = Path(__file__).with_suffix(".json")


def design(q, p, width, price_only):
    w = 10 * np.minimum(0.20, np.maximum(0, width))
    cols = [np.ones_like(q), q - 0.5, w, w * (q - 0.5)]
    if not price_only:
        cols.extend((p - q, w * (p - q)))
    return np.stack(cols, axis=-1)


def fit(q, p, width, y):
    out = {}
    for k in ("price_width", "width_model"):
        a = design(q, p, width, k == "price_width")
        out[k] = np.linalg.solve(a.T @ a + 25 * np.eye(a.shape[1]), a.T @ (y - q)).tolist()
    return out


def correct(settings, q, p, width):
    result = {}
    for k in ("price_width", "width_model"):
        x = design(q, p, width, k == "price_width")
        result[k] = np.clip(q + x @ settings[k], 0.01, 0.99)
    ask = q * (1 + width)
    result["bounded"] = np.clip(result["width_model"], ask - width, ask)
    return result


def freeze():
    path = ROOT / "kalshi.npz"
    ref = json.loads((Path(__file__).parents[1] / "frontier/results.json").read_text())
    require(checksum(path) == ref["evidence"][path.name], "wrong price sample")
    with np.load(path) as d:
        params = fit(d["market"], d["opportunity"], d["width"], d["y"])
        params.update(training=checksum(path), released=int(max(d["cut"]) + 45000), n=len(d["y"]))
    text = canonical(params) + "\n"
    if not FILE.exists():
        with FILE.open("x") as f:
            f.write(text)
    else:
        require(FILE.read_text() == text, "width model changed")
    print(text)


if __name__ == "__main__":
    freeze()
