"""W201–202. Recover individual outcomes after anchoring the team total."""

import numpy as np
from scipy.special import gammaln

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired

from .data import HERE, ROOT, load
from .games import bridge, rosters, saved

EARLY = ("raw", "team", "players", "half", "adaptive", "no_reserve")
LATE = ("raw", "team", "availability", "minutes", "late")


def rates(before, after):
    return np.clip(1 + 0.5 * (after - before) / np.maximum(8, before), 0.5, 1.5)


def scale(p, ratio):
    """Binomial thinning or independent Poisson addition with an overflow bin."""
    require(
        p.ndim == 2 and ratio.shape == (len(p),) and (ratio > 0).all() and np.isfinite(ratio).all(),
        "invalid rate",
    )
    result = p.copy()
    n = p.shape[1]
    grid = np.arange(n)
    i, j = np.tril_indices(n)
    f = gammaln(grid + 1)
    coef = f[i] - f[j] - f[i - j]
    smaller = np.flatnonzero(ratio < 1)
    for start in range(0, len(smaller), 128):
        ix = smaller[start : start + 128]
        r = ratio[ix, None]
        bins = np.exp(coef + j * np.log(r) + (i - j) * np.log1p(-r))
        weights = np.zeros((len(ix), n, n))
        weights[:, i, j] = bins
        result[ix] = np.einsum("ij,ijk->ik", p[ix], weights)
    for row in np.flatnonzero(ratio > 1):
        mu = (ratio[row] - 1) * (p[row] @ grid)
        if mu == 0:
            continue
        noise = np.exp(-mu + grid * np.log(mu) - f)
        v = np.convolve(p[row], noise)
        result[row] = v[:n]
        result[row, -1] += v[n:].sum() + max(0, 1 - noise.sum())
    require((result >= 0).all() and np.max(abs(result.sum(1) - 1)) < 1e-10, "invalid shifted mass")
    return result / result.sum(1, keepdims=True)


def update(matrix, prob, parts):
    """Preserve the conditional split between an absence and an active zero."""
    posterior = np.stack(parts)
    prior0 = 1 - prob + prob * matrix[:, 0]
    posterior[:, 0] *= np.divide(
        prob * matrix[:, 0], prior0, out=np.zeros_like(prob), where=prior0 > 0
    )
    chance = posterior.sum(1)
    require(((chance > 0) & (chance <= 1 + 1e-10)).all(), "invalid chance")
    return posterior / chance[:, None], np.minimum(chance, 1)


def recover(d, t, targets):
    m = d["points"]
    a = d["30"]
    b = d["15"]
    shifted = scale(m, rates(d["m30"], d["m15"]))
    models = dict(raw=(m, a), availability=(m, b), minutes=(shifted, b))
    for k in ("no_reserve", "late", *targets):
        models[k] = (np.empty_like(m), np.empty_like(a))
    residual = {}
    grid = np.arange(m.shape[1])
    expected = np.arange(targets["team"].shape[1])
    error = 0.0
    for j, ix in enumerate(rosters(d)):
        for names, p, chance, reserve in [
            (tuple(targets), m[ix], a[ix], t["prior"][j]),
            (("no_reserve",), m[ix], a[ix], np.ones(1)),
            (("late",), shifted[ix], b[ix], t["prior"][j]),
        ]:
            combined = bridge(p, chance, reserve)
            for name in names:
                target = targets.get(name, targets["team"])[j]
                *parts, other = combined.marginals(target)
                post, q = update(p, chance, parts)
                models[name][0][ix] = post
                models[name][1][ix] = q
                extra = other @ np.arange(len(other))
                residual.setdefault(name, []).append(extra)
                error = max(error, abs(q @ (post @ grid) + extra - target @ expected))
    require(error < 1e-8, "expectation mismatch")
    return models, dict(
        max_error=float(error), reserve={k: np.mean(v) for k, v in residual.items()}
    )


def losses(d, models):
    y = d["y"][:, 1].astype(int)
    active = d["y"][:, 0] > 0
    require((y == d["y"][:, 1]).all() and (y[~active] == 0).all(), "invalid points")
    loss = {k: {} for k in ("appearance", "rps", "exact", "conditional_rps", "conditional_exact")}
    for k, (mass, chance) in models.items():
        loss["appearance"][k] = (chance - active) ** 2
        for flag in (True, False):
            prefix = "conditional_" if flag else ""
            p = mass
            if not flag:
                p = mass * chance[:, None]
                p[:, 0] += 1 - chance
            exact = -np.log(p[np.arange(len(y)), y])
            rps = ((p.cumsum(1)[:, :-1] - (np.arange(p.shape[1] - 1) >= y[:, None])) ** 2).sum(1)
            require(np.isfinite(exact).all() and np.isfinite(rps).all(), "nonfinite error")
            loss[prefix + "rps"][k] = np.where(active | np.logical_not(flag), rps, np.nan)
            loss[prefix + "exact"][k] = np.where(active | np.logical_not(flag), exact, np.nan)
    return loss


def summary(d, loss, mask, late):
    names = LATE if late else EARLY
    pairs = [(k, "raw") for k in names if k != "raw"]
    if late:
        pairs += [
            ("minutes", "availability"),
            ("late", "availability"),
            ("late", "minutes"),
            ("late", "team"),
        ]
    else:
        pairs += [("team", "half"), ("team", "no_reserve")]
    report = dict(n=int(mask.sum()), played=int((mask & (d["y"][:, 0] > 0)).sum()))
    frame = dict(event=d["event"][mask], cut=d["cut"][mask] + (900 if late else 0))
    for metric, values in loss.items():
        selected = {k: values[k][mask] for k in names}
        report[metric] = dict(
            means={k: np.nanmean(v) for k, v in selected.items()},
            tests=paired(frame, selected, pairs),
        )
    return report


def run():
    g, d, t = load()
    targets = saved(g)
    models, audit = recover(d, t, targets)
    loss = losses(d, models)
    revisions = (d["status15"] != d["status30"]).any(1)
    news = np.bincount(d["club"], weights=revisions)[d["club"]] > 0
    results = {}
    for year in (2026, 2027):
        mask = d["year"] == year
        for name, group in [("all", mask), ("news", mask & news), ("stable", mask & ~news)]:
            if not group.any():
                continue
            r = results[str(year) + "_" + name] = {}
            for late in (False, True):
                r["late" if late else "early"] = summary(d, loss, group, late)
            print(year, name, r["early"]["n"], r["late"]["rps"]["means"], flush=True)
    mask = d["year"] == 2027
    path = ROOT / "recent.npz"
    np.savez_compressed(
        path,
        event=d["event"][mask],
        pid=d["pid"][mask],
        **{k: v[0][mask] for k, v in models.items()},
    )
    write(
        ROOT / "players.json",
        dict(
            file=checksum(path), games=checksum(HERE / "games.json"), audit=audit, results=results
        ),
    )
    print(audit)


if __name__ == "__main__":
    run()
