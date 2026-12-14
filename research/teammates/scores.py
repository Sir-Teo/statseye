"""W219. Compare personal rates, projected lineups, and team score constraints."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.frontier.counts import context, threshold
from research.lateprops.grade import paired
from research.memory.data import load as memory
from research.memory.personal import saved as personal
from research.redistribution.score import combine
from research.teamplay.data import load
from research.teamplay.games import bridge, rosters, saved
from research.teamplay.players import losses, rates, scale, update

from .roles import HERE, ROOT

PAIRS = [
    ("combined", "personal"),
    ("combined", "W202"),
    ("combined", "base_team"),
    ("base_team", "base"),
    ("personal", "base"),
    ("lineup_team", "lineup"),
    ("lineup_team", "combined"),
    ("lineup", "personal"),
]


def calibrated(d):
    old, w4, m = memory()
    pin = json.loads((HERE / "roles.json").read_text())
    path = ROOT / "lineup.npz"
    require(
        pin["file"] == checksum(path)
        and pin["memory"] == checksum(HERE.parent / "memory/personal.json")
        and pin["plan"] == checksum(HERE / "plan.md"),
        "role input changed",
    )
    with np.load(path) as f:
        for k in ("event", "pid"):
            np.testing.assert_array_equal(f[k], old[k])
        means = dict(base=m["W166"], personal=personal(old)["personal"], lineup=f["projected"])
    idx = np.flatnonzero(old["year"] >= 2026)[d["position"]]
    for k in ("event", "pid", "team", "cut", "ready", "15", "30"):
        np.testing.assert_array_equal(old[k][idx], d[k])
    np.testing.assert_array_equal(old["y"][idx, :6], d["y"])
    a, pos, forecasts = combine(old, dict(W4=w4, **means))
    row = pos[idx]
    pg = a["pg"]
    year = a["year"][pg]
    cut = a["cut"][pg]
    end = a["ready"][pg]
    y = a["py"]
    forecasts.pop("W4")
    laws = {k: 0.01 * d["points"] for k in means}
    audit = {}
    for season in (2026, 2027):
        use = d["year"] == season
        test = row[use]
        boundary = cut[year == season].min()
        train = (year >= 2018) & (year < season) & (end < boundary) & (y[:, 0] > 0)
        require(
            end[train].max() < cut[test].min() and (year[test] == season).all(), "calibration clock"
        )
        inputs = context(a["px"][train], "pts"), context(a["px"][test], "pts")
        for k, v in forecasts.items():
            law = threshold(v[train, 1], v[test, 1], y[train, 1], inputs)
            laws[k][use, : law.shape[1]] += 0.99 * law
        audit[str(season)] = dict(
            train=int(train.sum()), latest=int(end[train].max()), first=int(cut[test].min())
        )
    for law in laws.values():
        np.testing.assert_allclose(law.sum(1), 1, atol=1e-12, rtol=0)
    return laws, audit


def constrain(ixs, d, t, prior, targets):
    chance = d["15"]
    out = np.empty_like(prior)
    play = np.empty_like(chance)
    error = 0.0
    for j, ix in enumerate(ixs):
        law = bridge(prior[ix], chance[ix], t["prior"][j])
        *parts, other = law.marginals(targets[j])
        out[ix], play[ix] = update(prior[ix], chance[ix], parts)
        mean = play[ix] @ (out[ix] @ np.arange(prior.shape[1])) + other @ np.arange(len(other))
        error = max(error, abs(mean - targets[j] @ np.arange(targets.shape[1])))
    require(error < 1e-8, "conservation failure")
    return (out, play), float(error)


def evaluate(d, models, pairs, mask):
    loss = losses(d, models)
    frame = dict(event=d["event"][mask], cut=d["cut"][mask] + 900)
    result = {}
    for name, values in loss.items():
        subset = {k: v[mask] for k, v in values.items()}
        result[name] = dict(
            means={k: np.nanmean(v) for k, v in subset.items()}, tests=paired(frame, subset, pairs)
        )
    return result


def run():
    g, d, t = load()
    laws, audit = calibrated(d)
    targets = saved(g)["team"]
    ixs = rosters(d)
    models = {k: (v, d["15"]) for k, v in laws.items()}
    shifted = scale(d["points"], rates(d["m30"], d["m15"]))
    checks = {}
    for k, prior in (
        ("W202", shifted),
        ("combined", laws["personal"]),
        ("base_team", laws["base"]),
        ("lineup_team", laws["lineup"]),
    ):
        models[k], checks[k] = constrain(ixs, d, t, prior, targets)
        print(k, checks[k], flush=True)
    ref = json.loads((HERE.parent / "teamplay/players.json").read_text())
    results = {}
    for year in (2026, 2027):
        key = str(year)
        r = results[key] = evaluate(d, models, PAIRS, d["year"] == year)
        for metric, values in r.items():
            expected = ref["results"][key + "_all"]["late"][metric]["means"]["late"]
            np.testing.assert_allclose(values["means"]["W202"], expected, atol=1e-12, rtol=0)
        print(year, r["rps"]["means"], flush=True)
    passed = all(
        r["rps"]["tests"]["combined_vs_" + k][group]["interval"][1] < 0
        for r in results.values()
        for k in ("personal", "W202")
        for group in ("week", "game")
    )
    path = ROOT / "scores.npz"
    arrays = {}
    for k in ("personal", "combined", "lineup_team", "W202"):
        use = slice(None) if k in ("personal", "combined") else d["year"] == 2027
        arrays[k] = models[k][0][use]
        arrays[k + "_play"] = models[k][1][use]
    np.savez_compressed(path, **arrays)
    write(
        ROOT / "scores.json",
        dict(
            roles=checksum(HERE / "roles.json"),
            reference=checksum(HERE.parent / "teamplay/players.json"),
            file=checksum(path),
            checks=checks,
            calibration=audit,
            results=results,
            passed=passed,
        ),
    )


def retrieve(recent=True):
    pin = json.loads((HERE / "scores.json").read_text())
    path = ROOT / "scores.npz"
    require(
        pin["file"] == checksum(path)
        and pin["roles"] == checksum(HERE / "roles.json")
        and pin["reference"] == checksum(HERE.parent / "teamplay/players.json"),
        "changed scores",
    )
    g, d, t = load()
    targets = saved(g)["team"]
    keep = d["year"] == 2027 if recent else np.ones(len(d["year"]), bool)
    models = {}
    with np.load(path) as f:
        for k in ("personal", "combined"):
            models[k] = (f[k][keep], f[k + "_play"][keep])
        if recent:
            for k in ("lineup_team", "W202"):
                models[k] = (f[k], f[k + "_play"])
    result = {k: v[keep] for k, v in d.items() if k != "points"}
    teams, result["club"] = np.unique(result["club"], return_inverse=True)
    return result, t["prior"][teams], targets[teams], models


if __name__ == "__main__":
    run()
