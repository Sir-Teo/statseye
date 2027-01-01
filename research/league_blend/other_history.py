"""Reduce the automatic draw discount with longer histories. See other_history.md."""

from . import other_steps, pooling
from .sports import VERSIONS

BANKS = {**other_steps.BANKS, "history_holdout": range(24000, 24384)}
Baseline, Current = VERSIONS["v50"]


def adjust(model, game, p):
    return other_steps.from_totals(model, game, p, history=True)


class VerifiedControl(Baseline):
    """Independently replay both versions and check against the frozen trial."""

    def __init__(self, **options):
        super().__init__(**options)
        self.current = Current(**options)

    def learn_day(self, games):
        super().learn_day(games)
        self.current.learn_day(games)


def verified(model, game, p):
    expected = adjust(model, game, p)
    m = model._match(game)
    q, a, result = model.current.components(game)
    if (m.quick, m.adaptive, expected) != (q, a, result):
        raise ValueError("Production forecasts differ from the fixed trial")
    return result


if __name__ == "__main__":
    pooling.run(
        __file__,
        __doc__,
        verified,
        BANKS,
        expected=[],
        keep_favorites=True,
        version="v49",
        control_factory=VerifiedControl,
    )
