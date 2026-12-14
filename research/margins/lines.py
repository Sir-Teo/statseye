"""W47. Test previously issued probabilities at archive thresholds."""

import csv

import numpy as np

from research.arena.data import require
from research.universal.data import FIRST, NFL, football
from research.walkforward.clock import monday

from .condition import generate
from .model import HERE, ROOT, checksum, compare, save
from .transfer import law_for, team


def implied(american):
    odds = np.asarray(american, dtype=float)
    require((np.isfinite(odds) & (np.abs(odds) >= 100)).all(), "bad odds")
    return np.where(odds < 0, -odds / (100 - odds.clip(max=-100)), 100 / (100 + odds.clip(min=100)))


def settle(p, line):
    support = np.arange(p.shape[1]) - p.shape[1] // 2
    push = (p * (support == line[:, None])).sum(1)
    cover = (p * (support > line[:, None])).sum(1)
    require(np.all(push < 1), "always pushed")
    return push, cover / (1 - push)


def forecast(d):
    year, cut, ready, x, y, w = [d[k] for k in ("year", "cut", "ready", "x", "margin", "original")]
    models = {k: [] for k in ("flat", "learned", "empirical")}
    for season in np.unique(year[year >= FIRST[NFL]]):
        i = year == season
        past = (year < season) & (ready < cut[i].min())
        p, _ = generate(law_for(NFL), x[past], y[past], x[i], w[i])
        for k in models:
            models[k].append(p[k])
    return {k: np.concatenate(v) for k, v in models.items()}


def run():
    games = sorted(football(), key=lambda g: (g.tip, g.key))
    d = team(games)
    use = d["year"] >= FIRST[NFL]
    year, week, y = d["year"][use], monday(d["cut"][use]), d["margin"][use]
    p = forecast(d)
    with (ROOT.parent / "nfl.csv").open() as f:
        rows = {r["game_id"]: r for r in csv.DictReader(f)}
    prices = np.array(
        [
            [
                float(rows[g.key.event][k])
                for k in ("spread_line", "home_spread_odds", "away_spread_odds")
            ]
            for g in games
            if int(g.key.scope.season) >= FIRST[NFL]
        ]
    )
    line = prices[:, 0]
    require(
        np.array_equal(line, [g.expected for g in games if int(g.key.scope.season) >= FIRST[NFL]])
        and np.all(np.diff(year) >= 0)
        and np.all(2 * line == np.round(2 * line)),
        "threshold mismatch",
    )
    raw = implied(prices[:, 1:])
    market = raw[:, 0] / raw.sum(1)
    push, win = y == line, y > line
    integer = line == np.round(line)
    predictions = {k: settle(v, line) for k, v in p.items()}
    losses = {k: (q - win) ** 2 for k, (_, q) in predictions.items()}
    losses["market"] = (market - win) ** 2
    refunds = {k: (v - push) ** 2 for k, (v, _) in predictions.items()}

    def report(use):
        i = use & ~push
        j = use & integer
        return dict(
            games=int(use.sum()),
            pushes=int(push[use].sum()),
            decided=int(i.sum()),
            integers=int(j.sum()),
            cover={k: float(v[i].mean()) for k, v in losses.items()},
            push_brier={k: float(v[j].mean()) for k, v in refunds.items()} if j.any() else {},
            expected_pushes={k: float(v[use].sum()) for k, (v, _) in predictions.items()},
        )

    pairs = {
        k: compare(week[~push], losses[k][~push], losses["learned"][~push], 3, year[~push])
        for k in ("flat", "market")
    }
    pairs["push"] = compare(
        week[integer], refunds["flat"][integer], refunds["learned"][integer], 3, year[integer]
    )
    masks = dict(
        all=np.ones(len(y), bool), integer=integer, half=~integer, key=np.isin(abs(line), [3, 7])
    )
    masks.update({str(k): year == k for k in np.unique(year)})
    results = {k: report(v) for k, v in masks.items()}
    print(results["all"], results["key"], pairs)
    save("lines", dict(protocol=checksum(HERE / "lines.md"), pairs=pairs, reports=results))


if __name__ == "__main__":
    run()
