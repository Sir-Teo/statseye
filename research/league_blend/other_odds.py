"""Check automatic draw probabilities for Other against the v13 baseline."""

from concurrent.futures import ProcessPoolExecutor
from math import sqrt

import numpy as np

from statseye.adaptive import Chances
from statseye.league_blend import _clip

from . import pooling, unknown
from .paired import loss_slopes
from .report import scores
from .sports import SEASONS, inputs

BANKS = {**pooling.BANKS, "holdout": range(14400, 14784)}


def adjust(model, game, p):
    if not model._mix.profile.infer_draw_rate or model._mix.draw_mode != "auto" or p.draw >= 1 / 3:
        return p
    m = model._match(game)
    if not min(m.seen):
        return p
    if not m.draws:
        return pooling.adjust(model, game, p)
    r = m.step / m.scale * sqrt(1 - m.draws / m.prior)
    if r <= 0.35:
        return p
    win = p.home / (p.home + p.away)
    weight = min(1, 10 * m.draws / m.prior) * min(1, (r - 0.35) / 0.10) * 500 / (500 + m.prior)
    trend = min(1, abs(model._mix._trend(m)))
    draw = p.draw + weight * (0.25 * _clip(win * (1 - win) - p.draw, 0.10) - 0.10 * p.draw * trend)
    ratio = (1 - draw) / (1 - p.draw)
    return Chances(ratio * p.home, draw, ratio * p.away)


def _continuous(job):
    key, first, cutoff, last, minimum = job
    _, seasons = inputs(key, first, last)
    meta, p = unknown.replay(seasons, cutoff, False, minimum=minimum, version="v13", trial=adjust)
    y = meta[:, -1]
    changed = p[:, 0, 1] != p[:, 1, 1]
    if not changed.any():
        return None
    p, y = p[changed], y[changed]
    brier, log_loss = loss_slopes(p, y).sum(0)
    slope = 2 * (p[:, 0, 1] - (y == 1)) * (p[:, 1, 1] - p[:, 0, 1])
    before, after = scores(p, y).sum(0)
    return np.array(
        [
            len(y),
            (y == 1).sum(),
            *p[:, :, 1].sum(0),
            *(after - before)[:2],
            brier,
            log_loss,
            slope.sum(),
        ]
    )


def diagnose(workers=4):
    """Show totals and initial loss derivatives on changed forecasts only."""
    from .replay import jobs

    comparisons = {
        "continuous": [(k, *years, 2) for k, years in SEASONS.items()],
        "full": [(k, ys[0], ys[0], ys[-1], 20) for k, _, ys in jobs("continuous")],
    }
    print(
        "sample league changed draws expected_base expected_trial delta_brier delta_log "
        "slope_brier slope_log slope_draw"
    )
    with ProcessPoolExecutor(workers) as pool:
        for sample, blocks in comparisons.items():
            groups = {}
            for job, totals in zip(blocks, pool.map(_continuous, blocks), strict=True):
                if totals is not None:
                    groups[job[0]] = groups.get(job[0], 0) + totals
            for key, totals in [*sorted(groups.items()), ("all", sum(groups.values()))]:
                print(sample, key, *totals, flush=True)


if __name__ == "__main__":
    pooling.run(
        __file__,
        __doc__,
        adjust,
        BANKS,
        expected=["continuous", "full"],
        keep_favorites=True,
        reference=pooling.__file__,
    )
