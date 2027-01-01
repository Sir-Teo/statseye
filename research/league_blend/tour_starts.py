"""Test how often players return from a break. See tour_starts.md."""

from collections import defaultdict

from statseye.any_sport import DAY, names

from .sports import VERSIONS
from .strength import adjusted
from .tour_dates import run_study

Baseline = VERSIONS["v45"][1]


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.played = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        if self._tour is None:
            return
        for result in games:
            for player in names(result.contest):
                self.played[player].append(result.contest.at)

    def frequency(self, player, at):
        dates = self.played.get(player, ())
        # Use one pre-date gap for all appearances on that date.
        previous = current = None
        count = starts = 0
        for t in dates:
            if t != current:
                previous, current = current, t
            if 0 < at - t <= 90 * DAY:
                count += 1
                starts += previous is None or t - previous > 4 * DAY
        return starts / (count + 2)

    def shift(self, p, gap, n):
        return max(-0.15, min(0.15, 0.75 * gap * 40 / (40 + n)))

    def components(self, game):
        q, a, p = super().components(game)
        if self._tour is None or not game.neutral:
            return q, a, p
        home, away = names(game)
        n = min(self.counts[home], self.counts[away])
        if not n:
            return q, a, p
        gap = self.frequency(home, game.at) - self.frequency(away, game.at)
        return q, a, adjusted(p, self.shift(p, gap, n))


def disagreements():
    """Compare development favorites to both input models on returning players."""
    import numpy as np

    from statseye.gui.history import _outcome

    from .opponents import forecast_dates
    from .paired import changed_picks
    from .report import scores
    from .sports import inputs

    for key in ("atp", "wta"):
        _, seasons = inputs(key, 2025, 2025)
        rows, outcomes = [], []
        for _, old, _, games in forecast_dates(seasons, 2025, 1, (Baseline, Baseline)):
            for g in games:
                if min(old._match(g.contest).seen):
                    rows.append(old.components(g.contest))
                    outcomes.append(_outcome(g.margin))
        for i, label in enumerate(("Quick", "Adaptive")):
            pair = np.array(rows)[:, [2, i]]
            changed = changed_picks(pair)
            credit = scores(pair, np.array(outcomes))[changed, :, 2].sum(0)
            print(key, label, changed.sum(), *credit, credit[1] - credit[0])


def _collect(job, *, models):
    from statseye.gui.history import _outcome

    from .opponents import forecast_dates
    from .sports import inputs

    key, first = job
    _, seasons = inputs(key, first, 2026)
    rows = {}
    for day, old, new, games in forecast_dates(seasons, 2026, 1, models):
        for i, g in enumerate(games):
            c = g.contest
            rows[key, day, i, *names(c)] = (_outcome(g.margin), old.forecast(c), new.forecast(c))
    return rows


def diagnose(models=(Baseline, Trial)):
    """Compare changes in favorite on identical fixtures across the two histories."""
    from concurrent.futures import ProcessPoolExecutor
    from functools import partial

    import numpy as np

    from .paired import changed_picks
    from .report import scores

    jobs = [(key, first) for first in (2026, 2025) for key in ("atp", "wta")]
    with ProcessPoolExecutor(4) as pool:
        a, b, c, d = pool.map(partial(_collect, models=models), jobs)
    fresh, continuous = a | b, c | d
    if not fresh.keys() <= continuous.keys() or (len(fresh), len(continuous)) != (5510, 5515):
        raise ValueError("Tennis histories do not align")
    if not all(fresh[k][0] == continuous[k][0] for k in fresh):
        raise ValueError("Tennis outcomes do not align")
    changes = []
    for data in (fresh, continuous):
        y, base, trial = zip(*(data[k] for k in fresh), strict=True)
        pair = np.stack([base, trial], axis=1)
        changes.append((changed_picks(pair), scores(pair, np.array(y))))
    reset, carry = (row[0] for row in changes)
    print("picks_changed games restart_delta_brier_log_picks continuous_delta_brier_log_picks")
    for label, mask in (
        ("both", reset & carry),
        ("restart", reset & ~carry),
        ("continuous", ~reset & carry),
        ("neither", ~reset & ~carry),
    ):
        deltas = [(v[mask, 1] - v[mask, 0]).sum(0) for _, v in changes]
        print(label, mask.sum(), *deltas[0], *deltas[1])
    extra = continuous.keys() - fresh.keys()
    extra_y, base, trial = zip(*(continuous[k] for k in extra), strict=True)
    pair = np.stack([base, trial], axis=1)
    print("extra", len(extra), "changed picks", changed_picks(pair).sum())
    extra_scores = scores(pair, np.array(extra_y))
    for label, keys, values in (
        ("restart", list(fresh), changes[0][1]),
        ("continuous", [*fresh, *extra], np.concatenate([changes[1][1], extra_scores])),
    ):
        print(label, "trial", *(f"{x:.12f}" for x in values[:, 1].mean(0)))
        # Omit each calendar week from scoring only. The original forecasts
        # already include every result available before their match dates.
        weeks = np.array([(key[1] - 1) // 7 for key in keys])
        delta = values[:, 1] - values[:, 0]
        omissions = []
        for week in np.unique(weeks):
            kept = delta[weeks != week]
            omissions.append((*kept[:, :2].mean(0), kept[:, 2].sum()))
        print(label, "omitting one week", np.min(omissions, 0), np.max(omissions, 0))


if __name__ == "__main__":
    run_study(__file__, __doc__, Trial, [False, True], months=(7, 3, 5, 9), baseline=Baseline)
