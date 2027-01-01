"""Test Australian football margins against shared opponents. See afl_shared.md."""

import argparse
from collections import defaultdict
from itertools import product
from math import fsum
from pathlib import Path

import numpy as np

from statseye.any_sport import names

from .afl import summarize
from .afl_favorites import check_control
from .paired import Comparison, adjustment_slopes
from .report import scores
from .sports import SEASONS, VERSIONS, inputs, paired_models
from .standings_picks import summarize as describe_picks
from .strength import adjusted

Baseline = VERSIONS["v46"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        enabled = sport == "australian-football" and self._mix.draw_mode == "auto"
        self.meetings = defaultdict(dict) if enabled else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.meetings is None:
            return
        for result in games:
            c = result.contest
            h, a = names(c)
            role = int(not c.neutral)
            for team, other, sign in ((h, a, 1), (a, h, -1)):
                record = self.meetings[c.season, team].setdefault(other, [])
                record.append((c.at, sign * role, sign * result.margin))

    def shift(self, game):
        scale = self._adaptive._scale
        if self.meetings is None or not scale:
            return 0.0
        h, a = (self.meetings.get((game.season, t), {}) for t in names(game))
        edges, weights = [], []
        for opponent in h.keys() & a.keys():
            first = [r for r in h[opponent] if r[0] < game.at]
            second = [r for r in a[opponent] if r[0] < game.at]
            for (_, role1, x), (_, role2, y) in product(first, second):
                if role1 == role2:
                    w = 1 / (len(first) * len(second))
                    edges.append(w * max(-1, min(1, (x - y) / scale)))
                    weights.append(w)
        return 0.10 * fsum(edges) / (4 + fsum(weights))

    def components(self, game):
        q, a, p = super().components(game)
        return q, a, adjusted(p, self.shift(game))


def evaluate(
    results,
    seasons,
    cutoff,
    restart,
    *,
    models=(Baseline, Trial),
    limit=0.10,
    positive=True,
    preserve=False,
):
    p, y, years = paired_models(
        "australian-football", seasons, cutoff, restart, *models, check_inputs=True
    )
    z = np.log(p[:, :, 0] / p[:, :, 2])
    shift = z[:, 1] - z[:, 0]
    if np.max(abs(shift)) > limit + 1e-12:
        raise ValueError("Exceeded the adjustment limit")
    changed = abs(shift) > 1e-12
    groups = {
        "supports": changed & (z[:, 0] * shift > 0),
        "opposes": changed & (z[:, 0] * shift < 0),
    }
    losses, picks = summarize(results, restart, p, y, years, groups=groups, preserve=preserve)
    if not preserve:
        print("Changed favorites", *describe_picks(p, scores(p, y)))
    slopes = adjustment_slopes(p, y).mean(0)
    print("Slopes", *slopes)
    if positive and cutoff == SEASONS["afl"][1] and not (slopes > 0).all():
        raise ValueError("Changed direction of shared-opponent slopes")
    return losses and bool(picks >= 0)


def run(source, description, models, *, limit, expected, positive=False, preserve=False):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--development", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    first, cutoff, last = SEASONS["afl"]
    if args.development:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("afl", first, last)
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected"])
    passed = [
        evaluate(
            results,
            seasons,
            cutoff,
            r,
            models=models,
            limit=limit,
            positive=positive,
            preserve=preserve,
        )
        for r in (True, False)
    ]
    if not args.development:
        check_control(results.rows)
    print("Passed", passed)
    if args.check:
        path = Path(source)
        results.check(path.with_name(f"{path.stem}_development.csv") if args.development else path)
        if passed != ([True, True] if args.development else expected):
            parser.exit(1, "Unexpected AFL result\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    run(__file__, __doc__, (Baseline, Trial), limit=0.10, expected=[False, False], positive=True)
