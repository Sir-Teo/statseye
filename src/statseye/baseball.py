"""What the players of a baseball game did before it, as facts for the filter.

    from statseye.baseball import Form
    from statseye.presets import preset
    from statseye.skill import Contest, Skill

    model, form = Skill(preset("mlb")), Form()
    facts = form.factors(at, "NYA", "BOS", ("p1", "p2"), (nine_home, nine_away))
    game = Contest("g", at, "2027", {"team:NYA": 1}, {"team:BOS": 1}, factors=facts)
    model.forecast(game).home
    # Once the game is out, and before asking of a later one:
    model.learn(game, margin=3)
    form.add(at, "NYA", "BOS", threw, batted)

The settings were fitted on who won in 2014-24 and on the closing prices of 2025, and scored once
on 1981-94, in ``research/climb/frozen17.json``. The prices are from minmaxxxer's
``mlb-closing-odds-2025`` (CC BY 4.0).

The information used here was obtained free of charge from and is copyrighted by Retrosheet.
Interested parties may contact Retrosheet at "www.retrosheet.org".
"""

from collections.abc import Hashable, Iterable, Sequence
from typing import NamedTuple

from .record import Record, pitching

SCALE = 4.4
FACED, SENT, RELIEF = 22.0 / SCALE, 38.0 / SCALE, 15.0 / SCALE
"""Batters a starter meets, a side sends up, and a bullpen meets, over the scale."""


def batting(singles: float, doubles: float, triples: float, homers: float, free: float) -> float:
    """Runs a batter's own work is worth. ``free`` is walks not intended, and hit by a pitch."""
    return 0.55 * free + 0.7 * singles + 1.0 * doubles + 1.27 * triples + 1.65 * homers


class Threw(NamedTuple):
    who: Hashable
    home: bool
    started: bool
    faced: float
    good: float
    """From :func:`statseye.record.pitching`."""


class Batted(NamedTuple):
    who: Hashable
    came: float
    """Times at the plate."""
    good: float
    """From :func:`batting`."""


class Form:
    """The records of starters, batters and bullpens. Days are the unit of time here: ask of a
    game before adding any that ended later."""

    def __init__(self, starter: tuple[float, float] = (321.17873205324736, 803.1278131937705),
                 relief: tuple[float, float] = (187.4930824999205, 437.2685013791073),
                 batter: tuple[float, float] = (292.55568037647777, 539.2979593566849)):
        self.starter, self.relief, self.batter = Record(*starter), Record(*relief), Record(*batter)

    def add(self, at: float, home: str, away: str, threw: Iterable[Threw],
            batted: Iterable[Batted]) -> None:
        """Take in a game that is out. A starter's record also holds what he does in relief."""
        for p in threw:
            p = Threw(*p)
            if p.faced:
                self.starter.add(p.who, at, p.faced, p.good)
                if not p.started:
                    self.relief.add(home if p.home else away, at, p.faced, p.good)
        for b in batted:
            b = Batted(*b)
            if b.came:
                self.batter.add(b.who, at, b.came, b.good)

    def factors(self, at: float, home: str, away: str, starters: Sequence[Hashable],
                nines: Sequence[Sequence[Hashable]] | None = None) -> dict[str, float]:
        """Home less away. Leave the nines out while they are not known."""
        facts = self.starter.factors(*starters, at, FACED)
        facts["relief"] = self.relief.factors(home, away, at, RELIEF)["record"]
        if nines is not None:
            if len(nines) != 2 or not all(nines):
                raise ValueError("give the batters of both sides, or of neither")
            told = [[self.batter.ask(p, at) for p in side] for side in nines]
            good, less = ([sum(x[i] for x in t) / len(t) for t in told] for i in (0, 1))
            facts |= {"lineup": (good[0] - good[1]) * SENT, "fresh": less[0] - less[1]}
        return facts


__all__ = ["Batted", "Form", "Threw", "batting", "pitching"]
