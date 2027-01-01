"""Issue and grade local league comparisons. A saved round needs no model for scoring.

A digest makes accidental changes detectable. It is not a signature or evidence
of time. Dates are the competition calendar dates in the CSV. With no dependable
kick-off time, prospective issuance closes before the fixture date in UTC.
"""

from collections import defaultdict
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from math import fsum, log

from . import any_sport
from .core import canonical, digest, identifier, instant, parse_json, stamp
from .entrants import experience_group
from .gui.history import OUTCOMES, _error, _outcome
from .gui.read import LARGEST, MATCH_RULES, File
from .league_blend import DRAW_MODES, SPORTS
from .saved import _day

FORMAT = "statseye-round-v1"
MODEL_SET = "league-debut-v4"
SOCCER_SET = "league-debut-soccer-v5"
COLLEGE_SET = "league-debut-college-football-v6"
TENNIS_SET = "league-debut-tennis-v6"
CONFIDENCE_SET = "league-debut-tennis-v8"
PROMOTION_SET = "league-debut-soccer-v7"
RECORD_SET = "league-debut-basketball-v7"
OPENING_SET = "league-debut-american-football-v9"
UNKNOWN_SET = "league-debut-other-v10"
MIXTURE_SET = "league-debut-other-v11"
SPACING_SET = "league-debut-other-v12"
WIDTH_SET = "league-debut-other-v13"
BALANCE_SET = "league-debut-soccer-v14"
PROMOTED_BALANCE_SET = "league-debut-promoted-soccer-v14"
DRAW_HOME_SET = "league-debut-soccer-v15"
PROMOTED_DRAW_HOME_SET = "league-debut-promoted-soccer-v15"
WORKLOAD_SET = "league-debut-basketball-v16"
COVERAGE_SET = "league-debut-college-football-v17"
COLLEGE_MIX_SET = "league-debut-college-football-v18"
SURPRISE_SET = "league-debut-basketball-v19"
OPPONENT_GAPS_SET = "league-debut-tennis-v20"
TOUR_RECORDS_SET = "league-debut-tennis-v21"
DRAW_ODDS_SET = "league-debut-soccer-v22"
PROMOTED_DRAW_ODDS_SET = "league-debut-promoted-soccer-v22"
SOCCER_HISTORY_SET = "league-debut-soccer-v23"
PROMOTED_SOCCER_HISTORY_SET = "league-debut-promoted-soccer-v23"
HOCKEY_SPLIT_SET = "league-debut-ice-hockey-v24"
BASEBALL_RECORDS_SET = "league-debut-baseball-v25"
AFL_DRAW_ODDS_SET = "league-debut-australian-football-v26"
HOCKEY_ODDS_SET = "league-debut-ice-hockey-v27"
TOUR_FIELD_SET = "league-debut-tennis-v28"
AFL_MONTH_SET = "league-debut-australian-football-v29"
BASKETBALL_GAPS_SET = "league-debut-basketball-v30"
TOUR_LOSSES_SET = "league-debut-tennis-v31"
COLLEGE_HOME_SET = "league-debut-college-football-v32"
NFL_EXPERIENCE_SET = "league-debut-american-football-v33"
BASKETBALL_STANDINGS_SET = "league-debut-basketball-v34"
BASKETBALL_AGREEMENT_SET = "league-debut-basketball-v35"
BASEBALL_SCHEDULE_SET = "league-debut-baseball-v36"
HOCKEY_LOSSES_SET = "league-debut-ice-hockey-v37"
TOUR_BREAKS_SET = "league-debut-tennis-v38"
TOUR_ACTIVITY_SET = "league-debut-tennis-v39"
SOCCER_PACE_SET = "league-debut-soccer-v40"
PROMOTED_SOCCER_PACE_SET = "league-debut-promoted-soccer-v40"
SOCCER_ROLES_SET = "league-debut-soccer-v41"
PROMOTED_SOCCER_ROLES_SET = "league-debut-promoted-soccer-v41"
HOCKEY_PACE_SET = "league-debut-ice-hockey-v42"
TOUR_BALANCE_SET = "league-debut-tennis-v43"
SOCCER_SPREAD_SET = "league-debut-soccer-v44"
PROMOTED_SOCCER_SPREAD_SET = "league-debut-promoted-soccer-v44"
OTHER_PACE_SET = "league-debut-other-v45"
TOUR_FREQUENCY_SET = "league-debut-tennis-v46"
TOUR_RUNS_SET = "league-debut-tennis-v47"
TOUR_FOLLOW_SET = "league-debut-tennis-v48"
OTHER_SCHEDULE_SET = "league-debut-other-v49"
OTHER_HISTORY_SET = "league-debut-other-v50"
TOUR_EXITS_SET = "league-debut-tennis-v51"
NFL_MONDAY_SET = "league-debut-american-football-v52"
HOCKEY_CONFIDENCE_SET = "league-debut-ice-hockey-v53"
COLLEGE_GAPS_SET = "league-debut-college-football-v54"
AFL_BALANCE_SET = "league-debut-australian-football-v55"
BASEBALL_CONFIDENCE_SET = "league-debut-baseball-v56"
# Save the latest version, retaining older versions for grading.
AUTO_DRAW_SETS = {
    "baseball": (BASEBALL_CONFIDENCE_SET,),
    "college-football": (COLLEGE_GAPS_SET,),
    "american-football": (NFL_MONDAY_SET,),
    "other": (
        UNKNOWN_SET,
        SPACING_SET,
        WIDTH_SET,
        OTHER_PACE_SET,
        OTHER_SCHEDULE_SET,
        OTHER_HISTORY_SET,
    ),
    "ice-hockey": (HOCKEY_SPLIT_SET, HOCKEY_ODDS_SET, HOCKEY_PACE_SET, HOCKEY_CONFIDENCE_SET),
    "australian-football": (AFL_DRAW_ODDS_SET, AFL_MONTH_SET, AFL_BALANCE_SET),
}
SPORT_SETS = {
    "baseball": BASEBALL_SCHEDULE_SET,
    "ice-hockey": HOCKEY_LOSSES_SET,
    "other": MIXTURE_SET,
    "american-football": NFL_EXPERIENCE_SET,
    "basketball": BASKETBALL_AGREEMENT_SET,
    "college-football": COLLEGE_HOME_SET,
    "tennis": TOUR_EXITS_SET,
}
MARGIN_SET = "league-debut-v3"
ORIGINAL_SET = "league-debut-v1"
BASKETBALL_SET = "league-debut-basketball-v2"
METHODS = ("quick", "adaptive", "blend", "challenger")
CONFIG = ("mode", "about", "sport", "draws", "promotion", "model_set", "result_rule")
FIELDS = {"date", "season", "neutral", "home", "away", "home_games", "away_games", "probabilities"}
HEAD = {*CONFIG, "format", "version", "saved_at", "prior", "through", "id", "games"}


def _now():
    return datetime.now(UTC)


def _identity(game):
    return game["date"], game["home"], game["away"]


def _group(game):
    return experience_group(game["home_games"], game["away_games"])


def _changed(probabilities):
    return any(
        abs(a - b) > 1e-12
        for a, b in zip(probabilities["blend"], probabilities["challenger"], strict=True)
    )


def _check_game(game, prior, draws):
    if not isinstance(game, dict) or game.keys() != FIELDS:
        raise ValueError("Expected a complete four-model forecast for each game")
    _day(game["date"])
    for field in ("season", "home", "away"):
        identifier(game[field])
    if game["home"] == game["away"] or type(game["neutral"]) is not bool:
        raise ValueError("Check the teams and venue in the saved game")
    if not all(
        type(v) is int and 0 <= v <= prior for v in (game["home_games"], game["away_games"])
    ):
        raise ValueError("Invalid earlier appearance counts in saved game")
    ps = game["probabilities"]
    if not isinstance(ps, dict) or set(ps) != set(METHODS):
        raise ValueError("Expected probabilities for all four models")
    for p in ps.values():
        if (
            not isinstance(p, list)
            or len(p) != 3
            or not all(type(v) in (float, int) and 0 <= v <= 1 for v in p)
            or abs(fsum(p) - 1) > 1e-9
        ):
            raise ValueError("Invalid win, draw or loss probabilities in saved game")
    if draws == "never" and any(p[1] != 0 for p in ps.values()):
        raise ValueError("Unexpected draw probability with draws disabled")
    if ps["blend"][1] != ps["challenger"][1]:
        raise ValueError("The debut model must preserve the Blend draw probability")
    if _group(game) != "debut" and ps["blend"] != ps["challenger"]:
        raise ValueError("The debut model can only differ on a debut against an established team")


def _check(record, now):
    if not isinstance(record, dict) or record.get("format") != FORMAT:
        raise ValueError("Choose a comparison round JSON saved from Blend")
    if record.keys() != HEAD or not (
        (
            record["sport"] != "college-football"
            and record["model_set"] in (MODEL_SET, MARGIN_SET, ORIGINAL_SET)
        )
        or (
            record["model_set"] == PROMOTION_SET
            and record["sport"] == "soccer"
            and record["promotion"] is True
        )
        or (
            record["sport"] == "soccer"
            and record["model_set"]
            in (
                SOCCER_SET,
                PROMOTED_SOCCER_HISTORY_SET if record["promotion"] else SOCCER_HISTORY_SET,
                PROMOTED_SOCCER_ROLES_SET if record["promotion"] else SOCCER_ROLES_SET,
            )
        )
        or (
            record["sport"] == "soccer"
            and record["draws"] in ("auto", "allowed")
            and record["model_set"]
            in (
                (
                    PROMOTED_BALANCE_SET,
                    PROMOTED_DRAW_HOME_SET,
                    PROMOTED_DRAW_ODDS_SET,
                    PROMOTED_SOCCER_PACE_SET,
                    PROMOTED_SOCCER_SPREAD_SET,
                )
                if record["promotion"]
                else (BALANCE_SET, DRAW_HOME_SET, DRAW_ODDS_SET, SOCCER_PACE_SET, SOCCER_SPREAD_SET)
            )
        )
        or (
            record["draws"] == "auto"
            and any(
                record["sport"] == sport and record["model_set"] in versions
                for sport, versions in AUTO_DRAW_SETS.items()
            )
        )
        or (record["sport"] == "american-football" and record["model_set"] == OPENING_SET)
        or (record["sport"] == "baseball" and record["model_set"] == BASEBALL_RECORDS_SET)
        or (
            record["model_set"] in (COLLEGE_SET, COVERAGE_SET, COLLEGE_MIX_SET)
            and record["sport"] == "college-football"
        )
        or (
            record["model_set"]
            in (
                TENNIS_SET,
                CONFIDENCE_SET,
                OPPONENT_GAPS_SET,
                TOUR_RECORDS_SET,
                TOUR_FIELD_SET,
                TOUR_LOSSES_SET,
                TOUR_BREAKS_SET,
                TOUR_ACTIVITY_SET,
                TOUR_BALANCE_SET,
                TOUR_FREQUENCY_SET,
                TOUR_RUNS_SET,
                TOUR_FOLLOW_SET,
            )
            and record["sport"] == "tennis"
        )
        or (
            record["model_set"]
            in (
                BASKETBALL_SET,
                RECORD_SET,
                WORKLOAD_SET,
                SURPRISE_SET,
                BASKETBALL_GAPS_SET,
                BASKETBALL_STANDINGS_SET,
            )
            and record["sport"] == "basketball"
        )
        or any(
            record["sport"] == sport and record["model_set"] == version
            for sport, version in SPORT_SETS.items()
        )
    ):
        raise ValueError("Incomplete round or unsupported forecast models")
    if (
        record["sport"] not in SPORTS
        or not isinstance(record["result_rule"], str)
        or record["result_rule"] not in MATCH_RULES
        or record["draws"] not in DRAW_MODES
        or type(record["promotion"]) is not bool
        or record["mode"] not in ("prospective", "practice")
    ):
        raise ValueError("Invalid round settings")
    if record["about"] != "":
        identifier(record["about"])
    identifier(record["version"])
    saved = record["saved_at"]
    if not isinstance(saved, str) or not saved.endswith("Z") or instant(saved) > now:
        raise ValueError("Check the saved UTC time and the clock on this computer")
    issued = instant(saved).date().isoformat()
    through = _day(record["through"])
    live = record["mode"] == "prospective"
    if live and through > issued:
        raise ValueError("The results used for a prospective round cannot be in the future")
    if type(record["prior"]) is not int or record["prior"] < 2:
        raise ValueError("Invalid history count in round")
    games = record["games"]
    if not isinstance(games, list) or not games:
        raise ValueError("Choose a date with at least one upcoming game")
    keys = set()
    for game in games:
        _check_game(game, record["prior"], record["draws"])
        day = game["date"]
        if day <= through:
            raise ValueError("Every forecast must use results from earlier dates only")
        if live and day <= issued:
            raise ValueError(
                "Choose a date after today (UTC). For past or same-day fixtures, use practice mode."
            )
        key = _identity(game)
        if key in keys:
            raise ValueError(f"Ambiguous fixture {key!r}. Use one match per date and ordered pair.")
        keys.add(key)
    if record["id"] != digest(canonical({k: v for k, v in record.items() if k != "id"})):
        raise ValueError("This comparison round has changed. Use the original saved JSON file.")


def _check_file(file: File):
    if file.kind != "games":
        raise ValueError("Choose a match CSV with two sides")
    if file.told:
        raise ValueError(f"Fix the CSV before comparing forecasts. {file.told[0]['said']}")


def _check_times(file, about, day, now):
    """Explicit UTC offsets give us another way to detect unavailable results or late saves."""
    for row in file.rows:
        if (row.get("competition") or "") != about:
            continue
        when = datetime.fromisoformat(row["date"])
        if when.tzinfo is None:
            continue
        if any_sport.score(row) is not None:
            if when > now:
                raise ValueError("An earlier result has a future start time. Check its UTC offset.")
        elif (not day or when.date().isoformat() == day) and when <= now:
            raise ValueError(
                "The fixture start time has passed. Check its UTC offset or use practice."
            )


def issue(
    file: File, forecast: dict, *, sport: str, draws="auto", promotion=False, day="", practice=False
) -> dict:
    """Freeze the completed application's predictions, never accepting client probabilities."""
    _check_file(file)
    if forecast.get("round_settings") != dict(sport=sport, draws=draws, promotion=promotion):
        raise ValueError("Choose the same Blend settings used to forecast these games")
    if type(practice) is not bool:
        raise ValueError("Choose practice or prospective mode")
    if day:
        _day(day)
    games = [g for g in forecast["round_games"] if not day or g["date"] == day]
    if not games:
        raise ValueError("Choose a date with at least one upcoming game")
    first = forecast["games"][0]
    try:
        release = version("statseye")
    except PackageNotFoundError:
        release = "source"
    now = _now()
    if not practice:
        _check_times(file, first["about"], day, now)
    model_set = SPORT_SETS.get(sport, MODEL_SET)
    if sport == "soccer":
        if draws == "never":
            model_set = PROMOTED_SOCCER_ROLES_SET if promotion else SOCCER_ROLES_SET
        else:
            model_set = PROMOTED_SOCCER_SPREAD_SET if promotion else SOCCER_SPREAD_SET
    if draws == "auto" and sport in AUTO_DRAW_SETS:
        model_set = AUTO_DRAW_SETS[sport][-1]
    record = dict(
        format=FORMAT,
        model_set=model_set,
        saved_at=stamp(now),
        version=release,
        mode="practice" if practice else "prospective",
        about=first["about"],
        result_rule=file.ranked_by or "score",
        through=first["through"],
        prior=first["prior"],
        sport=sport,
        draws=draws,
        promotion=promotion,
        games=games,
    )
    record["id"] = digest(canonical(record))
    _check(record, now)
    # Round-trip through the browser as a JSON string inside a JSON array.
    if len(canonical([canonical(record) + "\r\n"]).encode()) > LARGEST:
        raise ValueError("This round is too large to reload. Select a single fixture date.")
    return record


def _load(texts, now):
    if not isinstance(texts, list) or not texts:
        raise ValueError("Choose at least one saved comparison round")
    records = []
    for i, text in enumerate(texts, 1):
        try:
            if not isinstance(text, str):
                raise ValueError("Choose saved comparison round files")
            record = parse_json(text.removeprefix("\ufeff"))
            _check(record, now)
        except (ValueError, OverflowError, RecursionError) as exc:
            raise ValueError(f"Round {i} could not be read. {exc}") from None
        if records and any(record[k] != records[0][k] for k in CONFIG if k != "model_set"):
            raise ValueError(
                "Use the same competition, sport, result columns, draw rule and promotion setting. "
                "Score practice rounds separately from prospective rounds."
            )
        if records and record["model_set"] != records[0]["model_set"]:
            raise ValueError("Score rounds from different model versions separately.")
        records.append(record)
    return sorted(records, key=lambda r: (instant(r["saved_at"]), r["id"]))


def _first(records):
    """One vote per fixture, independent of the order of selected files."""
    first = {}
    repeated = 0
    for r in records:
        for g in r["games"]:
            key = _identity(g)
            if key in first:
                prior, previous = first[key]
                if (previous["neutral"], previous["season"]) != (g["neutral"], g["season"]):
                    raise ValueError(f"Conflicting season or venue for {key!r}")
                if instant(r["saved_at"]) == instant(prior["saved_at"]) and (
                    previous != g
                    or r["through"] != prior["through"]
                    or r["prior"] != prior["prior"]
                ):
                    raise ValueError(f"Conflicting forecasts have the same save time for {key!r}")
                repeated += 1
            else:
                first[key] = r, g
    return first, repeated


def _outcomes(file, first, about, now):
    matched = {}
    for row in file.rows:
        if (row.get("competition") or "") != about:
            continue
        when = datetime.fromisoformat(row["date"])
        key = (when.date().isoformat(), row["home"], row["away"])
        if key not in first:
            continue
        if key in matched:
            raise ValueError(f"Ambiguous result for {key!r}. Give one match per date and pair.")
        record, saved = first[key]
        if row.get("season") and row["season"] != saved["season"]:
            raise ValueError(f"Result season differs from the saved fixture for {key!r}")
        if row.get("neutral") and (row["neutral"] in any_sport.YES) != saved["neutral"]:
            raise ValueError(f"Result venue differs from the saved fixture for {key!r}")
        margin = any_sport.score(row)
        if record["mode"] == "prospective" and margin is not None:
            if when.date() > now.date() or (when.tzinfo is not None and when > now):
                raise ValueError(f"Result for {key!r} is in the future. Check the CSV.")
            if when.tzinfo is not None and when <= instant(record["saved_at"]):
                raise ValueError(f"Start time for {key!r} precedes or equals the forecast time.")
        matched[key] = margin
    return matched


def _measures(p, y):
    top = max(p)
    return _error(p, y), -log(max(1e-9, p[y])), (p[y] == top) / p.count(top)


def _summary(rows):
    result = {"n": len(rows)}
    for method in METHODS:
        columns = zip(*(_measures(ps[method], y) for ps, y in rows), strict=True)
        means = (fsum(values) / len(rows) for values in columns)
        result[method] = dict(zip(("brier", "log", "accuracy"), means, strict=True))
    return result


def grade(file: File, texts: list[str]) -> dict:
    """Score identical fixtures across methods. Never learn from the results CSV."""
    _check_file(file)
    now = _now()
    records = _load(texts, now)
    settings = {k: records[0][k] for k in CONFIG}
    if settings["result_rule"] != (file.ranked_by or "score"):
        raise ValueError(
            "Use the same scoring rule as the saved round. "
            f"Expected {MATCH_RULES[settings['result_rule']]}."
        )
    first, repeated = _first(records)
    matched = _outcomes(file, first, settings["about"], now)
    warnings = list(file.match_notes)
    if settings["mode"] == "practice":
        warnings.append("Practice only. These scores cannot measure prospective performance.")
    if repeated:
        warnings.append("Repeated fixtures count once using the earliest saved forecast.")
    groups = defaultdict(list)
    games = []
    missed_draw = later_debut = False
    first_dates = {}
    for key, (r, g) in sorted(first.items()):
        group = _group(g)
        # Track every saved date, including unmatched and unplayed fixtures.
        # A later final score must never turn a side into a first appearance.
        for side in ("home", "away"):
            first_dates.setdefault(g[side], g["date"])
        first_scheduled = False
        if group == "debut":
            newcomer = g["away"] if g["home_games"] else g["home"]
            first_scheduled = first_dates[newcomer] == g["date"]
            later_debut |= not first_scheduled
        status = "unmatched" if key not in matched else "unplayed"
        outcome = None
        if (margin := matched.get(key)) is not None:
            status = "scored"
            y = _outcome(margin)
            outcome = OUTCOMES[y]
            missed_draw |= outcome == "draw" and settings["draws"] == "never"
            ps = g["probabilities"]
            labels = ["all", group]
            if first_scheduled:
                labels.append("first_scheduled")
            if r["prior"] < 100:
                labels.append("early")
            if _changed(ps):
                labels.append("changed")
            for label in labels:
                groups[label].append((ps, y))
        games.append(
            dict(
                **g,
                group=group,
                first_scheduled=first_scheduled,
                status=status,
                outcome=outcome,
                about=r["about"],
                through=r["through"],
                prior=r["prior"],
                round_id=r["id"],
                saved_at=r["saved_at"],
            )
        )
    if later_debut:
        warnings.append(
            "A side with no results at forecast time appears on multiple dates. "
            "Debut counts all eligible games. First saved date counts only eligible games "
            "on that side’s earliest fixture date in these rounds, even if earlier scores "
            "are missing. The saved schedule may be incomplete."
        )
    else:
        groups.pop("first_scheduled", None)
    if missed_draw:
        warnings.append("A result was tied with draws disabled. It still counts in all scores.")
    if len(matched) < len(first):
        warnings.append("Check unmatched fixtures for date, competition, spelling and side order.")
    return dict(
        **settings,
        rounds=len(records),
        repeated=repeated,
        scored=len(groups.get("all", [])),
        changed=len(groups.get("changed", [])),
        unplayed=sum(v is None for v in matched.values()),
        unmatched=len(first) - len(matched),
        groups={k: _summary(v) for k, v in groups.items()},
        games=games,
        warnings=warnings,
    )
