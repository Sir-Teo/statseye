"""Compare recent basketball margin variation against v44. See basketball_variance.md."""

from collections import defaultdict, deque
from math import exp, fsum

from statseye.adaptive import Chances
from statseye.any_sport import names

from . import basketball_openers, home_week
from .sports import VERSIONS

Baseline = VERSIONS["v44"][1]


def variation(history, limit, scale):
    """Divide the weight of a date evenly if the window boundary splits it."""
    left = limit
    values = []
    for day in reversed(history):
        count = min(left, len(day))
        values.extend((v / scale, count / len(day)) for v in day)
        left -= count
        if not left:
            break
    n = limit - left
    if n < 2:
        return None
    mean = fsum(x * w for x, w in values) / n
    squared = fsum(w * (x - mean) ** 2 for x, w in values)
    return (squared - 0.85 * (n - 1)) / (n + 5)


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.margins = {} if sport == "basketball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.margins is None:
            return
        grouped = defaultdict(list)
        for result in games:
            c = result.contest
            home, away = names(c)
            grouped[c.season, home].append(result.margin)
            grouped[c.season, away].append(-result.margin)
        for key, values in grouped.items():
            self.margins.setdefault(key, deque(maxlen=20)).append(values)

    def components(self, game):
        q, a, p = super().components(game)
        scale = self._adaptive._scale
        if (
            self.margins is None
            or game.neutral
            or not scale
            or (q.home - q.away) * (a.home - a.away) <= 0
        ):
            return q, a, p
        home, away = (self.margins.get((game.season, t), ()) for t in names(game))
        shift = 0.0
        for k, weight in ((10, 0.75), (20, 0.25)):
            x, y = variation(home, k, scale), variation(away, k, scale)
            if x is None or y is None:
                return q, a, p
            if (x - y) * (q.home - q.away) < 0:
                shift += weight * (x - y)
        if not shift:
            return q, a, p
        win = p.home / (p.home + p.away * exp(-max(-0.15, min(0.15, 0.05 * shift))))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def openings():
    return basketball_openers.openings(models=(Baseline, Trial), steps=("v44-trial",))


if __name__ == "__main__":
    home_week.run(
        __file__,
        __doc__,
        (Baseline, Trial),
        "v44",
        0.15,
        expected=False,
        openings=openings,
        control="basketball_agreement.csv",
        affected_tolerance=1e-12,
    )
