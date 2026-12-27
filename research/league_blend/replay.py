"""Chronological paired scores. See README.md for the local input locations.

Run each history once. Keep the same Quick and Adaptive inputs for the five
component checks and keep independent state for all the variants.
"""

import argparse
import hashlib
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import groupby
from pathlib import Path

import numpy as np

from research.adaptive.simulation import league
from statseye import adapt, any_sport
from statseye.league_blend import Blend, _Adjustments

from .data import histories, season


class _NoCalibration(_Adjustments):
    def _calibrated(self, m, base):
        return base, base


class _NoEntrants(_Adjustments):
    def _newcomer(self, m):
        return 0.0


class _NoChanges(_Adjustments):
    def _change(self, m):
        return 0.0


class _QuickOnly(_Adjustments):
    def _weight(self, m):
        return 0.0


class _Equal(_Adjustments):
    def _weight(self, m):
        return 0.5


class _NoDrawPrior(_Adjustments):
    def _draw(self, m, win):
        w = self._weight(m)
        return (1 - w) * m.quick.draw + w * m.adaptive.draw


VARIANTS = {
    "no_calibration": _NoCalibration,
    "no_entrants": _NoEntrants,
    "no_changes": _NoChanges,
    "quick_only": _QuickOnly,
    "equal_weight": _Equal,
    "no_draw_prior": _NoDrawPrior,
}
METHODS = ("quick", "adaptive", "blend", *VARIANTS)
COLUMNS = ("year", "prior", "few", "many", "returning", "first_draw", "jump", "outcome")


def compare(rows, sport, *, opening=False, recent=()):
    model = Blend(sport=sport, promotion=sport in {"soccer", "handball"})
    variants = [cls(sport, "auto") for cls in VARIANTS.values()]
    seen = Counter()
    metadata, forecasts = [], []
    for day, group in groupby(sorted(rows, key=lambda r: r["date"]), lambda r: r["date"]):
        if opening and model.prior >= 100:
            break
        games = [
            any_sport.day_game(day, row, i)
            for i, row in enumerate(sorted(group, key=any_sport.day_order))
        ]
        batch = []
        if model.prior >= 2 and model.prior > model.draws:
            for g in games:
                m = model._match(g.contest)
                batch.append((m, g.margin))
                if not opening and m.prior < 20:
                    continue
                names = any_sport.names(g.contest)
                year = int(g.contest.season)
                returning = any(
                    seen[year, side] < 5 and seen[year, side] < count
                    for side, count in zip(names, m.seen, strict=True)
                )
                outcome = 0 if g.margin > 0 else 2 if g.margin < 0 else 1
                metadata.append(
                    (
                        year,
                        m.prior,
                        *sorted(m.seen),
                        returning,
                        not m.draws and outcome == 1,
                        any((day, t) in recent for t in names),
                        outcome,
                    )
                )
                ps = (
                    m.quick,
                    m.adaptive,
                    model._mix.forecast(m),
                    *(v.forecast(m) for v in variants),
                )
                forecasts.append(ps)
        for variant in variants:
            variant.learn_day(batch)
        model.learn_day(games)
        for g in games:
            seen.update((int(g.contest.season), t) for t in any_sport.names(g.contest))
    p = np.asarray(forecasts)
    if not (
        p.shape == (len(metadata), len(METHODS), 3)
        and np.isfinite(p).all()
        and p.min() >= 0
        and p.max() <= 1
        and np.max(abs(p.sum(axis=2) - 1)) < 1e-10
    ):
        raise ValueError("Incomplete or invalid probabilities")
    if not opening and model.prior != len(rows):
        raise ValueError("Input count mismatch")
    return np.asarray(metadata, dtype=np.int64), p


def compute(job):
    args, key, sport, years = job
    now = time.monotonic()
    adapt.AHEAD = 1
    manifest = {}
    recent = set()
    if sport == "other":
        rows, recent = league(years[0])
    else:
        rows = []
        for year in years:
            records = sorted(
                season(key, year, args.nba, args.nfl),
                key=lambda r: (r["date"], r["home"], r["away"]),
            )
            if not records or any(int(r["season"]) != year for r in records):
                raise ValueError(f"Invalid season in {key} {year}")
            manifest[str(year)] = {
                "input": len(records),
                "sha256": hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest(),
            }
            rows.extend(records)
    meta, p = compare(rows, sport, opening=args.mode == "opening", recent=recent)
    name = f"{key}-{years[0]}-{years[-1]}"
    dest = args.out / args.mode / name
    np.savez(dest, meta=meta, p=p)
    Path(str(dest) + ".json").write_text(
        json.dumps(
            dict(
                sport=sport,
                league=key,
                years=years,
                manifest=manifest,
                methods=METHODS,
                columns=COLUMNS,
                count=len(meta),
                inputs=len(rows),
            ),
            sort_keys=True,
        )
    )
    print(args.mode, name, len(meta), round(time.monotonic() - now, 2), flush=True)


def jobs(mode):
    if mode in ("simulation", "fresh"):
        seeds = range(1200, 1392) if mode == "fresh" else [*range(48), *range(600, 648)]
        return [("seed", "other", [seed]) for seed in seeds]
    return sorted(
        histories(mode),
        key=lambda h: len(h[2]) * {"mlb": 8, "nba": 5, "nhl": 4}.get(h[0], 1),
        reverse=True,
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("opening", "pairs", "continuous", "simulation", "fresh"))
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--nba", type=Path, default=Path(".data/nba"))
    cli.add_argument("--nfl", type=Path, help="Optional nfl.csv matching research/trials.sha256")
    cli.add_argument("--workers", type=int, default=1)
    args = cli.parse_args()
    (args.out / args.mode).mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(args.workers) as pool:
        list(pool.map(compute, [(args, *job) for job in jobs(args.mode)]))


if __name__ == "__main__":
    main()
