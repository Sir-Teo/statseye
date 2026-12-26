"""Turn final scores or elapsed times into places within each field.

These numbers are outcomes. Remove them before the race model sees the rows, since
it uses other columns as facts known before the event. Keep the original row order.
"""

import re
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal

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


def selected_places(rows: Iterable[dict], about: str = "") -> list[dict]:
    """Only rank the chosen competition, retaining source line numbers for errors."""
    source = rows if isinstance(rows, list) else list(rows)
    chosen = select(source, about)
    lines = None
    if len(chosen) != len(source):
        label = about.strip()
        lines = [i for i, row in enumerate(source, 2) if competition(row) == label]
    return as_places(chosen, lines)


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
