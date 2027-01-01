"""Compare automatic draws across scoring systems against v45. See other_steps.md."""

from math import sqrt

from statseye import any_sport
from statseye.adaptive import Chances
from statseye.league_blend import _clip

from . import other_pace, pooling

BANKS = {**other_pace.BANKS, "steps_holdout": range(20400, 20784)}


def _surprise(model, game):
    recent = model._mix.recent
    return max(
        (abs(recent[team].before(game)) for team in any_sport.names(game) if team in recent),
        default=0.0,
    )


def adjust(model, game, p):
    return from_totals(model, game, p, history=False)


def from_totals(model, game, p, *, history):
    if (
        model._other_scoring is None
        or p.draw >= 1 / 3
        or abs(p.home - p.away) <= 1e-15
        or not model.draws
        or model.draws / model.prior <= 0.04
    ):
        return p
    m = model._match(game)
    if m.other_scoring is None or not m.step or not m.scale:
        return p
    rate = m.draws / m.prior
    step = m.step / m.scale * sqrt(1 - rate)
    if step <= 0.20:
        return p
    scoring = model._other_scoring.totals.estimate(game)
    level = scoring.goals / scoring.games / m.step
    share = min(1, (rate - 0.04) / 0.06) * min(1, (step - 0.20) / 0.10)
    keep = 400 / (400 + m.prior)
    x = min(1, max(0, (6 - level) / 3))
    gap = (p.home - p.away) / (p.home + p.away)
    pace = sqrt(scoring.relative)
    peak = 0.30 - 0.05 * keep if history else 0.29 - 0.04 * keep
    low = peak * (1 - 0.85 * gap**2) / pace
    high = min(0.20, max(0.10, 0.40 / sqrt(level))) * (1 - 0.25 * gap**2) / pace
    surprise = _surprise(model, game)
    discount = 0.15 * p.draw * min(1, max(0, (surprise - 1.8) / 1.2))
    if history:
        discount *= min(1, 200 / m.prior) ** 2
    move = (
        share
        * keep
        * (
            x * (0.25 * _clip(low - p.draw, 0.10) - discount)
            + (1 - x) * 0.25 * _clip(high - p.draw, 0.10)
        )
    )
    draw = p.draw + min(max(_clip(move, 0.025), -p.draw / 2), (1 / 3 - p.draw) / 2)
    factor = (1 - draw) / (p.home + p.away)
    return Chances(p.home * factor, draw, p.away * factor)


def diagnose():
    """Decompose the continuous loss totals and check smaller constant trial weights."""
    import numpy as np

    from .paired import loss_slopes
    from .report import scores
    from .sports import SEASONS, inputs
    from .unknown import replay

    print(
        "league sample changed draws expected_v45 expected_trial brier log draw slope_brier slope_log"
    )
    totals = []
    for key in ("en.1", "de.1", "nhl"):
        first, cutoff, last = SEASONS[key]
        _, seasons = inputs(key, first, last)
        discounted = []

        def record(model, game, p, discounted=discounted):
            q = adjust(model, game, p)
            active = False
            if p.draw != q.draw:
                stats = model._other_scoring.totals.estimate(game)
                level = stats.goals / stats.games / model._match(game).step
                active = level < 6 and _surprise(model, game) > 1.8
            discounted.append(active)
            return q

        meta, pair = replay(seasons, cutoff, False, version="v45", trial=record)
        changed = pair[:, 0, 1] != pair[:, 1, 1]
        active = np.asarray(discounted)
        for label, mask in (
            ("all", changed),
            ("discount", active),
            ("no-discount", changed & ~active),
        ):
            if not mask.any():
                continue
            y, p = meta[mask, -1], pair[mask]
            draws = y == 1
            draw = ((p[:, :, 1] - draws[:, None]) ** 2).sum(0)
            base, trial = scores(p, y).sum(0)
            slopes = loss_slopes(p, y).sum(0)
            delta = [*(trial - base)[:2], draw[1] - draw[0], *slopes]
            if label == "all":
                totals.append(delta)
            print(key, label, len(y), draws.sum(), *p[:, :, 1].sum(0), *delta, flush=True)
    print("changed total", *np.sum(totals, axis=0))


if __name__ == "__main__":
    pooling.run(
        __file__,
        __doc__,
        adjust,
        BANKS,
        expected=["continuous", "full"],
        keep_favorites=True,
        reference=other_pace.__file__,
        version="v45",
    )
