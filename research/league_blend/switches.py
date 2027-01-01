"""Where did v19 change basketball picks? See switches.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from .archive import inventory
from .paired import Comparison, changed_picks
from .records import season_check
from .report import scores
from .sports import VERSIONS, paired_models
from .surprises import check_archive


def replay(job, *, models=VERSIONS["v19"]):
    history, restart = job
    seasons = defaultdict(list)
    for row in history.rows:
        seasons[int(row["season"])].append(row)
    if set(seasons) != history.years:
        raise ValueError("Unexpected basketball seasons")
    p, y, years = paired_models(
        history.sport,
        seasons,
        min(history.years),
        restart,
        *models,
        check_inputs=True,
        minimum=2 if restart else 20,
    )
    labels = np.array([f"{history.league}-{year}" for year in years])
    return p, y, labels


def attribution(p, y):
    values = scores(p, y)
    changed = changed_picks(p)
    winners = p == p.max(axis=2, keepdims=True)
    credit = winners / winners.sum(axis=2, keepdims=True)
    expected = (p[:, 1] * (credit[:, 1] - credit[:, 0])).sum(axis=1)
    return values, changed, expected


def add(results, key, restart, p, y, labels):
    values, changed, expected = attribution(p, y)
    results.add(key, restart, values)
    brier = values[:, 1, 0] - values[:, 0, 0]
    _, bounds = season_check(values, labels)
    delta = values[:, 1, 2] - values[:, 0, 2]
    results.rows[-1].extend(
        [
            str(len(np.unique(labels))),
            str(changed.sum()),
            *(f"{v:g}" for v in values[changed, :, 2].sum(axis=0)),
            f"{expected.sum():.5f}",
            *(
                f"{v:.9f}"
                for v in (
                    brier[changed].sum() / len(p),
                    brier[~changed].sum() / len(p),
                    *bounds[:, 2],
                )
            ),
            str(np.sum(delta > 0)),
            str(np.sum(delta < 0)),
        ]
    )


def by_history(workers, *, models, expected_label):
    """Attribute changed picks using the archive's two scoring cutoffs."""
    histories = [h for h in inventory(Path(".data")) if h.sport == "basketball"]
    jobs = [(h, r) for h in histories for r in (True, False)]
    results = Comparison()
    results.rows[0].extend(
        [
            "league_seasons",
            "changed_picks",
            "old_correct_changed",
            "new_correct_changed",
            expected_label,
            "changed_half_brier_contribution",
            "same_half_brier_contribution",
            "correct_low95",
            "correct_high95",
            "gained",
            "lost",
        ]
    )
    pooled = defaultdict(list)
    with ProcessPoolExecutor(workers) as pool:
        for (h, r), data in zip(jobs, pool.map(partial(replay, models=models), jobs), strict=True):
            add(results, f"{h.league}-{min(h.years)}-{max(h.years)}", r, *data)
            pooled[r].append(data)
    for r, blocks in pooled.items():
        add(results, "pooled", r, *(np.concatenate(v) for v in zip(*blocks, strict=True)))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = by_history(args.workers, models=VERSIONS["v19"], expected_label="expected_net_at_v19")
    check_archive([r for r in results.rows if r[0] == "pooled"], [("v16", 3), ("v19", 6)])
    if args.check:
        results.check(__file__)
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
