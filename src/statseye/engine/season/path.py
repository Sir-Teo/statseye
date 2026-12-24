"""One simulated season from its first unplayed game to its champion, open to inspection."""

from dataclasses import dataclass, replace
from functools import cached_property

from ..future import Unsupported
from .bracket import Bye
from .ranking import Standings, Table, rank
from .simulate import NOBODY, run
from .snapshot import Fixture, Result, Season
from .streams import normal, uniforms


@dataclass(frozen=True, slots=True)
class SeriesPath:
    """One tie of one simulated season."""

    tie: str
    round: str
    a: str | None
    b: str | None
    winner: str | None
    length: int = 0
    """How many games it took. None are played where a side has a bye."""
    observed: int = 0
    """How many of its first games had really been played by the cutoff. The rest are simulated."""
    games: tuple[tuple[str, str, str], ...] = ()
    """Each game's home side, away side and winner."""
    how: str = ""
    """``walkover``, ``retired`` or ``defaulted`` where that ended it, and ``bye``."""

    def to_dict(self) -> dict:
        return {
            "tie": self.tie,
            "round": self.round,
            "a": self.a,
            "b": self.b,
            "winner": self.winner,
            "length": self.length,
            "observed": self.observed,
            "games": [list(g) for g in self.games],
            **({"how": self.how} if self.how else {}),
        }


@dataclass(frozen=True, eq=False)
class Path:
    """One season of a ``SeasonFuture``, with everything that happened in it.

    The games settled before the cutoff are as they were. Those after
    it are simulated, and marked so.
    """

    future: object
    draw: int
    games: tuple[tuple[Fixture, Result], ...]
    """The regular stage's games that were still to come, by date, and how each ended here."""
    series: tuple[SeriesPath, ...]

    @classmethod
    def of(cls, future, draw: int) -> "Path":
        plan, held = future.plan, future._held
        again = None if future.exact else run(plan, draw, 1, detail=True)
        ended = {}
        for k, f in enumerate(plan.games):
            winner = int(future._outcome(k)[draw])
            result = Result(winner)
            if again is not None and "gap" in again:
                gap = int(again["gap"][0, k])
                if (gap > 0) - (gap < 0) != winner:
                    raise RuntimeError(f"draw {draw} did not come out the same again")
                if "goals" in again:
                    home = int(again["goals"][0, k])
                    result = Result(winner, home, home - gap)
            ended[f.id] = (f, result)
        order = [ended[f.id] for f in future.season.remaining]
        found = cls(future, draw, tuple(order), ())
        object.__setattr__(found, "_gap", None if again is None else again.get("gap"))
        if plan.bracket is not None:
            object.__setattr__(found, "series", tuple(found._series(held)))
        return found

    _gap = None

    def _series(self, held):
        future, plan, d = self.future, self.future.plan, self.draw
        name = lambda i: None if i == NOBODY else plan.teams[int(i)]  # noqa: E731
        strengths = None
        if plan.drawn:
            c, p = plan.season.competition, plan.provider
            who = (c.sport, c.key, c.season)
            strengths = {
                t: p.rating[t]
                + p.error[t]
                * float(normal(uniforms(plan.seed, who, f"strength {t}", "strength", d, 1))[0])
                for t in plan.teams
            }
        for t, tie in enumerate(plan.bracket.ties):
            a, b, won = (name(held[k][d, t]) for k in ("a", "b", "winner"))
            games, length = (), int(held["length"][d, t])
            if length and not self.future.exact:
                first, second = (b, a) if held["second"][d, t] else (a, b)
                games = tuple(self._games(tie, first, second, length, strengths))
                if sum(g[2] == won for g in games) != tie.needed:
                    raise RuntimeError(f"{tie.key} of draw {d} did not come out the same again")
            real = plan.played.get((tie.stage, frozenset((a, b))), ())
            settled = sum(future.season.fixture(id).status == "settled" for _, id, *_ in real)
            ends = [future.season.fixture(id).result for _, id, *_ in real[:length]]
            how = next((r.how for r in reversed(ends) if r is not None and r.how), "")
            if isinstance(tie.a, Bye) or isinstance(tie.b, Bye):
                how = "bye"
            elif won is not None and len(real) < length and {a, b} & plan.out:
                how = "walkover"
            yield SeriesPath(
                tie.key, tie.round, a, b, won, length, min(settled, length), games, how
            )

    def _games(self, tie, first, second, length, strengths):
        """Each game of a tie again, from its own number. ``first`` had the choice of venue."""
        plan = self.future.plan
        c = plan.season.competition
        who = (c.sport, c.key, c.season)
        known = plan.played.get((tie.stage, frozenset((first, second))), [])
        for g, host in enumerate(tie.hosts[:length]):
            home, away = (second, first) if host == "B" else (first, second)
            u = uniforms(plan.seed, who, f"{tie.key} | game {g + 1}", "outcome", self.draw, 1)
            if g < len(known):
                _, _, was, chance = known[g]
                won = u[0] >= 1 - (chance if plan.at[home] == was else 1 - chance)
            else:
                chance = plan.chances(tie.stage, host == "N")[plan.at[home], plan.at[away]]
                if strengths is None:
                    won = u[0] >= 1 - chance
                else:
                    edge = strengths[home] - strengths[away] + chance
                    if hasattr(plan.provider, "beats"):
                        won = u[0] >= 1 - plan.provider.beats(edge)
                    else:
                        won = normal(u)[0] >= -edge / plan.provider.sd
            yield home, away, home if won else away

    @property
    def champion(self) -> str | None:
        if self.series:
            return self.series[-1].winner
        place = self.future.competition.places.get("champion")
        if not place:
            return None
        (group,) = self.standings.orders
        return self.standings.holder(group, place[0])

    @cached_property
    def season(self) -> Season:
        """The season with every game of its regular stage settled as it went here."""
        return self.upto(len(self.games))

    def upto(self, games: int) -> Season:
        """The season after some of this one's games, to go on from.

        The same provider and seed play the rest of this draw the same
        way. The results are simulated, which the season's changes say.
        """
        rules = self.future.competition.ranking
        if (
            rules is not None
            and {"scored", "each_other_away"} & set(rules.codes)
            and not self.future.plan.goals
        ):
            raise Unsupported(
                "the table goes by what each side scored, and only winners were drawn"
            )
        ended = {}
        for f, result in self.games[:games]:
            if result.home is None and self._margin(f) is not None:
                # A margin is all that was drawn. Put it on a scoreless game.
                gap = self._margin(f)
                result = Result(result.winner, max(gap, 0), max(-gap, 0))
            ended[f.id] = replace(f, status="settled", result=result, basis="hypothetical")
        season = self.future.season
        note = {"change": "simulated", "draw": self.draw, "games": games, "from": self.future.id}
        return replace(
            season,
            fixtures=tuple(ended.get(f.id, f) for f in season.fixtures),
            changes=(*season.changes, note),
        )

    def _margin(self, fixture) -> int | None:
        if self._gap is None:
            return None
        return int(self._gap[0, self.future._place[fixture.id]])

    @cached_property
    def standings(self) -> Standings:
        """The final table of this season, with the steps that ordered it."""
        return rank(self.future.competition, self._table)

    @property
    def _table(self) -> Table:
        return Table.of(self.future.competition, self.season.settled)

    def to_dict(self) -> dict:
        called = {t.id: t.name for t in self.future.competition.teams}
        return {
            "simulation_id": self.future.id,
            "draw": self.draw,
            "games": [
                {
                    "id": f.id,
                    "starts": f.to_dict()["starts"],
                    "home": f.home,
                    "away": f.away,
                    "winner": {1: f.home, -1: f.away, 0: None}[r.winner],
                    "margin": self._margin(f),
                    "simulated": True,
                }
                for f, r in self.games
            ],
            "standings": self.standings.to_dict() if self.future.competition.ranking else None,
            "series": [s.to_dict() for s in self.series],
            "champion": self.champion,
            "names": called,
        }

    def __str__(self):
        called = {t.id: t.name for t in self.future.competition.teams}
        called[None] = "not decided"
        lines = [f"season {self.draw} of {self.future!r}"]
        for s in self.series:
            need = self.future.bracket.tie(s.tie).needed
            score = f" {need}-{s.length - need}" if s.length and need > 1 else ""
            score += f" ({s.how})" if s.how not in ("", "bye") else ""
            lines.append(
                f"  {s.round}: {called[s.a]} v {called[s.b]}, {called[s.winner]}{score}"
                if s.a and s.b
                else f"  {s.round}: {called[s.winner]} goes through"
            )
        lines.append(f"  champion: {called[self.champion]}")
        return "\n".join(lines)


__all__ = ["Path", "SeriesPath"]
