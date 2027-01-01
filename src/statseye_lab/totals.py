"""How many two sides score between them, by the same filter that says who is better.

    from statseye_lab.totals import Totals, preset

    model = Totals(**preset("soccer"))
    told = model.forecast("g1", at=0.0, season="2026", home="Reds", away="Blues")
    told.mean, told.above(2.5), told.range(0.8)
    model.learn("g1", at=0.0, season="2026", home="Reds", away="Blues", total=3, line=2.6)

Each side pushes the total up or down by an amount of its own, and the level of the whole
field moves too. As with strengths, the current game's line is never read.
"""

from dataclasses import replace

from statseye.skill import Contest, Forecast, Kind, Settings, Skill


class Totals:
    """``typical`` is a usual total, and ``scale`` how far totals stray from it."""

    def __init__(self, typical: float, scale: float, *, sd: float = 0.18, drift: float = 0.015,
                 carry: float = 0.75, level: float = 0.013, noise: float = 0.65,
                 line: float = 0.23, cap: float = 3.0, out: float = 1.0):  # fmt: skip
        self.typical = typical
        # What is the home edge for a margin is the level of the whole field here.
        self.model = Skill(Settings(
            scale=scale, noise=noise, line=line, cap=cap, out=out, stray=out, home=0.0,
            home_sd=0.3, home_drift=level, kinds={"team": Kind(sd, drift, carry)}))  # fmt: skip

    @staticmethod
    def _contest(event, at, season, home, away) -> Contest:
        # The filter takes the away side off, so its weight is turned to add it on.
        return Contest(event, at, season, {f"team:{home}": 1.0}, {f"team:{away}": -1.0})

    def forecast(self, event: str, at: float, season: str, home: str, away: str) -> Forecast:
        """The total as one distribution. Read it by ``mean``, ``above``, ``quantile``, ``range``
        and ``crps``. Its chances of who wins mean nothing here."""
        told = self.model.forecast(self._contest(event, at, season, home, away))
        parts = {("level" if k == "home:edge" else k): v for k, v in told.parts.items()}
        return replace(told, mean=told.mean + self.typical, parts={"typical": self.typical, **parts})

    def learn(self, event: str, at: float, season: str, home: str, away: str, total: float,
              line: float | None = None) -> None:  # fmt: skip
        """Take in a total that is out, and that past game's own closing line."""
        self.model.learn(self._contest(event, at, season, home, away), total - self.typical,
                         None if line is None else line - self.typical)  # fmt: skip


TUNED: dict[str, dict[str, float]] = {
    "soccer": dict(
        typical=2.7, scale=1.65, sd=0.18733004996285005, drift=0.007219362354627178,
        carry=0.8952195252984093, level=0.017930579100576608, noise=0.9176581353170424,
        line=0.28872093847802366, out=1.009,
    ),  # fmt: skip
    "nfl": dict(
        typical=44.0, scale=13.5, sd=0.16559651855586566, drift=0.02989433251041973,
        carry=0.6064808922199375, level=0.009532639764449792, noise=0.45724657365821486,
        line=0.1822940162875076, out=0.974,
    ),  # fmt: skip
}
"""Frozen in ``research/climb/frozen2.json``. ``out`` is from development games."""


def preset(sport: str) -> dict[str, float]:
    """The settings of a sport whose totals were tuned: soccer or nfl."""
    if sport not in TUNED:
        raise KeyError(f"totals of {sport!r} were not tuned. Give Totals a typical total and scale")
    return dict(TUNED[sport])
