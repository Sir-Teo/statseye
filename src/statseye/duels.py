"""Read head-to-head times and lower-is-better scores as wins, draws and losses."""

from collections.abc import Iterable, Sequence
from decimal import Decimal, DecimalException
from math import isfinite

from . import finishes

SCORES = ("home_score", "away_score")
PAIRS = {
    "low_score": ("home_low_score", "away_low_score"),
    "elapsed": ("home_elapsed", "away_elapsed"),
}
_MEASURES = {name for pair in PAIRS.values() for name in pair}


def rule(columns: Iterable[str]) -> str:
    """Check the entire header before duplicate names are lost in a dictionary."""
    found = [c for c in columns if c in _MEASURES or c in SCORES]
    if len(set(found)) != len(found):
        twice = next(c for c in found if found.count(c) > 1)
        raise ValueError(f"Use exactly one result pair. The column {twice} appears twice.")
    if not any(c in _MEASURES for c in found):
        return ""
    for kind, pair in PAIRS.items():
        if len(found) == 2 and set(found) == set(pair):
            return kind
    raise ValueError(
        "Use exactly one result pair. Choose home_score and away_score, home_low_score "
        "and away_low_score, or home_elapsed and away_elapsed."
    )


def _text(cell) -> str:
    return "" if cell is None else str(cell).strip()


def margin(home, away) -> float | None:
    """Subtract CSV scores before rounding to the model's floating-point units."""
    try:
        if isinstance(home, str) and isinstance(away, str):
            if not home or not away:
                return None
            home, away = Decimal(home), Decimal(away)
        elif type(home) is not int or type(away) is not int:
            home, away = float(home), float(away)
        value = float(home - away)
    except (TypeError, ValueError, DecimalException):
        return None
    if not isfinite(value) or (not value and home != away):
        raise ValueError("Score difference outside the supported range")
    return value


def _check_scores(row: dict, line: int) -> None:
    """Only two blank cells denote a fixture. A numeric zero is a result."""
    if not all(key in row for key in SCORES):
        raise ValueError(f"Check line {line}. Give both home_score and away_score on every row.")
    cells = [_text(row[key]) for key in SCORES]
    for key, text in zip(SCORES, cells, strict=True):
        if not text:
            continue
        try:
            if isfinite(float(row[key])):
                continue
        except (TypeError, ValueError, OverflowError):
            pass
        raise ValueError(
            f"The game on line {line} has the score {text:.40} in {key}. "
            "Give two finite numbers or leave both scores blank for a future game."
        )
    if any(cells) and not all(cells):
        raise ValueError(
            f"Check line {line}. Give both scores or leave both blank for a future game."
        )
    if all(cells):
        try:
            gap = margin(*cells)
        except ValueError:
            gap = None
        if gap is None:
            raise ValueError(f"Check line {line}. Rescale the scores so their difference fits.")


def _scores(row: dict, kind: str) -> tuple[str, str]:
    for name in ("line", "total_line"):
        if _text(row.get(name)):
            raise ValueError(f"Leave {name} blank. Only wins, draws and losses are used")
    pair = PAIRS[kind]
    if not all(key in row for key in pair):
        raise ValueError(f"Give both {pair[0]} and {pair[1]} on every row")
    cells = [_text(row[key]) for key in pair]
    if not any(cells):
        return "", ""
    if not all(cells):
        raise ValueError("Give both results, use DNF for a non-finisher or leave both blank")
    if all(c.upper() == "DNF" for c in cells):
        raise ValueError("Both sides have DNF. Remove the game or give the winner's result")
    home, away = (
        Decimal("Infinity") if c.upper() == "DNF" else finishes.value(c, kind) for c in cells
    )
    return ("1" if home < away else "0", "1" if away < home else "0")


def as_scores(rows: list[dict], lines: Sequence[int] | None = None) -> list[dict]:
    """Validate file scores and remove raw outcomes before learning any features.

    File readers supply physical lines. Low-level callers may also pass partially
    known ordinary scores, which the replay and model treat as unplayed.
    """
    columns = set()
    for row in rows:
        columns.update(row)
    kind = rule(columns)
    if not kind:
        if lines is not None and columns.intersection(SCORES):
            for row, line in zip(rows, lines, strict=True):
                _check_scores(row, line)
        return rows
    result = []
    for i, row in enumerate(rows):
        try:
            home, away = _scores(row, kind)
        except ValueError as exc:
            line = lines[i] if lines is not None else i + 2
            raise ValueError(f"Check {kind} on line {line}. {exc}.") from None
        copy = {k: v for k, v in row.items() if k not in PAIRS[kind]}
        result.append(copy | {"home_score": home, "away_score": away})
    return result
