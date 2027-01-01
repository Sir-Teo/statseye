"""Test automatic draw forecasts in leagues with frequent ties. See draw_frequency.md."""

from math import sqrt

from statseye.adaptive import Chances

from . import other_odds, pooling

BANKS = {**other_odds.BANKS, "additional_holdout": range(16200, 16584)}


def adjust(model, game, p):
    mix = model._mix
    if (
        not mix.profile.infer_draw_rate
        or mix.draw_mode != "auto"
        or p.draw >= 1 / 3
        or not model.draws
        or model.draws / model.prior <= 0.15
    ):
        return p
    m = model._match(game)
    if not min(m.seen) or not m.step or not m.scale:
        return p
    rate = m.draws / m.prior
    step = m.step / m.scale * sqrt(1 - rate)
    if step <= 0.35:
        return p
    share = min(1, (rate - 0.15) / 0.05) * min(1, (step - 0.35) / 0.10)
    history = m.prior / (m.prior + 400)
    win = p.home / (p.home + p.away)
    gap = win * (1 - win) + 0.04 * history - p.draw
    trend = min(1, abs(mix._trend(m)))
    move = 0.25 * max(-0.10, min(0.10, gap)) - 0.20 * (1 - history) * p.draw * trend
    draw = p.draw + share * move
    factor = (1 - draw) / (1 - p.draw)
    result = Chances(p.home * factor, draw, p.away * factor)
    if any((old == max(p)) != (new == max(result)) for old, new in zip(p, result, strict=True)):
        return p
    return result


def diagnose():
    """Split the continuous soccer comparison by pre-game conditional odds."""
    from .paired import loss_slopes
    from .report import scores
    from .sports import SEASONS, inputs
    from .unknown import replay

    print(
        "league sample changed draws expected_base expected_trial delta_brier delta_log slope_brier slope_log"
    )
    for league in ("en.1", "de.1"):
        first, cutoff, last = SEASONS[league]
        _, seasons = inputs(league, first, last)
        meta, p = replay(seasons, cutoff, False, version="v13", trial=adjust)
        changed = p[:, 0, 1] != p[:, 1, 1]
        y, pair = meta[changed, -1], p[changed]
        home, _, away = pair[:, 0].T
        gap = abs(home - away) / (home + away)
        for name, mask in [
            ("all", slice(None)),
            ("close", gap < 0.35),
            ("middle", (gap >= 0.35) & (gap < 0.55)),
            ("uneven", gap >= 0.55),
        ]:
            actual, predictions = y[mask], pair[mask]
            before, after = scores(predictions, actual).sum(0)
            print(
                league,
                name,
                len(actual),
                (actual == 1).sum(),
                *predictions[:, :, 1].sum(0),
                *(after - before)[:2],
                *loss_slopes(predictions, actual).sum(0),
            )


if __name__ == "__main__":
    pooling.run(
        __file__,
        __doc__,
        adjust,
        BANKS,
        expected=["continuous"],
        keep_favorites=True,
        reference=other_odds.__file__,
    )
