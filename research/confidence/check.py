"""Test a fixed confidence adjustment on one competition using earlier dates only."""

import argparse
import json
from collections.abc import Iterator, Sequence
from itertools import groupby
from math import exp, fsum, log
from operator import itemgetter
from pathlib import Path
from statistics import fmean

POWERS = (2 / 3, 1.0, 1.5)
PRIOR = (0.25, 0.5, 0.25)


def normalized(values: Sequence[float]) -> tuple[float, ...]:
    total = fsum(values)
    return tuple(v / total for v in values)


def loss(chances: Sequence[float], credit: Sequence[float]) -> float:
    """Apply the floor only when taking logs. Joint winners share the observation."""
    return -fsum(y * log(max(p, 1e-15)) for p, y in zip(chances, credit, strict=True) if y)


def adjusted(events: Sequence[dict]) -> Iterator[tuple[float, ...]]:
    """One competition's GUI replay. A whole date uses the same weights."""
    evidence = [log(p) for p in PRIOR]
    previous = ""
    for day, group in groupby(events, key=itemgetter("date")):
        if day <= previous:
            raise ValueError("supply one competition in date order")
        previous = day
        best = max(evidence)
        weights = normalized([exp(v - best) for v in evidence])
        changes = [[] for _ in POWERS]
        for event in group:
            options = [normalized([p**a for p in event["prediction"]]) for a in POWERS]
            yield tuple(
                fsum(w * p for w, p in zip(weights, outcome, strict=True))
                for outcome in zip(*options, strict=True)
            )
            for change, option in zip(changes, options, strict=True):
                change.append(loss(option, event["credit"]))
        for i, change in enumerate(changes):
            evidence[i] -= fsum(change)


def compare(events: Sequence[dict]) -> dict:
    """Half Brier and log loss, counting each event once regardless of field size."""
    if not events:
        raise ValueError("the replay needs at least one scored event")
    errors, logs = [], []
    for event, chances in zip(events, adjusted(events), strict=True):
        y = event["credit"]
        errors.append(0.5 * fsum((p - c) ** 2 for p, c in zip(chances, y, strict=True)))
        logs.append(loss(chances, y))
    original = fmean(e["brier"] for e in events)
    log_original = fmean(loss(e["prediction"], e["credit"]) for e in events)
    return dict(
        n=len(events),
        ordinary=original,
        candidate=fmean(errors),
        difference=fmean(errors) - original,
        log_ordinary=log_original,
        log_candidate=fmean(logs),
        log_difference=fmean(logs) - log_original,
        elo=fmean(e["rating_error"] for e in events),
        simple=fmean(e["baseline_error"] for e in events),
    )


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
    result = check(raw.rows, about=args.competition, details=True)
    if result.get("winner_order"):
        parser.error("verify side order in the original file before using these results")
    print(json.dumps(compare(result["events"]), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
