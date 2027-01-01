"""Check confidence from baseball runs allowed. See baseball_confidence.md."""

import argparse
from math import log
from pathlib import Path

from statseye.league_blend import _clip

from . import baseball_prevention
from .baseball_runs import run
from .paired import Comparison, VerifyTrial
from .sports import VERSIONS
from .strength import adjusted

Baseline, Current = VERSIONS["v56"]


class Trial(baseball_prevention.Trial):
    def components(self, game):
        q, a, p = Baseline.components(self, game)
        shift = 0.0
        if self._mix.draw_mode == "auto" and p.home != p.away:
            limit = min(0.10, abs(log(p.home / p.away)) / 2)
            shift = _clip(self.raw_shift(game), limit)
        new = adjusted(p, shift)
        if any((x == max(p)) != (y == max(new)) for x, y in zip(p, new, strict=True)):
            new, shift = p, 0.0
        if self.shifts is not None:
            self.shifts.append(shift)
        return q, a, new


class Verified(VerifyTrial, Current):
    trial = Trial

    def __init__(self, *, shifts=None, **options):
        super().__init__(**options)
        self.reference.shifts = shifts


def archive_scores(workers=2):
    """Compare v56 with v55 on the archive's longer continuous history."""
    from concurrent.futures import ProcessPoolExecutor
    from functools import partial

    from research.entrants.sources import History

    from . import archive
    from .sports import inputs

    sport, seasons = inputs("mlb", 2004, 2025)
    rows = [row for year in sorted(seasons) for row in seasons[year]]
    history = History("original", "mlb", sport, rows, set(seasons))
    compare = partial(archive.compare, model_type=Verified, reference=Baseline, keep_favorites=True)
    with ProcessPoolExecutor(workers) as pool:
        groups = archive.aggregate(pool.map(compare, [(history, True), (history, False)]))
    results = Comparison()
    for label in archive.RELEASE:
        [(_, values)] = groups[label]
        results.add(label, label != "continuous", values[:, 2:])
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--archive", action="store_true")
    parser.add_argument(
        "--omissions", action="store_true", help="Print scores omitting each season"
    )
    args = parser.parse_args()
    path = Path(__file__)
    if args.archive:
        if args.development or args.omissions:
            parser.error("Archive covers all seasons together")
        results = archive_scores(args.workers)
        path = path.with_name(path.stem + "_archive.csv")
    else:
        omissions = Comparison()
        results, checks, passed = run(
            args.workers, args.development, models=(Baseline, Verified), omissions=omissions
        )
        if not passed or any(int(row[10]) for row in results.rows[1:]):
            raise ValueError(f"Check baseball scores and favorites {checks}")
        if args.development:
            path = path.with_name(path.stem + "_development.csv")
        if args.check:
            omissions.check(path.with_name(path.stem + "_omissions.csv"))
    if args.check:
        results.check(path)
    else:
        for row in (omissions if args.omissions else results).rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
