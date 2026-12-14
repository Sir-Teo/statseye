"""Price-free team history and a separately scored historical-market variant."""

import json

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, require
from research.arena.metrics import intervals
from research.frontier.counts import get
from research.walkforward.longrun import predict, sample
from statseye.nba_features import ABSENCE

from .players import reference
from .state import HERE, ROOT, histories


def roster(game, x, n):
    share = sum(v * get(x, k.lower()) for k, v in ABSENCE.items())
    m = get(x, "role_min")
    exposure = get(x, "min_10")
    form = get(x, "recent_min") - m
    out = []
    for value in (
        share * m,
        share * m**2,
        share * m * get(x, "pts_rate"),
        (1 - share) * np.maximum(form, 0),
        (1 - share) * m * m,
        (1 - share) * get(x, "role_sd"),
        (1 - share) * (get(x, "gap") > 7) * exposure,
        (1 - share) * m * get(x, "pts_rate"),
        (1 - share) * m * get(x, "reb_rate"),
        (1 - share) * m * get(x, "ast_rate"),
    ):
        side = np.bincount(
            2 * game + get(x, "home").astype(int), weights=value, minlength=2 * n
        ).reshape(n, 2)
        out.extend([side[:, 1] - side[:, 0], side.sum(1)])
    return np.column_stack(out)


def team_memory(d, errors):
    n = len(errors)
    e = np.repeat(errors, 2, axis=0)
    e[1::2, 0] *= -1
    ids = np.column_stack((d["home"], d["away"])).ravel()
    ready = np.where(np.isfinite(errors).all(axis=1), d["ready"], np.inf)
    memory = histories(ids, np.repeat(d["cut"], 2), np.repeat(ready, 2), e)
    home, away = memory[::2], memory[1::2]
    return np.column_stack((home[:, ::2] - away[:, ::2], home[:, 1::2] + away[:, 1::2])).reshape(
        n, -1
    )


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    d = sample()
    t, ready = d["cut"], d["ready"]
    y = np.column_stack((d["margin"], d["total"]))
    offset = np.column_stack((np.zeros(len(t)), d["strength"][:, 0]))
    x = np.column_stack((d["gx"][:, :-1], d["bonus"], d["strength"][:, 1:]))
    base = reference("strong")
    hist = team_memory(d, y - base)
    changes = roster(d["pg"], d["px"], len(t))
    require(np.isfinite(hist).all() and np.isfinite(changes).all(), "invalid team history")
    total_rating = np.concatenate(
        [np.load(".data/frontier/team-" + k + ".npz")["features"][:, 5] for k in ("older", "nba")]
    )
    prices = np.column_stack((d["gx"][:, -1], total_rating))
    predictions = {"W1": base}
    for k, z in [
        ("memory", hist),
        ("roster", changes),
        ("combined", np.column_stack((hist, changes))),
        ("prices", prices),
        ("combined_prices", np.column_stack((hist, changes, prices))),
    ]:
        pred, stamp = predict(np.column_stack((x, z)), y - offset, t, ready)
        require((stamp <= t).all(), "late team fit")
        predictions[k] = pred + offset
    np.savez(ROOT / "games.npz", **predictions)
    use = (d["year"] >= 2018) & np.isfinite(ready)
    result = dict(
        plan=checksum(HERE / "plan.md"), n=int(use.sum()), forecast=checksum(ROOT / "games.npz")
    )
    for j, (name, close) in enumerate(
        [("margin", "spread"), ("total", "close_total"), ("win", "close")]
    ):
        values = {k: v[:, j] if j < 2 else ndtr(v[:, 0] / 13) for k, v in predictions.items()}

        def score(p, j=j):
            return abs(p - y[:, j]) if j < 2 else (p - (y[:, 0] > 0)) ** 2

        loss = {k: score(v) for k, v in values.items()}
        match = use & np.isfinite(d[close])
        years = d["year"]
        result[name] = dict(
            scores={k: float(e[use].mean()) for k, e in loss.items()},
            tests=intervals(
                years[use],
                t[use],
                loss["W1"][use],
                {k: v[use] for k, v in loss.items() if k != "W1"},
            ),
            matched=dict(
                n=int(match.sum()),
                market=float(score(d[close])[match].mean()),
                **{k: float(v[match].mean()) for k, v in loss.items()},
            ),
            seasons={
                str(s): {k: float(v[use & (years == s)].mean()) for k, v in loss.items()}
                for s in np.unique(years[use])
            },
        )
        print(name, result[name]["scores"])
    (ROOT / "games.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
