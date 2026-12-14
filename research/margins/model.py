"""Vectorized batch fit and scoring. No fitting dependency for serving."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from statseye.margin import MarginLaw

HERE = Path(__file__).parent
ROOT = Path(".data/margins")


def save(name, obj):
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / (name + ".json")).write_text(
        json.dumps(
            dict(obj, plan=checksum(HERE / "plan.md")), sort_keys=True, allow_nan=False, indent=2
        )
        + "\n"
    )


def density(law, location, *, conditional=False):
    x = np.asarray(location, dtype=float)
    require(np.all(np.abs(x) <= law.bound), "location outside support")
    k = np.asarray(law.support)
    logits = -0.5 * ((k - x[..., None]) / law.scale) ** 2
    if conditional:
        # Separate normalizers prevent losing all the mass on one side.
        for side in (slice(0, law.bound), slice(law.bound + 1, None)):
            logits[..., side] -= logits[..., side].max(-1, keepdims=True)
    else:
        if not law.weight(0):
            logits[..., law.bound] = -np.inf
        logits -= logits.max(-1, keepdims=True)
    mass = np.exp(logits)
    mass *= [law.weight(int(i)) for i in k]
    return mass / mass.sum(-1, keepdims=True)


def fit(base, locations, margins):
    """One observed-to-expected update with pooled tails and pseudo-counts."""
    x, y = np.asarray(locations), np.asarray(margins)
    require(x.ndim == 1 and x.shape == y.shape and len(y) > 0, "missing history")
    require(np.all((np.abs(y) <= base.bound) & (y == np.floor(y))), "invalid margins")
    require(base.weight(0) or not np.any(y == 0), "unexpected tie")
    cap = min(base.bound, int(np.ceil(3 * base.scale)))
    observed = np.bincount(np.minimum(np.abs(y).astype(int), cap), minlength=cap + 1)
    expected = np.bincount(np.minimum(np.abs(base.support), cap), weights=density(base, x).sum(0))
    correction = np.clip((observed + 5) / (expected + 5), 0.1, 10)
    return MarginLaw(
        base.scale, base.bound, tuple(float(w * base.weight(i)) for i, w in enumerate(correction))
    )


def compare(groups, baseline, alternative, family, strata=None):
    """Paired resampling of whole time clusters, stratified by season."""
    groups = np.asarray(groups)
    strata = np.zeros(len(groups)) if strata is None else np.asarray(strata)
    delta = np.asarray(alternative) - baseline
    require(
        delta.shape == groups.shape == strata.shape and len(delta) and np.isfinite(delta).all(),
        "bad pairs",
    )
    rng = np.random.default_rng(44045)
    draws = np.zeros((10000, 2))
    clusters = 0
    for season in np.unique(strata):
        use = strata == season
        _, ix = np.unique(groups[use], return_inverse=True)
        sums = np.column_stack([np.bincount(ix, weights=delta[use]), np.bincount(ix)])
        clusters += len(sums)
        draws += (
            rng.multinomial(len(sums), np.full(len(sums), 1 / len(sums)), size=len(draws)) @ sums
        )
    tail = 0.025 / family
    return dict(
        games=len(delta),
        clusters=clusters,
        base=float(np.mean(baseline)),
        model=float(np.mean(alternative)),
        delta=float(delta.mean()),
        interval=np.quantile(draws[:, 0] / draws[:, 1], [tail, 1 - tail]).tolist(),
    )
