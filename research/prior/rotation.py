"""Freeze the secondary W4 transfer forecasts without reading any candle data."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.transfer import probability
from research.rotation.forecast import ROOT as W4
from research.walkforward.longrun import sample

from .archive import HERE, ROOT


def run():
    pin = json.loads((HERE / "selection.json").read_text())
    require(checksum(ROOT / "selected.json") == pin["strikes"], "different sample")
    rows = json.loads((ROOT / "selected.json").read_text())
    fit = json.loads((W4 / "fit.json").read_text())
    require(checksum(W4 / "means.npz") == fit["means"], "different rotation fit")
    with np.load(W4 / "means.npz") as f:
        p = probability(
            sample(),
            f["stack"],
            2026,
            np.array([r["index"] for r in rows]),
            np.array([r["stat"] for r in rows]),
            np.array([r["threshold"] for r in rows]),
        )
    dest = ROOT / "rotation.npz"
    np.savez(dest, ticker=np.array([r["ticker"] for r in rows]), p=p)
    report = dict(
        plan=checksum(HERE / "extension.md"), forecast=checksum(dest), train=fit["fit"][-2]
    )
    (ROOT / "rotation.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    print(report["forecast"])


if __name__ == "__main__":
    run()
