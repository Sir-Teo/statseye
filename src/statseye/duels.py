"""Read head-to-head times and lower-is-better scores as wins, draws and losses."""

from collections.abc import Iterable, Sequence
from decimal import Decimal

from . import finishes

PAIRS = {
    "low_score": ("home_low_score", "away_low_score"),
    "elapsed": ("home_elapsed", "away_elapsed"),
}
_MEASURES = {name for pair in PAIRS.values() for name in pair}


def rule(columns: Iterable[str]) -> str:
    """Check the entire header before duplicate names are lost in a dictionary."""
    found = [c for c in columns if c in _MEASURES or c in ("home_score", "away_score")]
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
    """Preserve side order and remove both raw outcomes before learning any features."""
    columns = set()
    for row in rows:
        columns.update(row)
    kind = rule(columns)
    if not kind:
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
