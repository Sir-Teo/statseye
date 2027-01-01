"""Test a steeper draw response to differences in team strength in soccer."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from . import draws
from .paired import changed_picks
from .report import scores
from .sports import VERSIONS, paired_models

METRICS = ("half_brier", "log_loss", "correct", "draw_brier")


def compare(job):
    group, key, seasons, cutoff, restart = job
    p, y, _ = paired_models("soccer", seasons, cutoff, restart, *VERSIONS["v14"], draw_change=True)
    error = (p[:, :, 1] - (y == 1)[:, None]) ** 2
    return group, restart, key, np.dstack((scores(p, y), error)), int(changed_picks(p).sum())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--development", action="store_true")
    modes.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results, changed = defaultdict(dict), defaultdict(dict)
    with ProcessPoolExecutor(args.workers) as pool:
        for group, restart, key, metrics, count in pool.map(compare, draws.jobs(args.development)):
            if key in results[group, restart]:
                raise ValueError("Repeated division")
            results[group, restart][key] = metrics
            changed[group, restart][key] = count
    rows = [
        [
            "group",
            "history",
            "division",
            "games",
            *(f"{s}_{k}" for s in ("base", "trial") for k in METRICS),
            "net_picks",
            "changed_picks",
        ]
    ]
    with Path(__file__).with_name("settings.csv").open(newline="") as f:
        controls = {
            (r["group"], r["history"], r["division"]): [r["games"], *(r[k] for k in METRICS)]
            for r in csv.DictReader(f)
            if r["sport"] == "soccer" and r["promotion"] == "True"
        }
    for (group, restart), leagues in results.items():
        history = "restart" if restart else "continuous"
        print(group, history)
        draws.report(leagues)
        counts = changed[group, restart]
        counts["all"] = sum(counts.values())
        for key, v in [("all", np.concatenate(list(leagues.values()))), *sorted(leagues.items())]:
            net = (v[:, 1, 2] - v[:, 0, 2]).sum()
            row = [
                group,
                history,
                key,
                str(len(v)),
                *(f"{x:.9f}" for x in v.mean(0).flat),
                f"{net:g}",
                str(counts[key]),
            ]
            if not args.development and row[3:8] != controls.pop((group, history, key)):
                raise ValueError(f"Changed v13 control for {key}")
            rows.append(row)
    if not args.development and controls:
        raise ValueError("Missing divisions")
    if args.check:
        with Path(__file__).with_suffix(".csv").open(newline="") as f:
            if rows != list(csv.reader(f)):
                parser.exit(1, "Soccer balance comparison changed\n")
        draws.check(results)
    else:
        for row in rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
