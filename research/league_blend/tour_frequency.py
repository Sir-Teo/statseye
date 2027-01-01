"""Test tennis confidence using returns after breaks. See tour_frequency.md."""

from math import log

from . import tour_starts
from .paired import VerifyTrial
from .sports import VERSIONS
from .tour_balance import run_study

Baseline, Current = VERSIONS["v46"]


class Trial(tour_starts.Trial):
    def shift(self, p, gap, n):
        if p.draw >= 1 / 3 or abs(p.home - p.away) <= 1e-15:
            return 0.0
        limit = min(0.15, abs(log(p.home / p.away)) / 2)
        return max(-limit, min(limit, 0.30 * gap * 40 / (40 + n)))


class Verified(VerifyTrial, Current):
    trial = Trial


def _development_grid(job):
    """Score all weight/limit combinations using one pair of fits per history."""
    from datetime import date

    import numpy as np

    from statseye.any_sport import names
    from statseye.gui.history import _outcome

    from .opponents import forecast_dates
    from .paired import changed_picks
    from .report import scores
    from .sports import inputs
    from .strength import adjusted

    tour, reset = job
    _, seasons = inputs(tour, 2025, 2025)
    cutoff = date(2025, 7, 1)
    if reset:
        seasons = {2025: [r for r in seasons[2025] if r["date"] >= cutoff.isoformat()]}
    rows, outcomes, dates = [], [], []
    for day, old, new, games in forecast_dates(seasons, 2025, 1, (Baseline, Trial)):
        for g in games:
            c = g.contest
            p = old.forecast(c)
            h, a = names(c)
            n = min(new.counts[h], new.counts[a])
            unit = 0.0
            if n and c.neutral and p.draw < 1 / 3 and abs(p.home - p.away) > 1e-15:
                unit = (new.frequency(h, c.at) - new.frequency(a, c.at)) * 40 / (40 + n)
            z = abs(log(p.home / p.away))
            row = [p]
            for method, weight in GRID:
                limit = min(0.15, z / 2) if method == "direct" else 0.15
                shift = max(-limit, min(limit, weight * unit))
                if method == "smooth":
                    shift *= min(1, z / 0.30)
                row.append(adjusted(p, shift))
            rows.append(row)
            outcomes.append(_outcome(g.margin))
            dates.append(day)
    forecasts = np.array(rows)
    if any(changed_picks(forecasts[:, [0, i]]).any() for i in range(1, len(GRID) + 1)):
        raise ValueError("Development adjustment changed a favorite")
    values = scores(forecasts, np.array(outcomes))
    change = values[:, 1:, :2] - values[:, :1, :2]
    early = np.array(dates) < cutoff.toordinal()
    if reset:
        return {tour + " reset": change.mean(0)}
    return {tour + " early": change[early].mean(0), tour + " carry": change[~early].mean(0)}


GRID = [
    (method, weight)
    for method in ("smooth", "direct")
    for weight in (0.05, 0.15, 0.25, 0.30, 0.40, 0.50, 0.60, 0.75)
]


def sensitivity():
    """Reproduce selection on the six 2025 views without opening the evaluation seasons."""
    from concurrent.futures import ProcessPoolExecutor

    jobs = [(tour, reset) for tour in ("atp", "wta") for reset in (False, True)]
    with ProcessPoolExecutor(4) as pool:
        views = {k: v for group in pool.map(_development_grid, jobs) for k, v in group.items()}
    print("limit weight | changes in half Brier and log loss |", " | ".join(views))
    for i, (method, weight) in enumerate(GRID):
        pairs = [v[i] for v in views.values()]
        outcome = "pass" if all((pair < 0).all() for pair in pairs) else "fail"
        print(method, weight, outcome, *(f"{b:+.7f} {ll:+.7f}" for b, ll in pairs))


def timing(*, check=True, workers=4):
    """Check the same early and later blocks as the original winner trial."""
    from pathlib import Path

    from . import tour_dates
    from .opponents import samples
    from .paired import Comparison

    periods = Comparison()
    periods.rows[0].extend(["affected", "changed_picks", "mean_absolute_shift", "capped"])
    models = (Baseline, Current if check else Trial)
    for first, last, lag, _, _, pooled in samples(models, development=False, workers=workers):
        tour_dates.timing(periods, *pooled, first == last, lag)
    if check:
        periods.check(Path(__file__).with_name("tour_frequency_timing.csv"))
    else:
        for row in periods.rows:
            print(",".join(row))


if __name__ == "__main__":
    run_study(
        __file__, __doc__, Baseline, Trial, Verified, control="v44", previous="tour_balance.csv"
    )
