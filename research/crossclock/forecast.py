"""W240–241. Change only the game book clock, leaving team and player priors fixed."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.courtside.model import allocate, models
from research.courtside.replay import panel
from research.lateprops.grade import paired
from research.teamplay.games import grade
from research.teamplay.players import losses

from .archive import HERE, ROOT
from .clocks import LEADS, read

BASE = HERE.parent / "courtside/replay.json"
TYPES = ("all", "simple")


def score(d, loss, key):
    result = {}
    pairs = [(k + str(h), k + "30") for k in TYPES for h in LEADS if h != 30]
    pairs += [("all" + str(h), "simple" + str(h)) for h in LEADS]
    pairs += [("all30", "base"), ("all15", "base")]
    for metric, arms in loss.items():
        valid = np.ones(len(d["event"]), bool)
        for values in arms.values():
            valid &= np.isfinite(values)
        subset = {k: v[valid] for k, v in arms.items()}
        frame = {k: d[k][valid] for k in ("event", "cut")}
        result[metric] = dict(
            n=int(valid.sum()),
            means={k: v.mean() for k, v in subset.items()},
            tests=paired(frame, subset, pairs),
        )
        if metric in ("rps", "exact") and (metric == "rps" or key == "games"):
            print(key, metric, valid.sum(), result[metric]["means"], flush=True)
    return result


def run():
    settings, g, d, d1, margin, total = panel()
    reference = json.loads(BASE.read_text())
    require(settings == reference["settings"], "model settings drift")
    books = read(g)
    games = defaultdict(dict)
    players = defaultdict(dict)
    priors = dict(D1=d1, W24=d["points"])
    usable = np.ones(len(margin), bool)
    missing = []
    for i, event in enumerate(g["event"]):
        ix = np.flatnonzero(d["event"] == event)
        side = (d["team"][ix] == g["away"][i]).astype(int)
        y = int((g["total"][i] + g["margin"][i]) / 2), int((g["total"][i] - g["margin"][i]) / 2)
        for h in LEADS:
            full = models(settings["params"], margin[i], total[i], books[str(h)][event])
            names = {k: k + str(h) for k in TYPES if k in full}
            if h == 30:
                names["base"] = "base"
            if "simple" not in names:
                missing.append([event, h])
                usable[i] = False
            for k, tag in names.items():
                _, v = grade(full[k], y)
                for metric, x in v.items():
                    games[metric].setdefault(tag, np.full(len(g["event"]), np.nan))[i] = x
            for label, prior in priors.items():
                chosen = {k: full[k] for k in names}
                laws = allocate(prior[ix], d["15"][ix], settings["reserve"], side, chosen)
                for k, tag in names.items():
                    if tag not in players[label]:
                        players[label][tag] = (
                            np.full_like(prior, np.nan),
                            np.full_like(d["15"], np.nan),
                        )
                    players[label][tag][0][ix], players[label][tag][1][ix] = laws[k]
    for metric, arms in games.items():
        for k in ("base", *TYPES):
            np.testing.assert_allclose(
                arms[k if k == "base" else k + "30"].mean(),
                reference["games"][metric]["means"][k],
                rtol=0,
                atol=1e-10,
            )
    result = dict(games=score(g, games, "games"))
    common = np.isin(d["event"], g["event"][usable])
    kept = {k: d[k][common] for k in ("event", "cut", "y")}
    arrays = {k: d[k] for k in ("event", "pid", "cut")}
    for name, laws in players.items():
        control = losses(d, {k: laws[k if k == "base" else k + "30"] for k in ("base", *TYPES)})
        for metric, values in control.items():
            for k, v in values.items():
                np.testing.assert_allclose(
                    np.nanmean(v), reference["points"][name][metric]["means"][k], rtol=0, atol=1e-10
                )
        subset = {k: (m[common], p[common]) for k, (m, p) in laws.items()}
        result[name] = score(kept, losses(kept, subset), name)
        for k in ("base", "all30", "all15", "simple30", "simple15"):
            require(np.isfinite(laws[k][0]).all(), "missing primary pair")
            arrays[name + k] = laws[k][0]
        arrays[name + "raw"] = priors[name]
    file = ROOT / "scoring.npz"
    np.savez_compressed(file, **arrays)
    write(
        ROOT / "forecast.json",
        dict(
            source=checksum(BASE),
            clocks=checksum(HERE / "clocks.json"),
            file=checksum(file),
            missing=missing,
            results=result,
        ),
    )


def predictions():
    file = ROOT / "scoring.npz"
    pin = json.loads((HERE / "forecast.json").read_text())
    require(
        checksum(file) == pin["file"]
        and checksum(BASE) == pin["source"]
        and checksum(HERE / "clocks.json") == pin["clocks"],
        "player panel drift",
    )
    with np.load(file) as f:
        return dict(f)


if __name__ == "__main__":
    run()
