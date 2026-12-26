"""Turn final scores or elapsed times into places within each field.

These numbers are outcomes. Remove them before the race model sees the rows, since
it uses other columns as facts known before the event. Keep the original row order.
"""

import re
from collections import defaultdict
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


def _value(text: str, column: str) -> Decimal:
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


def as_places(rows: list[dict], lines: list[int] | None = None) -> list[dict]:
    """Assign competition ranks (1, 1, 3). Blank fields are upcoming events."""
    if not rows:
        return rows
    column = result_column(dict.fromkeys(key for row in rows for key in row))
    if column == "place":
        return rows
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
        key = row["date"], row["race"]
        if text.upper() == "DNF":
            item["place"] = "DNF"
            nonfinishers.setdefault(key, line)
        elif text:
            try:
                value = _value(text, column)
            except ValueError as exc:
                raise ValueError(
                    f"Check {column} on line {line}. {exc}. Write DNF for a non-finisher."
                ) from None
            fields[key].append((value, i))

    for key, line in nonfinishers.items():
        if key not in fields:
            raise ValueError(
                f"Line {line} has DNF in an event with no finishers. Remove the event or "
                "leave every result blank for a future event."
            )
    for field in fields.values():
        field.sort(key=lambda pair: pair[0], reverse=column == "high_score")
        previous = None
        for position, (value, i) in enumerate(field, 1):
            if value != previous:
                rank = str(position)
                previous = value
            ranked[i]["place"] = rank
    return ranked
