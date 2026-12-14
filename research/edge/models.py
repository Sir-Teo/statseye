"""Joint normal count approximation and expanding trust models."""

import json

import numpy as np
from scipy.special import ndtr, ndtri

from research.arena.data import checksum, require
from research.frontier.grade import central
from research.tight.fetch import D1
from research.tight.fetch import ROOT as F1

STATS = ("pts", "reb", "ast", "pra")


def week_start(t):
    return ((t + 259200) // 604800) * 604800 - 259200


def reconcile(lines, q, width, scales, corr):
    # p=P(X>=k), continuous boundary k-0.5. The variance of PRA
    # includes the covariance of each pair of counts.
    total = np.sqrt(np.einsum("ij,jk,ik->i", scales, corr, scales))
    sd = np.column_stack((scales, total))
    loc = lines + sd * ndtri(q)
    direction = np.array([1.0, 1.0, 1.0, -1.0])
    error = loc @ direction
    variance = (sd * (0.01 + width)) ** 2
    shift = -error[:, None] * direction * variance / variance.sum(axis=1, keepdims=True)
    return ndtr((loc + shift - lines) / sd), loc + shift


def joint(d):
    # Use the full pregame ladder for sibling prices before participation filters.
    require(
        checksum(D1 / "quotes.json") == json.loads((D1 / "archive.json").read_text())["quotes"],
        "ladders",
    )
    quotes = central(json.loads((D1 / "quotes.json").read_text()))
    markets = {
        (g, p, stat, cut): (k - 0.5, mid, w)
        for g, p, stat, k, t, cut, _, w, age, mid in quotes
        if w <= 0.05 + 1e-12 and age <= 120
    }
    with np.load(D1 / "pmf.npz") as r:
        means = []
        scales = []
        for stat in STATS[:3]:
            pmf = r["opportunity_" + stat].astype(float)
            pmf /= pmf.sum(1, keepdims=True)
            bins = np.arange(pmf.shape[1])
            mu = pmf @ bins
            means.append(mu)
            scales.append(np.sqrt(np.maximum(pmf @ (bins**2) - mu**2, 0.25)))
        sd = np.column_stack(scales)
        outcomes = r["outcomes"]
        residual = (outcomes[:, 1:4] - np.column_stack(means)) / sd
        times = r["cut"]
        keys = list(zip(r["event"], r["player"], times, strict=True))
    idx = {
        (g, p, s, t): i
        for i, (g, p, s, t) in enumerate(
            zip(d["event"], d["pid"], d["stat"], d["cut"], strict=True)
        )
    }
    aligned = []
    rows = []
    for j, (g, p, t) in enumerate(keys):
        group = [(g, p, s, t) for s in STATS]
        if all(k in markets for k in group):
            aligned.append(j)
            rows.append([markets[k] for k in group])
    lines, q, w = np.array(rows).transpose(2, 0, 1)
    aligned = np.array(aligned)
    pred = d["midpoint"].copy()
    naive = pred.copy()
    covered = np.zeros(len(pred), bool)
    log = []
    boundaries = week_start(times[aligned])
    for start in np.unique(boundaries):
        past = (times + 45000 <= start) & (outcomes[:, 0] > 0)
        corr = np.corrcoef(residual[past].T) if past.sum() >= 100 else np.eye(3)
        log.append(dict(start=int(start), train=int(past.sum()), correlation=corr.tolist()))
        b = boundaries == start
        for target, c in [(pred, corr), (naive, np.eye(3))]:
            adjusted, loc = reconcile(lines[b], q[b], w[b], sd[aligned[b]], c)
            require(np.allclose(loc[:, :3].sum(axis=1), loc[:, 3]), "PRA identity")
            for j, prices in zip(aligned[b], adjusted, strict=True):
                g, p, t = keys[j]
                for s, v in zip(STATS, prices, strict=True):
                    if (g, p, s, t) in idx:
                        i = idx[g, p, s, t]
                        target[i] = v
                        covered[i] = True
    return pred, naive, covered, log


def trust(d, joint, recent, motion):
    q, p, w, age, y, t = (d[k] for k in ("midpoint", "opportunity", "width", "age", "y", "cut"))
    prior = week_start(t)
    gap = p - q
    context = np.column_stack(
        (
            np.ones(len(p)),
            *[d["stat"] == s for s in STATS],
            np.minimum(np.abs(gap) * 5, 1),
            np.minimum(w * 10, 1),
            age / 600,
            np.clip(motion[:, 0] * 10, -1, 1),
            motion[:, 5],
            recent,
        )
    )
    z = np.column_stack((gap[:, None] * context, (joint - q)[:, None] * context))
    state = np.array(
        [
            f"{s}-{int(a)}-{int(b)}"
            for s, a, b in zip(d["stat"], w <= 0.01 + 1e-12, np.abs(gap) > 0.1, strict=True)
        ]
    )
    out = {k: np.full(len(q), np.nan) for k in ("constant", "conditional", "regime")}
    log = []
    for start in np.unique(prior):
        if start < t.min() + 21 * 86400:
            continue
        train = t + 45000 <= start
        test = prior == start
        require(not np.any(train & test), "leakage")
        weight = np.clip((gap[train] @ (y - q)[train]) / (gap[train] @ gap[train] + 1), 0, 1)
        out["constant"][test] = q[test] + weight * gap[test]
        beta = np.linalg.solve(
            z[train].T @ z[train] + 10 * np.eye(z.shape[1]), z[train].T @ (y - q)[train]
        )
        out["conditional"][test] = np.clip(
            q[test] + np.clip(z[test] @ beta, -0.08, 0.08), 0.01, 0.99
        )
        options = dict(midpoint=q, independent=p, joint=joint)
        choices = {}
        for code in np.unique(state[test]):
            a = train & (state == code)
            b = test & (state == code)
            # Require enough examples and charge the alternatives a fixed
            # squared-error penalty before leaving the midpoint.
            losses = {
                k: float(np.sum((v[a] - y[a]) ** 2)) + 0.25 * (k != "midpoint")
                for k, v in options.items()
            }
            chosen = min(losses, key=losses.get) if a.sum() >= 100 else "midpoint"
            out["regime"][b] = options[chosen][b]
            choices[str(code)] = chosen
        log.append(
            dict(
                start=int(start),
                n=int(train.sum()),
                released=int(t[train].max() + 45000),
                constant=float(weight),
                conditional=beta.tolist(),
                choices=choices,
            )
        )
    return out, log


def forecasts(d, recent):
    joint_pred, naive, covered, corr = joint(d)
    with np.load(F1 / "history.npz") as h:
        require(np.array_equal(d["ticker"], h["ticker"]), "history")
        predictions, log = trust(d, joint_pred, recent, h["motion"])
    with np.load(F1 / "forecasts.npz") as prev:
        require(np.array_equal(d["ticker"], prev["ticker"]), "forecasts")
        predictions.update({k: prev[k] for k in ("d3", "width", "independent", "midpoint")})
    predictions.update(joint=joint_pred, uncorrelated=naive)
    return predictions, covered, dict(corr=corr, trust=log)
