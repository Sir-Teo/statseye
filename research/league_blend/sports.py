"""Paired historical check of Blend, with independent fits for both versions.

Run from the project root with local archives. No downloads or per-game exports.
"""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
from pathlib import Path

import numpy as np

from research.owned.data import LEAGUES
from research.universal import tour
from statseye.adaptive import league_days
from statseye.gui.history import _outcome
from statseye.league_blend import Blend

from .data import season
from .replay import (
    AflBalanceBlend,
    AflDrawOddsBlend,
    AflMonthBlend,
    BalanceBlend,
    BaseballRecordsBlend,
    BaseballScheduleBlend,
    BasketballAgreementBlend,
    BasketballGapsBlend,
    BasketballStandingsBlend,
    CollegeGapsBlend,
    CollegeHomeBlend,
    CollegeMixBlend,
    ConfidenceBlend,
    CoverageBlend,
    DrawBlend,
    DrawHomeBlend,
    DrawOddsBlend,
    HockeyConfidenceBlend,
    HockeyLossesBlend,
    HockeyOddsBlend,
    HockeyPaceBlend,
    HockeySplitBlend,
    MarginBlend,
    MixtureBlend,
    NflExperienceBlend,
    NflMondayBlend,
    OpeningBlend,
    OpponentBlend,
    OpponentGapsBlend,
    OtherHistoryBlend,
    OtherPaceBlend,
    OtherScheduleBlend,
    RecordBlend,
    RestBlend,
    ScheduleBlend,
    SoccerHistoryBlend,
    SoccerPaceBlend,
    SoccerRolesBlend,
    SoccerSpreadBlend,
    SpacingBlend,
    SurpriseBlend,
    TourActivityBlend,
    TourBalanceBlend,
    TourBreaksBlend,
    TourExitsBlend,
    TourFieldBlend,
    TourFollowBlend,
    TourFrequencyBlend,
    TourLossesBlend,
    TourRecordsBlend,
    TourRunsBlend,
    UnknownBlend,
    WidthBlend,
    WorkloadBlend,
)
from .report import scores
from .rest import earlier

# First development season, first evaluation season, final evaluation season.
SEASONS = {
    "nfl": (1999, 2015, 2025),
    "en.1": (2010, 2019, 2024),
    "de.1": (2010, 2019, 2024),
    "afl": (2008, 2018, 2024),
    "hbl": (2010, 2013, 2015),
    "nhl": (1980, 1992, 1998),
    "mlb": (2020, 2023, 2025),
    "nba_recent": (2017, 2023, 2026),
    "atp": (2025, 2026, 2026),
    "wta": (2025, 2026, 2026),
}


def inputs(league, first, last):
    if league in tour.TOURS:
        by_year = defaultdict(list)
        for q, result, *_ in tour.read(league):
            if not result.outcome:
                continue
            home, away = q.data["participants"]
            # The archived question is issued 30 minutes before the match.
            day = (q.at + timedelta(minutes=30)).date()
            year = int(q.key.scope.season)
            if not first <= year <= last:
                continue
            by_year[year].append(
                dict(
                    date=day.isoformat(),
                    season=str(year),
                    home=home,
                    away=away,
                    neutral="1",
                    home_score=int(result.outcome == "home"),
                    away_score=int(result.outcome == "away"),
                )
            )
        return "tennis", by_year
    sport = (
        "basketball" if league == "nba_recent" else LEAGUES[league].sport.lower().replace(" ", "-")
    )
    return sport, {
        y: earlier(Path(".data/arena/earlier"), y)
        if league == "nba_recent" and y < 2022
        else season(league, y, Path(".data/nba"), Path(".data/nfl.csv"))
        for y in range(first, last + 1)
    }


VERSIONS = {
    "v3": (RestBlend, MarginBlend),
    "v4": (MarginBlend, ScheduleBlend),
    "v5": (ScheduleBlend, DrawBlend),
    "v6": (DrawBlend, OpponentBlend),
    "v7": (OpponentBlend, RecordBlend),
    "v8": (RecordBlend, ConfidenceBlend),
    "v9": (ConfidenceBlend, OpeningBlend),
    "v10": (OpeningBlend, UnknownBlend),
    "v11": (UnknownBlend, MixtureBlend),
    "v12": (MixtureBlend, SpacingBlend),
    "v13": (SpacingBlend, WidthBlend),
    "v14": (WidthBlend, BalanceBlend),
    "v15": (BalanceBlend, DrawHomeBlend),
    "v16": (DrawHomeBlend, WorkloadBlend),
    "v17": (WorkloadBlend, CoverageBlend),
    "v18": (CoverageBlend, CollegeMixBlend),
    "v19": (CollegeMixBlend, SurpriseBlend),
    "v20": (SurpriseBlend, OpponentGapsBlend),
    "v21": (OpponentGapsBlend, TourRecordsBlend),
    "v22": (TourRecordsBlend, DrawOddsBlend),
    "v23": (DrawOddsBlend, SoccerHistoryBlend),
    "v24": (SoccerHistoryBlend, HockeySplitBlend),
    "v25": (HockeySplitBlend, BaseballRecordsBlend),
    "v26": (BaseballRecordsBlend, AflDrawOddsBlend),
    "v27": (AflDrawOddsBlend, HockeyOddsBlend),
    "v28": (HockeyOddsBlend, TourFieldBlend),
    "v29": (TourFieldBlend, AflMonthBlend),
    "v30": (AflMonthBlend, BasketballGapsBlend),
    "v31": (BasketballGapsBlend, TourLossesBlend),
    "v32": (TourLossesBlend, CollegeHomeBlend),
    "v33": (CollegeHomeBlend, NflExperienceBlend),
    "v34": (NflExperienceBlend, BasketballStandingsBlend),
    "v35": (BasketballStandingsBlend, BasketballAgreementBlend),
    "v36": (BasketballAgreementBlend, BaseballScheduleBlend),
    "v37": (BaseballScheduleBlend, HockeyLossesBlend),
    "v38": (HockeyLossesBlend, TourBreaksBlend),
    "v39": (TourBreaksBlend, TourActivityBlend),
    "v40": (TourActivityBlend, SoccerPaceBlend),
    "v41": (SoccerPaceBlend, SoccerRolesBlend),
    "v42": (SoccerRolesBlend, HockeyPaceBlend),
    "v43": (HockeyPaceBlend, TourBalanceBlend),
    "v44": (TourBalanceBlend, SoccerSpreadBlend),
    "v45": (SoccerSpreadBlend, OtherPaceBlend),
    "v46": (OtherPaceBlend, TourFrequencyBlend),
    "v47": (TourFrequencyBlend, TourRunsBlend),
    "v48": (TourRunsBlend, TourFollowBlend),
    "v49": (TourFollowBlend, OtherScheduleBlend),
    "v50": (OtherScheduleBlend, OtherHistoryBlend),
    "v51": (OtherHistoryBlend, TourExitsBlend),
    "v52": (TourExitsBlend, NflMondayBlend),
    "v53": (NflMondayBlend, HockeyConfidenceBlend),
    "v54": (HockeyConfidenceBlend, CollegeGapsBlend),
    "v55": (CollegeGapsBlend, AflBalanceBlend),
    "v56": (AflBalanceBlend, Blend),
}


def paired(sport, seasons, cutoff, restart, *, version="v56"):
    """Return aligned forecasts and results, with each model fit independently."""
    p, y, _ = paired_models(
        sport,
        seasons,
        cutoff,
        restart,
        *VERSIONS[version],
        check_inputs=version
        in (
            "v19",
            "v20",
            "v21",
            "v22",
            "v23",
            "v24",
            "v25",
            "v26",
            "v27",
            "v28",
            "v29",
            "v30",
            "v31",
            "v32",
            "v33",
            "v34",
            "v35",
            "v36",
            "v37",
            "v38",
            "v39",
            "v40",
            "v41",
            "v42",
            "v43",
            "v44",
            "v45",
            "v46",
            "v47",
            "v48",
            "v49",
            "v50",
            "v51",
            "v52",
            "v53",
            "v54",
            "v55",
            "v56",
        ),
        preserve_gap=(version, sport) == ("v24", "ice-hockey"),
        draw_change=(version, sport)
        in {
            ("v5", "soccer"),
            ("v10", "other"),
            ("v12", "other"),
            ("v13", "other"),
            ("v45", "other"),
            ("v50", "other"),
            ("v14", "soccer"),
            ("v15", "soccer"),
            ("v22", "soccer"),
            ("v40", "soccer"),
            ("v44", "soccer"),
            ("v26", "australian-football"),
            ("v27", "ice-hockey"),
            ("v42", "ice-hockey"),
        },
    )
    if (
        version in ("v17", "v18")
        and sport != "college-football"
        and not np.array_equal(p[:, 0], p[:, 1])
    ):
        raise ValueError("College change affected another sport")
    if version == "v19" and sport != "basketball" and not np.array_equal(p[:, 0], p[:, 1]):
        raise ValueError("Basketball change affected another sport")
    affected = {
        "v20": "tennis",
        "v21": "tennis",
        "v22": "soccer",
        "v23": "soccer",
        "v24": "ice-hockey",
        "v25": "baseball",
        "v26": "australian-football",
        "v27": "ice-hockey",
        "v28": "tennis",
        "v29": "australian-football",
        "v30": "basketball",
        "v31": "tennis",
        "v32": "college-football",
        "v33": "american-football",
        "v34": "basketball",
        "v35": "basketball",
        "v36": "baseball",
        "v37": "ice-hockey",
        "v38": "tennis",
        "v39": "tennis",
        "v40": "soccer",
        "v41": "soccer",
        "v42": "ice-hockey",
        "v43": "tennis",
        "v44": "soccer",
        "v45": "other",
        "v46": "tennis",
        "v47": "tennis",
        "v48": "tennis",
        "v49": "other",
        "v50": "other",
        "v51": "tennis",
        "v52": "american-football",
        "v53": "ice-hockey",
        "v54": "college-football",
        "v55": "australian-football",
        "v56": "baseball",
    }
    if version in affected and sport != affected[version] and not np.array_equal(p[:, 0], p[:, 1]):
        raise ValueError(f"{version} affected another sport")
    if version in (
        "v20",
        "v21",
        "v22",
        "v24",
        "v25",
        "v26",
        "v27",
        "v28",
        "v33",
        "v36",
        "v38",
        "v39",
        "v40",
        "v42",
        "v43",
        "v44",
        "v45",
        "v46",
        "v48",
        "v50",
        "v51",
        "v52",
        "v53",
        "v55",
        "v56",
    ):
        favorites = p == p.max(2, keepdims=True)
        if not np.array_equal(favorites[:, 0], favorites[:, 1]):
            raise ValueError(f"{version} changed a favorite")
    return p, y


def paired_models(
    sport,
    seasons,
    cutoff,
    restart,
    baseline,
    candidate,
    *,
    draw_change=False,
    preserve_gap=False,
    check_inputs=False,
    minimum=2,
):
    if draw_change and preserve_gap:
        raise ValueError("Choose either fixed conditional win odds or a fixed win gap")
    if minimum < 2:
        raise ValueError("At least two earlier games are required")
    pairs, outcomes, years = [], [], []
    options = dict(sport=sport, promotion=sport in ("soccer", "handball"))
    for year in sorted(seasons):
        if restart and year < cutoff:
            continue
        if restart or year == min(seasons):
            old, new = baseline(**options), candidate(**options)
        days = defaultdict(list)
        for row in seasons[year]:
            days[row["date"]].append(row)
        for day in league_days(days):
            if year >= cutoff and old.prior >= minimum and old.prior > old.draws:
                for game in day.games:
                    if check_inputs:
                        q, a, before = old.components(game.contest)
                        quick, adaptive, after = new.components(game.contest)
                        if (q, a) != (quick, adaptive):
                            raise ValueError("Quick or Adaptive forecast changed")
                    else:
                        before, after = old.forecast(game.contest), new.forecast(game.contest)
                    if preserve_gap:
                        if abs((after.home - after.away) - (before.home - before.away)) > 1e-12:
                            raise ValueError("Unexpected change to home minus away probability")
                    elif draw_change:
                        if abs(before.home * after.away - before.away * after.home) > 1e-12:
                            raise ValueError("Unexpected change to conditional odds")
                    elif before.draw != after.draw:
                        raise ValueError("Unexpected change to draw probability")
                    pairs.append((before, after))
                    outcomes.append(_outcome(game.margin))
                    years.append(year)
            old.learn_day(day.games)
            new.learn_day(day.games)
    if not pairs:
        raise ValueError("No eligible fixtures")
    p = np.asarray(pairs)
    if not (
        np.isfinite(p).all()
        and p.min() >= 0
        and p.max() <= 1
        and np.max(abs(p.sum(axis=2) - 1)) < 1e-10
    ):
        raise ValueError("Invalid paired probabilities")
    return p, np.asarray(outcomes), np.asarray(years)


def evaluate(sport, seasons, cutoff, restart, *, version="v56"):
    return scores(*paired(sport, seasons, cutoff, restart, version=version))


def compare(job):
    league, restart, generic, version, development = job
    first, cutoff, last = SEASONS[league]
    if development:
        cutoff, last = first, cutoff - 1
    sport, seasons = inputs(league, cutoff if restart else first, last)
    values = evaluate("other" if generic else sport, seasons, cutoff, restart, version=version)
    return restart, sport, values


def regressions(results, reference):
    """Check coverage and both losses against recorded scores at CSV precision."""
    current = {
        ("restart" if restart else "continuous", sport): np.concatenate(groups)[:, 1]
        for restart, sports in results.items()
        for sport, groups in sports.items()
    }
    for row in reference:
        key = row["history"], row["sport"]
        label = " ".join(key)
        games = current.pop(key, None)
        if games is None or len(games) != int(row["games"]):
            yield f"{label} coverage differs from snapshot"
            continue
        for metric, value in zip(("half_brier", "log_loss", "correct"), games.mean(0), strict=True):
            if not np.isfinite(value):
                yield f"{label} missing {metric}"
            elif metric == "correct":
                if round(value, 7) < float(row[metric]):
                    print(f"Review {label} top picks {row[metric]} → {value:.7f}")
            elif round(value, 7) > float(row[metric]):
                yield f"{label} {metric} increased from {row[metric]} to {value:.7f}"
    for history, sport in current:
        yield f"Unexpected {history} {sport} sample"


def report(groups):
    pooled = {name: np.concatenate(values) for name, values in groups.items()}
    records = list(pooled.values())
    for sport, games in [*pooled.items(), ("Overall", np.concatenate(records))]:
        old, new = games.mean(axis=0)
        print(f"{sport:20} {len(games):6}", *(f"{v:.7f}" for v in (*old, *new)))
    # Resample the eight sports together with all their games and both forecasts.
    counts = np.array([len(group) for group in records])
    totals = np.array([group.sum(axis=0) for group in records])
    n = len(records)
    draws = np.random.default_rng(405).multinomial(n, np.full(n, 1 / n), size=20000)
    differences = (draws @ (totals[:, 1] - totals[:, 0])) / (draws @ counts)[:, None]
    print("Paired 95% intervals", np.quantile(differences, [0.025, 0.975], axis=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument(
        "--by-league", action="store_true", help="Also print each competition before pooling sports"
    )
    parser.add_argument("--generic", action="store_true", help="Use Other for every league")
    versions = parser.add_mutually_exclusive_group()
    versions.add_argument("--version", choices=VERSIONS, default="v56")
    versions.add_argument(
        "--previous",
        dest="version",
        action="store_const",
        const="v3",
        help="Alias for --version v3",
    )
    parser.add_argument("--development", action="store_true", help="Score earlier seasons only")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check against recorded scores for the selected settings",
    )
    args = parser.parse_args()
    if args.check and (args.version == "v3" or args.development):
        parser.error("--check requires v4 or later and evaluation seasons")
    revision = int(args.version[1:])
    if args.check and args.generic and revision < 10:
        parser.error("Generic snapshots start at v10")
    modes = {True: "Season restarts", False: "Continuous history"}
    jobs = [
        (league, restart, args.generic, args.version, args.development)
        for restart in modes
        for league in SEASONS
    ]
    results = defaultdict(lambda: defaultdict(list))
    with ProcessPoolExecutor(args.workers) as pool:
        for job, (restart, sport, values) in zip(jobs, pool.map(compare, jobs), strict=True):
            if args.by_league:
                print(
                    modes[restart],
                    job[0],
                    len(values),
                    *(f"{v:.7f}" for v in values.mean(0).flat),
                    "change in picks",
                    (values[:, 1, 2] - values[:, 0, 2]).sum(),
                )
            results[restart][sport].append(values)
    print(args.version, "development seasons" if args.development else "evaluation seasons")
    for restart, label in modes.items():
        print(label, " | Games | Old Brier, log loss, correct | New Brier, log loss, correct")
        report(results[restart])
    if args.check:
        # Only Other changed in v10 through v13. Verify named sports against v9 directly.
        # College football has its own benchmark outside these eight sports.
        snapshot = "v16" if args.version in ("v17", "v18") else args.version
        if args.version == "v32":
            snapshot = "v31"
        if args.version in ("v10", "v11", "v12", "v13"):
            snapshot = f"{args.version}-generic" if args.generic else "v9"
        if args.version == "v24":
            # The 1992–98 NHL sample has draws early in every history.
            snapshot = "v23"
        if args.version == "v54":
            snapshot = "v53"
        if revision >= 51:
            snapshot = "v50-generic" if args.generic else snapshot
        elif revision >= 49:
            snapshot = f"{args.version}-generic" if args.generic else "v48"
        elif args.generic and revision >= 45:
            snapshot = "v45-generic"
        elif args.version == "v45":
            snapshot = "v44"
        elif args.generic and revision >= 14:
            snapshot = "v13-generic"
        with Path(__file__).with_name(f"{snapshot}.csv").open(newline="") as f:
            issues = list(regressions(results, csv.DictReader(f)))
        if issues:
            parser.exit(1, "\n".join(issues) + "\n")
        print(f"Coverage matches {args.version}. No increase in half Brier or log loss.")


if __name__ == "__main__":
    main()
