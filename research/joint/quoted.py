"""W73–74. Evaluate conjunction forecasts at the archived one-cent prop strikes."""

import json
import os
from collections import defaultdict
from itertools import combinations

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, PREV, STATS, inputs, mass
from research.dispersion.forecasts import load
from research.margins.model import compare
from research.possessions.market import tail
from research.prior.evaluate import panel as old_panel
from research.walkforward.clock import monday
from research.walkforward.props import panel
from statseye.copula import ranks

from .data import HERE, ROOT
from .players import STATS4, binary, history


def quotes(d, pin):
    ref = HERE.parent / "possessions/market.json"
    path = ROOT.parent / "possessions/market.npz"
    require(checksum(path) == json.loads(ref.read_text())["file"], "market panel drift")
    with np.load(path) as f:
        q = {k: f[k] for k in ("event", "ticker", "cut", "midpoint")}
    a = old_panel()
    _, b, *_ = panel()
    for quotes, ix in ((a, slice(0, 1213)), (b, slice(1213, None))):
        mapping = {key: i for i, key in enumerate(quotes["ticker"])}
        require(len(mapping) == len(quotes["ticker"]), "duplicate ticker")
        j = np.array([mapping[k] for k in q["ticker"][ix]])
        for k in ("event", "cut", "midpoint"):
            np.testing.assert_array_equal(quotes[k][j], q[k][ix])
        require((quotes["width"][j] <= 0.01000001).all(), "not a tight quote")
        for k in ("pid", "threshold", "stat", "y"):
            q[k] = np.r_[q[k], quotes[k][j]] if k in q else quotes[k][j]
    original, *_ = load()
    use = original["year"] >= 2026
    for k in ("event", "pid", "cut", "ready"):
        np.testing.assert_array_equal(original[k][use], d[k])
    lookup = {k: i for i, k in enumerate(zip(d["event"], d["pid"], strict=True))}
    require(len(lookup) == len(d["pid"]), "duplicate player")
    i = np.array([lookup[k] for k in zip(q["event"], q["pid"], strict=True)])
    np.testing.assert_array_equal(d["cut"][i], q["cut"])
    q.update(
        team=original["team"][use][i],
        ready=d["ready"][i],
        sports=np.full(len(i), np.nan),
        archive=np.arange(len(i)) >= 1213,
    )
    for j, k in enumerate(STATS, 1):
        mask = q["stat"] == k
        y = d["y"][i[mask]]
        threshold = q["threshold"][mask]
        outcome = np.where(y[:, 0] > 0, y[:, j] >= threshold, np.nan)
        np.testing.assert_array_equal(outcome, q["y"][mask])
        q["sports"][mask] = tail(mass(CACHE, pin, k)[i[mask]], threshold)
    good = np.isfinite(q["y"])
    earlier = json.loads((PREV / "lines.json").read_text())["combined"]
    require(len(i) == earlier["n"] and good.sum() == earlier["graded"], "panel size")
    for k, ref in (("sports", "sports_W24"), ("midpoint", "midpoint")):
        require(
            abs(np.mean((q[k][good] - q["y"][good]) ** 2) - earlier["brier"][ref]) < 1e-12,
            "W25 drift",
        )
    return q


def surfaces(d, pin):
    path = ROOT / "players.npz"
    saved = json.loads((HERE / "players.json").read_text())
    require(
        checksum(path) == saved["forecast"] and checksum(HERE / "players.md") == saved["plan"],
        "W72 drift",
    )
    with np.load(path) as f:
        out = dict(f)
    obs = {}
    rows = np.arange(len(d["pid"]))
    for j, k in enumerate(STATS, 1):
        p = mass(CACHE, pin, k)
        y = d["y"][:, j].astype(int)
        actual = p[rows, y]
        obs[k] = ranks(p.cumsum(1)[rows, y] - actual, actual)
    ready = np.where(d["y"][:, 0] > 0, d["ready"], np.inf)
    for k in STATS4:
        out[k + "_pra"] = history(d["cut"], ready, obs[k], obs["pra"])[0]
    return out


def combinations_by_game(q, same):
    groups = defaultdict(list)
    games = defaultdict(list)
    for i, e in enumerate(q["event"]):
        games[e].append(i)
    for indices in games.values():
        ordered = sorted(
            indices, key=lambda i: (STATS.index(q["stat"][i]), q["pid"][i], q["ticker"][i])
        )
        for i, j in combinations(ordered, 2):
            if (q["pid"][i] == q["pid"][j]) != same or (same and q["stat"][i] == q["stat"][j]):
                continue
            name = q["stat"][i] + "_" + q["stat"][j]
            group = "same" if same else ("team" if q["team"][i] == q["team"][j] else "opponent")
            groups[(group, name)].append((i, j))
    return groups


def binary_ranks(p, y):
    return ranks(np.where(y, 1 - p, 0), np.where(y, p, 1 - p))


def compute(q, surface, same):
    rows = []
    for (group, name), members in combinations_by_game(q, same).items():
        i, j = np.array(members).T
        for k in ("cut", "ready", "archive", "event"):
            np.testing.assert_array_equal(q[k][i], q[k][j])
        cut = q["cut"][i]
        p, r = q["midpoint"][i], q["midpoint"][j]
        a, b = q["y"][i], q["y"][j]
        good = np.isfinite(a) & np.isfinite(b)
        left, right = a == 1, b == 1
        if same:
            ix = np.searchsorted(surface["cut"], cut)
            np.testing.assert_array_equal(surface["cut"][ix], cut)
            density = surface[name][ix]
        else:
            ready = np.where(good, q["ready"][i], np.inf)
            _, ix = np.unique(q["event"][i], return_inverse=True)
            denom = np.bincount(ix, weights=good)
            weight = good / np.maximum(1, denom[ix])
            table, index = history(
                cut, ready, binary_ranks(p, left), binary_ranks(r, right), weight=weight, prior=50
            )
            density = table[index]
            if name.split("_")[0] == name.split("_")[1]:
                density = (density + density.transpose(0, 2, 1)) / 2
        scores = binary(density, p, r, left, right)
        sports = binary(density, q["sports"][i], q["sports"][j], left, right)
        possible = np.zeros(len(i))
        baseline = possible.copy()
        structural = np.zeros(len(i), bool)
        if same and (name == "pts_fg3m" or name.endswith("_pra")):
            first, second = (j, i) if name == "pts_fg3m" else (i, j)
            mult = 3 if "fg3m" in name else 1
            structural = mult * q["threshold"][first] >= q["threshold"][second]
            require(
                not np.any(good & structural & (q["y"][first] == 1) & (q["y"][second] == 0)),
                "incompatible outcomes",
            )
            possible = np.where(structural, q["midpoint"][first] - scores["both"], 0)
            baseline = np.where(structural, q["midpoint"][first] - scores["product"], 0)
        row = dict(
            event=q["event"][i],
            cut=cut,
            archive=q["archive"][i],
            pair=np.repeat(name, len(i)),
            group=np.repeat(group, len(i)),
            first_index=i,
            second_index=j,
            structural=structural,
            impossible=possible,
            original=baseline,
            **scores,
            **{"sports_" + k: v for k, v in sports.items()},
        )
        rows.append({k: v[good] for k, v in row.items()})
    return {k: np.concatenate([row[k] for row in rows]) for k in rows[0]}


def summarize(d, mask):
    _, first, ix = np.unique(d["event"][mask], return_index=True, return_inverse=True)
    cuts = d["cut"][mask][first]
    require(np.array_equal(cuts[ix], d["cut"][mask]), "cutoff mismatch")

    def average(k):
        return np.bincount(ix, weights=d[k][mask]) / np.bincount(ix)

    week = monday(cuts)
    result = {}
    for prefix in ("", "sports_"):
        for k, base in (("exact", "independent"), ("brier", "base")):
            result[prefix + k] = compare(week, average(prefix + base), average(prefix + k), 4)
    result.update(
        pairs=int(mask.sum()),
        games=len(first),
        means={k: float(average(k).mean()) for k in ("both", "product", "observed")},
    )
    return result


def report(d, same):
    full = np.ones(len(d["event"]), bool)
    result = {
        k: summarize(d, m)
        for k, m in dict(combined=full, prior=~d["archive"], recent=d["archive"]).items()
    }
    if same:
        independent = ~np.char.endswith(d["pair"], "_pra")
        result["no_pra"] = summarize(d, independent)
        result["disjoint"] = summarize(d, independent & (d["pair"] != "pts_fg3m"))
        s = d["structural"]
        result["structural"] = dict(
            n=int(s.sum()),
            **{k: float(d[k][s].mean()) if s.any() else None for k in ("impossible", "original")},
        )
    else:
        for k in ("team", "opponent"):
            result[k] = summarize(d, d["group"] == k)
    result["breakdown"] = {
        str(k): dict(
            n=int((d["pair"] == k).sum()),
            mean_delta=float((d["exact"] - d["independent"])[d["pair"] == k].mean()),
        )
        for k in np.unique(d["pair"])
    }
    return result


def main():
    os.environ["STATSEYE_OFFLINE"] = "1"
    d, pin = inputs()
    q = quotes(d, pin)
    table = surfaces(d, pin)
    results = {}
    for k, same in [("player", True), ("different", False)]:
        data = compute(q, table, same)
        results[k] = report(data, same)
        print(k, results[k]["combined"], flush=True)
    out = dict(
        results,
        source=checksum(HERE / "players.json"),
        scope=checksum(HERE / "quoted.md"),
        plan=checksum(HERE / "players.md"),
    )
    (ROOT / "quoted.json").write_text(
        json.dumps(out, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
