"""What the starting quarterbacks did before a game, as facts for the filter.

    from statseye.football import Form
    from statseye.presets import preset
    from statseye.skill import Contest, Skill

    model, form = Skill(preset("nfl-passer")), Form()
    facts = form.factors(at, ("q1", "q2"))
    game = Contest("g", at, "2026", {"team:KC": 1, "qb:q1": 1}, {"team:LV": 1, "qb:q2": 1},
                   factors=facts)
    model.forecast(game).home
    # Once the game is out:
    model.learn(game, margin=7, line=6.5)
    form.add(at, [("q1", 41, 9.2), ("q2", 36, -4.0)])   # plays, and expected points added

The settings were fitted on 2015 to 2025 and scored once on 2001 to 2014 and 2026, in
``research/climb/frozen14.json``. Do not add who else played: reserves come on once a game is
decided, so that would tell the result.
"""

from collections.abc import Hashable, Iterable, Sequence

from .record import Record

PLAYS = 38 / 14
"""Plays a quarterback has a hand in, over the scale of a margin."""


class Form:
    """The record of every quarterback, per play: passes, sacks and runs. Add a game once it is
    out, in time order."""

    def __init__(self, half: float = 234.28375750613375,
                 prior: float = 773.6832045702688):
        self.passer = Record(half, prior)

    def add(self, at: float, played: Iterable[tuple[Hashable, float, float]]) -> None:
        """Each quarterback who played: who, how many plays, and the expected points they added."""
        for who, plays, good in played:
            if plays:
                self.passer.add(who, at, plays, good)

    def factors(self, at: float, starters: Sequence[Hashable]) -> dict[str, float]:
        """Home less away, for the two who are to start."""
        home, away = starters
        return self.passer.factors(home, away, at, PLAYS)
