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
from .gui.history import OUTCOMES, _error, _outcome
from .gui.read import LARGEST, MATCH_RULES, File
from .league_blend import DRAW_MODES, SPORTS
from .saved import _day

FORMAT = "statseye-round-v1"
MODEL_SET = "league-debut-v1"
METHODS = ("quick", "adaptive", "blend", "challenger")
CONFIG = ("mode", "about", "sport", "draws", "promotion", "model_set", "result_rule")
FIELDS = {"date", "season", "neutral", "home", "away", "home_games", "away_games", "probabilities"}
HEAD = {*CONFIG, "format", "version", "saved_at", "prior", "through", "id", "games"}


def _now():
    return datetime.now(UTC)


def _identity(game):
    return game["date"], game["home"], game["away"]


def _group(game):
    few, many = sorted((game["home_games"], game["away_games"]))
    if many < 5:
        return "both_new"
    if few == 0:
        return "debut"
    return "limited" if few < 5 else "established"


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
    if record.keys() != HEAD or record["model_set"] != MODEL_SET:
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
    record = dict(
        format=FORMAT,
        model_set=MODEL_SET,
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
        if records and any(record[k] != records[0][k] for k in CONFIG):
            raise ValueError(
                "Use the same competition, sport, result columns, draw rule and promotion setting. "
                "Score practice rounds separately from prospective rounds."
            )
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
    warnings = []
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
