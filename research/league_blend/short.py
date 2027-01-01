"""Test the fixed winner confidence rule on short histories. See short.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from research.adaptive.simulation import league

from .archive import RELEASE, inventory
from .decisive import passes, replay
from .paired import Comparison, changed_picks
from .records import season_check
from .report import EXPECTED, scores
from .sports import SEASONS, inputs

SEEDS = range(12000, 12384)


def jobs(root):
    for history in inventory(root):
        seasons = defaultdict(list)
        for row in history.rows:
            year = int(row["season"])
            if year in history.years:
                seasons[year].append(row)
        for year in sorted(history.years):
            yield history.source, history.league, {year: seasons[year]}
    for key in SEASONS:
        yield "restart", key, None
    for seed in SEEDS:
        yield "simulation", seed, None


def evaluate(job):
    mode, key, seasons = job
    if mode == "restart":
        _, cut, last = SEASONS[key]
        key, seasons = inputs(key, cut, last)
    elif mode == "simulation":
        seasons = {0: league(key)[0]}
    meta, p = replay(seasons, min(seasons), True, opening=True)
    if meta[:, 0].max() >= 100:
        raise ValueError("Outside opening window")
    v = scores(p[:, :2], meta[:, -1])
    return mode, key, np.column_stack((meta[:, 0], changed_picks(p))), v


def reference(mode, sample, values):
    with Path(__file__).with_name("decisive.csv").open(newline="") as f:
        row = next(r for r in csv.DictReader(f) if r["sample"] == mode and r["group"] == sample)
    expected = [
        row[f"{model}_{metric}"]
        for model in ("v13", "trial")
        for metric in ("half_brier", "log_loss", "correct")
    ]
    if len(values) != int(row["games"]) or [f"{x:.9f}" for x in values.mean(0).flat] != expected:
        raise ValueError(f"Changed {mode} {sample} results")


def report(mode, groups, comparison):
    labels = np.concatenate([np.repeat(k, len(m)) for k, m, _ in groups])
    meta = np.concatenate([m for _, m, _ in groups])
    values = np.concatenate([v for _, _, v in groups])
    n, changed = meta.T
    if mode == "simulation":
        seeds, sizes = np.unique(labels, return_counts=True)
        if list(seeds) != list(SEEDS) or not (sizes == 96).all():
            raise ValueError("Unexpected simulation coverage")
    masks = {"all": n >= 2, "2-19": n < 20, "20-99": n >= 20}
    required = {
        "transfer": {"all"},
        "original": {"2-19", "20-99"},
        "archive": {"2-19", "20-99"},
        "restart": {"2-19", "20-99"},
        "simulation": {"20-99"},
    }.get(mode, set())
    ok = True
    for name, mask in masks.items():
        v = values[mask]
        if not len(v):
            raise ValueError(f"Missing {mode} {name}")
        if name != "all":
            if mode == "archive" and len(v) != RELEASE[name][0]:
                raise ValueError("Unexpected archive coverage")
            if mode == "original":
                if len(v) != EXPECTED[name]:
                    raise ValueError("Unexpected original coverage")
                reference("opening", name, v)
            if mode == "restart":
                reference("restart", name, v)
        delta = (v[:, 1] - v[:, 0]).sum(0)
        wins, interval = season_check(v, labels[mask])
        comparison.add(f"{mode} {name}", mode != "simulation", v)
        print("Changed picks", changed[mask].sum())
        print(
            mode,
            name,
            "improved",
            *wins,
            "of",
            len(np.unique(labels[mask])),
            "interval",
            *interval.flat,
        )
        if name in required:
            ok &= passes(delta, True)
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--check", action="store_true", help="Reproduce the reported scores and decision"
    )
    args = parser.parse_args()
    comparison = Comparison()
    groups = defaultdict(list)
    with ProcessPoolExecutor(args.workers) as pool:
        for mode, key, meta, v in pool.map(evaluate, jobs(Path(".data"))):
            if args.check and meta[:, 1].any():
                parser.exit(1, f"Unexpected changed pick in {mode} {key}\n")
            groups[mode].append((key, meta, v))
    groups["transfer"] = groups["america"] + groups["soccer"]
    groups["archive"] = groups["original"] + groups["transfer"]
    failed = [
        mode
        for mode in (
            "original",
            "restart",
            "america",
            "soccer",
            "transfer",
            "archive",
            "simulation",
        )
        if not report(mode, groups[mode], comparison)
    ]
    print("Failed comparisons", failed)
    if args.check:
        comparison.check(__file__)
        if failed != ["transfer", "archive"]:
            parser.exit(1, "Unexpected opening decision\n")


if __name__ == "__main__":
    main()
