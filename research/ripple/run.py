"""W271–272 and W274. Freeze player and game forecasts, then score."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from statseye.nba_features import STATS

from .data import HERE, PLAN, ROOT, chances, inputs, winner
from .fit import games, peer_features, players, score


def attribution(y, p0, p1, m0, m1):
    """Split per-row squared error reduction equally across both switch orders."""
    before = (y - p0 * m0) ** 2
    own = (y - p1 * m0) ** 2
    peers = (y - p0 * m1) ** 2
    after = (y - p1 * m1) ** 2
    a = (before - own + peers - after) / 2
    b = (before - peers + own - after) / 2
    np.testing.assert_allclose(a + b, before - after, rtol=1e-11, atol=1e-11)
    return dict(own=a, peers=b, total=before - after)


def player_losses(a, arms, mu):
    loss = {}
    split = {}
    for i, stat in enumerate(STATS):
        y = a["y"][:, i]
        loss["conditional_" + stat] = {k: abs(v[:, i] - y) for k, v in mu.items()}
        loss["all_" + stat] = {
            k: (v[:, i] * arms.get(k, arms["W9"]) - y) ** 2 for k, v in mu.items()
        }
        split[stat] = attribution(
            y, arms["W9"], arms["combined"], mu["W9"][:, i], mu["combined"][:, i]
        )
    return loss, split


def game_losses(g, f):
    y = g["margin"] > 0
    p = {k: winner(v) for k, v in f.items()}
    return dict(
        log={k: -np.log(np.where(y, v, 1 - v)) for k, v in p.items()},
        brier={k: (y - v) ** 2 for k, v in p.items()},
        margin={k: abs(g["margin"] - v) for k, v in f.items()},
        line={k: abs(g["spread"] - v) for k, v in f.items()},
    )


def scenario(a, g, h, delay, saved):
    arms, use = chances(a, h, delay)
    _, first = np.unique(a["game"], return_index=True)
    guse = use[first]
    np.testing.assert_array_equal(guse[a["game"]], use)
    changed = arms["combined"].copy()
    _, rows = np.unique(a["group"], return_index=True)
    changed[rows] = 1 - changed[rows]
    x = peer_features(a, arms["combined"])
    alt = peer_features(a, changed)
    np.testing.assert_array_equal(x[rows], alt[rows])
    require(np.any(alt != x), "ineffective intervention")
    mu, pa = players(a, h, arms, delay)
    f, ga = games(a, g, arms, delay)
    if not delay:
        saved.update({h + "_" + k: v for k, v in mu.items()})
    pl, split = player_losses(a, arms, mu)
    gl = game_losses(g, f)
    results = {}
    for year in np.unique(g["year"]):
        m = use & (a["year"] == year)
        gm = guse & (g["year"] == year)
        s = score(a, pl, m)
        s["gains"] = {
            k: {name: v[m].mean() for name, v in values.items()} for k, values in split.items()
        }
        t = score(g, gl, gm)
        results[str(year)] = dict(players=s, games=t)
        print(h, delay, year, s["games"], s["gains"]["pts"], t["rows"]["log"]["means"], flush=True)
    return dict(results=results, player_audit=pa, game_audit=ga, interventions=len(rows))


def run():
    a, g = inputs()
    saved = {k: a[k] for k in ("event", "pid", "cut")}
    for delay in (0, 48):
        cases = {h: scenario(a, g, h, delay, saved) for h in ("30", "blind")}
        file = ROOT / "means.npz"
        if delay == 0:
            np.savez_compressed(file, **saved)
        write(
            ROOT / f"replay{delay}.json",
            dict(
                plan=PLAN,
                cases=cases,
                listing=checksum(HERE.parent / "availability/listing.json"),
                inputs=checksum(HERE.parent / "availability/data.json"),
                means=checksum(file) if not delay else None,
            ),
        )


if __name__ == "__main__":
    run()
