"""How confident was v34 when it changed a recent NBA pick? See standings_picks.md."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .form import SPLIT
from .paired import Comparison, changed_picks
from .report import scores
from .sports import VERSIONS, inputs, paired_models


def summarize(p, values):
    changed = changed_picks(p)
    if not changed.any():
        raise ValueError("Expected at least one changed favorite")
    confidence = p[changed, 1].max(axis=1)
    diff = values[:, 1, :2] - values[:, 0, :2]
    return [
        str(changed.sum()),
        *(f"{n:g}" for n in values[changed, :, 2].sum(axis=0)),
        f"{confidence.sum():.6f}",
        f"{confidence.max():.6f}",
        *(f"{x:.9f}" for mask in (changed, ~changed) for x in diff[mask].sum(0) / len(p)),
    ]


def replay(restart):
    first, cutoff, end = SPLIT["nba_recent"]
    sport, seasons = inputs("nba_recent", first, end)
    return paired_models(sport, seasons, first, restart, *VERSIONS["v34"], check_inputs=True)


def report(pairs):
    first, cutoff, end = SPLIT["nba_recent"]
    results = Comparison()
    results.rows[0].extend(
        [
            "changed_picks",
            "old_correct_changed",
            "new_correct_changed",
            "expected_correct_at_v34",
            "max_favorite_at_v34",
            "changed_brier_contribution",
            "changed_log_contribution",
            "same_brier_contribution",
            "same_log_contribution",
        ]
    )
    with Path(__file__).with_name("basketball_standings.csv").open(newline="") as f:
        reference = {r[1]: r[:11] for r in csv.reader(f) if r[0] == "nba_recent"}
    for restart, (p, y, years) in zip((True, False), pairs, strict=True):
        if set(years) != set(range(first, end + 1)):
            raise ValueError("Missing or unexpected NBA seasons")
        for label, mask in (("development", years < cutoff), ("nba_recent", years >= cutoff)):
            values = scores(p[mask], y[mask])
            results.add(label, restart, values)
            row = results.rows[-1]
            row.extend(summarize(p[mask], values))
            if label == "nba_recent" and row[:11] != reference[row[1]]:
                raise ValueError("Recent NBA comparison changed")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with ProcessPoolExecutor(2) as pool:
        results = report(pool.map(replay, (True, False)))
    if args.check:
        results.check(__file__)
    else:
        for row in results.rows:
            print(",".join(row))
