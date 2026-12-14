"""W178. Withhold each market and infer from the player's remaining prices."""

import json
from pathlib import Path

import numpy as np
from scipy.special import ndtri

from research.arena.data import checksum, require
from research.calibration.props import STATS
from research.calibration.props import inputs as sports
from research.combinations.source import write
from research.flow.features import mid, quotes, width
from research.joint.quoted import surfaces
from research.lateprops.archive import HERE as PREV
from research.lateprops.quotes import LEADS, decision, inputs
from statseye.conditioning import RelatedForecast, stabilize

ROOT = Path(".data/conditional")
HERE = Path(__file__).parent
KINDS = ("binary", "normal")
SETS = ("cross", "sibling", "all")
MODELS = tuple(k + "_" + s for k in KINDS for s in SETS)


def surface():
    a = surfaces(*sports())
    tables = np.zeros((len(a["cut"]), len(STATS), len(STATS), 6, 6))
    for i, k in enumerate(STATS):
        for j in range(i + 1, len(STATS)):
            v = a[k + "_" + STATS[j]]
            tables[:, i, j] = v
            tables[:, j, i] = v.transpose(0, 2, 1)
    z = np.arange(6) - 2.5
    corr = z @ tables @ z / (6 * (z @ z))
    corr[:, np.arange(len(STATS)), np.arange(len(STATS))] = 1.0
    return a["cut"], tables, np.stack([stabilize(r)[0] for r in corr])


def kernels(p, stat, density, corr):
    same = stat[:, None] == stat
    # Integral of each upper-tail indicator over every rank bin.
    parts = np.clip(6 * p[:, None] - np.arange(5, -1, -1), 0, 1) / 6
    pairs = density[stat[:, None], stat]
    joint = np.einsum("ik,ijkl,jl->ij", parts, pairs, parts)
    binary = np.where(same, np.minimum.outer(p, p), joint) - np.outer(p, p)
    z = ndtri(np.clip(p, 1e-8, 1 - 1e-8))
    g = np.exp(-0.5 * z * z) / np.sqrt(2 * np.pi)
    normal = np.outer(g, g) * (corr[stat[:, None], stat] + 0.25 * np.outer(z, z) * same)
    return dict(binary=RelatedForecast(p, binary), normal=RelatedForecast(p, normal))


def snapshot(bars, lead):
    end = 31 - lead
    require(end >= 3 and bars.shape[1] >= end, "late observation")
    b, age = quotes(bars[:, None, end - 3 : end])
    q = b[:, 0, -1]
    w = width(q)
    eligible = np.isfinite(w) & (w <= 0.050000001)
    price = np.where(eligible, mid(q), np.nan)
    var = np.where(eligible, np.maximum(1, w * 100) ** 2 * (1 + age[:, 0, -1]), 1.0)
    return price, var


def player_groups(tab):
    _, code = np.unique(np.column_stack((tab["event"], tab["pid"])), axis=0, return_inverse=True)
    ids = np.flatnonzero(tab["known"])
    ordered = ids[np.argsort(code[ids], kind="stable")]
    return np.split(ordered, np.flatnonzero(np.diff(code[ordered])) + 1)


def project(d, tab, bars, surfaces, lead, audit):
    price, var = snapshot(bars, lead)
    q0, v0 = snapshot(bars[:, : 31 - lead], lead)
    np.testing.assert_array_equal(q0, price)
    np.testing.assert_array_equal(v0, var)
    ix = d["index"]
    np.testing.assert_array_equal(price[ix], d["midpoint"])
    return recover(d, tab, price, var, surfaces, audit)


def recover(d, tab, price, var, surfaces, audit=False):
    ix = d["index"]
    time, tables, corr = surfaces
    ids = np.array([STATS.index(s) for s in tab["stat"]])
    use = np.zeros(len(price), bool)
    use[ix] = True
    out = {k: np.full(len(price), np.nan) for k in MODELS}
    counts = {k: np.zeros(len(price), int) for k in SETS}
    dropped = {k: [] for k in KINDS}
    checks = 0
    for rows in player_groups(tab):
        targets = use[rows]
        if not targets.any():
            continue
        stat = ids[rows]
        t = tab["t30"][rows[0]]
        j = np.searchsorted(time, t)
        require(time[j] == t and (tab["t30"][rows] == t).all(), "surface timing")
        same = stat[:, None] == stat
        masks = dict(cross=same, sibling=~same, all=np.zeros_like(same))
        p = tab["W24"][rows]
        q = price[rows]
        models = kernels(p, stat, tables[j], corr[j])
        for name, m in models.items():
            dropped[name].append(m.discarded)
        for group, mask in masks.items():
            block = mask | np.eye(len(stat), dtype=bool)
            counts[group][rows] = ((~block) & np.isfinite(q)).sum(1)
            for name, m in models.items():
                noise = var[rows] * (0.02 if name == "binary" else 0.01)
                pred = m.estimate(q, noise, exclude=mask)
                out[name + "_" + group][rows] = pred
                if audit:
                    original = m.covariance
                    # Every target is compared with a direct solve using only retained inputs.
                    for r in np.flatnonzero(targets):
                        keep = ~block[r] & np.isfinite(q)
                        v = p[r]
                        if keep.any():
                            k = original[keep][:, keep] + np.diag(noise[keep])
                            v += original[r, keep] @ np.linalg.solve(k, q[keep] - p[keep])
                        require(abs(np.clip(v, 0, 1) - pred[r]) < 1e-12, "target leaked")
                        checks += 1
                    # Change the entire excluded set including precision for one target in each group.
                    r = np.flatnonzero(targets)[0]
                    altered = m.estimate(
                        np.where(block[r], 0.999, q), np.where(block[r], 100.0, noise), exclude=mask
                    )
                    require(altered[r] == pred[r], "excluded value changed estimate")
    pred = {k: v[ix] for k, v in out.items()}
    for v in pred.values():
        require(np.array_equal(np.isfinite(v), d["known"]), "missing target")
    audit = dict(
        n=len(ix),
        known=int(d["known"].sum()),
        direct_checks=checks,
        references={k: int((v[ix] > 0).sum()) for k, v in counts.items()},
        psd={
            k: dict(players=len(v), affected=int((np.array(v) > 1e-10).sum()), max=max(v))
            for k, v in dropped.items()
        },
    )
    return pred, {k: v[ix] for k, v in counts.items()}, audit


def run():
    tab, a, bars = inputs()
    ROOT.mkdir(exist_ok=True, parents=True)
    s = surface()
    results = {}
    for lead in LEADS:
        d, _ = decision(a, tab, bars, lead)
        pred, counts, audit = project(d, tab, bars, s, lead, lead == 14)
        file = ROOT / f"recovered{lead}.npz"
        np.savez_compressed(file, ticker=d["ticker"], cut=d["cut"], **pred, **counts)
        results[str(lead)] = dict(audit=audit, file=checksum(file))
        print(lead, audit, flush=True)
    write(
        ROOT / "forecast.json",
        dict(
            plan=checksum(HERE / "plan.md"), source=checksum(PREV / "payout.json"), results=results
        ),
    )


def load(d, lead):
    pin = json.loads((HERE / "forecast.json").read_text())
    path = ROOT / f"recovered{lead}.npz"
    require(
        pin["plan"] == checksum(HERE / "plan.md")
        and pin["source"] == checksum(PREV / "payout.json")
        and pin["results"][str(lead)]["file"] == checksum(path),
        "forecast drift",
    )
    with np.load(path) as f:
        for k in ("cut", "ticker"):
            np.testing.assert_array_equal(f[k], d[k])
        return {k: f[k] for k in MODELS}, {k: f[k] for k in SETS}


if __name__ == "__main__":
    run()
