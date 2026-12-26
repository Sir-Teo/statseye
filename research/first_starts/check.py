"""Check the first-appearance adjustment on one historical competition."""

import argparse
import json
from collections.abc import Iterator, Sequence
from datetime import date
from itertools import groupby
from math import exp, fsum, log
from pathlib import Path
from statistics import fmean

from research.confidence.check import loss

PRECISION = 4.0
LIMIT = log(2)


def _day(event: dict) -> date:
    return date.fromisoformat(event["date"])


def adjusted(events: Sequence[dict]) -> Iterator[tuple[float, ...]]:
    """Issue a full date before using its results. Draw probabilities stay fixed."""
    residual = information = 0.0
    previous = None
    for day, contests in groupby(events, key=_day):
        if previous is not None and day <= previous:
            raise ValueError("supply one competition in date order")
        previous = day
        shift = residual / (PRECISION + information)
        factor = exp(max(-LIMIT, min(LIMIT, shift)))
        changes, weights = [], []
        for event in contests:
            original = tuple(event["prediction"])
            counts = event["appearances"]
            pairs = list(zip(original, counts, strict=True))
            new = fsum(p for p, n in pairs if n == 0)
            returning = fsum(p for p, n in pairs if n is not None and n > 0)
            if not new or not returning:
                yield original
                continue
            if factor == 1:
                yield original
            else:
                scale = (new + returning) / (new * factor + returning)
                yield tuple(
                    p if n is None else p * scale * (factor if n == 0 else 1) for p, n in pairs
                )

            # The evidence describes the original forecast conditional on a winner.
            # An observed draw gives no evidence about which side would win.
            credit = list(zip(event["credit"], counts, strict=True))
            if any(y for y, n in credit if n is None):
                continue
            q = new / (new + returning)
            changes.append(fsum(y for y, n in credit if n == 0) - q)
            weights.append(q * (returning / (new + returning)))
        residual += fsum(changes)
        information += fsum(weights)


def _brier(chances: Sequence[float], credit: Sequence[float]) -> float:
    return 0.5 * fsum((p - y) ** 2 for p, y in zip(chances, credit, strict=True))


def _summary(rows: list[dict]) -> dict:
    return dict(
        events=len(rows),
        changed=sum(r["changed"] for r in rows),
        **{key: fmean(r[key] for r in rows) for key in rows[0] if key != "changed"},
    )


def compare(events: Sequence[dict]) -> dict:
    """Score the entire outcome vector, including draws, once per event."""
    if not events:
        raise ValueError("the replay needs at least one scored event")
    all_rows, mixed = [], []
    for event, trial in zip(events, adjusted(events), strict=True):
        p, y = event["prediction"], event["credit"]
        counts = event["appearances"]
        ordinary, candidate = _brier(p, y), _brier(trial, y)
        log_ordinary, log_candidate = loss(p, y), loss(trial, y)
        row = dict(
            changed=tuple(p) != trial,
            ordinary=ordinary,
            candidate=candidate,
            difference=candidate - ordinary,
            log_ordinary=log_ordinary,
            log_candidate=log_candidate,
            log_difference=log_candidate - log_ordinary,
        )
        all_rows.append(row)
        if 0 in counts and any(n for n in counts):
            first = [i for i, n in enumerate(counts) if n == 0]
            mixed.append(
                dict(
                    **row,
                    new_original=fsum(p[i] for i in first),
                    new_adjusted=fsum(trial[i] for i in first),
                    new_actual=fsum(y[i] for i in first),
                )
            )
    return _summary(all_rows) | {"mixed": _summary(mixed) if mixed else None}


def main() -> None:
    from statseye.gui import history, race_history
    from statseye.gui.read import read

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--competition", default="")
    args = parser.parse_args()
    raw = read(args.file.read_bytes(), args.file.name)
    if raw.told or raw.kind not in {"games", "races"}:
        parser.error("check the file and any import warnings in statseye gui first")
    check = history.check if raw.kind == "games" else race_history.check
    try:
        result = check(raw.rows, about=args.competition, details=True)
    except ValueError as exc:
        parser.error(str(exc))
    if result.get("winner_order"):
        parser.error("verify side order in the original file before using these results")
    print(json.dumps(compare(result["events"]), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
