"""What the skaters of a hockey game did before it, as facts for the filter.

    from statseye.hockey import Form, Skated
    from statseye.presets import preset
    from statseye.skill import Contest, Skill

    model, form = Skill(preset("nhl")), Form()
    facts = form.factors(at, (dressed_home, dressed_away), tired=(False, True))
    game = Contest("g", at, "2026-27", {"team:BOS": 1}, {"team:NYR": 1}, factors=facts)
    model.forecast(game).home
    # Once the game is out. A shootout is a margin of 0: the skaters were level.
    model.learn(game, margin=2, measures={"shots": 7})
    form.add(at, [Skated("s1", shots=3, goals=1, assists=0, blocks=1, penalties=2), ...])

The settings were fitted on 2009-10 to 2018-19 and scored once on later seasons, in
``research/climb/frozen13.json``. Goalkeepers were tried three times and did not help.
"""

from collections.abc import Hashable, Iterable, Sequence
from typing import NamedTuple

from .record import Record

GOAL, ASSIST = 8.321907125183806, 3.275132413062989
BLOCK, FOUL = 1.8304619027724016, 0.14799632071373137
"""What each is worth in shots. A penalty is counted by its minutes."""


class Skated(NamedTuple):
    who: Hashable
    shots: float
    goals: float
    assists: float
    blocks: float
    penalties: float
    """Minutes."""


class Form:
    """The record of every skater, per game. Add a game once it is out, in time order."""

    def __init__(self, half: float = 954.3997032503229,
                 prior: float = 9.199146623331576,
                 worth: tuple[float, float, float, float] = (GOAL, ASSIST, BLOCK, FOUL)):
        self.skater, self.worth = Record(half, prior), worth

    def add(self, at: float, skated: Iterable[Skated]) -> None:
        goal, assist, block, foul = self.worth
        for s in skated:
            s = Skated(*s)
            self.skater.add(s.who, at, 1.0, s.shots + goal * s.goals + assist * s.assists
                            + block * s.blocks - foul * s.penalties)

    def factors(self, at: float, dressed: Sequence[Sequence[Hashable]],
                tired: tuple[bool, bool] = (False, False)) -> dict[str, float]:
        """Home less away. ``tired`` is a side that played within 30 hours."""
        if len(dressed) != 2 or not all(dressed):
            raise ValueError("give the skaters of both sides")
        told = [[self.skater.ask(p, at) for p in side] for side in dressed]
        good, less = ([sum(x[i] for x in t) / len(t) for t in told] for i in (0, 1))
        return {"skaters": good[0] - good[1], "fresh": less[0] - less[1],
                "tired": float(tired[0]) - float(tired[1])}
