"""Basketball teams and earlier mismatches. See basketball_gaps.md."""

from collections import defaultdict
from math import exp, fsum

from statseye import any_sport
from statseye.adaptive import Chances
from statseye.league_blend import _clip

from . import home_week
from .paired import VerifyTrial
from .sports import VERSIONS

Baseline, Current = VERSIONS["v30"]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.gaps = {} if sport == "basketball" else None

    def learn_day(self, games):
        today = defaultdict(list)
        if self.gaps is not None and self.prior >= 2 and self.prior > self.draws:
            for result in games:
                c = result.contest
                _, _, p = super().components(c)
                for team in any_sport.names(c):
                    today[c.season, team].append(abs(p.home - p.away))
        super().learn_day(games)
        for key, gaps in today.items():
            self.gaps[key] = self.gaps.get(key, 0.0) + fsum(gaps)

    def components(self, game):
        q, a, p = super().components(game)
        if self.gaps is None:
            return q, a, p
        h, b = (self.gaps.get((game.season, name)) for name in any_sport.names(game))
        if h is None or b is None or h == b:
            return q, a, p
        shift = _clip(0.01 * (b - h), 0.15)
        win = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))


class Verified(VerifyTrial, Current):
    trial = Trial


def openings():
    """Inspect the archive's shorter restart windows without fitting later dates."""
    from pathlib import Path

    import numpy as np

    from statseye.adaptive import league_days
    from statseye.gui.history import _outcome

    from .archive import inventory
    from .paired import Comparison, changed_picks
    from .report import scores

    counts, forecasts, outcomes = [], [], []
    for history in inventory(Path(".data")):
        if history.sport != "basketball":
            continue
        seasons = defaultdict(lambda: defaultdict(list))
        for row in history.rows:
            seasons[int(row["season"])][row["date"]].append(row)
        for year in sorted(history.years):
            model = Verified(sport="basketball")
            for day in league_days(seasons[year]):
                if model.prior >= 100:
                    break
                if model.prior >= 2 and model.prior > model.draws:
                    for g in day.games:
                        p = model.forecast(g.contest)
                        old = Baseline.components(model.reference, g.contest)[2]
                        counts.append(model.prior)
                        forecasts.append((old, p))
                        outcomes.append(_outcome(g.margin))
                model.learn_day(day.games)
    p = np.asarray(forecasts)
    values = scores(p, np.asarray(outcomes))
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected", "max_win_change"])
    for label, mask in (("2-19", np.asarray(counts) < 20), ("20-99", np.asarray(counts) >= 20)):
        results.add(label, True, values[mask])
        shift = abs(p[mask, 0, 0] - p[mask, 1, 0])
        results.rows[-1].extend(
            [str(changed_picks(p[mask]).sum()), str((shift > 1e-12).sum()), f"{shift.max():.9f}"]
        )
    for row in results.rows:
        print(",".join(row))
    return results


if __name__ == "__main__":
    home_week.run(
        __file__, __doc__, (Baseline, Verified), "v29", 0.15, expected=True, openings=openings
    )
