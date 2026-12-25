"""Play out what is left of a season, many times or in every way it can go.

Each draw is one whole season. A game is played once in it, and both
sides' records, the table, the bracket and the champion follow from that
one outcome. Later rounds exist only once the draw has decided who is in
them. ``exact`` follows every outcome instead of drawing some, with the
same code, for a season with few enough games left.

A draw depends on the seed, its number and the names of the games. How
many are made, in what batches, by how many workers or after how many
others changes nothing.
"""

from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cached_property

import numpy as np

from ...core import canonical, digest
from ..future import Unsupported
from ..rules import RULES
from .bracket import Bye, Entrant, Loser, Seed
from .competition import REGULAR
from .providers import Law, Matchup, Provider, phi
from .ranking import rank_many
from .snapshot import Result
from .streams import SAMPLER, normal, normals, uniforms

BATCH = 8192
MOST = 2_000_000
"""Rows an exact answer may grow to before it is refused."""
NOBODY = -1


@dataclass(frozen=True, eq=False)
class Plan:
    """One season made ready to play: the games, the chances and what is taken as given."""

    season: object
    provider: Provider
    seed: int
    live: Mapping[str, Law] = field(default_factory=dict)
    play: tuple[str, ...] = ()
    partial: bool = False

    def __post_init__(self):
        audit = self.season.audit()
        refused = []
        if audit.over:
            refused.append(f"{len(audit.over)} teams are listed for more games than they owe")
        if audit.short and not self.partial:
            refused.append(
                f"{sum(audit.short.values())} team-games are owed and not listed. partial=True "
                "projects only the games listed"
            )
        for id in self.play:
            f = self.season.fixture(id)
            if f.status != "unresolved":
                raise ValueError(f"{id} is {f.status}. play is for fixtures that are unresolved")
            if not set(f.sides) <= set(self.season.competition.ids):
                raise Unsupported(f"{id} cannot be played: it is not known who is in it")
        left = [id for id in audit.unresolved if id not in self.play]
        if left:
            refused.append(
                f"fixtures are unresolved: {', '.join(left[:5])}"
                f"{f' and {len(left) - 5} more' if len(left) > 5 else ''}. "
                "Name them in play to have them played"
            )
        alive = [id for id in audit.in_progress if id not in self.live and id not in self.forced]
        if alive:
            refused.append(
                f"fixtures are under way: {', '.join(alive[:5])}"
                f"{f' and {len(alive) - 5} more' if len(alive) > 5 else ''}. Give each a chance "
                "from where it stands in live. None is played again from its start"
            )
        waiting = [f.id for f in self.season.remaining if f.status == "conditional"]
        if waiting:
            refused.append(f"games of the regular stage are conditional: {', '.join(waiting[:5])}")
        if refused:
            raise Unsupported("the season cannot be projected: " + "; ".join(refused))
        for id, law in self.live.items():
            if self.season.fixture(id).status != "in_progress":
                raise ValueError(f"{id} is not under way, so it has no live chance")
            self._legal(law, self.season.fixture(id).stage, id)

    def _legal(self, law: Law, stage: str, what: str) -> Law:
        """A law none of whose endings the competition or its sport rules out."""
        if law.level and not (self.season.competition.draws and stage == REGULAR):
            raise ValueError(f"{what} cannot end level, and is given a chance to")
        rules = RULES.get(self.season.competition.sport)
        # A later round's game may be level and settled by kicks, and a match without a clock may
        # be given up at any score.
        if stage == REGULAR and rules is not None and rules.sport.clock and law.margin is not None:
            if ((law.margin == 0) & (law.winner != 0)).any():
                raise ValueError(f"{what} is given a winner at a level score")
        return law

    @cached_property
    def forced(self) -> dict[str, Result]:
        """Results a scenario puts in, by fixture. The last one said of a game stands."""
        return {
            c["fixture"]: Result(**c["result"])
            for c in self.season.changes
            if c["change"] == "force"
        }

    @cached_property
    def teams(self) -> tuple[str, ...]:
        return self.season.competition.ids

    @cached_property
    def at(self) -> dict[str, int]:
        return {team: i for i, team in enumerate(self.teams)}

    @cached_property
    def games(self) -> tuple:
        """The regular stage's games still to be decided, in the order of their IDs."""
        return tuple(sorted(self.season.remaining, key=lambda f: f.id))

    @cached_property
    def drawn(self) -> bool:
        """Whether each season draws its own strengths."""
        return getattr(self.provider, "error", None) is not None

    @cached_property
    def pace(self) -> float:
        """By how many points a team's strength moves from one of its games to its next."""
        return (getattr(self.provider, "pace", None) or 0.0) if self.drawn else 0.0

    @cached_property
    def turns(self) -> dict[str, tuple[str, ...]]:
        """For each team the games it has left in the regular stage, in the order it plays them.
        Those without a time go last, by their names."""
        found: dict[str, list] = {t: [] for t in self.teams}
        for f in self.games:
            for t in f.sides:
                found[t].append((f.starts is None, f.starts, f.id))
        return {t: tuple(x[2] for x in sorted(held, key=lambda x: (x[0], x[1] or 0, x[2])))
                for t, held in found.items()}  # fmt: skip

    @cached_property
    def out(self) -> frozenset[str]:
        """Entrants a scenario withdraws. Whoever meets one goes through."""
        return frozenset(c["team"] for c in self.season.changes if c["change"] == "withdraw")

    @cached_property
    def missing(self) -> dict[str, dict[str, tuple[str, ...]]]:
        """Players out, by fixture, then by team. A key of None is every later round."""
        found: dict = {}
        for change in self.season.changes:
            if change["change"] != "unavailable":
                continue
            ids = [*change["fixtures"], *([None] if change["later_rounds"] else [])]
            for id in ids:
                held = found.setdefault(id, {})
                out = held.get(change["team"], ())
                if change["player"] not in out:  # Said twice, somebody is still out once.
                    held[change["team"]] = (*out, change["player"])
        return found

    def matchup(self, fixture) -> Matchup:
        return Matchup(
            fixture.home,
            fixture.away,
            fixture.stage,
            fixture.neutral,
            level=self.season.competition.draws and fixture.stage == REGULAR,
            starts=fixture.starts,
            fixture=fixture.id,
            missing=self.missing.get(fixture.id, {}),
        )

    def ends(self, id: str) -> Law:
        """How one listed game ends in these seasons, with everything that was put in.

        It is what the seasons are played by, so whoever shows a game's
        chance beside them takes it from here: a result that was chosen
        is certain, a game under way goes on from where it stands, and
        one to come is asked of the provider with whoever is missing.
        """
        if id not in self._ends:
            self._ends[id] = self._ending(self.season.fixture(id))
        return self._ends[id]

    def _ending(self, f) -> Law:
        if f.result is not None:
            return Law.of(f.result)
        if f.status == "canceled":
            raise Unsupported(f"{f.id} is called off")
        if None in f.sides or not set(f.sides) <= set(self.teams):
            raise Unsupported(f"it is not known who is in {f.id}")
        put, table = self.forced.get(f.id), f.stage == REGULAR
        if put is not None:
            # Where the strengths are drawn anew for each season no one law says by how much.
            unsaid = not table or (self.drawn and f.id not in self.live)
            if put.home is not None or unsaid:
                return Law.of(put)
        if f.id in self.live:
            law = self.live[f.id]
        elif table:
            law = self.provider.law(self.matchup(f))
        else:
            law = self._later(*f.sides, f.stage, f.neutral)
        return law if put is None else law.given(put.winner)

    def _later(self, home: str, away: str, stage: str, neutral: bool) -> Law:
        """A game of a later round, which whoever meets a side that withdrew goes through."""
        if gone := [t for t in (home, away) if t in self.out]:
            if len(gone) == 2:
                raise Unsupported(f"{home} and {away} both withdrew, so nobody goes through")
            return Law.of(float(gone == [away]))
        missing = {t: p for t, p in self.missing.get(None, {}).items() if t in (home, away)}
        law = self.provider.law(Matchup(home, away, stage, neutral, missing=missing))
        if law.level:
            raise Unsupported(f"{self.provider.name} lets an elimination game end level")
        return law

    @cached_property
    def _ends(self) -> dict:
        return {}

    @cached_property
    def laws(self) -> list:
        """For each game its law, or its bonus where the strengths are drawn."""
        found = []
        for f in self.games:
            put = self.forced.get(f.id)
            if self.drawn and f.id not in self.live and (put is None or put.home is None):
                for team in f.sides:
                    self.provider._rated(team)
                found.append(self.provider.bonus(self.matchup(f)))
            else:
                found.append(self._legal(self.ends(f.id), f.stage, f.id))
        return found

    @cached_property
    def scores(self) -> bool:
        """Whether every margin is known, settled or to come."""
        whole = all(f.result.margin is not None for f in self.season.settled)
        return whole and all(
            (self.provider.scores if isinstance(law, float) else law.margin is not None)
            for law in self.laws
        )

    @cached_property
    def goals(self) -> bool:
        """Whether what each side scored is known too."""
        whole = all(f.result.home is not None for f in self.season.settled)
        # A provider of its own strengths may draw a score that goes with each margin.
        drawn = getattr(self.provider, "goals", False)
        return whole and all(x.home is not None if isinstance(x, Law) else drawn for x in self.laws)

    @cached_property
    def base(self) -> tuple:
        from .ranking import Table

        table = Table.of(self.season.competition, self.season.settled)
        return table.wins, table.draws, table.margin, table.scored, table.away

    @cached_property
    def given(self) -> np.ndarray | None:
        """Each team's points that no game gave. See ``Table``."""
        from .ranking import Table

        return Table.of(self.season.competition, (), self.season.given).given

    @cached_property
    def bracket(self):
        return self.season.competition.bracket

    @cached_property
    def used(self) -> dict[str, frozenset[int]]:
        """The places of each group the bracket takes teams from."""
        found: dict[str, set[int]] = {}
        for tie in self.bracket.ties if self.bracket else ():
            for side in (tie.a, tie.b):
                if isinstance(side, Seed):
                    found.setdefault(side.group, set()).add(side.place)
        return {g: frozenset(p) for g, p in found.items()}

    @cached_property
    def series(self) -> dict[tuple[str, frozenset], tuple]:
        """Every listed game of the later stages between two known teams, by stage and pair, in
        the order they are played. A game's place here, from 0, is its number in its series."""
        stages = {tie.stage for tie in self.bracket.ties} if self.bracket else set()
        found: dict = {}
        for f in self.season.fixtures:
            if f.stage in stages and f.status != "canceled" and set(f.sides) <= set(self.at):
                found.setdefault((f.stage, frozenset(f.sides)), []).append(f)
        return {key: tuple(sorted(held, key=self._turn)) for key, held in found.items()}

    def _turn(self, f) -> tuple:
        """Sorts the games of one pair. One that has begun comes before any still to come,
        whatever date a postponed one had. Those without a time go last, by their names."""
        past = f.starts is None or f.starts <= self.season.cutoff
        begun = f.status == "in_progress" or (f.status == "settled" and past)
        begun |= f.status == "unresolved" and f.starts is not None and past
        return not begun, f.starts is None, f.starts and f.starts.timestamp(), f.id

    def _order(self, one, two) -> str:
        """Why it is not known which of two games of a pair is played first, or nothing."""
        games = one, two
        begun = [f.status in ("settled", "in_progress") and not self._turn(f)[0] for f in games]
        if all(begun) or (any(begun) and "unresolved" not in (one.status, two.status)):
            return ""
        for f, other in (games, games[::-1]):
            if f.status == "postponed":
                # Put off means later, so what was to come before it still does.
                dated = f.starts is not None and other.starts is not None
                if dated and other.status != "postponed" and other.starts < f.starts:
                    return ""
                return f"{f.id} is postponed"
            if f.starts is None and f.status not in ("upcoming", "conditional"):
                return f"{f.id} has no time"
        if self._turn(one)[:-1] == self._turn(two)[:-1]:
            return "neither has a time" if one.starts is None else "both have one time"
        return ""

    @cached_property
    def played(self) -> dict[tuple[str, frozenset], dict[int, tuple[str, int, float]]]:
        """Games of later stages that are over, under way or put in, by stage and pair, then by
        their number in the series, from 0: the ID, the home side and its chance."""
        if self.bracket is None:
            return {}
        stages = {tie.stage for tie in self.bracket.ties}
        known: dict[str, float] = {}
        for f in self.season.fixtures:
            put = self.forced.get(f.id)
            if f.stage not in stages:
                continue
            if put is None and f.status in ("upcoming", "conditional", "postponed"):
                continue
            if f.status == "canceled":
                continue
            if f.status == "unresolved" and f.id in self.play and put is None:
                continue  # Its start has passed. Until it is heard of it is played as if to come.
            if f.status == "unresolved":
                raise Unsupported(f"{f.id}, of a later round, is unresolved: {'; '.join(f.notes)}")
            if self.games:
                raise Unsupported(
                    f"{f.id} of a later round has begun while the table still has games to come"
                )
            if None in f.sides:
                raise Unsupported(
                    f"{f.id} of a later round has begun, and it does not say between whom"
                )
            if put is not None:
                won = 1.0 if put.winner > 0 else 0.0
            elif f.status == "in_progress":
                if f.id not in self.live:
                    raise Unsupported(f"{f.id} is under way. Give its chance in live")
                won = self.live[f.id].wins()
            else:
                won = 1.0 if f.result.winner > 0 else 0.0
            known[f.id] = won
        found: dict = {}
        for key, games in self.series.items():
            held = {g: f for g, f in enumerate(games) if f.id in known}
            won = {f.id: _victor(f, known[f.id]) for f in held.values()}
            for f in held.values():
                for other in games:
                    if other is f or not (why := self._order(f, other)):
                        continue
                    if won[f.id] is not None and won[f.id] == won.get(other.id):
                        continue  # One side won both, so either may be the first.
                    raise Unsupported(
                        f"it cannot be told which game of its series {f.id} is: it may be played "
                        f"before {other.id} or after it, as {why}"
                    )
            if held:
                found[key] = {g: (f.id, self.at[f.home], known[f.id]) for g, f in held.items()}
        return found

    def chances(self, stage: str, neutral: bool) -> np.ndarray:
        """The home side's chance, or its bonus, for every pair of teams in a later round."""
        key = stage, neutral
        if key not in self._tables:
            n = len(self.teams)
            table = np.full((n, n), np.nan)
            missing, out = self.missing.get(None, {}), self.out
            for i, home in enumerate(self.teams):
                for j, away in enumerate(self.teams):
                    if i == j:
                        continue
                    try:
                        if self.drawn and not {home, away} & out:
                            gone = {t: p for t, p in missing.items() if t in (home, away)}
                            ask = Matchup(home, away, stage, neutral, missing=gone)
                            table[i, j] = self.provider.bonus(ask)
                            continue
                        won = self._later(home, away, stage, neutral).wins()
                        # A walkover. With strengths drawn, an edge no number overcomes.
                        table[i, j] = (np.inf if won else -np.inf) if self.drawn else won
                    except Unsupported as why:
                        self._why[stage, neutral, i, j] = str(why)
            self._tables[key] = table
        return self._tables[key]

    @cached_property
    def _tables(self) -> dict:
        return {}

    @cached_property
    def _why(self) -> dict:
        return {}

    def warm(self) -> None:
        """Work everything out before several workers read it."""
        self.laws, self.base, self.played, self.used, self.missing  # noqa: B018
        for tie in self.bracket.ties if self.bracket else ():
            for host in set(tie.hosts):
                self.chances(tie.stage, host == "N")

    @cached_property
    def id(self) -> str:
        """Names the inputs: the season as it was read, the provider and what was taken as given."""
        body = {
            "format": 2,
            "season": self.season.id,
            "provider": self.provider.to_dict(),
            "sampler": SAMPLER,
            "seed": self.seed,
            "live": {id: law.to_dict() for id, law in sorted(self.live.items())},
            "play": sorted(self.play),
            "partial": self.partial,
        }
        return digest(canonical(body))

    def _without(self, id: str) -> bool:
        """Whether a scenario takes somebody out of a game."""
        f = self.season.fixture(id)
        held = self.missing.get(id if f.stage == REGULAR else None, {})
        return any(team in held for team in f.sides)

    @property
    def assumptions(self) -> tuple[str, ...]:
        season, found = self.season, list(self.provider.assumptions)
        audit = season.audit()
        if audit.postponed:
            found.append(
                f"{len(audit.postponed)} postponed games are played before the season ends"
            )
        if self.forced:
            found.append(f"{len(self.forced)} results are put in by the scenario")
            begun = [
                id for id, put in self.forced.items()
                if put.home is None and id not in self.live
                and self.season.fixture(id).status == "in_progress"
            ]  # fmt: skip
            if begun:
                found.append(
                    f"{len(begun)} of them are of games under way whose standing was not given, so "
                    "by how much is as before they began"
                )
        told = [c["change"] for c in season.changes]
        if n := told.count("rewrite"):
            found.append(f"{n} {'result is' if n == 1 else 'results are'} not as it happened")
        if n := told.count("leave out"):
            found.append(
                f"{n} later {'game was' if n == 1 else 'games were'} played by teams that would "
                "not have met, and left out"
            )
        if self.live:
            found.append(f"{len(self.live)} games under way end by the chances supplied")
            if n := sum(self._without(id) for id in self.live):
                found.append(
                    f"{'one' if n == 1 else n} of those games {'has' if n == 1 else 'have'} "
                    "somebody out. That changes nothing there, as the chance supplied already "
                    "stands for whoever is playing"
                )
        if self.play:
            found.append(f"{len(self.play)} unresolved fixtures are played as if still to come")
        if self.partial and audit.short:
            missing = sum(audit.short.values())
            found.append(
                f"{missing} team-games owed and not listed are left out, so records are short"
            )
        if not audit.prospective:
            found.append("the remaining schedule is not known to have been known at the cutoff")
        if self.bracket is not None:
            found += self.bracket.assumptions
            found.append("later rounds are played with no rest or travel taken into account")
        return tuple(found)


class _Run:
    """One batch of draws, or every way the season can go, held a row for each."""

    def __init__(self, plan: Plan, start: int, count: int, exact: bool):
        self.plan, self.start, self.count, self.exact = plan, start, count, exact
        self.rows = 1 if exact else count
        self.weight = np.ones(1) if exact else None
        self.held: dict[str, np.ndarray] = {}

    def uniform(self, slot: str, purpose: str) -> np.ndarray:
        c = self.plan.season.competition
        return uniforms(
            self.plan.seed, (c.sport, c.key, c.season), slot, purpose, self.start, self.count
        )

    def normal(self, slot: str, purpose: str) -> np.ndarray:
        """The standard normal values of the same numbers."""
        c = self.plan.season.competition
        return normals(
            self.plan.seed, (c.sport, c.key, c.season), slot, purpose, self.start, self.count
        )

    def _grow(self, index: np.ndarray, share: np.ndarray) -> None:
        """Follow several outcomes of each row: ``index`` is where each new row comes from."""
        if len(index) > MOST:
            raise Unsupported(
                f"there are more than {MOST:,} ways this can go. Give draws to sample them"
            )
        self.weight = self.weight[index] * share
        self.held = {name: value[index] for name, value in self.held.items()}
        self.rows = len(index)

    def pick(self, slot: str, law: Law) -> np.ndarray:
        """An outcome of one game with the same chances in every row."""
        if not self.exact:
            return law.pick(self.uniform(slot, "outcome"))
        some = np.flatnonzero(law.chance > 0)
        index = np.repeat(np.arange(self.rows), len(some))
        choice = np.tile(some, self.rows)
        self._grow(index, law.chance[choice])
        return choice

    def decide(self, slot: str, chance: np.ndarray, live: np.ndarray, edge=None) -> np.ndarray:
        """Whether the home side wins a game with its own chance in each row. Only where live.

        Where there is an ``edge``, the home side's advantage in standard
        deviations, it decides every row whose chance is not a number.
        """
        if not self.exact:
            u = self.uniform(slot, "outcome")
            won = u >= 1 - chance
            if edge is not None:
                won = np.where(np.isnan(chance), self.normal(slot, "outcome") >= -edge, won)
            return won & live
        chance = np.where(live, chance, 0.0)
        home, away = np.flatnonzero(chance > 0), np.flatnonzero(chance < 1)
        index = np.concatenate([home, away])
        won = np.concatenate([np.ones(len(home), bool), np.zeros(len(away), bool)])
        order = np.argsort(index, kind="stable")
        index, won = index[order], won[order]
        self._grow(index, np.where(won, chance[index], 1 - chance[index]))
        return won

    @cached_property
    def strengths(self) -> np.ndarray | None:
        """Each team's strength in each season, where a season draws its own."""
        plan = self.plan
        if not plan.drawn:
            return None
        if self.exact:
            raise Unsupported(
                "strengths drawn for each season cannot be listed in full. Give draws, or a "
                "provider without an error"
            )
        p = plan.provider
        if hasattr(p, "drawn"):
            return p.drawn(self)  # Its doubts about two teams hang together.
        return np.stack(
            [
                p.rating[t] + p.error[t] * self.normal(f"strength {t}", "strength")
                for t in plan.teams
            ],
            axis=1,
        )

    @cached_property
    def _paths(self) -> dict[str, np.ndarray]:
        return {}

    def path(self, team: str) -> np.ndarray:
        """How far a team's strength has moved by each of its games left, and after the last.

        A step follows each game and is named by the team and that game. So what a team is at
        one game does not depend on which other games are played, or in what order.
        """
        if team not in self._paths:
            turns = self.plan.turns[team]
            steps = np.zeros((self.rows, len(turns) + 1), np.float32)
            for j, id in enumerate(turns):
                steps[:, j + 1] = self.normal(f"move {team} {id}", "strength")
            self._paths[team] = self.plan.pace * np.cumsum(steps, axis=1)
        return self._paths[team]

    def moved(self, team: str, id: str) -> np.ndarray:
        return self.path(team)[:, self.plan.turns[team].index(id)]

    @cached_property
    def ended(self) -> np.ndarray:
        """Each team's strength once the regular stage is over, in each season."""
        if not self.plan.pace:
            return self.strengths
        return self.strengths + np.stack([self.path(t)[:, -1] for t in self.plan.teams], axis=1)

    def game(self, k: int) -> tuple[np.ndarray, np.ndarray | None, np.ndarray | None]:
        """How one game ends in each row: who wins, by how much, and what the home side scores.

        The last two are None where some game of the season does not say.
        """
        plan, f, law = self.plan, self.plan.games[k], self.plan.laws[k]
        if isinstance(law, Law):
            at = self.pick(f.id, law)
            return (
                law.winner[at],
                law.margin[at] if plan.scores else None,
                law.home[at] if plan.goals else None,
            )
        if hasattr(plan.provider, "ended"):
            # Each game has a law of its own around the strengths drawn, and may end level.
            put = plan.forced.get(f.id)
            way = None if put is None else put.winner
            gap = plan.provider.ended(self, f, way)
            home = plan.provider.scored(self, f, way, gap) if plan.goals else None
            return np.sign(gap).astype(np.int8), gap if plan.scores else None, home
        h, a = plan.at[f.home], plan.at[f.away]
        edge = self.strengths[:, h] - self.strengths[:, a] + law
        if plan.pace:
            edge = edge + self.moved(f.home, f.id) - self.moved(f.away, f.id)
        put = plan.forced.get(f.id)
        if hasattr(plan.provider, "gaps"):
            # Its games end by laws of its own and not by a normal margin.
            gap = plan.provider.gaps(edge, self.uniform(f.id, "outcome"),
                                     0 if put is None else put.winner)  # fmt: skip
            return np.sign(gap).astype(np.int8), gap if plan.scores else None, None
        if put is None:
            luck = self.normal(f.id, "outcome")
        else:
            u = self.uniform(f.id, "outcome")
            # The margin as it is once the winner is known, at the same point of its range.
            lose = np.array([phi(-e / plan.provider.sd) for e in edge])
            luck = normal(lose + u * (1 - lose) if put.winner > 0 else u * lose)
        gap = edge + plan.provider.sd * luck
        # Away from zero to the next whole point: nobody draws.
        gap = np.where(gap >= 0, np.maximum(np.ceil(gap), 1), np.floor(gap)).astype(np.int16)
        if put is not None:
            gap = np.maximum(np.abs(gap), 1) * put.winner
        return np.sign(gap), gap if plan.scores else None, None

    def play(self) -> dict[str, np.ndarray]:
        plan, held = self.plan, self.held
        n, season = len(plan.teams), plan.season
        wins, draws, margin, scored, away = plan.base
        self.strengths  # noqa: B018 - refused here, before anything is made, where it must be
        held["outcome"] = np.zeros((self.rows, len(plan.games)), np.int8)
        if plan.scores:
            held["gap"] = np.zeros((self.rows, len(plan.games)), np.int16)
        if plan.goals:
            held["goals"] = np.zeros((self.rows, len(plan.games)), np.int32)
        for k in range(len(plan.games)):
            # Following every outcome makes new rows, so what is held is looked up afterwards.
            for name, value in zip(("outcome", "gap", "goals"), self.game(k), strict=True):
                if value is not None:
                    self.held[name][:, k] = value
        return self._table(wins, draws, margin, scored, away, n, season)

    def _table(self, wins, draws, margin, scored, visited, n, season):
        plan, held, rows = self.plan, self.held, self.rows
        home = np.array([plan.at[f.home] for f in plan.games], int)
        away = np.array([plan.at[f.away] for f in plan.games], int)
        outcome = held["outcome"]
        won = np.broadcast_to(wins.astype(np.int16), (rows, n, n)).copy()
        drawn = season.competition.draws or draws.any()
        level = np.broadcast_to(draws.astype(np.int16), (rows, n, n))
        level = level.copy() if drawn else level
        pairs: dict[tuple[int, int], list[int]] = {}
        for k in range(len(plan.games)):
            pairs.setdefault((home[k], away[k]), []).append(k)
        for (h, a), ks in pairs.items():
            part = outcome[:, ks]
            won[:, h, a] += (part > 0).sum(1, dtype=np.int16)
            won[:, a, h] += (part < 0).sum(1, dtype=np.int16)
            if season.competition.draws:
                even = (part == 0).sum(1, dtype=np.int16)
                level[:, h, a] += even
                level[:, a, h] += even
        totals = {"margin": None, "scored": None}
        if plan.scores:
            totals["margin"] = np.tile(margin.astype(np.int32), (rows, 1))
        visits = None
        if plan.goals:
            totals["scored"] = np.tile(scored.astype(np.int32), (rows, 1))
            ranking = season.competition.ranking
            if ranking is not None and "each_other_away" in ranking.codes:
                visits = np.broadcast_to(visited.astype(np.int16), (rows, n, n)).copy()
        if plan.scores and len(plan.games):
            # Whole numbers far below where a float would round one.
            sides = np.zeros((len(plan.games), n))
            np.add.at(sides, (np.arange(len(home)), home), 1.0)
            np.add.at(sides, (np.arange(len(away)), away), -1.0)
            totals["margin"] += (held["gap"].astype(float) @ sides).astype(np.int32)
        for k in range(len(plan.games) if plan.goals else 0):
            totals["scored"][:, home[k]] += held["goals"][:, k]
            visitors = held["goals"][:, k] - held["gap"][:, k]
            totals["scored"][:, away[k]] += visitors
            if visits is not None:
                visits[:, away[k], home[k]] += visitors
        held["wins"] = won.sum(2, dtype=np.int16)
        held["drew"] = level.sum(2, dtype=np.int16)
        if plan.scores:
            held["margin"] = totals["margin"]
        self.places = None
        if season.competition.ranking is not None:
            lots = None
            if "lot" in season.competition.ranking.codes:
                lots = np.stack([self.uniform(f"lot {t}", "lot") for t in plan.teams], axis=1)
            self.places = rank_many(
                season.competition,
                won,
                level if drawn else None,
                totals["margin"],
                totals["scored"],
                visits,
                lots,
                plan.given,
            )
            held["seed"] = self.places.seed.astype(np.int8 if n < 128 else np.int16)
            held["tied"] = self.places.tied
        if plan.bracket is not None:
            self._rounds()
        if self.places is not None and not self.exact:
            self.held["fine"] = self.places.fine
        return self.held

    def _holder(self, group: str, place: int) -> np.ndarray:
        competition = self.plan.season.competition
        held = np.array(
            [self.plan.at[t] for t in competition.groups(competition.ranking.level)[group]]
        )
        here = (self.held["seed"][:, held] == place) & ~self.held["tied"][:, held]
        return np.where(here.any(1), held[here.argmax(1)], NOBODY)

    def _rounds(self) -> None:
        """Play the bracket. A row is open once something it needs is not decided by the rules."""
        plan, bracket = self.plan, self.plan.bracket
        n, size = len(plan.teams), len(bracket.ties)
        small = np.int8 if n < 128 else np.int16
        held = self.held
        held["row"] = np.arange(self.rows)
        for name in ("a", "b", "winner"):
            held[name] = np.full((self.rows, size), NOBODY, small)
        held["length"] = np.zeros((self.rows, size), np.int8)
        # Who won each game of each tie, by number from 1. 0 where it was not played.
        most = max((len(tie.hosts) for tie in bracket.ties), default=0)
        held["won_by"] = np.zeros((self.rows, size, most), np.int8 if n < 127 else np.int16)
        held["second"] = np.zeros((self.rows, size), bool)
        held["place"] = np.zeros((self.rows, n), np.int16)
        held["open"] = np.zeros(self.rows, bool)
        index = {tie.key: t for t, tie in enumerate(bracket.ties)}
        for tie in bracket.ties:
            for side in (tie.a, tie.b):
                if isinstance(side, Seed):
                    held["open"] |= self._holder(side.group, side.place) == NOBODY
        for t, tie in enumerate(bracket.ties):
            for name, side in (("a", tie.a), ("b", tie.b)):
                held = self.held
                if isinstance(side, Bye):
                    continue
                if isinstance(side, Seed):
                    who = self._holder(side.group, side.place)
                elif isinstance(side, Entrant):
                    who = np.full(self.rows, plan.at[side.team])
                else:
                    other = index[side.tie]
                    who = held["winner"][:, other]
                    if isinstance(side, Loser):
                        who = np.where(
                            who == held["a"][:, other], held["b"][:, other], held["a"][:, other]
                        )
                who = np.where(held["open"], NOBODY, who)
                held[name][:, t] = who
                if side.place is not None:
                    some = np.flatnonzero(who >= 0)
                    held["place"][some, who[some]] = side.place
            if isinstance(tie.a, Bye) or isinstance(tie.b, Bye):
                self.held["winner"][:, t] = self.held["b" if isinstance(tie.a, Bye) else "a"][:, t]
                continue
            self._tie(t, tie)
        self.held.pop("row")

    def _tie(self, t: int, tie) -> None:
        plan, held = self.plan, self.held
        turn = np.zeros(self.rows, bool)
        fixed = set(tie.hosts) == {"N"}
        if tie.first != "a" and not fixed:
            a, b = held["a"][:, t].astype(int), held["b"][:, t].astype(int)
            some = np.flatnonzero(~held["open"])
            if tie.first == "place":
                place = held["place"]
                gap = place[some, b[some]] - place[some, a[some]]
                if (gap == 0).any():
                    raise ValueError(
                        f"{tie.key}: both sides have one place, so neither has the choice"
                    )
                turn[some] = gap < 0
            else:
                # The tables were ranked before any row was split, so ask for the row's own.
                ahead = self.places.ahead(held["row"][some], a[some], b[some])
                turn[some] = ahead < 0
                held["open"][some[ahead == 0]] = True
                shut = held["open"]
                for name in ("a", "b"):
                    held[name][shut, t] = NOBODY
        held["second"][:, t] = turn
        held["won"], held["lost"] = np.zeros((2, self.rows), np.int8)
        stage = tie.stage
        known = {
            tuple(sorted(plan.at[x] for x in pair)): games
            for (at, pair), games in plan.played.items()
            if at == stage
        }
        for g, host in enumerate(tie.hosts):
            held = self.held
            live = ~held["open"] & (held["won"] < tie.needed) & (held["lost"] < tie.needed)
            if not live.any():
                break
            a, b = held["a"][:, t].astype(int), held["b"][:, t].astype(int)
            first, second = (
                np.where(held["second"][:, t], b, a),
                np.where(held["second"][:, t], a, b),
            )
            home, away = (second, first) if host == "B" else (first, second)
            # A game that is over, or under way with its own chance, needs none from the provider.
            begun = []
            for (x, y), games in known.items():
                here = live & (np.minimum(a, b) == x) & (np.maximum(a, b) == y)
                if here.any() and g in games:
                    begun.append((here, *games[g]))
            asked = live.copy()
            for here, *_ in begun:
                asked &= ~here
            chance, edge = self._chance(tie, home, away, host == "N", asked)
            for here, id, was, won in begun:
                chance = np.where(here, np.where(home == was, won, 1 - won), chance)
                self.seen.add(id)
            took = self.decide(f"{tie.key} | game {g + 1}", chance, live, edge)
            # Following both outcomes makes new rows.
            held = self.held
            if self.exact:
                live = ~held["open"] & (held["won"] < tie.needed) & (held["lost"] < tie.needed)
            mine = took == (host != "B")
            held["won"] += (live & mine).astype(np.int8)
            held["lost"] += (live & ~mine).astype(np.int8)
            held["length"][:, t] += live.astype(np.int8)
            a, b = held["a"][:, t].astype(int), held["b"][:, t].astype(int)
            first = np.where(held["second"][:, t], b, a)
            second = np.where(held["second"][:, t], a, b)
            held["won_by"][:, t, g] = np.where(live, np.where(mine, first, second) + 1, 0)
        held = self.held
        turn, won = held["second"][:, t], held.pop("won")
        held.pop("lost")
        ok = ~held["open"]
        first = np.where(turn, held["b"][:, t], held["a"][:, t])
        second = np.where(turn, held["a"][:, t], held["b"][:, t])
        held["winner"][:, t] = np.where(ok, np.where(won == tie.needed, first, second), NOBODY)

    def _chance(self, tie, home, away, neutral, live):
        table = self.plan.chances(tie.stage, neutral)
        value = np.where(live, table[home, away], 0.0)
        bad = np.flatnonzero(np.isnan(value))
        if len(bad):
            why = self.plan._why[tie.stage, neutral, int(home[bad[0]]), int(away[bad[0]])]
            raise Unsupported(f"{tie.key}: {why}")
        if not self.plan.drawn:
            return value, None
        row = np.arange(self.rows)
        gap = self.ended[row, home] - self.ended[row, away] + value
        if hasattr(self.plan.provider, "beats"):
            return np.where(live, self.plan.provider.beats(gap), 0.0), None
        return np.full(self.rows, np.nan), gap / self.plan.provider.sd

    @cached_property
    def seen(self) -> set:
        return set()


def run(plan: Plan, start: int, count: int, *, exact: bool = False, detail: bool = False) -> dict:
    """Some consecutive draws, or every outcome. The arrays have a row for each.

    Each game's own margin and score take room, and are left out but for ``detail``.
    """
    return finish(_Run(plan, start, count, exact), detail=detail)


def finish(one: _Run, *, detail: bool = False) -> dict:
    """Play a run and keep what is asked about later."""
    plan, held = one.plan, one.play()
    for name in ("gap", "goals", "place"):
        if name in held and not detail:
            held.pop(name)
    if not plan.season.competition.draws:
        held["outcome"] = np.packbits(held["outcome"] > 0, axis=1)
    held["weight"] = one.weight
    held["seen"] = one.seen
    return held


def gather(plan: Plan, start: int, draws: int, *, batch: int, workers: int) -> dict:
    """Draws in batches, put back in order."""
    plan.warm()
    jobs = [(at, min(batch, start + draws - at)) for at in range(start, start + draws, batch)]
    if workers > 1 and len(jobs) > 1:
        with ThreadPoolExecutor(workers) as pool:
            parts = list(pool.map(lambda job: run(plan, *job), jobs))
    else:
        parts = [run(plan, *job) for job in jobs]
    return merge(parts)


def merge(parts: list[dict]) -> dict:
    found = {}
    for name in parts[0]:
        held = [part[name] for part in parts]
        if name == "seen":
            found[name] = set().union(*held)
        elif held[0] is None:
            found[name] = None
        else:
            found[name] = held[0] if len(held) == 1 else np.concatenate(held)
    return found


class Unplaced(ValueError):
    """Games of a later round were played that no season has a place for. ``games`` names them."""

    def __init__(self, text: str, games: tuple[str, ...]):
        super().__init__(text)
        self.games = games


def _victor(fixture, chance: float) -> str | None:
    """Who won a game that is over or put in. None where only the home side's chance is known."""
    return {1.0: fixture.home, 0.0: fixture.away}.get(chance)


def _sure(plan: Plan, tie, pair: frozenset, before: int | None = None) -> dict[str, int]:
    """How many of the first games of a tie each side of a pair is certain to have won."""
    won = dict.fromkeys(pair, 0)
    for g, (id, _, chance) in plan.played.get((tie.stage, pair), {}).items():
        side = _victor(plan.season.fixture(id), chance)
        if side is not None and g < (len(tie.hosts) if before is None else before):
            won[side] += 1
    return won


def _meetings(plan: Plan, held: dict) -> dict[str, tuple[set, set]]:
    """Who could be on either side of each tie, whatever the games not yet decided come to."""
    sides, through, out = {}, {}, {}
    for t, tie in enumerate(plan.bracket.ties):
        found = []
        for name, side in (("a", tie.a), ("b", tie.b)):
            if isinstance(side, Bye):
                found.append(set())
            elif isinstance(side, (Seed, Entrant)):
                found.append({plan.teams[i] for i in np.unique(held[name][:, t]) if i >= 0})
            else:
                found.append((out if isinstance(side, Loser) else through)[side.tie])
        a, b = sides[tie.key] = tuple(found)
        if isinstance(tie.a, Bye) or isinstance(tie.b, Bye):
            through[tie.key], out[tie.key] = a | b, set()
            continue
        through[tie.key], out[tie.key] = set(), set()
        for pair in {frozenset((x, y)) for x in a for y in b if x != y}:
            won = _sure(plan, tie, pair)
            for x, y in (tuple(pair), tuple(pair)[::-1]):
                if won[y] < tie.needed:
                    through[tie.key].add(x)
                    out[tie.key].add(y)
    return sides


def check(plan: Plan, held: dict) -> None:
    """Refuse an answer that left out a game which was played or put in.

    One that no season happened to come to is no fault. A game that was
    really played needs its two sides to meet in some season, and one put
    in only that they still may. Either needs that their series is not
    sure to be over before it.
    """
    if plan.bracket is None or held["open"].all():
        return
    could = None
    # Only a side that goes on after a loss can meet the same one again.
    again = any(isinstance(s, Loser) for tie in plan.bracket.ties for s in (tie.a, tie.b))
    for (stage, pair), games in plan.played.items():
        left = {g: id for g, (id, *_) in games.items() if id not in held["seen"]}
        if not left and not again:
            continue
        (one, x), (two, y) = ((t, plan.at[t]) for t in sorted(pair))
        who = f"{stage}, between {one} and {two}"
        ties = [t for t, tie in enumerate(plan.bracket.ties) if tie.stage == stage]
        a, b = held["a"][:, ties], held["b"][:, ties]
        met = ((a == x) & (b == y)) | ((a == y) & (b == x))
        if (met.sum(1) > 1).any():
            raise Unsupported(
                f"it cannot be told which tie {', '.join(id for id, *_ in games.values())} of "
                f"{who}, is part of: the two can meet twice. Give each tie a stage of its own"
            )
        if not left:
            continue
        could = could or _meetings(plan, held)
        gone, over = [], False
        for g, id in left.items():
            put = plan.season.fixture(id).status not in ("settled", "in_progress")
            theirs = [
                tie for t, here in zip(ties, met.any(0), strict=True)
                for tie in [plan.bracket.ties[t]]
                if here or (put and any(one in p and two in q for p, q in
                                        (could[tie.key], could[tie.key][::-1])))
            ]  # fmt: skip
            if not any(
                g < len(tie.hosts) and max(_sure(plan, tie, pair, g).values()) < tie.needed
                for tie in theirs
            ):
                gone.append(id)
                over |= bool(theirs)
        if gone:
            raise Unplaced(
                f"{', '.join(gone)} of {who}, has no place in the bracket these rules make"
                + (": their series is over before it" if over else ""),
                tuple(gone),
            )


__all__ = ["BATCH", "MOST", "Plan", "Unplaced", "check", "finish", "gather", "merge", "run"]
