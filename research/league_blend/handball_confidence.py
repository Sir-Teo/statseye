"""Check decisive handball probabilities with short team histories."""

import argparse
import csv
from math import exp, log
from pathlib import Path

import numpy as np

from statseye.adaptive import Chances
from statseye.league_blend import _clip

from .paired import Comparison, changed_picks
from .records import season_check
from .report import scores
from .sports import SEASONS, VERSIONS, inputs, paired_models

Baseline = VERSIONS["v19"][1]


class Trial(Baseline):
    def components(self, game):
        q, a, p = super().components(game)
        n = min(self._match(game).seen)
        if not 1 <= n < 5:
            return q, a, p
        shift = _clip(0.2 * (1 - n / 5) * log(p.home / p.away), 0.35)
        if not shift:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def compare(results, seasons, cutoff, restart):
    p, y, years = paired_models(
        "handball", seasons, cutoff, restart, Baseline, Trial, check_inputs=True
    )
    if (abs(np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)) > 0.35 + 1e-12).any():
        raise ValueError("Handball confidence exceeded limit")
    return summarize(results, restart, p, y, years, keep_favorites=True)


def summarize(results, restart, p, y, years, *, keep_favorites):
    values = scores(p, y)
    changed = changed_picks(p)
    affected = np.any(abs(p[:, 1] - p[:, 0]) > 1e-12, axis=1)
    groups = [("all", np.ones(len(p), dtype=bool)), ("affected", affected)]
    groups.extend((str(year), years == year) for year in np.unique(years))
    for name, mask in groups:
        ok = results.add(name, restart, values[mask])
        results.rows[-1].extend([str(changed[mask].sum()), str(affected[mask].sum())])
        if name == "all":
            picks = values[:, 1, 2].sum() - values[:, 0, 2].sum()
            passed = ok and (not changed.any() if keep_favorites else picks >= 0)
    wins, interval = season_check(values, years)
    print("Improved", *wins, "intervals", *interval.flat)
    return bool(passed)


def check_control(rows):
    with Path(__file__).with_name("handball.csv").open(newline="") as f:
        expected = [r[:6] for r in csv.reader(f) if r[0] != "affected"]
    if expected != [r[:6] for r in rows if r[0] != "affected"]:
        raise ValueError("Unexpected handball control")


def run_study(source, description, comparison, *, expected):
    parser = argparse.ArgumentParser(description=description)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    first, cutoff, last = SEASONS["hbl"]
    if args.development:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("hbl", first, last)
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected"])
    passed = [comparison(results, seasons, cutoff, r) for r in (True, False)]
    if not args.development:
        check_control(results.rows)
    print("Passed", passed)
    if args.check:
        results.check(source)
        if passed != expected:
            parser.exit(1, "Unexpected handball decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


def main():
    run_study(__file__, __doc__, compare, expected=[False, False])


if __name__ == "__main__":
    main()
