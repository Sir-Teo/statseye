"""Match changed favorites across both basketball histories. See basketball_venue.md."""

import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from statseye.any_sport import names

from . import basketball_agreement, basketball_venue
from .form import SPLIT
from .paired import Comparison, changed_picks
from .report import scores
from .sports import inputs, paired_models


def replay(job, *, models):
    baseline, trial = models
    key, restart = job
    first, cutoff, end = SPLIT[key]
    sport, seasons = inputs(key, cutoff if restart else first, end)
    ids = []

    class Logged(trial):
        def components(self, game):
            ids.append((game.season, game.event, *names(game)))
            return super().components(game)

    p, y, _ = paired_models(sport, seasons, cutoff, restart, baseline, Logged, check_inputs=True)
    return ids, p, y


def breakdown(restarted, continuous):
    keys, p, y = restarted
    all_keys, q, actual = continuous
    for ids, forecasts, outcomes in (restarted, continuous):
        if not len(ids) == len(set(ids)) == len(forecasts) == len(outcomes):
            raise ValueError("Missing or duplicate fixture")
    index = {k: i for i, k in enumerate(all_keys)}
    if not index.keys() >= set(keys):
        raise ValueError("Missing continuous fixture")
    shared = np.array([index[k] for k in keys])
    if not np.array_equal(y, actual[shared]):
        raise ValueError("Mismatched fixture result")
    extra = np.ones(len(q), dtype=bool)
    extra[shared] = False
    before, after = changed_picks(p), changed_picks(q)
    both = before & after[shared]
    rows = []
    for mode, pair, outcomes, indices, unique in [
        ("restart", p, y, np.arange(len(p)), before & ~both),
        ("continuous", q, actual, shared, after[shared] & ~both),
    ]:
        values = scores(pair, outcomes)
        delta = values[:, 1, 2] - values[:, 0, 2]
        for label, mask in (("both", both), ("this_history_only", unique)):
            take = indices[mask]
            rows.append([mode, label, str(len(take)), f"{delta[take].sum():g}"])
        if mode == "continuous":
            rows.append([mode, "extra_games", str(after[extra].sum()), f"{delta[extra].sum():g}"])
    return rows


def report(pairs, snapshot):
    results = Comparison()
    results.rows = [["sample", "history", "change", "changed_picks", "net_picks"]]
    with snapshot.open(newline="") as f:
        reference = {(r[0], r[1]): r[:11] for r in csv.reader(f)}
    for key in SPLIT:
        for mode in ("restart", "continuous"):
            _, p, y = pairs[key, mode]
            sample = Comparison()
            sample.add(key, mode == "restart", scores(p, y))
            if [*sample.rows[-1], str(changed_picks(p).sum())] != reference[key, mode]:
                raise ValueError("Venue replay changed")
        for row in breakdown(pairs[key, "restart"], pairs[key, "continuous"]):
            results.rows.append([key, *row])
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--agreement", action="store_true", help="Check the agreement trial")
    args = parser.parse_args()
    study = basketball_agreement if args.agreement else basketball_venue
    run = partial(replay, models=(study.Baseline, study.Trial))
    output = Path(__file__).with_name(
        "venue_picks-agreement.csv" if args.agreement else "venue_picks.csv"
    )
    jobs = [(key, r) for key in SPLIT for r in (True, False)]
    with ProcessPoolExecutor(4) as pool:
        pairs = {
            (key, "restart" if r else "continuous"): data
            for (key, r), data in zip(jobs, pool.map(run, jobs), strict=True)
        }
    results = report(pairs, Path(study.__file__).with_suffix(".csv"))
    if args.check:
        results.check(output)
    else:
        for row in results.rows:
            print(",".join(row))
