"""Test team scoring and margin history for automatic draws. See other_pace.md."""

from math import sqrt

from statseye.adaptive import Chances
from statseye.league_blend import _clip, _GoalTotals, _SquaredMargins

from . import draw_frequency, pooling
from .replay import WidthBlend
from .sports import VERSIONS

BANKS = {**draw_frequency.BANKS, "pace_holdout": range(18400, 18784)}


class Control(WidthBlend):
    """Collect earlier score totals without changing either input or the v13 forecast."""

    def __init__(self, **options):
        super().__init__(**options)
        self.pace = _GoalTotals()
        self.margins = _SquaredMargins()

    def learn_day(self, today):
        super().learn_day(today)
        self.pace.learn_day(today)
        self.margins.learn_day(today)


def adjust(model, game, p):
    mix = model._mix
    if (
        not mix.profile.infer_draw_rate
        or mix.draw_mode != "auto"
        or p.draw >= 1 / 3
        or abs(p.home - p.away) <= 1e-15
        or not model.draws
        or model.draws / model.prior <= 0.15
    ):
        return p
    m = model._match(game)
    if not min(m.seen) or not m.step or not m.scale:
        return p
    rate = m.draws / m.prior
    step = m.step / m.scale * sqrt(1 - rate)
    pace = model.pace.pace(game)
    if step <= 0.35 or pace is None:
        return p
    share = min(1, (rate - 0.15) / 0.05) * min(1, (step - 0.35) / 0.10)
    history = m.prior / (m.prior + 400)
    win = p.home / (p.home + p.away)
    target = win * (1 - win) + 0.04 * history
    trend = min(1, abs(mix._trend(m)))
    move = 0.25 * _clip(target - p.draw, 0.10) - 0.20 * (1 - history) * p.draw * trend
    gap = (p.home - p.away) / (p.home + p.away)
    move += p.draw * (0.10 * gap * model.margins.difference(game) - 0.25 * (pace - 1))
    change = _clip(share * move, 0.025)
    draw = p.draw + min(max(change, -p.draw / 2), (1 / 3 - p.draw) / 2)
    scale = (1 - draw) / (p.home + p.away)
    return Chances(p.home * scale, draw, p.away * scale)


class VerifiedControl(Control):
    """Fit the shipping model independently on exactly the dates given to the trial."""

    def __init__(self, **options):
        super().__init__(**options)
        self.current = VERSIONS["v45"][1](**options)

    def learn_day(self, today):
        super().learn_day(today)
        self.current.learn_day(today)


def verified(model, game, p):
    expected = adjust(model, game, p)
    quick, adaptive, current = model.current.components(game)
    m = model._match(game)
    if (quick, adaptive) != (m.quick, m.adaptive):
        raise ValueError("Component forecasts changed")
    if max(abs(x - y) for x, y in zip(current, expected, strict=True)) > 1e-12:
        raise ValueError("Implementation differs from trial")
    return current


def diagnose():
    """Count ties and expected ties on changed forecasts in the historical comparison."""
    from .sports import SEASONS, inputs
    from .unknown import replay

    print("history league sample changed draws expected_v13 expected_v45")
    for key in ("en.1", "de.1", "nhl"):
        first, cutoff, last = SEASONS[key]
        _, seasons = inputs(key, first, last)
        for restart in (True, False):
            meta, p = replay(
                seasons,
                cutoff,
                restart,
                version="v13",
                trial=verified,
                control_factory=VerifiedControl,
            )
            changes = p[:, 0, 1] != p[:, 1, 1]
            for label, group in (("all", changes), ("2-99", changes & (meta[:, 0] < 100))):
                if group.any():
                    print(
                        "restart" if restart else "continuous",
                        key,
                        label,
                        group.sum(),
                        (meta[group, -1] == 1).sum(),
                        *p[group, :, 1].sum(0),
                    )


if __name__ == "__main__":
    pooling.run(
        __file__,
        __doc__,
        verified,
        BANKS,
        expected=[],
        keep_favorites=True,
        reference=draw_frequency.__file__,
        control_factory=VerifiedControl,
    )
