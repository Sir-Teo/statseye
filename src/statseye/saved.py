"""Grade saved match forecasts against a later results file, without fitting a model.

    statseye score-saved forecast.json results.csv

Use JSON from Games to come or Adaptive league (including Blend) and a CSV with
the same result columns, dates, competitions and sides in the same order.
Each game must be identifiable without its start time.
The half Brier score averages over matched, completed games only. Lower is better.
The save time comes from the file and cannot establish when a prediction was made.
"""

from datetime import date, datetime
from math import fsum
from pathlib import Path

from .any_sport import score
from .core import instant, parse_json
from .gui.history import _error, _outcome
from .gui.read import LARGEST, MATCH_RULES, read


def _day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Expected a calendar date written as YYYY-MM-DD")
    return value


def _forecasts(data, notices: list[str] | None = None):
    if not isinstance(data, dict) or data.get("format") != "statseye-fixtures-v1":
        raise ValueError("Expected a StatsEye match forecast saved as JSON")
    version = data.get("version")
    if not isinstance(version, str) or not version.strip() or not version.isprintable():
        raise ValueError("Missing or invalid StatsEye version")
    saved_at = data.get("saved_at")
    if not isinstance(saved_at, str) or not saved_at.endswith(("Z", "+00:00")):
        raise ValueError("Expected a save time in UTC")
    instant(saved_at)
    games = data.get("games")
    if not isinstance(games, list) or not games:
        raise ValueError("Expected a nonempty list of saved games")

    forecasts = {}
    for n, game in enumerate(games, 1):
        if not isinstance(game, dict) or not all(
            isinstance(game.get(k), str) for k in ("home", "away", "about")
        ):
            raise ValueError(f"Check the names and competition for saved game {n}")
        # Legacy single-model downloads could preserve padding from the original CSV.
        # Normalize only the lookup key. Never rewrite the export or its probabilities.
        original = game["about"], game["home"], game["away"]
        competition, home, away = (value.strip() for value in original)
        if not home or not away or home == away:
            raise ValueError(f"Expected two different sides for saved game {n} after trimming spaces")
        if notices is not None and original != (competition, home, away):
            notices.append(
                f"Saved game {n} has outer spaces in a team or competition name. "
                "Matching ignores those spaces. The original file is unchanged."
            )
        day = _day(game.get("date"))
        if _day(game.get("through")) >= day:
            raise ValueError(f"Saved game {n} must use results from earlier dates only")
        key = day, competition, home, away
        if key in forecasts:
            raise ValueError(f"Ambiguous saved forecast for {key!r} after trimming spaces")
        level = game.get("level", "")
        chances = game.get("win"), 0 if level is None else level, game.get("lose")
        if (
            not all(type(p) in (int, float) and 0 <= p <= 1 for p in chances)
            or abs(fsum(chances) - 1) > 1e-9
        ):
            raise ValueError(f"Invalid probabilities for saved game {n}")
        forecasts[key] = chances
    return forecasts


def main(forecast: str, results: str) -> None:
    data = parse_json(Path(forecast).read_text(encoding="utf-8-sig"))
    notices = []
    forecasts = _forecasts(data, notices)
    method = None
    if data.get("method") == "adaptive-blend":
        from .adaptive_cli import blend_label

        method = blend_label(data.get("sport"), data.get("draws"), data.get("promotion"))
    with Path(results).open("rb") as source:
        file = read(source.read(LARGEST + 1), Path(results).name)
    if file.kind != "games":
        raise ValueError("Expected results for matches between two sides")
    # Older fixture exports did not record which side of the score wins.
    if "result_rule" in data:
        rule = data["result_rule"]
        if not isinstance(rule, str) or rule not in MATCH_RULES:
            raise ValueError("Invalid scoring rule in saved forecasts")
        if rule != (file.ranked_by or "score"):
            raise ValueError(
                f"Use the same scoring rule as the saved forecasts. Expected {MATCH_RULES[rule]}."
            )
    matched = {}
    for row in file.rows:
        day = datetime.fromisoformat(row["date"]).date().isoformat()
        key = day, row.get("competition", ""), row["home"], row["away"]
        if key not in forecasts:
            continue
        if key in matched:
            raise ValueError(f"Ambiguous result for {key!r}. Give one match per date and pair.")
        matched[key] = score(row)

    print(f"StatsEye {data['version']} · saved at {data['saved_at']} (as recorded in the file)")
    if method:
        print(method)
    if "result_rule" not in data:
        print(f"No scoring rule saved. Using the results CSV · {MATCH_RULES[file.ranked_by or 'score']}.")
    for note in notices + file.match_notes:
        print(note)
    for warning in file.told:
        print(f"Results warning: {warning['said']}")
    errors = []
    for key, chances in forecasts.items():
        day, competition, home, away = key
        label = f"{day} {competition!r} " if competition else f"{day} "
        result = "unmatched" if key not in matched else "unplayed"
        if (margin := matched.get(key)) is not None:
            outcome = _outcome(margin)
            error = _error(chances, outcome)
            errors.append(error)
            winner = ("home win", "draw", "away win")[outcome]
            result = f"{winner} · saved chance {chances[outcome]:.2%} · half Brier {error:.6f}"
        print(f"{label}{home!r} vs {away!r} · {result}")
    print(
        f"{len(errors)} scored · {len(matched) - len(errors)} unplayed · "
        f"{len(forecasts) - len(matched)} unmatched"
    )
    if errors:
        print(f"Mean half Brier score {fsum(errors) / len(errors):.6f} (lower is better)")
