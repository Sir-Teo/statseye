"""Historical T−30 NBA what-if. Preserve projected minutes, revalue the game once."""

import argparse
import json
from datetime import UTC, datetime
from math import fsum

import numpy as np
from scipy.special import ndtr

from statseye_lab.allocation import Workload, allocate

from .counts import scale
from .data import load
from .games import align, estimate, reference, w15
from .transfer import protect


def override(ids, p, base, changes):
    if len(set(ids)) != len(ids) or not changes or not set(changes) <= set(ids):
        raise ValueError("need unique players and known overrides")
    roster = {
        k: Workload(changes.get(k, a), m, 48, protect(m))
        for k, a, m in zip(ids, p, base[:, 0], strict=True)
    }
    new = allocate(roster, fsum(p * base[:, 0]))
    a = np.array([v.participation for v in new.values()])
    m = np.array([v.conditional for v in new.values()])
    return a, scale(base, m)


def simulate(event, player, chance):
    d, _ = load()
    hit = np.flatnonzero((d["event"] == event) & (d["pid"] == player))
    if len(hit) != 1:
        raise ValueError("unknown candidate for event")
    ix = np.flatnonzero(d["club"] == d["club"][hit[0]])
    p = d["30"][ix]
    base = d["base"][ix]
    ids = d["pid"][ix]
    a, mu = override(ids, p, base, {player: chance})
    g, _, projected, boxes, overlaps, n, _, _ = w15.inputs()
    ref = reference(g)
    pg, side, rows = align(g, d, projected)
    i = pg[ix[0]]
    if i not in rows or not np.isfinite(ref["x"][i]).all() or d["year"][hit[0]] < 2025:
        raise ValueError("game outside W15 evaluation coverage")
    people, w = projected[i]
    altered = w.copy()
    volume = a * mu[:, 0]
    altered[np.searchsorted(rows[i], ix), 1] = side[ix] * volume / volume.sum()
    # Keep all other projections fixed. Only the requested event is read from this run.
    projected[i] = (people, altered)
    after, _ = estimate(g, ref["lagged"], projected, boxes, overlaps, n)
    np.testing.assert_array_equal(after[:i], ref["full"][:i])

    def summary(margin):
        return dict(home_margin=margin, home_win=ndtr(margin / 13))

    players = []
    for j, k in enumerate(ids):
        old = p[j] * base[j]
        new = a[j] * mu[j]
        players.append(
            dict(
                player=str(k),
                chance=[p[j], a[j]],
                expected_minutes=[old[0], new[0]],
                expected_points=[old[1], new[1]],
                delta_minutes=new[0] - old[0],
            )
        )
    return dict(
        event=event,
        as_of=datetime.fromtimestamp(g["cut"][i], UTC).isoformat(),
        home=str(g["home"][i]),
        away=str(g["away"][i]),
        team=str(d["team"][ix[0]]),
        overrides={player: chance},
        baseline=summary(ref["full"][i]),
        scenario=summary(after[i]),
        players=sorted(players, key=lambda r: -abs(r["delta_minutes"])),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", default="0022500260")
    parser.add_argument("--player", default="203999")
    parser.add_argument("--chance", type=float, default=0.0)
    args = parser.parse_args()
    print(json.dumps(simulate(**vars(args)), indent=2, allow_nan=False))
