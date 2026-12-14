"""Paired error and concentration checks, with a shared clock for each game."""

import numpy as np

from research.edge.models import week_start
from research.linked.data import compare


def paired(d, loss, pairs):
    return compare(d, {k + "_vs_" + ref: (loss[ref], loss[k]) for k, ref in pairs})


def influence(d, delta):
    use = np.isfinite(delta)
    event = d["event"][use]
    weeks = week_start(d["cut"][use])
    values = delta[use]
    if not len(values):
        return dict(n=0)
    games, g = np.unique(event, return_inverse=True)
    by_game = np.bincount(g, weights=values)
    impact = int(np.argmax(abs(by_game)))
    other = g != impact
    return dict(
        n=len(values),
        games=len(games),
        delta=values.mean(),
        largest_game=str(games[impact]),
        without_largest=values[other].mean() if other.any() else None,
        weeks={
            str(int(w)): dict(n=int((weeks == w).sum()), delta=values[weeks == w].mean())
            for w in np.unique(weeks)
        },
    )


def slices(d):
    all_rows = np.ones(len(d["cut"]), bool)
    return dict(
        all=all_rows,
        own=d["own"],
        mate=d["mate"],
        other=d["known"] & ~(d["mate"] | d["own"]),
        unknown=~d["known"],
        fresh=d["age"] == 0,
        carried=d["age"] > 0,
        **{k: d["stat"] == k for k in np.unique(d["stat"])},
    )


def summarize(d, loss):
    results = {}
    for k, m in slices(d).items():
        results[k] = dict(
            n=int(m.sum()),
            games=len(set(d["event"][m])),
            played=int(d["played"][m].sum()),
            mse={
                name: v[m & np.isfinite(v)].mean() if np.isfinite(v[m]).any() else None
                for name, v in loss.items()
            },
        )
    return results
