"""Paired evaluation of short team histories against v8. See openings.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import exp, log

import numpy as np

from statseye.adaptive import Chances, league_days
from statseye.gui.history import _outcome

from .data import blocks
from .records import season_check
from .report import scores
from .sports import SEASONS, VERSIONS, inputs

Baseline, Current = VERSIONS["v9"]
PRIMARY = {k: (SEASONS[k],) for k in ("nfl", "mlb", "nhl")}
EXTRA = {
    "mlb": ((2004, 2014, 2019),),
    "nhl": ((1970, 1970, 1979), (1999, 1999, 2003), (2005, 2005, 2015)),
}
DEV = {
    "mlb": ((2004, 2004, 2013), (2020, 2020, 2022)),
    "nhl": ((1980, 1980, 1991),),
    "nfl": ((1999, 1999, 2014),),
}


def trial(p, m, sport, profile):
    """Apply the proposed shift to the old probabilities, before any rest edge."""
    n = max(m.seen)
    if n >= 20 or m.margin_logit is None:
        return p
    if sport == "baseball":
        target, alpha = profile.edge * (not m.game.neutral), 0.70
    elif sport in ("ice-hockey", "american-football"):
        target, alpha = m.margin_logit, 0.60
    else:
        raise ValueError("Unregistered sport")
    z = log(p.home / p.away) - profile.rest * m.rest_edge
    delta = alpha * (1 - n / 20) * (target - z)
    win = p.home / (p.home + p.away * exp(-delta))
    return Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def compare(job):
    group, key, (first, cutoff, end), mode = job
    sport, seasons = inputs(key, first if mode == "continuous" else cutoff, end)
    width = {"restart": 1, "pairs": 2, "continuous": 0}[mode]
    rows = []
    for block in blocks(sorted(seasons), width):
        old, new = Baseline(sport=sport), Current(sport=sport)
        for year in block:
            days = defaultdict(list)
            for row in seasons[year]:
                days[row["date"]].append(row)
            for day in league_days(days):
                if (
                    year >= cutoff
                    and old.prior >= (20 if mode == "pairs" else 2)
                    and old.prior > old.draws
                ):
                    for g in day.games:
                        c = g.contest
                        q, a, before = old.components(c)
                        quick, adaptive, current = new.components(c)
                        m = old._match(c)
                        if (quick, adaptive) != (q, a) or before.draw != current.draw:
                            raise ValueError("Control changed")
                        proposed = trial(before, m, sport, old._mix.profile)
                        if key == "nfl":
                            if abs(proposed.home - current.home) > 1e-12:
                                raise ValueError("Implementation differs from trial")
                            after = current
                        else:
                            if before != current:
                                raise ValueError("Rejected trial changed application forecasts")
                            after = proposed
                        if (max(m.seen) >= 20 or m.margin_logit is None) and before != after:
                            raise ValueError("Later forecast changed")
                        rows.append(
                            (year, old.prior, max(m.seen), _outcome(g.margin), before, after)
                        )
                old.learn_day(day.games)
                new.learn_day(day.games)
    year, prior, many, y, p, q = map(np.asarray, zip(*rows, strict=True))
    pair = np.stack((p, q), axis=1)
    if not np.all(np.isfinite(pair)) or (pair < 0).any() or np.any(abs(pair.sum(2) - 1) > 1e-12):
        raise ValueError("Bad probabilities")
    return (
        (group, key, mode),
        np.column_stack((year, prior, many, np.any(p != q, axis=1))),
        scores(pair, y),
    )


def report(k, meta, v):
    year, prior, many, changed = meta.T

    def line(label, mask):
        if not mask.any():
            return
        data = v[mask]
        a, b = data.mean(0)
        print(
            *k,
            label,
            len(data),
            changed[mask].sum(),
            *(f"{x:.9f}" for x in (*a, *b)),
            (data[:, 1, 2] - data[:, 0, 2]).sum(),
        )

    line("all", year > 0)
    line("changed", changed == 1)
    if k[-1] == "restart":
        line("2-19", prior < 20)
        line("20-99", (20 <= prior) & (prior < 100))
        line("100+", prior >= 100)
        line("both-new", many < 5)
        improved, bounds = season_check(v, year)
        print(*k, "seasons improved", *improved, "intervals", *bounds.flat)
        for y in np.unique(year):
            line(y, year == y)
    old, new = v.mean(0)
    if k[-1] == "continuous":
        return (new[:2] <= old[:2]).all()
    return (new[:2] < old[:2]).all()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--check", action="store_true", help="Check the recorded decisions")
    args = parser.parse_args()
    sets = {"dev": DEV} if args.development else {"main": PRIMARY, "extra": EXTRA}
    jobs = [
        (group, key, span, mode)
        for group, samples in sets.items()
        for key, spans in samples.items()
        for span in spans
        for mode in ("restart", "pairs", "continuous")
    ]
    results = defaultdict(list)
    with ProcessPoolExecutor(args.workers) as pool:
        for k, meta, v in pool.map(compare, jobs):
            results[k].append((meta, v))
    passed = defaultdict(list)
    for k, values in results.items():
        meta, v = map(np.concatenate, zip(*values, strict=True))
        passed[k[1]].append(report(k, meta, v))
    decisions = {name: all(checks) for name, checks in passed.items()}
    for name, decision in decisions.items():
        print(name, "passed", decision)
    if not args.development:
        # The release archive starts a separate NFL history in partial 2026.
        # Show both scoring cutoffs outside the 2015–25 decision sample.
        for mode in ("restart", "pairs"):
            report(*compare(("archive", "nfl", (2026, 2026, 2026), mode)))
    if args.check:
        expected = {key: args.development or key == "nfl" for key in PRIMARY}
        if decisions != expected:
            parser.exit(1, f"Unexpected trial results {decisions}\n")


if __name__ == "__main__":
    main()
