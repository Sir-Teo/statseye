"""Test possession matchups incrementally against the full W13 player calibration."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.players import rps
from research.dispersion.calibration import apply, moments, weekly
from research.dispersion.forecasts import cumulative, design, original
from research.dispersion.forecasts import load as original_panel
from research.dispersion.risk import HERE as W13
from research.dispersion.risk import ROOT as P13
from research.frontier.counts import STATS5
from research.redistribution.score import comparison

from .data import ROOT, save
from .fit import VARIANTS, features, load

NAMES = ("W13", "pace", "scoring", *VARIANTS)


def context(panel, d, name, ratings=None):
    offset = len(panel["pg"]) - len(d["pid"])
    ix = slice(offset, None)
    g = panel["pg"][ix]
    require(
        offset >= 0
        and np.array_equal(panel["event"][g], d["event"])
        and np.array_equal(panel["person"][panel["player"][ix]], d["pid"])
        and np.array_equal(panel["cut"][g], d["cut"]),
        "player calendar",
    )
    side = panel["club"][ix] % 2
    require(
        np.array_equal(d["team"], np.where(side, panel["away"][g], panel["home"][g])), "player side"
    )
    r = features(name) if ratings is None else ratings
    team = r["x"][g, side]
    other = r["x"][g, 1 - side]
    # Own effect, rest of team (remove projected self), opposing lineup. Each block
    # has four offensive and four defensive outcomes. Keep both teams' pace separately.
    individual = r["own"][ix]
    mates = team[:, :8] - panel["w"][ix, None] * individual
    return np.column_stack((team[:, 8], other[:, 8], individual, mates, other[:, :8]))


def adjust(d, base, z, gram, rhs, full):
    x = np.column_stack((base, z))
    n = base.shape[1]
    ix = np.arange(n)
    fitted = (0, 1, 2)
    specs = {full: (np.arange(x.shape[1]), fitted)}
    if full == "full":
        specs.update(
            W13=(ix, fitted),
            pace=(np.arange(n + 2), fitted),
            scoring=(np.r_[ix, n + np.array([2, 6, 10, 14, 18, 22])], fitted),
        )
    release = np.where(d["y"][:, 0] > 0, d["ready"], np.inf)
    return weekly(d["cut"], release, x, gram, rhs, specs)[0]


def compare(d, scores):
    main = np.isin(d["year"], [2025, 2026])
    masks = dict(
        primary=main,
        prior=d["year"] == 2025,
        later=d["year"] == 2026,
        partial=d["year"] == 2027,
        news=main & d["changed"],
    )
    reports = {}
    for label, mask in masks.items():
        m = mask & (d["y"][:, 0] > 0)
        avg = {k: v[m].mean(0) for k, v in scores.items()}
        require(all(np.isfinite(v).all() for v in avg.values()), "score missing")
        paired = comparison(d, scores, m, "W13", True)
        reports[label] = dict(
            n=int(m.sum()),
            games=len(set(d["event"][m])),
            vs_W13=paired,
            scores={k: v.tolist() for k, v in avg.items()},
        )
        print(label, {k: round(v["delta"] * 100, 5) for k, v in paired["pairs"].items()})

    def passes(name):
        def delta(label):
            return reports[label]["vs_W13"]["pairs"][name]["delta"]

        return (
            delta("primary") <= -0.001
            and reports["primary"]["vs_W13"]["pairs"][name]["simultaneous"][1] < 0
            and delta("prior") < 0
            and delta("later") < 0
            and delta("partial") <= 0.001
        )

    return reports, {k: passes(k) for k in NAMES[1:]}


def run():
    d, a, index, base, risk = original_panel()
    p = load()
    z = {k: context(p, d, k) for k in VARIANTS}
    pin = json.loads((W13 / "forecasts.json").read_text())
    require(checksum(P13 / "scores.npz") == pin["files"]["scores"], "W13 scores drift")
    with np.load(P13 / "scores.npz") as f:
        ref = f["full"]
    use = (d["year"] >= 2025) & (d["y"][:, 0] > 0)
    save_rows = d["year"] >= 2026
    scores = {k: np.full_like(ref, np.nan) for k in NAMES}
    files = {}
    end = int(np.datetime64("2026-01-12", "s").astype(int))
    prior = d["cut"] <= end
    pending = d["ready"] > end
    audit = {}
    for j, stat in enumerate(STATS5, 1):
        pmf = original(d, a, index, base, j, stat)
        cdf = cumulative(pmf)
        gram, rhs = moments(cdf, d["y"][:, j])
        x, _ = design(d, risk, j, stat, pmf)
        coeff = {}
        for name, v in z.items():
            coeff.update(adjust(d, x, v, gram, rhs, name))
        require(set(coeff) == set(NAMES), "variants")
        # Perturb even labels of games already forecast but still pending.
        altered = dict(d, y=d["y"].copy())
        altered["y"][pending, j] += 9
        xp, _ = design(altered, risk, j, stat, pmf)
        stress = adjust(
            altered,
            xp,
            np.where(prior[:, None], z["full"], 0),
            gram,
            np.where(pending[:, None], rhs + 9, rhs),
            "audit",
        )["audit"]
        require(
            np.allclose(stress[prior], coeff["full"][prior], atol=1e-10, rtol=0), "player leakage"
        )
        audit[stat] = int(np.any(abs(stress - coeff["full"]) > 1e-9, axis=1).sum())
        require(audit[stat] > 0, "ineffective stress")
        masses = {}
        for k in NAMES:
            for start in range(0, len(cdf), 8192):
                b = np.arange(start, min(start + 8192, len(cdf)))
                m = b[use[b]]
                if len(m):
                    scores[k][m, j - 1] = rps(apply(cdf[m], coeff[k][m]), d["y"][m, j])
            if k in ("W13", "full"):
                masses[k] = apply(cdf[save_rows], coeff[k][save_rows])
        require(
            np.allclose(scores["W13"][use, j - 1], ref[use, j - 1], rtol=0, atol=1e-10),
            "W13 RPS mismatch",
        )
        path = ROOT / (stat + ".npz")
        np.savez(path, **masses)
        files[stat] = checksum(path)
        print(stat, "matched W13", flush=True)
        del pmf, cdf, masses
    file = ROOT / "players.npz"
    np.savez(file, **scores)
    reports, gate = compare(d, scores)
    save(
        "players",
        dict(
            stats=STATS5,
            ratings=checksum(ROOT / "ratings.json"),
            score_file=checksum(file),
            mass=files,
            gate=gate,
            reports=reports,
            audit=dict(
                prior=int(prior.sum()), pending=int((prior & pending).sum()), later_changes=audit
            ),
        ),
    )


if __name__ == "__main__":
    run()
