"""Basketball schedules at the start of a season. See basketball_openers.md."""

from collections import defaultdict
from math import exp

from statseye import any_sport
from statseye.adaptive import Chances

from . import home_week
from .sports import VERSIONS

Baseline = VERSIONS["v35"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.starts = {} if sport == "basketball" else None

    def learn_day(self, games):
        super().learn_day(games)
        if self.starts is None:
            return
        for result in games:
            game = result.contest
            for name, sign in zip(any_sport.names(game), (1, -1), strict=True):
                key = game.season, name
                count, balance = self.starts.get(key, (0, 0))
                self.starts[key] = count + 1, balance + (0 if game.neutral else sign)

    def _bonus(self, season, name):
        count, balance = self.starts.get((season, name), (0, 0))
        if not count:
            return None
        if count >= 5 or abs(balance) != count:
            return 0.0
        return (5 - count) * (0.02 if balance > 0 else -0.02)

    def components(self, game):
        q, a, p = super().components(game)
        if self.starts is None or game.neutral:
            return q, a, p
        h, v = (self._bonus(game.season, name) for name in any_sport.names(game))
        if h is None or v is None or h == v:
            return q, a, p
        win = p.home / (p.home + p.away * exp(v - h))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


def openings(*, models=(*VERSIONS["v35"], Trial), steps=("v34-v35", "v35-trial")):
    """Compare consecutive models on the same dates in the two shorter restart windows."""
    if len(steps) != len(models) - 1 or not steps:
        raise ValueError("Expected a label for each consecutive pair")
    from pathlib import Path

    import numpy as np

    from statseye.adaptive import league_days
    from statseye.gui.history import _outcome

    from .archive import inventory
    from .paired import Comparison, adjustment_slopes, changed_picks
    from .records import season_check
    from .report import scores

    counts, forecasts, outcomes = [], [], []
    sources, seasons_scored = [], []
    for history in inventory(Path(".data")):
        if history.sport != "basketball":
            continue
        source = f"{history.league}-{min(history.years)}-{max(history.years)}"
        seasons = defaultdict(lambda: defaultdict(list))
        for row in history.rows:
            seasons[int(row["season"])][row["date"]].append(row)
        for year in sorted(history.years):
            fits = [cls(sport="basketball") for cls in models]
            base = fits[0]
            for day in league_days(seasons[year]):
                if base.prior >= 100:
                    break
                if base.prior >= 2 and base.prior > base.draws:
                    for g in day.games:
                        counts.append(base.prior)
                        sources.append(source)
                        seasons_scored.append(f"{history.league}-{year}")
                        forecasts.append([m.forecast(g.contest) for m in fits])
                        outcomes.append(_outcome(g.margin))
                for model in fits:
                    model.learn_day(day.games)
    p = np.asarray(forecasts)
    y = np.asarray(outcomes)
    values = scores(p, y)
    early = np.asarray(counts) < 20
    groups = [("2-19", early), ("20-99", ~early)]
    for source in sorted(set(sources)):
        groups.append((f"20-99 {source}", ~early & (np.asarray(sources) == source)))
    results = Comparison()
    results.rows[0].extend(
        [
            "changed_picks",
            "affected",
            "max_win_change",
            "brier_slope",
            "log_slope",
            "log_odds_slope",
            "league_seasons",
            "lower_brier",
            "lower_log",
            "brier_low95",
            "brier_high95",
            "log_low95",
            "log_high95",
        ]
    )
    for label, mask in groups:
        labels = np.asarray(seasons_scored)[mask]
        for i, step in enumerate(steps):
            block = values[mask, i : i + 2]
            results.add(f"{label} {step}", True, block)
            wins, bounds = season_check(block, labels)
            pair = p[mask, i : i + 2]
            shift = abs(pair[:, 0, 0] - pair[:, 1, 0])
            results.rows[-1].extend(
                [
                    str(changed_picks(pair).sum()),
                    str((shift > 1e-12).sum()),
                    f"{shift.max():.9f}",
                    *(f"{x:.9f}" for x in adjustment_slopes(pair, y[mask]).mean(0)),
                    str(len(np.unique(labels))),
                    *(str(x) for x in wins),
                    *(f"{x:.9f}" for x in bounds[:, :2].T.flat),
                ]
            )
    for row in results.rows:
        print(",".join(row))
    return results


if __name__ == "__main__":
    home_week.run(
        __file__,
        __doc__,
        (Baseline, Trial),
        "v35",
        0.16,
        expected=False,
        openings=openings,
        control="basketball_agreement.csv",
        affected_tolerance=1e-12,
    )
