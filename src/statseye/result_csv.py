"""Read result files without losing column positions or physical line numbers."""

import csv
import re
from collections.abc import Callable, Sequence
from datetime import datetime


def timestamp(text: str) -> datetime:
    """Read an ISO timestamp without silently correcting a bad UTC offset."""
    when = datetime.fromisoformat(text)
    # A sign immediately after the date looks like a UTC offset. Python
    # would instead read it as a separator followed by a local time.
    if len(text) > 8 and re.match(r"(?:\d{4}-\d\d-\d\d|\d{8})[+-]", text):
        raise ValueError(text)
    # Python normalizes offsets such as +01:60 to +02:00. A changed offset
    # can move a kickoff across the cutoff for a prospective forecast.
    if when.tzinfo is not None and not re.search(
        r"(?:Z|[+-]\d{2}(?::?[0-5]\d){0,2}(?:[.,]\d+)?)$", text
    ):
        raise ValueError(text)
    return when


def tidy(name: str) -> str:
    """Compare headings as the import form does, keeping the actual names intact."""
    return re.sub(r"[\s-]+", "_", name.strip().lower())


def check_width(cells: Sequence, columns: Sequence, line: int) -> None:
    """Require an explicit cell for each result, including an intentionally blank one."""
    if len(cells) == len(columns):
        return
    fix = (
        "Include a cell for every column, even if blank."
        if len(cells) < len(columns)
        else "Remove extra cells or put quotes around text containing commas."
    )
    raise ValueError(
        f"Check line {line}. Found {len(cells)} cells for {len(columns)} columns. {fix}"
    )


def _records(reader, first_line):
    """Keep blank lines in the count. A quoted cell can span several physical lines."""
    start = 1
    try:
        for cells in reader:
            if cells:
                yield start if first_line else reader.line_num, cells
            start = reader.line_num + 1
    except csv.Error as exc:
        if "limit" in str(exc) or "unexpected end" in str(exc):
            fix = "a quote is opened and not closed, or a cell is too long. Check the quotes and cell lengths."
        else:
            fix = f"{exc}. Check the commas and quotes."
        raise ValueError(f"The record on line {start} cannot be read as CSV: {fix}") from None


def load(
    path, headings: Callable[[list[str], int], str], *, first_line: bool = False
) -> tuple[list[dict], list[int], str]:
    """Check the header, then return rows, physical lines and the scoring rule.

    Match the form's convention of citing the last line of a record. The season
    application cites the first line instead.
    """
    rows, lines = [], []
    with open(path, encoding="utf-8-sig", newline="") as f:
        records = _records(csv.reader(f, strict=True), first_line)
        line, columns = next(records, (1, []))
        rule = headings(columns, line)
        seen = set()
        for name in columns:
            key = tidy(name)
            if key in seen:
                raise ValueError(f"The column {name!r} appears twice on line {line}. Rename one.")
            seen.add(key)
        for line, cells in records:
            check_width(cells, columns, line)
            rows.append(dict(zip(columns, cells, strict=True)))
            lines.append(line)
    return rows, lines, rule
