"""W223. Blend two joint allocations using released scoring errors only."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.teamplay.games import bridge, rosters
from research.teamplay.players import update
from research.walkforward.clock import blocks

from .roles import HERE, ROOT
from .scores import evaluate, retrieve


def mix(a, b, w):
    """Mix joint active-count probabilities before recovering the conditional law."""
    pa, qa = a
    pb, qb = b
    chance = qa * (1 - w) + qb * w
    require((chance > 0).all(), "zero probability of playing")
    share = (w * qb / chance)[:, None]
    return pa * (1 - share) + pb * share, chance


def cdf(model):
    m, q = model
    return (1 - q[:, None]) + q[:, None] * m.cumsum(1)[:, :-1]


def fit(cut, ready, first, second, actual):
    """Sequential least squares on cumulative probabilities. Start equally weighted."""
    a = cdf(first)
    diff = cdf(second) - a
    y = actual[:, None] <= np.arange(a.shape[1])
    numer = (diff * (y - a)).sum(1)
    denom = (diff * diff).sum(1)
    weight = np.empty(len(cut))
    top, bot = 0.5, 1.0
    for _, ix, past in blocks(cut, ready):
        top += numer[past].sum()
        bot += denom[past].sum()
        weight[ix] = np.clip(top / bot, 0, 1)
    return weight


def run():
    d, reserve, _, models = retrieve(False)
    prior, p = d["15"], models["personal"][0]
    loose = (np.empty_like(p), np.empty_like(prior))
    for i, ix in enumerate(rosters(d)):
        b = bridge(p[ix], prior[ix], reserve[i])
        *parts, _ = b.marginals(b.prior)
        loose[0][ix], loose[1][ix] = update(p[ix], prior[ix], parts)
    strict = models["combined"]
    cut = d["cut"] + 900
    ready = d["ready"]
    y = d["y"][:, 1]
    w = fit(cut, ready, loose, strict, y)
    extra = fit(cut, ready + 48 * 3600, loose, strict, y)
    pivot = np.median(np.unique(cut))
    mutated = fit(cut, ready, loose, strict, np.where(ready > pivot, y + 15, y))
    np.testing.assert_array_equal(w[cut <= pivot], mutated[cut <= pivot])
    require((w != mutated).any(), "inactive label test")
    pred = dict(
        loose=loose,
        strict=strict,
        half=mix(loose, strict, np.full(len(y), 0.5)),
        learned=mix(loose, strict, w),
        delayed=mix(loose, strict, extra),
    )
    pairs = [(k, b) for k in ("learned", "half", "delayed") for b in ("loose", "strict")]
    pairs.append(("learned", "half"))
    results = {}
    for year in (2026, 2027):
        mask = d["year"] == year
        stats = evaluate(d, pred, pairs, mask)
        results[str(year)] = dict(mean_weight=w[mask].mean(), last=w[mask][-1], scores=stats)
        print(year, w[mask].mean(), stats["rps"]["means"], flush=True)
    write(
        ROOT / "blend.json",
        dict(
            scores=checksum(HERE / "scores.json"),
            results=results,
            early=int((cut <= pivot).sum()),
            changed=int((w != mutated).sum()),
        ),
    )


if __name__ == "__main__":
    run()
