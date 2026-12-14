"""W63. Recalibrate conditional player counts while retaining nonparticipants."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.margins.model import compare
from research.universal.props import HERE as PREV
from research.universal.props import ROOT as CACHE
from research.universal.props import STATS
from research.walkforward.clock import monday

from .common import ROOT, audit, replay, save


def inputs():
    path = CACHE.parent / "matchups/state.npz"
    ref = PREV.parent / "matchups"
    pin = json.loads((PREV / "tails.json").read_text())
    base = json.loads((PREV / "props.json").read_text())
    require(
        pin["inputs"] == checksum(PREV / "props.json")
        and base["reference"] == checksum(ref / "replay.json")
        and json.loads((ref / "replay.json").read_text())["state"] == checksum(ref / "state.json")
        and json.loads((ref / "state.json").read_text())["file"] == checksum(path),
        "W24 input drift",
    )
    with np.load(path) as data:
        use = data["year"] >= 2026
        return {k: data[k][use] for k in ("year", "event", "pid", "cut", "ready", "y")}, pin


def mass(folder, pin, stat):
    path = folder / (stat + ".npy")
    require(checksum(path) == pin["mass"][stat], "mass drift")
    return np.load(path, mmap_mode="r")


def score(p, y):
    require(((y >= 0) & (y < p.shape[1])).all(), "count out of bounds")
    cdf = p.cumsum(1)[:, :-1]
    return dict(
        exact=-np.log(p[np.arange(len(p)), y]),
        rps=((cdf - (np.arange(cdf.shape[1]) >= y[:, None])) ** 2).sum(1),
    )


def main():
    d, pin = inputs()
    ROOT.mkdir(parents=True, exist_ok=True)
    played = d["y"][:, 0] > 0
    ready = np.where(played, d["ready"], np.inf)
    result = {}
    hashes = {}
    for j, stat in enumerate(STATS):
        y = d["y"][:, j + 1].astype(int)
        require((y == d["y"][:, j + 1]).all(), "non-integer count")
        p = mass(CACHE, pin, stat)
        args = (p, y, d["cut"], ready)
        q, weights = replay(*args)
        check = audit(*args, q)
        delayed, _ = replay(p, y, d["cut"], ready + 48 * 3600)
        path = ROOT / (stat + ".npy")
        np.save(path, q)
        hashes[stat] = checksum(path)
        samples = {}
        for year, key in ((2026, "later"), (2027, "partial")):
            test = played & (d["year"] == year)
            base = score(p[test], y[test])
            alt = score(q[test], y[test])
            lag = score(delayed[test], y[test])
            previous = pin["results"][key]
            require(test.sum() == previous["appearances"], "participation drift")
            for metric, old in [("exact", "log_loss"), ("rps", "relative_rps")]:
                table = previous["metrics"][old]
                raw = table["reference"][j]
                delta = table["pairs"]["adaptive"]["by_stat"][j]
                target = raw + delta * (raw if metric == "rps" else 1)
                require(abs(base[metric].mean() - target) < 1e-10, "W24 score drift")
            week = monday(d["cut"][test])
            samples[key] = {
                k: dict(**compare(week, v, alt[k], 10), delayed=float(lag[k].mean()))
                for k, v in base.items()
            }
        result[stat] = dict(weights=weights, audit=check, **samples)
        print(stat, samples["later"], flush=True)
    save("props", reports=result, mass=hashes, reference=checksum(PREV / "tails.json"))


if __name__ == "__main__":
    main()
