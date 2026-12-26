"""Turn final scores or elapsed times into places within each field.

These numbers are outcomes. Remove them before the race model sees the rows, since
it uses other columns as facts known before the event. Keep the original row order.
"""

import re
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from math import isfinite
from typing import NamedTuple

MEASURES = {
    "high_score": "Highest score wins",
    "low_score": "Lowest score wins",
    "elapsed": "Fastest time wins",
}
RESULTS = ("place", *MEASURES)
ALIASES = "position pos rank finishing_position finish result score points strokes time finish_time"
_HEADINGS = frozenset((*RESULTS, *ALIASES.split()))
_NUMERIC = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,9})?")
_CLOCK = re.compile(r"(?:([0-9]+):)?([0-9]+):([0-5][0-9])(\.[0-9]+)?")
_TIED = re.compile(r"(?:T\s*|=)([1-9][0-9]*)|([1-9][0-9]*)=", re.I)
_ORDINAL = re.compile(r"([1-9][0-9]*)(st|nd|rd|th)", re.I)


def competition(row: dict) -> str:
    label = row.get("competition")
    return str(label).strip() if label is not None else ""


def competitions(rows: Iterable[dict]) -> list[str]:
    """Require a label on every starter if any competition is named."""
    labels = {competition(row) for row in rows}
    if "" in labels and len(labels) > 1:
        raise ValueError(
            "Some competition names are missing. Fill in the competition column on every row "
            "or leave the whole column blank."
        )
    return sorted(labels - {""})


def select(rows: Iterable[dict], about: str = "") -> list[dict]:
    """Choose one competition, including its upcoming events, in original order."""
    if not isinstance(rows, list):
        rows = list(rows)
    labels = competitions(rows)
    about = about.strip()
    if about and about not in labels:
        choices = f"Choose from {', '.join(labels)}." if labels else "Leave the competition blank."
        raise ValueError(f"Unknown competition {about!r}. {choices}")
    if len(labels) <= 1:
        return rows
    if not about:
        raise ValueError(f"Choose one competition from {', '.join(labels)}.")
    return [row for row in rows if competition(row) == about]


def field_key(row: dict) -> tuple[str, str, str]:
    """Race names can recur on the same date in different competitions."""
    return competition(row), row["date"], row["race"]


def _selected(rows: Iterable[dict], about: str, lines: list[int] | None = None):
    """Keep original line numbers when selecting a competition."""
    source = rows if isinstance(rows, list) else list(rows)
    chosen = select(source, about)
    if lines is None:
        lines = list(range(2, len(source) + 2))
    if len(chosen) != len(source):
        label = about.strip()
        lines = [n for row, n in zip(source, lines, strict=True) if competition(row) == label]
    return chosen, lines


def selected_places(rows: Iterable[dict], about: str = "") -> list[dict]:
    """Only rank the chosen competition, retaining source line numbers for errors."""
    return as_places(*_selected(rows, about))


def check_headings(columns) -> None:
    """Never let a second outcome become a shared pre-event attribute."""
    found = [c for c in columns if c and re.sub(r"[\s-]+", "_", c.strip().lower()) in _HEADINGS]
    if len(found) > 1:
        raise ValueError(
            f"Use exactly one result column. Found {found[0]!r} and {found[1]!r}. "
            "Remove extra results. Give numbers known before the event a known_ prefix."
        )


def result_column(columns) -> str:
    """One scoring rule for the whole file. Never infer the direction from values."""
    check_headings(columns)
    found = [c for c in columns if c in RESULTS]
    if not found:
        raise ValueError(
            "Use exactly one result column for this file. Choose place, high_score, low_score or elapsed."
        )
    return found[0]


def value(text: str, column: str) -> Decimal:
    """Compare printed decimals exactly, including times written in different units."""
    if _NUMERIC.fullmatch(text):
        value = Decimal(text)
        if column != "elapsed" or value > 0:
            return value
    if column != "elapsed":
        raise ValueError("Use a number such as 9.75")
    if match := _CLOCK.fullmatch(text):
        hours, minutes, seconds, fraction = match.groups()
        if len(hours or minutes) <= 9 and (hours is None or len(minutes) == 2 and minutes < "60"):
            whole = 3600 * int(hours or 0) + 60 * int(minutes) + int(seconds)
            value = Decimal(str(whole) + (fraction or ""))
            if value > 0:
                return value
    raise ValueError("Use positive seconds, M:SS or H:MM:SS, with optional fractions of a second")


def _official(rows: list[dict], lines: list[int] | None) -> list[dict]:
    """Recognize common printed ranks. An unknown result must never award a rival a win."""
    out = []
    for i, row in enumerate(rows):
        line = lines[i] if lines is not None else i + 2
        if "place" not in row:
            raise ValueError(f"Missing place on line {line}. Give every starter a result column.")
        raw = row["place"]
        text = "" if raw is None else str(raw).strip()
        if not text or text.upper() == "DNF":
            out.append(row)
            continue
        try:
            float(text)  # Preserve existing handling of missing and nonfinite numeric values.
        except ValueError:
            if tied := _TIED.fullmatch(text):
                out.append(row | {"place": tied[1] or tied[2]})
                continue
            if ordinal := _ORDINAL.fullmatch(text):
                digits, suffix = ordinal.groups()
                teen = digits[-2:] in ("11", "12", "13")
                ending = "th" if teen else {"1": "st", "2": "nd", "3": "rd"}.get(digits[-1], "th")
                if suffix.lower() == ending:
                    out.append(row | {"place": digits})
                    continue
            raise ValueError(
                f"Check place on line {line}. Use a number, a tied place such as T1, "
                "or DNF for a non-finisher. Omit non-starters."
            ) from None
        out.append(row)
    return out


def as_places(rows: list[dict], lines: list[int] | None = None) -> list[dict]:
    """Assign competition ranks (1, 1, 3). Blank fields are upcoming events."""
    if not rows:
        return rows
    column = result_column(dict.fromkeys(key for row in rows for key in row))
    if column == "place":
        return _official(rows, lines)
    fields = defaultdict(list)
    nonfinishers = {}
    ranked = []
    for i, row in enumerate(rows):
        line = lines[i] if lines is not None else i + 2
        if column not in row:
            raise ValueError(
                f"Use the same {column} column throughout the file. Check line {line}."
            )
        item = row.copy()
        raw = item.pop(column)
        text = "" if raw is None else str(raw).strip()
        item["place"] = ""
        ranked.append(item)
        key = field_key(row)
        if text.upper() == "DNF":
            item["place"] = "DNF"
            nonfinishers.setdefault(key, line)
        elif text:
            try:
                result = value(text, column)
            except ValueError as exc:
                raise ValueError(
                    f"Check {column} on line {line}. {exc}. Write DNF for a non-finisher."
                ) from None
            fields[key].append((result, i))

    for key, line in nonfinishers.items():
        if key not in fields:
            raise ValueError(
                f"Line {line} has DNF in an event with no finishers. Remove the event or "
                "leave every result blank for a future event."
            )
    for field in fields.values():
        field.sort(key=lambda pair: pair[0], reverse=column == "high_score")
        previous = None
        for position, (result, i) in enumerate(field, 1):
            if result != previous:
                rank = str(position)
                previous = result
            ranked[i]["place"] = rank
    return ranked


class IncompleteResults(ValueError):
    """Some starters have no result in an event that already has a finisher."""

    def __init__(self, lines: list[int], events: int):
        self.lines, self.events = lines, events
        super().__init__(
            f"Missing result on line {lines[0]} in an event with finishers. "
            "Fill in the result, write DNF for a non-finisher or DNS for a non-starter. "
            "Leave every result blank to forecast the event."
        )


class Results(NamedTuple):
    """Source and converted rows, still aligned after removing non-starters."""

    rows: list[dict]
    places: list[dict]
    lines: list[int]
    omitted: int
    confirmed: int
    unusual: list[int]

    def notes(self):
        if self.omitted:
            noun = "entry" if self.omitted == 1 else "entries"
            yield f"Excluded {self.omitted:,} DNS {noun} from the starting lists."
        if self.unusual:
            noun = "event" if len(self.unusual) == 1 else "events"
            yield (
                f"Check the places in {len(self.unusual):,} {noun}, starting on line "
                f"{self.unusual[0]}. The best listed place differs from 1. "
                "StatsEye counts the lowest listed number as the winner."
            )
        if self.confirmed:
            noun = "result" if self.confirmed == 1 else "results"
            yield (
                f"Counted {self.confirmed:,} blank {noun} as DNF in events with finishers. "
                "Events with all results blank are unchanged."
            )


def checked_results(
    rows: list[dict],
    lines: list[int] | None = None,
    *,
    about: str | None = None,
    blank_as_dnf: bool = False,
) -> Results:
    """Validate a file before a missing result can change a winner or a dropout rate.

    The browser reads every competition (about=None). A command chooses one before
    parsing its results. Keep the low-level as_places conversion independent of the
    file policy for callers that already know which entries are non-finishers.
    """
    if about is not None:
        rows, lines = _selected(rows, about, lines)
    if not rows:
        return Results([], [], [], 0, 0, [])
    column = result_column(dict.fromkeys(k for row in rows for k in row))
    if lines is None:
        lines = list(range(2, len(rows) + 2))
    starters, source, fields = _starters(rows, lines, column)
    places = as_places(starters, source)
    missing, affected, unusual = [], 0, []
    for indexes in fields.values():
        blanks, best = _check_field(places, source, indexes)
        if best is None:
            continue  # Every result is blank.
        if best != 1 and len(indexes) > 1:
            unusual.append(source[indexes[0]])
        if blanks:
            missing.extend(blanks)
            affected += 1
    if missing and not blank_as_dnf:
        raise IncompleteResults(sorted(source[i] for i in missing), affected)
    for i in missing:
        places[i] = places[i] | {"place": "DNF"}
    return Results(starters, places, source, len(rows) - len(starters), len(missing), unusual)


def _starters(rows, lines, column):
    """Remove non-starters before assigning places or learning shared attributes."""
    fields = defaultdict(list)
    dns = {}
    seen = {}
    starters, source = [], []
    for row, line in zip(rows, lines, strict=True):
        for key in ("date", "race", "name"):
            if not str(row.get(key) or "").strip():
                raise ValueError(f"Missing {key} on line {line}. Supply it for every entry.")
        event = field_key(row)
        entry = event, row["name"]
        if entry in seen:
            raise ValueError(f"Duplicate entrant on lines {seen[entry]} and {line}. Keep one row per starter.")
        seen[entry] = line
        if str(row.get(column)).strip().upper() == "DNS":
            dns.setdefault(event, line)
            continue
        fields[event].append(len(starters))
        starters.append(row)
        source.append(line)
    for event, line in dns.items():
        if len(fields[event]) < 2:
            raise ValueError(
                f"Check {column} on line {line}. After excluding DNS entries, fewer than "
                "two starters remain. Correct the entries or omit this event."
            )

    return starters, source, fields


def _check_field(places, lines, indexes):
    """Separate a scheduled field from a partial result, even if all starters fell."""
    blanks, dnf, best = [], None, None
    for i in indexes:
        place = places[i]["place"]
        text = "" if place is None else str(place).strip()
        if not text:
            blanks.append(i)
        elif text.upper() == "DNF":
            dnf = lines[i]
        elif isfinite(number := float(text)):
            best = min(best, number) if best is not None else number
        else:
            raise ValueError(
                f"Check place on line {lines[i]}. Give a finite place, DNF for a "
                "non-finisher or DNS for a non-starter."
            )
    if best is None and dnf is not None:
        raise ValueError(
            f"Line {dnf} has DNF in an event with no finishers. "
            "Remove the event or leave every result blank for a future event."
        )
    return blanks, best
