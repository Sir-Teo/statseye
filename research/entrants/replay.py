"""Replay the historical and synthetic checks on complete calendar dates."""

import argparse
import json
from collections import Counter
from itertools import groupby
from math import fsum, isfinite
from pathlib import Path

from research.adaptive.simulation import league
from research.entrants.sources import History, america, original, soccer
from research.league_blend.replay import ReleaseBlend
from statseye import adapt, any_sport
from statseye.adaptive import Chances
from statseye.entrants import DebutForecasts, _adjust, _evidence

METHODS = ("quick", "adaptive", "blend", "debut", "no_peers", "no_opponent", "even_prior", "alone")


def alternatives(batch, game, components):
    base = components[2]
    p = batch(game, components)
    e = _evidence(batch._model, game, batch)
    if e is None:
        if p != base:
            raise ValueError("Unexpected adjustment")
        return p, None
    prior = batch._model._mix.profile.promoted_wins
    values = (
        *components,
        p,
        _adjust(base, e._replace(wins=0, losses=0), promoted_wins=prior),
        _adjust(base, e._replace(opponent_wins=0, opponent_losses=0), promoted_wins=prior),
        _adjust(base, e._replace(promoted=False)),
        Chances(*(max(0, 2 * a - b) for a, b in zip(p, base, strict=True))),
    )
    if any(v.draw != base.draw for v in values[3:]):
        raise ValueError("Draw probability changed")
    return p, (e, values)


def replay(history: History, *, model_type=ReleaseBlend):
    """Keep the study on its original release unless explicitly comparing another fit."""
    source, key, sport, rows, years = history
    model = model_type(sport=sport, promotion=sport in ("soccer", "handball"))
    rows = sorted(rows, key=lambda r: (r["date"], r["home"], r["away"]))
    events = []
    coverage = Counter()
    scored = []
    through = None
    for day, group in groupby(rows, key=lambda r: r["date"]):
        games = [
            any_sport.day_game(day, r, i)
            for i, r in enumerate(sorted(group, key=any_sport.day_order))
        ]
        batch = DebutForecasts(model)
        for g in games:
            year = int(g.contest.season)
            if year not in years:
                continue
            coverage[year] += 1
            if model.prior < 2 or model.draws == model.prior:
                continue
            if through >= day or model._adaptive._ready > g.contest.at:
                raise ValueError("Date or result release crossed the cutoff")
            parts = model.components(g.contest)
            p, result = alternatives(batch, g.contest, parts)
            predictions = result[1] if result else (*parts, p)
            if any(
                abs(fsum(x) - 1) > 1e-10 or not all(isfinite(z) and 0 <= z <= 1 for z in x)
                for x in predictions
            ):
                raise ValueError("Invalid outcome probabilities")
            y = 0 if g.margin > 0 else 2 if g.margin < 0 else 1
            few, many = sorted(model.counts[t] for t in any_sport.names(g.contest))
            if (few == 0 and many >= 5) != (result is not None):
                raise ValueError("Unexpected eligibility")
            if model.prior >= 20:
                scored.append((y, parts))
            if result:
                e, values = result
                events.append(
                    dict(
                        source=source,
                        league=key,
                        prior=model.prior,
                        year=year,
                        promoted=e.promoted,
                        peers=e.wins + e.losses,
                        outcome=y,
                        probabilities=values,
                    )
                )
        model.learn_day(games)
        through = day
    if model.prior != len(rows) or set(coverage) != years:
        raise ValueError("Incomplete history")
    import numpy as np

    from research.league_blend.report import scores

    if scored:
        y, p = zip(*scored, strict=True)
        means = scores(np.array(p), np.array(y)).mean(0).tolist()
    else:
        means = None
    return dict(
        source=source, league=key, coverage=coverage, games=len(scored), means=means, events=events
    )


def histories(args):
    yield from original(args.nba, args.nfl)
    yield from america(args.nfl)
    yield from soccer(args.soccer)
    for seed in range(2400, 2592):
        rows, _ = league(seed)
        yield History("synthetic", str(seed), "other", rows, {2020, 2021, 2022})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nba", type=Path, default=Path(".data/nba"))
    parser.add_argument("--nfl", type=Path, default=Path(".data/nfl.csv"))
    parser.add_argument("--soccer", type=Path, default=Path(".data"))
    parser.add_argument(
        "--out", type=Path, required=True, help="Private output, including probabilities"
    )
    args = parser.parse_args()
    adapt.AHEAD = 1
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with args.out.open("w") as out:
        for task in histories(args):
            result = replay(task)
            print(json.dumps(result, allow_nan=False), file=out, flush=True)
            print(
                task.source,
                task.league,
                min(task.years),
                result["games"],
                len(result["events"]),
                flush=True,
            )


if __name__ == "__main__":
    main()
