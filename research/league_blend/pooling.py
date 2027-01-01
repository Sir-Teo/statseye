"""Test a revised draw estimate conditional on scoring margins. See pooling.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import sqrt
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.league_blend import _clip

from . import unknown, width
from .gap import ARCHIVE
from .replay import jobs as archive_jobs
from .report import EXPECTED
from .sports import SEASONS
from .unknown import HISTORIES

BANKS = {
    **width.BANKS,
    "extended": range(9600, 9984),
    "winner": range(11000, 11384),
    "unseen": range(13000, 13384),
}


def adjust(model, game, p):
    m = model._match(game)
    r = m.step / m.scale * sqrt(1 - m.draws / m.prior)

    def unit(x):
        return min(1, max(0, x))

    if not m.draws:
        middle = unit((r - 0.2) / 0.15) * unit((1 - r) / 0.15)
        change = -0.50 * p.draw * unit(1 - m.prior / 20) * (1 - middle)
    else:
        mix = model._mix
        _, _, win = mix._project(m)
        balance = (1 - 0.65 * (2 * win - 1) ** 2) * (mix.games + 32) / (mix.balance + 32)
        gap = _clip(0.225 * balance - p.draw, 0.10)
        trend = min(1, abs(mix._trend(m)))
        change = (
            unit(10 * m.draws / m.prior)
            * unit((r - 0.35) / 0.1)
            * (0.25 * 500 / (500 + m.prior) * gap - 0.10 * p.draw * trend)
        )
    if not change:
        return p
    draw = p.draw + change
    ratio = (1 - draw) / (1 - p.draw)
    return Chances(ratio * p.home, draw, ratio * p.away)


def report(mode, groups, *, rows=None, banks=BANKS, keep_favorites=False, version="v13"):
    labels = np.concatenate([np.repeat(k, len(meta)) for k, meta, _ in groups])
    meta = np.concatenate([m for _, m, _ in groups])
    values = np.concatenate([v for _, _, v in groups])
    n, draws, jump, _, changed = meta.T
    if keep_favorites and changed.any():
        raise ValueError("Changed a favorite")
    if not np.isfinite(values).all():
        raise ValueError("Invalid scores")
    if mode in HISTORIES:
        unknown.check_control(mode, labels, values[:, :, :3], version=version)
    elif mode in ARCHIVE:
        if len(np.unique(labels)) != 13 or len(n) != ARCHIVE[mode]:
            raise ValueError("Unexpected archive coverage")
        if mode == "opening" and (n < 20).sum() != EXPECTED["2-19"]:
            raise ValueError("Unexpected opening sample")
    else:
        seeds = width.POOLED if mode == "pooled" else banks[mode]
        unique, counts = np.unique(labels, return_counts=True)
        if list(unique) != list(seeds) or not (counts == 336).all():
            raise ValueError("Unexpected simulation coverage")
    unknown.report(mode, groups, seeds={**banks, "pooled": width.POOLED}, rows=rows)
    if mode == "full":
        for name in np.unique(labels):
            v = values[labels == name]
            print("League", name, len(v), "change in totals", *(v[:, 1] - v[:, 0]).sum(0))
    for group, mask in [("after-first-draw", draws > 0), ("before-first-draw", draws == 0)]:
        if mask.any():
            print(mode, group, "change in totals", *(values[mask, 1] - values[mask, 0]).sum(0))

    def diff(mask):
        if not mask.any():
            raise ValueError("Missing subgroup")
        return (values[mask, 1] - values[mask, 0]).sum(0)

    delta = diff(n >= 2)
    if mode in ARCHIVE:
        return bool((delta[:2] <= 0).all() and delta[2] >= 0)
    ok = width.passes(delta, mode in HISTORIES)
    if mode not in HISTORIES and mode not in ("validation", "fresh", "development"):
        ok &= width.passes(diff(labels % 2 == 0), False)
        ok &= width.passes(diff(jump == 1), False)
    return bool(ok)


def main():
    run(__file__, __doc__, adjust, BANKS, expected=["full"])


def check_controls(rows, reference, *, adopted=None):
    """Reproduce all earlier samples, counts and control scores before adding new banks."""
    with Path(reference).with_suffix(".csv").open(newline="") as f:
        if adopted is None:
            expected = [r[:7] for r in csv.reader(f)]
        else:
            # The adopted trial is the baseline for the next comparison.
            header, *body = csv.reader(f)
            metrics = ["half_brier", "log_loss", "correct", "draw_brier"]
            if header[7:11] != [f"trial_{m}" for m in metrics]:
                raise ValueError("Missing earlier trial scores")
            expected = [[*header[:3], *(f"{adopted}_{m}" for m in metrics)]]
            expected.extend([*r[:3], *r[7:11]] for r in body)
    histories = {r[0] for r in expected}
    if [r[:7] for r in rows if r[0] in histories] != expected:
        raise ValueError("Earlier draw control scores or coverage changed")


def run(
    source,
    description,
    trial,
    banks,
    *,
    expected,
    keep_favorites=False,
    reference=None,
    control_factory=None,
    version="v13",
):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--csv", type=Path, help="Save aggregate results in a new file")
    args = parser.parse_args()
    tasks = {
        **dict.fromkeys(HISTORIES, SEASONS),
        **{m: archive_jobs("continuous" if m == "full" else m) for m in ARCHIVE},
        **banks,
    }
    jobs = [(mode, k) for mode, keys in tasks.items() for k in keys]
    results = defaultdict(list)
    passed = {}
    rows = [
        [
            "history",
            "sample",
            "games",
            *(
                f"{model}_{metric}"
                for model in (version, "trial")
                for metric in ("half_brier", "log_loss", "correct", "draw_brier")
            ),
            "net_picks",
            "changed_picks",
        ]
    ]
    compute = partial(
        unknown.evaluate, version=version, seeds=banks, trial=trial, control_factory=control_factory
    )
    summarize = partial(
        report, banks=banks, rows=rows, keep_favorites=keep_favorites, version=version
    )
    with ProcessPoolExecutor(args.workers) as pool:
        for mode, key, meta, values in pool.map(compute, jobs):
            results[mode].append((key, meta, values))
            if len(results[mode]) == len(tasks[mode]):
                passed[mode] = summarize(mode, results[mode])
                print("Decision", mode, passed[mode], flush=True)
    passed["pooled"] = summarize("pooled", results["validation"] + results["fresh"])
    if passed.keys() != tasks.keys() | {"pooled"}:
        raise ValueError("Missing comparison")
    required = passed.keys() - {"development", "pairs", "opening"}
    failed = sorted(k for k in required if not passed[k])
    print("Failed comparisons", failed)
    if reference:
        check_controls(rows, reference, adopted=None if version == "v13" else version)
    if args.csv:
        with args.csv.open("x", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
    if args.check:
        with Path(source).with_suffix(".csv").open(newline="") as f:
            if rows != list(csv.reader(f)):
                parser.exit(1, "Draw comparison scores or coverage changed\n")
        if failed != expected:
            parser.exit(1, "Unexpected draw comparison decision\n")


if __name__ == "__main__":
    main()
