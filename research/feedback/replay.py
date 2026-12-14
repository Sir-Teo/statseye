"""Prequential correction from errors made by the frozen W17 forecast procedure."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.arena.players import rps
from research.dispersion.calibration import Update, apply, moments
from research.dispersion.forecasts import cumulative, design, errors, original
from research.dynamic.state import DAY, histories
from research.frontier.counts import STATS5
from research.possessions.data import HERE as W17
from research.possessions.data import ROOT as P17
from research.possessions.fit import load
from research.possessions.players import adjust, context, original_panel
from research.redistribution.score import comparison
from research.walkforward.clock import blocks, monday

ROOT = Path(".data/feedback")
HERE = Path(__file__).parent
ALL = np.arange(13)
SPECS = dict(level=ALL[:1], player=ALL[:5], team=np.r_[0, 5:9], opponent=np.r_[0, 9:13], online=ALL)


def save(name, d):
    (ROOT / (name + ".json")).write_text(
        json.dumps(d, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


def features(d, miss, cut, release):
    """Average appearances once per game and side before updating club histories."""
    require(miss.shape == (len(cut), 2) and np.isfinite(miss).all(), "bad errors")
    _, ix, group = np.unique(
        np.column_stack((d["event"], d["team"])), axis=0, return_index=True, return_inverse=True
    )
    group = group.reshape(-1)
    require(
        np.array_equal(d["opponent"][ix[group]], d["opponent"])
        and (d["team"] != d["opponent"]).all(),
        "invalid opponent",
    )
    require(
        np.array_equal(cut[ix[group]], cut) and np.array_equal(d["ready"][ix[group]], d["ready"]),
        "inconsistent clock",
    )
    played = np.isfinite(release)
    n = np.bincount(group[played], minlength=len(ix))
    mean = np.zeros((len(ix), 2))
    np.add.at(mean, group[played], miss[played])
    mean /= np.maximum(1, n[:, None])
    ready = np.full(len(ix), np.inf)
    np.minimum.at(ready, group, release)
    require(np.array_equal(ready[group[played]], release[played]), "partial team release")

    def lag(keys):
        return histories(keys, cut[ix], ready, mean, alpha=(1.0, 0.2))[group]

    player = histories(d["pid"], cut, release, miss, alpha=(1.0, 0.2))
    return np.column_stack(
        (np.ones(len(group)), player, lag(d["team"][ix]), lag(d["opponent"][ix]))
    )


def online(cut, release, x, g, h, specs, minimum=5000):
    require(np.isfinite(x).all() and (x[:, 0] == 1).all(), "bad inputs")
    state = Update(x.shape[1])
    out = {k: np.zeros((len(x), 3)) for k in specs}
    beta = {}
    count = 0
    for ts, rows, added in blocks(cut, release):
        if len(added):
            require(release[added].max() <= ts, "late label")
            state.add(x[added], g[added], h[added])
            if state.n >= minimum:
                beta = {k: state.fit(cols, (0, 1)) for k, cols in specs.items()}
                count += 1
        for k, b in beta.items():
            out[k][rows, :2] = x[np.ix_(rows, specs[k])] @ b
    return out, count


def predict(d, pmf, j, clock="online", audit=False):
    g, h = moments(cumulative(pmf), d["y"][:, j])
    miss = errors(d, j, pmf)[:, :2]
    cut = monday(d["cut"]) if clock == "weekly" else d["cut"]
    release = np.where(
        d["y"][:, 0] > 0, d["ready"] + (2 * DAY if clock == "delayed" else 0), np.inf
    )
    x = features(d, miss, cut, release)
    specs = SPECS if clock == "online" and not audit else {clock: ALL}
    return online(cut, release, x, g, h, specs)


def run():
    ROOT.mkdir(exist_ok=True)
    d, a, index, base, risk = original_panel()
    p = load()
    z = context(p, d, "full")
    # Roster coverage can be one-sided. Take the opposing team from the schedule.
    gi = p["pg"][-len(z) :]
    away = p["club"][-len(z) :] % 2
    d["opponent"] = np.where(away, p["home"][gi], p["away"][gi])
    pin = json.loads((W17 / "players.json").read_text())
    require(checksum(P17 / "players.npz") == pin["score_file"], "W17 drift")
    with np.load(P17 / "players.npz") as file:
        ref = file["full"]
    scores = dict(W17=ref)
    counts = {}
    hashes = {}
    use = (d["year"] >= 2025) & (d["y"][:, 0] > 0)
    priced = d["year"] >= 2026
    end = int(np.datetime64("2026-01-12", "s").astype(int))
    prior = d["cut"] <= end
    pending = d["ready"] > end
    audit = {}
    for j, stat in enumerate(STATS5, 1):
        pmf = original(d, a, index, base, j, stat)
        f = cumulative(pmf)
        g, h = moments(f, d["y"][:, j])
        b, _ = design(d, risk, j, stat, pmf)
        coef = adjust(d, b, z, g, h, "base")["base"]
        pmf = apply(f, coef)
        require(
            np.allclose(rps(pmf[use], d["y"][use, j]), ref[use, j - 1], atol=1e-10, rtol=0),
            "W17 parity",
        )
        require(checksum(P17 / (stat + ".npz")) == pin["mass"][stat], "W17 hash")
        with np.load(P17 / (stat + ".npz")) as file:
            require(np.allclose(file["full"], pmf[priced], rtol=0, atol=1e-10), "W17 mass")
        params = {}
        for clock in ("online", "weekly", "delayed"):
            result, n = predict(d, pmf, j, clock)
            require(counts.setdefault(clock, n) == n, "clock mismatch")
            params.update(result)
        altered = dict(d, y=d["y"].copy())
        altered["y"][pending, j] += 9
        altered["y"][pending, 0] = np.where(d["y"][pending, 0] > 0, 0, 20)
        alt = predict(altered, pmf, j, audit=True)[0]["online"]
        require(np.array_equal(alt[prior], params["online"][prior]), "future influence")
        audit[stat] = int(np.any(abs(alt - params["online"]) > 1e-10, axis=1).sum())
        require(audit[stat] > 0, "ineffective stress")
        f = cumulative(pmf)
        for k, v in params.items():
            if k not in scores:
                scores[k] = np.full_like(ref, np.nan)
            mass = apply(f, v)
            scores[k][use, j - 1] = rps(mass[use], d["y"][use, j])
            if k == "online":
                path = ROOT / (stat + ".npz")
                np.savez(path, online=mass[priced])
                hashes[stat] = checksum(path)
            del mass
        print(stat, counts, audit[stat], flush=True)
        del pmf, f
    reports = {}
    for k, m in dict(
        primary=use & (d["year"] <= 2026),
        prior=use & (d["year"] == 2025),
        later=use & (d["year"] == 2026),
        partial=use & (d["year"] == 2027),
        news=use & (d["year"] <= 2026) & d["changed"],
    ).items():
        reports[k] = dict(
            n=int(m.sum()),
            **{key: comparison(d, scores, m, key, True) for key in ("W17", "online")},
        )
        print(k, {key: round(100 * v["delta"], 5) for key, v in reports[k]["W17"]["pairs"].items()})
    save(
        "replay",
        dict(
            plan=checksum(HERE / "plan.md"),
            W17=checksum(W17 / "players.json"),
            mass=hashes,
            updates=counts,
            prior=int(prior.sum()),
            pending=int((prior & pending).sum()),
            changes=audit,
            reports=reports,
        ),
    )


if __name__ == "__main__":
    run()
