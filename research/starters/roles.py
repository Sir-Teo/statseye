"""W50. Coherent starter probabilities at the W12 decision time."""

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logit

from research.arena.data import checksum, require
from research.arena.metrics import binary, losses
from research.stints.score import load
from research.walkforward.clock import monday
from statseye.roster import roster

from .audit import ROOT, compare, save

FIXED = ("fixed", "calibrated")


def calibrate(d, p, *, portable=False):
    yr, cut, ready, role, play = (d[k] for k in ("year", "cut", "ready", "role", "play"))
    use = yr >= 2024
    offset = logit(np.clip(p["raw_conditional"], 1e-6, 1 - 1e-6))
    effect = logit(np.clip(p["conditional"], 1e-6, 1 - 1e-6)) - offset
    x = np.column_stack(
        [
            np.ones(len(cut)),
            offset,
            effect,
            logit(play),
            offset * (1 - play),
            role[:, [0, 1, 2, 3, 4, 9]],
            d["changed"],
        ]
    ).astype(float)
    if portable:
        x = x[:, :-1].copy()
    require(np.isfinite(x[use]).all(), "nonfinite calibration")
    result = p["raw_conditional"].copy()
    fits = {}
    for y in (2025, 2026, 2027):
        test = yr == y
        tr = use & (yr < y) & (ready < cut[test].min()) & (d["y"][:, 0] > 0)
        z = x[tr]
        label = d["starter"][tr].astype(float)
        base = offset[tr]

        def objective(b, z=z, label=label, base=base):
            logit_p = base + z @ b
            loss = np.logaddexp(0, logit_p) - label * logit_p
            return loss.sum() + 10 * (b @ b), z.T @ (expit(logit_p) - label) + 20 * b

        fit = minimize(
            objective,
            np.zeros(z.shape[1]),
            jac=True,
            method="L-BFGS-B",
            options={"ftol": 1e-13, "maxiter": 300},
        )
        require(fit.success, "calibration failure")
        result[test] = expit(offset[test] + x[test] @ fit.x)
        fits[str(y)] = dict(
            n=len(z),
            through=float(max(ready[tr])),
            first=float(min(cut[test])),
            coef=fit.x.tolist(),
        )
    return result, fits


def predict(d, p):
    calibrated, fits = calibrate(d, p)
    mask = d["year"] >= 2024
    ix = np.flatnonzero(mask)
    ix = ix[np.argsort(d["club"][ix], kind="stable")]
    groups = np.split(ix, np.flatnonzero(np.diff(d["club"][ix])) + 1)
    names = ("joint", *FIXED)
    data = {k: np.zeros((len(mask), 3)) for k in names}
    outside = {k: [] for k in names}
    play = d["play"]
    for rows in groups:
        ids = d["pid"][rows].tolist()
        require(len(set(ids)) == len(ids), "duplicate candidate")
        for k in names:
            c = calibrated if k == "calibrated" else p["raw_conditional"]
            prior = {
                player: (float(play[i]), float(c[i])) for player, i in zip(ids, rows, strict=True)
            }
            out, missing = roster(prior, 5, unlisted=0.02, preserve_play=k != "joint")
            data[k][rows] = [(v.start, v.play, v.start_if_playing) for v in out.values()]
            if d["year"][rows[0]] in (2025, 2026):
                outside[k].append(missing)
    np.testing.assert_allclose(data["joint"][mask, 0], p["slots"][mask], atol=1e-11, rtol=0)
    np.testing.assert_allclose(data["joint"][mask, 2], p["conditional"][mask], atol=1e-11, rtol=0)
    for k in FIXED:
        np.testing.assert_allclose(data[k][mask, 1], play[mask], atol=1e-12, rtol=0)
    for v in data.values():
        require(
            np.all((v[:, 0] >= 0) & (v[:, 1] >= v[:, 0]) & (v[:, 1] <= 1 + 1e-12)), "invalid roles"
        )
    return data, dict(
        fits=fits,
        teams=len(outside["joint"]),
        unlisted={k: float(sum(v)) for k, v in outside.items()},
    )


def scores(d, p, data, mask):
    y = d["starter"][mask].astype(float)
    active = (d["y"][mask, 0] > 0).astype(float)
    yr = d["year"][mask]
    week = monday(d["cut"][mask])
    play = d["play"][mask]
    start = {k: p[k][mask] for k in ("independent", "slots")}
    start.update({k: v[mask, 0] for k, v in data.items()})
    probs = {k: (v[mask, 0], v[mask, 1]) for k, v in data.items()}
    probs["independent"] = start["independent"], play

    def categorical(s, a):
        q = np.where(y > 0, s, np.where(active > 0, a - s, 1 - a))
        return float(-np.log(np.maximum(q, 1e-12)).mean())

    pair = {}
    for k in (*FIXED, "play"):
        if k == "play":
            ref, candidate, actual = play, probs["joint"][1], active
        else:
            ref, candidate, actual = start["slots"], start[k], y
        pair[k] = dict(
            brier=compare(week, (ref - actual) ** 2, (candidate - actual) ** 2, 6, yr),
            log=compare(week, losses(ref, actual), losses(candidate, actual), 6, yr),
        )
    gap = start["slots"] - play
    return dict(
        n=len(y),
        events=len(set(d["event"][mask])),
        clubs=len(set(d["club"][mask])),
        observed_unlisted=int(len(set(d["club"][mask])) * 5 - y.sum()),
        conflicts=int((gap > 1e-9).sum()),
        maximum=float(gap.max()),
        above_01=int((gap > 0.01).sum()),
        starter={k: binary(v, y) for k, v in start.items()},
        role_log={k: categorical(s, a) for k, (s, a) in probs.items()},
        pairs=pair,
    )


def run():
    d, _, _, p = load()
    data, meta = predict(d, p)
    altered = d["starter"].copy()
    test = d["year"] == 2026
    pivot = d["cut"][test].min()
    changed = (d["ready"] > pivot) & (d["y"][:, 0] > 0)
    altered[changed] = ~altered[changed]
    orig, _ = calibrate(d, p)
    stress, _ = calibrate(dict(d, starter=altered), p)
    require(
        np.array_equal(orig[d["year"] <= 2026], stress[d["year"] <= 2026])
        and np.any(orig != stress),
        "future leakage",
    )
    groups = {
        "main": np.isin(d["year"], [2025, 2026]),
        **{str(t): d["year"] == t for t in (2025, 2026, 2027)},
    }
    result = {k: scores(d, p, data, m) for k, m in groups.items()}
    path = ROOT / "roles.npz"
    ROOT.mkdir(parents=True, exist_ok=True)
    np.savez(path, **data)
    save(
        "roles",
        dict(
            meta=meta,
            audit=dict(altered=int(changed.sum()), later=int((orig != stress).sum())),
            panel=checksum(path),
            scores=result,
        ),
    )
    print(result["main"], flush=True)
    for k, v in result.items():
        print(k, {name: round(val["brier"], 6) for name, val in v["starter"].items()}, flush=True)


if __name__ == "__main__":
    run()
