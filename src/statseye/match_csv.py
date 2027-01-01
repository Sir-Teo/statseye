"""Validate match identity before a CSV can teach the models.

Readers supply fresh rows and physical line numbers. Keep the original result
columns for comparing two matches even when the model sees only a win or loss.
"""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from unicodedata import normalize

from . import duels, finishes, result_csv

OPTIONAL = {"season", "competition", "game_id", "neutral"}
_LIMIT = 4


def _name(value: str) -> str:
    return normalize("NFC", " ".join(value.split()).casefold())


def _notes(rows, lines):
    """Ignore padding. Preserve and flag other spelling differences, even in fixtures."""
    spellings = {}
    seen = {}
    for row, line in zip(rows, lines, strict=True):
        for field in ("home", "away", "season", "competition", "game_id"):
            if field in row and (clean := row[field].strip()) != row[field]:
                yield (
                    f"On line {line}, {field} {row[field][:60]!r} is read as {clean[:60]!r} "
                    "without outer spaces."
                )
                row[field] = clean
        for side in ("home", "away"):
            name = row[side]
            if not name:
                raise ValueError(f"Check line {line}. Give both team names.")
            if name in seen:
                continue
            seen[name] = _name(name)
            known, other = spellings.setdefault(seen[name], (name, line))
            if known != name:
                yield (
                    f"Check names on lines {other} and {line}. "
                    f"{known[:60]!r} and {name[:60]!r} count as different teams."
                )
        if seen[row["home"]] == seen[row["away"]]:
            raise ValueError(f"Check line {line}. Give two different team names.")
        if "neutral" in row:
            flag = row["neutral"].strip().lower()
            if flag not in ("", "0", "1", "false", "true"):
                raise ValueError(
                    f"Check neutral on line {line}. Use 1 or true for neutral ground, "
                    "0 or false for home ground, or leave it blank."
                )
            row["neutral"] = flag


def _values(row, rule):
    def value(column):
        text = row[column].strip()
        if rule not in duels.PAIRS:
            return Decimal(text)
        return None if text.upper() == "DNF" else finishes.value(text, rule)

    return tuple(value(c) for c in duels.PAIRS.get(rule, duels.SCORES))


def _start(text):
    """Distinguish an explicit midnight from a day without a start time."""
    try:
        date.fromisoformat(text)
    except ValueError:
        return datetime.fromisoformat(text)
    return None


def _clash(indices, rows):
    """A doubleheader needs distinct IDs or distinct, comparable start times."""
    by_id = any(rows[i].get("game_id") for i in indices)
    seen = {}
    first = indices[0]
    for i in indices:
        row = rows[i]
        key = row["game_id"] if by_id else _start(row["date"])
        if not key:
            return (first, i) if i != first else (i, indices[1])
        if not by_id:
            if i == first:
                aware = key.tzinfo is not None
            elif aware != (key.tzinfo is not None):
                return first, i
        if key in seen:
            return seen[key], i
        seen[key] = i
    return None


def _check_results(rows, lines, rule):
    first, repeats = {}, {}
    score = duels.PAIRS.get(rule, duels.SCORES)[0]
    for i, row in enumerate(rows):
        row["date"] = row["date"].strip()
        try:
            start = result_csv.timestamp(row["date"])
        except ValueError:
            raise ValueError(
                f"The match on line {lines[i]} has the date {row['date'][:40]!r}. "
                "Use YYYY-MM-DD and check any start time and UTC offset."
            ) from None
        if not row[score].strip():
            # A blank fixture may intentionally request a historical forecast.
            continue
        # Keep the local date for replay. A second feed may express the same
        # kickoff on another calendar date in a different UTC offset.
        keys = (start.date(), start) if start.tzinfo is not None else (start.date(),)
        for when in keys:
            key = (when, row.get("competition", ""), row["home"], row["away"])
            previous = first.setdefault(key, i)
            if i != previous:
                repeats.setdefault(key, [previous]).append(i)

    for (day, _, home, away), indices in repeats.items():
        if clash := _clash(indices, rows):
            a, b = clash
            problem = (
                "Duplicate result"
                if _values(rows[a], rule) == _values(rows[b], rule)
                else "Conflicting results"
            )
            raise ValueError(
                f"Ambiguous result for {home[:60]!r} vs {away[:60]!r} on {day}. "
                f"{problem} on lines {lines[a]} and {lines[b]}. Keep one row per match. "
                "For a doubleheader, give each match a distinct game_id or distinct start time."
            )


def prepare(rows: list[dict], lines: Sequence[int], rule: str) -> tuple[list[dict], list[str]]:
    """Normalize fresh CSV rows, check scores and identities, then return scores and notices."""
    notes = []
    extra = 0
    for note in _notes(rows, lines):
        if len(notes) < _LIMIT:
            notes.append(note)
        else:
            extra += 1
    if extra:
        notes.append(f"Check {extra:,} more names or IDs in the CSV.")
    scored = duels.as_scores(rows, lines)
    _check_results(rows, lines, rule)
    return scored, notes
