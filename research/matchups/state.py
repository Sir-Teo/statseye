"""As-of opponent kernels over released errors, shared by all count targets."""

import json
from pathlib import Path

import numpy as np
from scipy.spatial.distance import cdist

from research.arena.data import checksum, require
from research.arena.players import rps
from research.dispersion.calibration import apply, moments
from research.dispersion.forecasts import cumulative, design, original
from research.dynamic.state import DAY
from research.frontier.counts import STATS5
from research.possessions.data import HERE as W17
from research.possessions.data import ROOT as P17
from research.possessions.fit import load
from research.possessions.players import adjust, context, original_panel

ROOT = Path(".data/matchups")
HERE = Path(__file__).parent
EXTRA = 2 * DAY
END = int(np.datetime64("2026-01-12", "s").astype(int))


def save(name, report):
    (ROOT / (name + ".json")).write_text(
        json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


def styles(mu):
    neutral = np.array([17.0, 6.5, 4.0, 2.0])
    require(np.isfinite(mu).all() and (mu >= 0).all(), "bad production")
    per36 = (36 * mu[:, 1:5] + 6 * neutral) / (mu[:, :1] + 6)
    return np.clip((per36 - neutral) / np.array([6.0, 3.0, 2.5, 1.5]), -3, 3)


def rotate(club, style):
    order = np.argsort(club, kind="stable")
    result = np.empty_like(style)
    for ids in np.split(order, np.flatnonzero(np.diff(club[order])) + 1):
        result[ids] = style[np.roll(ids, 1)]
    return result


def surprises(y, minutes, centers, sd):
    """Signed errors, then the same errors after allowance for minutes played."""
    error = y[:, 1:6] - centers
    adjusted = error - (y[:, :1] - minutes[:, None]) * centers / (minutes[:, None] + 2)
    return np.clip(np.stack([error / sd, adjusted / sd], axis=-1), -4, 4)


def pool(values, weight, prior):
    return weight @ values / (weight.sum(axis=1, keepdims=True) + prior)


def past(key, players, cut, release, style, values, *, defense, chunk=128):
    """Batch by team with an explicit availability mask on every query-label pair."""
    require(
        (cut < release).all() and np.isfinite(cut).all() and np.isfinite(style).all(),
        "bad clock or style",
    )
    require(np.isfinite(values[np.isfinite(release)]).all(), "missing released error")
    flat = values.reshape(len(cut), -1)
    out = np.zeros((len(cut), 3 if defense else 1, flat.shape[1]))
    for k in np.unique(key):
        rows = np.flatnonzero(key == k)
        old = rows[np.isfinite(release[rows])]
        if not len(old):
            continue
        past_errors = flat[old]
        for i in range(0, len(rows), chunk):
            test = rows[i : i + chunk]
            age = cut[test, None] - release[old]
            weights = np.where(age >= 0, np.exp2(-np.maximum(age, 0) / (60 * DAY)), 0.0)
            out[test, 0] = pool(past_errors, weights, 100.0)
            if defense:
                dist = cdist(style[test], style[old], "sqeuclidean")
                kernel = np.exp(-dist / 2)
                out[test, 1] = pool(past_errors, weights * kernel, 25.0)
                same = players[test, None] == players[old]
                out[test, 2] = pool(past_errors, weights * same, 2.0)
    return out.reshape(len(out), out.shape[1], *values.shape[1:])


def histories(d, centers, sd, style, lag=0, rotate_roles=False):
    release = np.where(d["y"][:, 0] > 0, d["ready"] + lag, np.inf)
    errors = surprises(d["y"], d["mu"][:, 0], centers, sd)
    args = (d["pid"], d["cut"], release, style, errors)
    opp = past(d["opponent"], *args, defense=True)
    if rotate_roles:
        return opp
    team = past(d["team"], *args, defense=False)
    return np.concatenate([team, opp], axis=1)


def prepare():
    ROOT.mkdir(exist_ok=True)
    d, a, index, base, risk = original_panel()
    p = load()
    z = context(p, d, "full")
    gi = p["pg"][-len(z) :]
    club = p["club"][-len(z) :]
    d["opponent"] = np.where(club % 2, p["home"][gi], p["away"][gi])
    require((d["team"] != d["opponent"]).all() and np.array_equal(gi, club // 2), "team mismatch")
    pin = json.loads((W17 / "players.json").read_text())
    require(checksum(P17 / "players.npz") == pin["score_file"], "W17 scores")
    with np.load(P17 / "players.npz") as f:
        scores = f["full"]
    m = (d["year"] >= 2025) & (d["y"][:, 0] > 0)
    centers = np.empty((len(z), 5))
    sd = np.empty_like(centers)
    paths = {}
    for j, stat in enumerate(STATS5, 1):
        pmf = original(d, a, index, base, j, stat)
        f = cumulative(pmf)
        g, h = moments(f, d["y"][:, j])
        b, _ = design(d, risk, j, stat, pmf)
        params = adjust(d, b, z, g, h, "reference")["reference"]
        mass = apply(f, params)
        require(
            np.allclose(rps(mass[m], d["y"][m, j]), scores[m, j - 1], rtol=0, atol=1e-10),
            "reference score",
        )
        path = P17 / (stat + ".npz")
        require(checksum(path) == pin["mass"][stat], "forecast drift")
        with np.load(path) as file:
            require(
                np.allclose(mass[d["year"] >= 2026], file["full"], atol=1e-10, rtol=0),
                "price parity",
            )
        v = np.arange(mass.shape[1])
        centers[:, j - 1] = mass @ v
        sd[:, j - 1] = np.sqrt(np.maximum(mass @ (v * v) - centers[:, j - 1] ** 2, 0.25))
        path = ROOT / (stat + "-base.npy")
        np.save(path, mass)
        paths[stat] = checksum(path)
        print(stat, flush=True)
        del pmf, f, mass
    style = styles(d["mu"][:, :5])
    rotated = rotate(club, style)
    main = histories(d, centers, sd, style)
    print("computed histories", flush=True)
    delayed = histories(d, centers, sd, style, EXTRA)
    alt = histories(d, centers, sd, rotated, rotate_roles=True)
    require(
        np.array_equal(main[:, 1], alt[:, 0]) and np.array_equal(main[:, 3], alt[:, 2]),
        "rotation altered baseline",
    )
    prior = d["cut"] <= END
    future = d["ready"] > END
    shift = d["y"].copy()
    shift[future, 0] = np.where(shift[future, 0] > 0, 0, 25)
    shift[future, 1:6] += 9
    stress = histories(dict(d, y=shift), centers, sd, style)
    # Matrix multiplication may differ by a few ulps with a different number of rows.
    require(np.allclose(main[prior], stress[prior], rtol=0, atol=1e-12), "future error in history")
    changed = int(np.any(np.abs(main - stress) > 1e-10, axis=(1, 2, 3)).sum())
    require(changed > 0, "ineffective audit")
    path = ROOT / "state.npz"
    np.savez(
        path,
        main=main,
        delayed=delayed,
        stress=stress,
        altered=shift,
        rotated=rotated,
        placebo=alt[:, 1],
        style=style,
        centers=centers,
        sd=sd,
        ratings=z[:, np.r_[1, 18:26]],
        scores=scores,
        **{k: d[k] for k in ("cut", "ready", "year", "event", "pid", "y", "changed")},
    )
    save(
        "state",
        dict(
            plan=checksum(HERE / "plan.md"),
            W17=checksum(W17 / "players.json"),
            bases=paths,
            file=checksum(path),
            audit=dict(
                prior=int(prior.sum()), pending=int((prior & future).sum()), changed=changed
            ),
        ),
    )


if __name__ == "__main__":
    prepare()
