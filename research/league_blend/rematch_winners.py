"""Check how often the previous winner won again. See basketball_rematches.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from statseye.adaptive import league_days
from statseye.any_sport import DAY, names
from statseye.gui.history import _outcome

from .basketball_rematches import Baseline, Trial
from .form import SPLIT
from .paired import Comparison, adjustment_slopes, changed_picks
from .report import scores
from .sports import inputs, paired_models


def previous_results(seasons, cutoff, restart):
    """Label rematches independently using the actual winner and venue on file."""
    prior = 0
    rows = []
    for year in sorted(seasons):
        if restart:
            prior = 0
        days = defaultdict(list)
        for row in seasons[year]:
            days[row["date"]].append(row)
        meetings = {}
        for day in league_days(days):
            today = {}
            for g in day.games:
                c = g.contest
                h, v = names(c)
                key = frozenset((h, v))
                if not g.margin or key in today:
                    raise ValueError("Expected one decisive meeting per date")
                if year >= cutoff and prior >= 2:
                    winner, venue = -1, 0
                    if key in meetings and not c.neutral:
                        when, host, team = meetings[key]
                        if 0 < c.at - when <= 60 * DAY:
                            winner = 0 if h == team else 2
                            if host is not None:
                                venue = 1 if h == host else -1
                    rows.append((_outcome(g.margin), winner, venue))
                today[key] = (c.at, None if c.neutral else h, h if g.margin > 0 else v)
            meetings.update(today)
            prior += len(day.games)
    return np.array(rows).T


def evaluate(job):
    key, restart, development = job
    first, cutoff, last = SPLIT[key]
    if development:
        cutoff, last = first, cutoff - 1
    sport, seasons = inputs(key, cutoff if restart else first, last)
    pair, y, _ = paired_models(sport, seasons, cutoff, restart, Baseline, Trial, check_inputs=True)
    actual, previous, venue = previous_results(seasons, cutoff, restart)
    if not np.array_equal(actual, y):
        raise ValueError("Unexpected rematch outcomes")
    return key, restart, development, pair, y, previous, venue


def summarize(results, key, restart, pair, y, previous, venue):
    """In a decisive rematch the only team marked down is the earlier winner."""
    delta = pair[:, 1, 0] - pair[:, 0, 0]
    affected = abs(delta) > 1e-12
    switched = changed_picks(pair)
    if (switched & ~affected).any() or (y == 1).any():
        raise ValueError("Unexpected pick change or draw")
    odds = np.log(pair[:, :, 0] / pair[:, :, 2])
    if not np.allclose(abs(odds[:, 1] - odds[:, 0]), 0.05 * affected, rtol=0, atol=1e-12):
        raise ValueError("Expected a single previous result per date")
    if not np.array_equal(previous[affected], np.where(delta[affected] < 0, 0, 2)):
        raise ValueError("Adjustment did not lower the previous winner's odds")
    chances = pair[np.arange(len(pair)), :, previous]
    values = scores(pair, y)
    slopes = adjustment_slopes(pair, y)
    results.add(key, restart, values)
    results.rows[-1].extend(["", "", "", *(f"{x:.9f}" for x in slopes.mean(0))])
    for label, mask in (
        ("affected", affected),
        ("switched", switched),
        ("held", affected & ~switched),
        ("same host", affected & (venue == 1)),
        ("new host", affected & (venue == -1)),
    ):
        if mask.any():
            results.add(f"{key} {label}", restart, values[mask])
            results.rows[-1].extend(
                [
                    *(f"{x:.9f}" for x in chances[mask].mean(0)),
                    f"{(previous[mask] == y[mask]).mean():.9f}",
                    *(f"{x:.9f}" for x in slopes[mask].mean(0)),
                ]
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    jobs = [
        (key, r, dev)
        for dev in (True, False)
        for key, (start, cutoff, _) in SPLIT.items()
        if not dev or start < cutoff
        for r in (True, False)
    ]
    results = Comparison()
    results.rows[0].extend(
        [
            "previous_base",
            "previous_trial",
            "previous_won",
            "brier_slope",
            "log_slope",
            "log_odds_slope",
        ]
    )
    with ProcessPoolExecutor(args.workers) as pool:
        for key, restart, dev, pair, y, previous, venue in pool.map(evaluate, jobs):
            summarize(
                results, key + (" development" if dev else ""), restart, pair, y, previous, venue
            )
    if args.check:
        results.check(__file__)
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
