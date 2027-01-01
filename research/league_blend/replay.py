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
from statseye.football_ratings import CollegeRatings, CollegeScheduleRatings
from statseye.league_blend import Blend, _Adjustments

from .data import histories, season


class AflBalanceBlend(Blend):
    """Round v55, before baseball confidence used runs allowed at five-game intervals."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._runs_allowed = None


class CollegeGapsBlend(AflBalanceBlend):
    """Round v54, before Australian football used season home and away counts."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(afl_balance=False)


class HockeyConfidenceBlend(CollegeGapsBlend):
    """Round v53, before college football weighted short records by margin."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        if sport == "college-football":
            self._football = CollegeScheduleRatings()


class NflMondayBlend(HockeyConfidenceBlend):
    """Round v52, before scoring rates adjusted hockey win probabilities."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(hockey_confidence=False)


class TourExitsBlend(NflMondayBlend):
    """Round v51, before American football used recent Monday wins."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._monday = None


class OtherHistoryBlend(TourExitsBlend):
    """Round v50, before tennis confidence used run lengths before losses."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(tour_exits=False)


class OtherScheduleBlend(OtherHistoryBlend):
    """Round v49, before refining automatic draws using final winner odds."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(draw_totals=False)


class TourFollowBlend(OtherScheduleBlend):
    """Round v48, before adjusting Other winner odds for previous opponents."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._other_schedule = None


class TourRunsBlend(TourFollowBlend):
    """Round v47, before adjusting confidence using opponents' later records."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(tour_follow=False)


class TourFrequencyBlend(TourRunsBlend):
    """Round v46, before comparing the lengths of tennis runs at earlier wins."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(tour_runs=False)


class OtherPaceBlend(TourFrequencyBlend):
    """Round v45, before using the frequency of tennis returns after breaks."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(tour_frequency=False)


class SoccerSpreadBlend(OtherPaceBlend):
    """Round v44, before using team scoring for automatic draws in Other."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._other_scoring = None


class TourBalanceBlend(SoccerSpreadBlend):
    """Round v43, before adjusting soccer draws for squared margins."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._soccer_margins = None


class HockeyPaceBlend(TourBalanceBlend):
    """Round v42, before adjusting tennis confidence using both records."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(tour_balance=False)


class SoccerRolesBlend(HockeyPaceBlend):
    """Round v41, before using goal totals for automatic hockey draws."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._hockey_pace = None


class SoccerPaceBlend(SoccerRolesBlend):
    """Round v40, before allowing for one-sided soccer schedules."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._soccer_roles = None


class TourActivityBlend(SoccerPaceBlend):
    """Round v39, before adjusting soccer draws for relative scoring."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._soccer_pace = None
        self._mix.profile = self._mix.profile._replace(soccer_pace=False)


class TourBreaksBlend(TourActivityBlend):
    """Round v38, before using both tennis players' recent activity."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(tour_activity=False)


class HockeyLossesBlend(TourBreaksBlend):
    """Round v37, before adjusting tennis confidence after breaks."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(tour_breaks=False)


class BaseballScheduleBlend(HockeyLossesBlend):
    """Round v36, before counting heavy hockey losses."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._hockey = None


class BasketballAgreementBlend(BaseballScheduleBlend):
    """Round v35, before adjusting baseball records for opponent strength."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        if self._baseball is not None:
            self._baseball.use_schedule = False


class BasketballStandingsBlend(BasketballAgreementBlend):
    """Round v34, before varying home advantage with both teams' margins."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._venue = None


class NflExperienceBlend(BasketballStandingsBlend):
    """Round v33, before using basketball season win rates."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._standings = None


class CollegeHomeBlend(NflExperienceBlend):
    """Round v32, before the American football confidence adjustment."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._nfl = None


class TourLossesBlend(CollegeHomeBlend):
    """Round v31, before reducing home advantage after all-home college starts."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(college_home=False)


class BasketballGapsBlend(TourLossesBlend):
    """Round v30, before adjusting for quick returns after losses in tennis."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(tour_losses=False)


class AflMonthBlend(BasketballGapsBlend):
    """Round v29, before accounting for earlier basketball mismatches."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._gaps = None


class TourFieldBlend(AflMonthBlend):
    """Round v28, before the monthly AFL schedule adjustment."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._afl = None


class HockeyOddsBlend(TourFieldBlend):
    """Round v27, before the first-appearance adjustment for earlier tennis opponents."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(tour_field=False)


class AflDrawOddsBlend(HockeyOddsBlend):
    """Round v26, before using final win odds for hockey draws."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(hockey_odds=False)


class BaseballRecordsBlend(AflDrawOddsBlend):
    """Round v25, before using final win odds for Australian football draws."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(afl_draw_odds=False)


class HockeySplitBlend(BaseballRecordsBlend):
    """Round v24, before incorporating baseball season records."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._baseball = None


class SoccerHistoryBlend(HockeySplitBlend):
    """Round v23, before splitting excess draw probability in ice hockey."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(hockey_split=False)


class DrawOddsBlend(SoccerHistoryBlend):
    """Round v22, before adapting soccer win odds to both history lengths."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(soccer_history=False)


class TourRecordsBlend(DrawOddsBlend):
    """Round v21, before using the final winner odds for soccer draws."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(draw_odds=False)


class OpponentGapsBlend(TourRecordsBlend):
    """Round v20, before the short tennis record adjustment."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(tour_records=False)


class SurpriseBlend(OpponentGapsBlend):
    """Round v19, before timing the gaps in earlier tennis opponents' records."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(opponent_gaps=False)


class CollegeMixBlend(SurpriseBlend):
    """Round v18, before the basketball correction for earlier forecast errors."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._form = None


class CoverageBlend(CollegeMixBlend):
    """Round v17, before adjusting college confidence and the Quick weight."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(college_mix=False)


class WorkloadBlend(CoverageBlend):
    """Round v16, before checking earlier college visitors' game counts."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        if sport == "college-football":
            self._football = CollegeRatings()


class DrawHomeBlend(WorkloadBlend):
    """Round v15, before accounting for a week of close basketball games."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._workload = None


class BalanceBlend(DrawHomeBlend):
    """Round v14, before centering the soccer draw prior on home advantage."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(draw_home=False)


class WidthBlend(BalanceBlend):
    """Round v13, before the steeper soccer draw adjustment."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(draw_balance=False)


class SpacingBlend(WidthBlend):
    """Round v12, before the draw width and margin surprise adjustment."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(draw_width=False)


class MixtureBlend(SpacingBlend):
    """Round v11, before using the smallest winning margin for automatic draws."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(draw_spacing=False)


class UnknownBlend(MixtureBlend):
    """Round v10, before the decisive odds adjustment for Other."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(recalibration_weight=0.0)


class OpeningBlend(UnknownBlend):
    """Round v9, before inferring the draw rate for Other."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(infer_draw_rate=False)


class ConfidenceBlend(OpeningBlend):
    """Round v8, before American football's short-record margin adjustment."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(opening_margin=0.0)


class RecordBlend(ConfidenceBlend):
    """Round v7, before the tennis confidence adjustment."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(tour_confidence=False)


class OpponentBlend(RecordBlend):
    """Round v6, before promotion and basketball record changes."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._records = None
        self._mix.profile = self._mix.profile._replace(promoted_wins=4)


class DrawBlend(OpponentBlend):
    """Round v5, before the year of tennis opponent ratings."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(opposition=0.0)


class ScheduleBlend(DrawBlend):
    """Round v4, before stronger pooling of soccer draws."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._mix.profile = self._mix.profile._replace(draw_pool=0)


class MarginBlend(ScheduleBlend):
    """Round v3, before hockey rest, baseball's floor and recent tour opponents."""

    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self._tour = None
        self._mix.profile = self._mix.profile._replace(
            rest=0.25 if sport == "basketball" else 0.0, margin_floor=0.0
        )


class RestBlend(MarginBlend):
    """The previous Blend, including basketball rest but no margin or tour adjustment."""

    def _context(self, game, seen):
        return None, 0.0


class ReleaseBlend(RestBlend):
    """Reproduce the published 0.2.0 controls before the basketball adjustment."""

    def rest_edge(self, game):
        return 0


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
    def _draw(self, m, win, *, prior_games=32):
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


def compare(rows, sport, *, opening=False, recent=(), model_type=Blend):
    model = model_type(sport=sport, promotion=sport in {"soccer", "handball"})
    variants = [cls(sport, "auto") for cls in VARIANTS.values()]
    for variant in variants:
        variant.profile = model._mix.profile
        if isinstance(variant, _NoDrawPrior):
            variant.profile = variant.profile._replace(afl_draw_odds=False, hockey_odds=False)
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
    meta, p = compare(
        rows, sport, opening=args.mode == "opening", recent=recent, model_type=ReleaseBlend
    )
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
