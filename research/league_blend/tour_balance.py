"""Check neutral tennis confidence using both win records. See tour_balance.md."""

import argparse
from collections import defaultdict
from math import log
from pathlib import Path

from statseye.any_sport import DAY, names

from .opponents import samples
from .paired import Comparison, VerifyTrial, adjustment_slopes
from .report import scores
from .sports import VERSIONS
from .strength import adjusted
from .tour_activity import report_completed
from .tour_records import check_previous, summarize
from .tour_upsets import development

Baseline, Current = VERSIONS["v43"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.played = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        if self._tour is None:
            return
        for result in games:
            c = result.contest
            value = (result.margin > 0) - (result.margin < 0)
            for player, side in zip(names(c), (1, -1), strict=True):
                self.played[player].append((c.at, value * side))

    def record(self, player, at):
        history = [v for t, v in self.played.get(player, ()) if 0 < at - t <= 365 * DAY]
        return sum(history) / (4 + len(history))

    def components(self, game):
        q, a, p = super().components(game)
        players = names(game)
        if (
            self._tour is None
            or not game.neutral
            or p.draw >= 1 / 3
            or abs(p.home - p.away) <= 1e-15
            or any(t not in self.played for t in players)
        ):
            return q, a, p
        balance = sum(self.record(t, game.at) for t in players)
        shift = max(-0.15, min(0.15, 0.10 * balance))
        shift *= max(-1.0, min(1.0, log(p.home / p.away) / 0.30))
        return q, a, adjusted(p, shift)


class Verified(VerifyTrial, Current):
    trial = Trial


def diagnostic(pair, y):
    confidence = pair.max(2)
    gain = confidence[:, 1] - confidence[:, 0]
    values = scores(pair, y)
    for label, subset in (("higher", gain > 1e-12), ("lower", gain < -1e-12)):
        if subset.any():
            old, new = values[subset].mean(0)
            print(
                label,
                subset.sum(),
                *confidence[subset].mean(0),
                old[2],
                "changes",
                *(new - old)[:2],
            )
    print("Slopes", *adjustment_slopes(pair, y).mean(0))


def run_study(source, description, baseline, trial, verified, *, control, previous):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    models = (baseline, verified if args.check else trial)
    results = Comparison()
    results.rows[0].append("affected")
    decisions = []
    for first, last, lag, suffix, group, pooled in samples(
        models, development=args.development, workers=args.workers
    ):
        for tour, data in [*group, ("both", pooled)]:
            ok = summarize(results, tour + suffix, first == last, *data, version=control)
            if tour == "both" and lag == 1:
                decisions.append(ok)
        diagnostic(*pooled[1:])
        if args.development:
            views = development(group, args.workers, models=models, version=control)
            if args.check:
                views.check(Path(source).with_name(Path(source).stem + "_development.csv"))
            else:
                for row in views.rows:
                    print(",".join(row))
        else:
            report_completed(group, first, last, lag)
    if not args.development:
        check_previous(results, Path(source).with_name(previous))
    print("Required comparisons", decisions)
    if args.check:
        if not args.development:
            results.check(source)
        if decisions != ([True] if args.development else [True, True]):
            parser.exit(1, "Unexpected tennis decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


def main():
    run_study(
        __file__, __doc__, Baseline, Trial, Verified, control="v42", previous="tour_activity.csv"
    )


if __name__ == "__main__":
    main()
