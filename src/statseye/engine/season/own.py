"""A competition of the application from somebody's own file of scores, in any sport of two sides.

    from statseye.engine.season.own import place

    mine = place(rows, points="3-1-0")
    app = Application([mine])

``rows`` are those of the file that ``statseye sport`` and ``statseye season`` read, each as a
mapping from the headings of its columns. The games of one season of one competition become the
season that is shown. Every other game of the file is learned from.

The chances are those of ``statseye sport``. The sport's own settings are found from the file, and
the chance told of a game is the one that command tells. The table goes by points, then by the sum
of the margins, then by lot, as in ``statseye season``.

Only what was known at the moment that is looked at has a part in anything. The scores of all later
games are taken out of the file before anything is learned from it, and that goes for the settings
too: they are found again from the results known by then. That takes a second or more for each set of
results, so what was found is kept, and no view finds it a second time.

A file tells the day of a game, no hour and no time zone. So its own dates are the clock, shown as
UTC. A result counts as known at the midnight that ends its day, and a game to come is taken to begin in the last second of its day. Nothing is
written to a disk here. Each thread has its records in memory.
"""

import csv
import threading
from collections import Counter, OrderedDict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import Future
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from math import sqrt
from pathlib import PurePath

import numpy as np

from ... import any_season, any_sport
from ...adapt import Fitted
from ...check import doubts
from ...core import Fact, Scope, canonical, digest, stamp
from ...doubt import LUCK, Wider, learn
from ...ledger import Ledger
from ...scores import Found, Scored, Scores
from ...skill import Contest
from ..future import Unsupported
from ..sports import Sport
from .application import Place
from .competition import Competition, Team
from .providers import MOST, Law, Matchup, Provider, phi
from .ranking import Ranking
from .streams import normal
from .timeline import Records, Source

FEWEST = 20
"""Results without which no settings are found."""
KNOWN = timedelta(days=30)
"""How long before its first game the schedule of a season is taken to have been known."""
BACK = 7
"""Days a chance is followed back if nobody says. Each day with results takes a fit of its own."""
KEPT = 96
"""Sets of results whose chances are kept."""
SPORT = "your file"
NEEDED = ("date", "home", "away", "home_score", "away_score")
GONE = 3
"""Games gone by without a score, and none with one since, that make a side look withdrawn."""


class Refused(ValueError):
    """Why a file is no season to show, and what to do about it."""


@dataclass(frozen=True)
class Unknown:
    """The rules of a sport that nobody named: how a game goes is not known, only how it ended."""

    sport: Sport

    def _none(self, *_, **__):
        raise Unsupported("a file of scores does not say how a game went, only how it ended")

    initial = legal = apply = terminal = elapsed = complete = winner = _none
    valid_final = valid_result = _none


def _day(row: Mapping) -> datetime:
    return datetime.fromisoformat(row["date"]).replace(
        hour=0, minute=0, second=0, microsecond=0, tzinfo=UTC
    )


def _some(names: Iterable[str], most: int = 8) -> str:
    names = list(names)
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def _called(names: Iterable[str], most: int = 80) -> dict[str, str]:
    """An ID for each name, nearly the name itself: printable, not too long, and no two alike."""
    found: dict[str, str] = {}
    for name in names:
        plain = " ".join("".join(c if c.isprintable() else " " for c in name).split())
        plain = plain[:most].strip() or "side"
        id, n = plain, 2
        while id in found.values():
            id, n = f"{plain} {n}", n + 1
        found[name] = id
    return found


def _worth(points: str) -> tuple[int, int, int]:
    """Points for a win, a level game and a loss, in whole numbers."""
    try:
        found = any_season.worth(str(points))
    except SystemExit as why:
        raise Refused(str(why)) from None
    if not all(float(p).is_integer() for p in found):
        twice = [2 * p for p in found]
        more = "-".join(f"{p:g}" for p in twice)
        raise Refused(
            f"points have to be whole numbers here, and {points} has others"
            + (f". {more} gives the same table" if all(p.is_integer() for p in twice) else "")
        )
    if not found[0] > found[2]:
        raise Refused("a win has to be worth more than a loss")
    if not found[0] >= found[1] >= found[2]:
        raise Refused("a level game is worth no more than a win and no less than a loss")
    return tuple(int(p) for p in found)


def _readable(rows: Sequence[Mapping], lines: Sequence[int]) -> None:
    """Refuse what nothing can be read from, with the row."""
    if not rows:
        raise Refused("the file has no games")
    if missing := [c for c in NEEDED if not any(c in r for r in rows)]:
        raise Refused(
            f"the file has no column {', '.join(missing)}. It needs {', '.join(NEEDED)}. "
            "statseye gui reads other headings and dates, and asks where it is not sure"
        )
    for n, r in zip(lines, rows, strict=True):
        for c in ("home", "away"):
            if not (r.get(c) or "").strip():
                raise Refused(f"line {n} has nobody under {c}. Fill it in or take the line out")
        try:
            datetime.fromisoformat(r.get("date") or "")
        except ValueError:
            raise Refused(
                f"line {n} has the date {r.get('date') or 'left empty'!s:.40}, which cannot be read. "
                "Write dates as 2026-12-22. A game with no date yet needs one, or has to be left out"
            ) from None
        if r["home"] == r["away"]:
            raise Refused(f"line {n} has {r['home']:.80} on both sides")


@dataclass(frozen=True)
class Learned:
    """What was found of the sport from some results: its settings, and how unsure strengths are."""

    both: Found | None
    """Of who wins and how much is scored. None where only who wins is learned."""
    found: Fitted
    wider: Wider
    results: int


class League:
    """A file, and the one season of one competition in it that is asked about."""

    def __init__(self, rows: Iterable[Mapping], *, points: str = "1-0-0", competition: str = "",
                 season: str = "", lines: Sequence[int] | None = None,
                 tell: Callable[[str], None] | None = None):  # fmt: skip
        rows = [dict(r) for r in rows]
        self.lines = list(lines or range(2, len(rows) + 2))
        _readable(rows, self.lines)
        self.points, self.tell = _worth(points), tell or (lambda said: None)
        several = sorted({r.get("competition") or "" for r in rows})
        if competition and competition not in several:
            raise Refused(f"the file has no competition {competition}. It has "
                          f"{_some(c or 'one without a name' for c in several)}")  # fmt: skip
        if len(several) > 1 and not competition:
            # As the command asks: about the one that has games to come, if it is only one.
            ahead = {r.get("competition") or "" for r in rows if any_sport.score(r) is None}
            if len(ahead) != 1:
                raise Refused("the file has several competitions, and one is shown at a time. "
                              f"Name one: {_some(c for c in several if c)}")  # fmt: skip
            competition = ahead.pop()
            if not competition:
                raise Refused("the games to come name no competition, and others do. Fill in the "
                              "column competition")  # fmt: skip
        self.about = competition if len(several) > 1 else ""
        if not self.about:
            # How far leagues are apart is learned only for one competition of several.
            rows = [{k: v for k, v in r.items() if k not in ("home_league", "away_league")}
                    for r in rows]  # fmt: skip
        self.rows = rows
        self.games = list(any_sport.read(rows))
        self.days = [_day(r) for r in rows]
        self.where = competition or several[0]
        self.season = self._season(season)
        self.mine = [i for i, g in enumerate(self.games)
                     if (g.contest.season, g.contest.where) == (self.season, self.where)]  # fmt: skip
        self.ids = {i: f"{self.days[i]:%Y-%m-%d}-{i}" for i in self.mine}
        self.index = {id: i for i, id in self.ids.items()}
        self._sound()
        names = sorted({x for i in self.mine for x in any_sport.names(self.games[i].contest)})
        self.names = _called(names)
        self.parts = {}
        for i in sorted(self.mine, key=lambda i: (self.games[i].contest.at, i)):
            c = self.games[i].contest
            for side in (c.home, c.away):
                self.parts[self.names[next(p for p in side if p.startswith("team:"))[5:]]] = side
        self.level = any(g.margin == 0 for g in self.games)
        self.scores = self._whole()
        self._held: OrderedDict[tuple, Future] = OrderedDict()
        self._lock = threading.Lock()
        self._bare = digest(canonical([self.rows[i] | {"n": i} for i in self.mine]))

    def _season(self, asked: str) -> str:
        """The season that is meant: the one asked for, that with games to come, or the last."""
        some = [g for g in self.games if g.contest.where == self.where]
        last: dict[str, float] = {}
        for g in some:
            last[g.contest.season] = max(last.get(g.contest.season, g.contest.at), g.contest.at)
        seasons = sorted(last, key=last.get)
        if asked:
            if asked not in last:
                raise Refused(f"the file has no season {asked}. It has {_some(seasons)}")
            return asked
        open_ = {g.contest.season for g in some if g.margin is None}
        ahead = [s for s in seasons if s in open_]
        if len(ahead) > 1:
            raise Refused("there are games without a score in more than one season, and one season "
                          f"is shown at a time. Name one: {_some(ahead)}. Without a column season "
                          "the year of the date is taken, so give that column where a season runs "
                          "over New Year")  # fmt: skip
        return ahead[0] if ahead else seasons[-1]

    def _sound(self) -> None:
        """Refuse a season that cannot be shown truly, with what to do about it."""
        games, told = [self.games[i] for i in self.mine], self.season
        if any(g.contest.people[0] for g in games):
            raise Refused("the sides are pairs of people who change partners, and there is no table "
                          "of such sides. statseye sport tells who wins a match of them")  # fmt: skip
        met: dict[tuple, int] = {}
        for i in self.mine:
            key = self.days[i], frozenset(any_sport.names(self.games[i].contest))
            if key in met:
                a, b = any_sport.names(self.games[i].contest)
                raise Refused(
                    f"{a:.80} and {b:.80} are in the file twice on {self.days[i]:%Y-%m-%d}, on lines "
                    f"{self.lines[met[key]]} and {self.lines[i]}. If it is one game, take a line "
                    "out. Two games of the same two sides on one day cannot be told apart from that "
                    "here, so give one of them another day"
                )
            met[key] = i
        done = [g for g in self.games if g.margin is not None]
        if len(done) < FEWEST:
            raise Refused(f"the file has {len(done)} games with a score, and {FEWEST} are needed to "
                          "find what this sport is like. Earlier seasons in the same file count "
                          "too. statseye gui answers from fewer, and says that it is rough")  # fmt: skip
        if not any(g.margin for g in done):
            raise Refused("every game with a score ended level, so no side can be told from another. "
                          "Look at the columns of the scores")  # fmt: skip
        if len(some := any_season.groups(g.contest for g in games)) > 1:
            raise Refused(
                f"the sides of {told} are {len(some)} groups that never meet, of "
                f"{' and '.join(str(len(s)) for s in some[:5])} sides. One of each: "
                f"{_some((s[0] for s in some), 5)}. They have no table together. Name the group of "
                "every game in the column competition, and ask for one"
            )
        self._gone()

    def _gone(self) -> None:
        """Refuse where a side seems to have withdrawn: nobody can say what became of its games."""
        over = [i for i in self.mine if self.games[i].margin is not None]
        if not over:
            return
        last, held = max(self.days[i] for i in over), {}
        for i in self.mine:
            if self.games[i].margin is None and self.days[i] < last:
                for name in any_sport.names(self.games[i].contest):
                    held.setdefault(name, []).append(self.days[i])
        for name, days in held.items():
            since = any(self.days[i] >= min(days) and name in any_sport.names(self.games[i].contest)
                        for i in over)  # fmt: skip
            if len(days) >= GONE and not since:
                raise Refused(
                    f"{name:.80} has {len(days)} games gone by without a score, the first on "
                    f"{min(days):%Y-%m-%d}, and no result since. If it has withdrawn, take out its "
                    "games without a score, and its results too where the competition struck them "
                    "off. If its games were put off, give them their new dates"
                )

    def _whole(self) -> bool:
        """Whether the scores can be shown as such, and margins part sides that are level."""
        sizes = set()
        for i, g in enumerate(self.games):
            if g.margin is None:
                continue
            both = [any_sport.number(self.rows[i], f"{s}_score") for s in ("home", "away")]
            if any(not float(x).is_integer() or not 0 <= x <= MOST for x in both):
                self.why = "Some scores are no whole numbers from nothing up"
                return False
            sizes.add(abs(g.margin))
        self.why = "The file tells only who won and not by how much"
        return len(sizes - {0}) > 1

    # What was known, and what was learned from it.

    def ready(self, i: int) -> datetime:
        """When a game's result counts as known: at the midnight that ends its day."""
        return self.days[i] + timedelta(days=1)

    def known(self, season) -> frozenset[int]:
        """Which results a season as it was read rests on: its own, and those of all other games
        whose day was over."""
        mine = {self.index[f.id] for f in season.fixtures
                if f.result is not None and f.id in self.index}  # fmt: skip
        own = set(self.mine)
        return frozenset(mine | {i for i, g in enumerate(self.games) if i not in own
                                 and g.margin is not None and self.ready(i) <= season.cutoff})  # fmt: skip

    def _once(self, key: tuple, make: Callable):
        with self._lock:
            held = self._held.get(key)
            if first := held is None:
                held = self._held[key] = Future()
                for old in [k for k, f in self._held.items() if f.done()]:
                    if len(self._held) <= KEPT:
                        break
                    del self._held[old]
            else:
                self._held.move_to_end(key)
        if first:
            try:
                held.set_result(make())
            except BaseException as why:
                with self._lock:
                    self._held.pop(key, None)
                held.set_exception(why)
        return held.result()

    def read(self, known: frozenset[int]) -> any_sport.File:
        """The file as it was when only these results were known: every other score is taken out."""
        blank = {"home_score": "", "away_score": ""}
        return any_sport.split(r if i in known else r | blank for i, r in enumerate(self.rows))

    def learned(self, known: frozenset[int]) -> Learned:
        """The sport's settings from these results alone, as ``statseye sport`` finds them."""

        def make():
            if len(known) < FEWEST:
                raise Unsupported(f"{len(known)} results of the file were known then, and {FEWEST} "
                                  "are needed to find what this sport is like")  # fmt: skip
            file = self.read(known)
            self.tell(f"finding what this sport is like from {len(known):,} results")
            try:
                both, found = any_sport.learned(file, self.about)
                return Learned(both, found, learn(file.past, found.settings), len(known))
            except ValueError as why:
                raise Unsupported(f"nothing could be learned from the {len(known):,} results that "
                                  f"were known then: {why}") from why  # fmt: skip

        return self._once(("learned", known), make)

    def provider(self, known: frozenset[int], held: Learned | None = None) -> "Own":
        """The chances from these results, with the settings found from them, or with others."""
        held = held or self.learned(known)
        return self._once(("chances", known, id(held)), lambda: Own(self, known, held))


class Own(Provider):
    """What ``statseye sport`` tells of each game, and seasons played out as ``statseye season`` does.

    A side that is better than it seems is so in all its games. So each season draws all strengths
    once, with the doubts about them hanging together as the filter has them and as wide as past
    games showed (``statseye.doubt``), and lets them drift. What is left of each game's spread is its
    own luck. So a game ends in the seasons as often one way as its chance says.
    """

    name = "your own file"

    def __init__(self, league: League, known: frozenset[int], held: Learned):
        self.league, self.known, self.held = league, known, held
        file, s = league.read(known), held.found.settings
        if held.both is None:
            self.model = replace(held.found, _played=tuple(file.past)).model()
        else:
            games = tuple(Scored(g, *t) for g, t in zip(file.past, file.sums, strict=True))
            self.model = replace(held.both, games=games).model()
        self.last = max(file.past, key=lambda g: g.contest.at).contest
        self.seen = any_sport.last_seen(file.past)
        self.scores, self.wider = league.scores, held.wider
        self.teams = tuple(sorted(league.names.values()))
        self.at = {t: k for k, t in enumerate(self.teams)}
        every = [(league.ids[i], league.games[i].contest) for i in league.mine if i not in known]
        self.coming = OrderedDict(sorted(every, key=lambda x: (x[1].at, x[1].event)))
        skill = deepcopy(self._skill)
        self.begins = next(iter(self.coming.values())).at if self.coming else self.last.at
        self.begins = max(self.begins, self.last.at)
        skill.move(self.begins, league.season)
        mean, cov = skill.joint([league.parts[t] for t in self.teams])
        beside = np.eye(len(self.teams)) - 1 / len(self.teams)
        spread = np.sqrt(np.maximum(0.0, np.diag(beside @ cov @ beside)))
        self.rating = dict(zip(self.teams, map(float, mean - mean.mean()), strict=True))
        self.error = dict(zip(self.teams, map(float, spread * self.wider.times), strict=True))
        n = len(self.teams)
        self._cov = cov * self.wider.times**2
        self._root = np.linalg.cholesky(
            self._cov + 1e-9 * np.eye(n) * max(1e-9, np.trace(self._cov)))  # fmt: skip
        self.drift = (s.kinds["team"].drift * s.scale * self.wider.times
                      if "team" in s.kinds else 0.0)  # fmt: skip
        self.turns = {t: [] for t in self.teams}
        for id, c in self.coming.items():
            for t in self._sides(c):
                self.turns[t].append((id, max(0.0, (c.at - self.begins) / any_sport.DAY)))
        self._ahead, self._told = deepcopy(self.model), {}
        for id, c in self.coming.items():  # In order of time, as asking moves the clock on.
            self._told[id] = self._ask(self._ahead, c)
        self.assumptions = (
            "each game's chance is what statseye sport tells of it from the results known",
            "each season draws all strengths once, from what is known of them, and lets them drift",
            "each game's luck is its own",
            "no result of these seasons teaches anything about a side",
        )

    @property
    def _skill(self):
        return self.model.winner if isinstance(self.model, Scores) else self.model

    def _sides(self, c: Contest) -> tuple[str, str]:
        return tuple(self.league.names[x] for x in any_sport.names(c))

    def _ask(self, model, c: Contest) -> tuple:
        """What is told of who wins, and how much wider than the strengths the gap is here."""
        if isinstance(model, Scores):
            plain = model.winner.forecast(c)
            told = model.forecast(c).winner
            return told, told.close / plain.close
        return model.forecast(c), 1.0

    def forecast(self, id: str | None, matchup: Matchup | None = None, starts=None) -> tuple:
        """The forecast of a game of the season, or of one that is on no schedule, played on the day
        after the last result as ``statseye sport`` asks it. ``starts`` is for a game that somebody
        moved to another day."""
        if id in self.league.index:
            i = self.league.index[id]
            c, days = self.league.games[i].contest, 0
            if starts is not None:
                days = (starts - self.league.days[i]).days
            if id in self._told and not days:
                return self._told[id]
            c = replace(c, at=c.at + days * any_sport.DAY)
        else:
            for t in (matchup.home, matchup.away):
                if t not in self.at:
                    raise Unsupported(f"{t} is not in this season")
            home, away = (self.league.parts[t] for t in (matchup.home, matchup.away))
            c = Contest("next", self.last.at + any_sport.DAY, self.league.season, home, away,
                        matchup.neutral, where=self.league.about)  # fmt: skip
        return self._ask(deepcopy(self.model), c)

    # One game.

    def law(self, matchup: Matchup) -> Law:
        self.refuse(matchup)
        told, _ = self.forecast(matchup.fixture, matchup, matchup.starts)
        home, level, away = told.home, told.draw, told.away
        if level and not matchup.level:
            raise Unsupported("a game that may not end level is of a kind this file does not tell")
        if not self.scores:
            return Law.of([home, level, away]) if level else Law.of(home)
        # A margin is told in whole numbers: the nearest one, and at least one where somebody won.
        most = min(MOST, int(abs(told.mean) + 9 * told.spread) + 1)
        steps = [max(m - 0.5, told.level) for m in range(2, most + 1)]
        up = np.minimum.accumulate([home, *(told.above(x) for x in steps), 0.0])
        down = np.minimum.accumulate([away, *(1 - told.above(-x) for x in steps), 0.0])
        chance = np.concatenate([(down[:-1] - down[1:])[::-1], [level], up[:-1] - up[1:]])
        chance = np.maximum(chance, 0.0)
        margin = np.arange(-most, most + 1)
        return Law(np.sign(margin), chance / chance.sum(), margin=margin)

    def _rated(self, team: str) -> float:
        if team not in self.rating:
            raise Unsupported(f"{team} is not in this season")
        return self.rating[team]

    def bonus(self, matchup: Matchup) -> float:
        """What the margin to expect has besides the two strengths."""
        self.refuse(matchup)
        told, _ = self.forecast(matchup.fixture, matchup, matchup.starts)
        return told.mean - self._rated(matchup.home) + self._rated(matchup.away)

    # A whole season, for ``simulate``.

    def drawn(self, run) -> np.ndarray:
        """How far each strength is from what is thought of it, in each season."""
        some = [run.normal(f"strength {t}", "strength") for t in self.teams]
        return np.stack(some, axis=1) @ self._root.T

    def _path(self, run, team: str) -> dict[str, np.ndarray]:
        """How far a strength has drifted by each of the team's games. The steps are named by the
        games that were to come when these chances were made, whatever has been played since."""
        if team not in run._paths:
            now, at, held = np.zeros(run.rows, np.float32), 0.0, {}
            for id, days in self.turns[team]:
                if days > at and self.drift:
                    step = run.normal(f"move {team} {id}", "strength")
                    now = now + np.float32(self.drift * sqrt(days - at)) * step.astype(np.float32)
                held[id], at = now, max(at, days)
            run._paths[team] = held
        return run._paths[team]

    def _luck(self, id: str, told, times: float) -> float:
        """What is left of the spread that tells who wins once strengths and drift are drawn."""
        c = self.league.games[self.league.index[id]].contest
        a, b = (self.at[t] for t in self._sides(c))
        days = max(0.0, (c.at - self.begins) / any_sport.DAY)
        shared = self._cov[a, a] + self._cov[b, b] - 2 * self._cov[a, b] + 2 * self.drift**2 * days
        plain = max(0.0, told.close**2 - told.doubt**2)
        return sqrt(max(told.close**2 - times**2 * shared, LUCK * plain))

    def ended(self, run, fixture, winner: int | None) -> np.ndarray:
        """The margin of one game in each season, or that of a result which was put in."""
        id = fixture.id
        told, wide = self.forecast(id, starts=fixture.starts)
        c = self.league.games[self.league.index[id]].contest
        times = wide * (self.held.found.settings.long if c.long else 1.0)
        home, away = self._sides(c)
        off = run.strengths[:, self.at[home]] - run.strengths[:, self.at[away]]
        if id in self._path(run, home):
            off = off + self._path(run, home)[id] - self._path(run, away)[id]
        edge, luck, level = told.mean + times * off, self._luck(id, told, times), told.level
        if winner is None:
            gap = edge + luck * run.normal(id, "outcome")
            way = np.where(np.abs(gap) <= level, 0, np.where(gap >= 0, 1, -1)) if level else (
                np.where(gap >= 0, 1, -1))  # fmt: skip
        else:
            # The margin as it is once the winner is known, at the same point of its range.
            low = -np.inf if winner < 0 else -level if winner == 0 else level
            high = np.inf if winner > 0 else level if winner == 0 else -level
            one, two = (np.array([phi((x - e) / luck) for e in edge]) for x in (low, high))
            at = one + run.uniform(id, "outcome") * (two - one)
            gap = edge + luck * normal(np.clip(at, 1e-12, 1 - 1e-12))
            gap, way = np.where(np.sign(gap) == winner, gap, 0.0), np.full(len(edge), winner)
        size = np.clip(np.rint(np.abs(gap)), 1, MOST)
        return (way * size).astype(np.int16)

    def to_dict(self) -> dict:
        s = self.held
        told = [sorted(self.known), s.found.settings.to_dict(), repr(s.both and s.both.sport),
                [s.wider.times, s.wider.doubt], self.league.about,
                [self.league.rows[i] for i in sorted(self.known)]]  # fmt: skip
        return {"provider": self.name, "file": self.league._bare, "learned": digest(canonical(told)),
                "results": len(self.known), "margins": self.scores,
                "note": f"settings found from {s.results} results"}  # fmt: skip


class Finder:
    """From a season as it was read to its chances. ``Place.provider`` of a file."""

    __qualname__ = "own"

    def __init__(self, league: League):
        self.league = league

    def __call__(self, season) -> Own:
        return self.league.provider(self.league.known(season))

    def keeping(self, before: Own) -> Callable:
        """The same with the settings another provider has, so that what a result taught of the sides
        is told apart from what it changed in the settings. It also takes no fit."""
        return lambda season: self.league.provider(self.league.known(season), before.held)


# The records, and the place.


def _facts(league: League, begins: datetime, scope: Scope) -> list[Fact]:
    """The schedule and the results as a source would have told them."""
    said, found = dict(scope=scope, source="file", basis="estimated"), []
    done = [league.days[i] for i in league.mine if league.games[i].margin is not None]
    last = max(done, default=None)
    for i in league.mine:
        g, id = league.games[i], league.ids[i]
        home, away = (league.names[x] for x in any_sport.names(g.contest))
        value = {"participants": [home, away], "status": "scheduled", "neutral": g.contest.neutral,
                 "starts_at": stamp(league.ready(i) - timedelta(seconds=1))}  # fmt: skip
        found.append(Fact(event_id=id, kind="schedule", ready_at=begins - KNOWN, value=value,
                          revision=1, **said))  # fmt: skip
        if g.margin is None:
            if last is not None and league.days[i] < last:
                found.append(Fact(event_id=id, kind="schedule", ready_at=league.ready(i),
                                  value=value | {"status": "postponed"}, revision=2, **said))  # fmt: skip
            continue
        if league.scores:
            both = (int(any_sport.number(league.rows[i], f"{s}_score")) for s in ("home", "away"))
            result = {"score": dict(zip((home, away), both, strict=True))}
        else:
            result = {"winner": home if g.margin > 0 else away if g.margin < 0 else None}
        found.append(Fact(event_id=id, kind="result", ready_at=league.ready(i), value=result,
                          revision=1, **said))  # fmt: skip
    return found


def _opens(rules: Competition, facts: Sequence[Fact], scope: Scope) -> Callable[[], Records]:
    """Opens the records in memory. Each thread gets a copy of its own, and none is on a disk."""
    with Ledger(":memory:") as ledger:
        ledger._db.execute("PRAGMA temp_store=MEMORY")
        ledger.append(list(facts), provenance={"writer": "statseye own file"})
        held = ledger._db.serialize()

    def made() -> Records:
        mine = Ledger(":memory:")
        mine._db.execute("PRAGMA temp_store=MEMORY")
        mine._db.deserialize(held)
        return Records(rules, [Source(mine, scope, "file", mode="historical")])

    return made


def _told(league: League, points: tuple) -> Iterable[str]:
    """What there is to say of how the file was read."""
    games = [league.games[i] for i in league.mine]
    yield ("The file has the day of a game, no hour and no time zone. A result counts as known at the "
           "midnight that ends its day, on a clock that has the file's own dates and is shown as UTC")  # fmt: skip
    yield ("At every moment what this sport is like is found again from the results known by then "
           "alone. No later score has a part in it")  # fmt: skip
    yield ("The table goes by points, "
           f"{'then by the sum of the margins, ' if league.scores else ''}then by lot. Games between "
           "those who are level, points taken away and play-offs are not in it")  # fmt: skip
    yield (f"A win is worth {points[0]}, "
           f"{f'a level game {points[1]}, ' if league.level else ''}a loss {points[2]}")  # fmt: skip
    if not league.scores:
        yield f"{league.why}, so no margin is told and none parts sides that are level on points"
    if not any((league.rows[i].get("season") or "") for i in league.mine):
        yield "The season is the year of the date, as the file has no column season"
    if all(g.contest.neutral for g in games):
        yield ("Nobody plays at home in this file. A at B only says that B stands in the column home, "
               "and a home win is a win of B")  # fmt: skip
    done = [i for i in league.mine if league.games[i].margin is not None]
    last = max((league.days[i] for i in done), default=None)
    late = [i for i in league.mine
            if last and league.games[i].margin is None and league.days[i] < last]  # fmt: skip
    if late:
        yield (f"{len(late)} {'game has' if len(late) == 1 else 'games have'} no score and a date "
               "gone by. They are taken to be put off and still to be played")  # fmt: skip
    played = Counter(x for i in done for x in any_sport.names(league.games[i].contest))
    new = [x for x in league.names if not played[x] and not any(
        g.margin is not None and x in any_sport.names(g.contest) for g in league.games)]  # fmt: skip
    if new:
        yield (f"Nothing is known yet of {_some(new, 5)}, so they are taken for sides like any other "
               "that is new")  # fmt: skip
    if any(k and k.startswith("home_known_") for r in league.rows for k in r):
        yield ("Numbers in columns such as home_known_ are taken as they stand in the file, also for "
               "games to come. When each was known is not in it")  # fmt: skip
    if league.about:
        yield (f"The other competitions of the file are learned from where that helped to tell "
               f"games of {league.about:.80}")  # fmt: skip
    past = [g for g in league.games if g.margin is not None]
    wrong = [d for d in doubts(past) if d.what != "apart"]
    if wrong:
        yield from (any_sport.look(d) for d in wrong[:5])
        if len(wrong) > 5:
            yield f"{len(wrong) - 5} more things look wrong in the file. statseye season names them"


def place(rows: Iterable[Mapping], *, points: str = "1-0-0", competition: str = "",
          season: str = "", name: str = "", lines: Sequence[int] | None = None,
          tell: Callable[[str], None] | None = None) -> Place:  # fmt: skip
    """The competition a file of scores is of, ready for the application.

    ``points`` are for a win, a level game and a loss, as in ``statseye season``. ``competition``
    and ``season`` are needed where the file has several. ``name`` is what the file is called.
    ``lines`` are the lines the rows stand on in the file, for refusals to name. ``tell`` is told
    what takes long. Raises ``Refused`` with a sentence that says what to do.
    """
    league = League(rows, points=points, competition=competition, season=season, lines=lines,
                    tell=tell)  # fmt: skip
    ids = sorted(league.names.values())
    called = {id: x for x, id in league.names.items()}
    held = " ".join((league.where or PurePath(name).stem or "Your league").split())
    key, label = _called([held])[held], " ".join(league.season.split())
    label = _called([label])[label]
    rules = Competition(
        sport=SPORT, key=key, season=label, version="file-1",
        teams=tuple(Team(t, " ".join(called[t].split()) or t) for t in ids),
        draws=league.level, points=league.points,
        ranking=Ranking(order="points", two=(how := ("margin", "lot") if league.scores else ("lot",)),
                        many=how),
        places={"champion": (1,), "last": (len(ids),)},
        notes=("the rules are those of statseye season: points, margins, lot",),
    )  # fmt: skip
    done = sorted(league.ready(i) for i in league.mine if league.games[i].margin is not None)
    first = min(league.days[i] for i in league.mine)
    over = [league.ready(i) for i, g in enumerate(league.games) if g.margin is not None]
    left = [i for i in league.mine if league.games[i].margin is None]
    start = first if done else min(first, max((t for t in over if t <= first), default=first))
    end = done[-1] if done else start
    scope = Scope(rules.sport, rules.key, rules.season)
    if len(ids) < 2:
        raise Refused("a season has at least two sides")
    sport = Sport(SPORT, "points", draws=league.level, periods=(), period_code="", clock=False)
    ahead = f", {len(left)} still to come" if left else ", all of them played"
    return Place(
        SPORT, rules.key, f"{key}, {label}",
        f"Your own file: {len(league.mine)} games of {len(ids)} sides{ahead}. The chances are those "
        "of statseye sport, with settings found on the file. How often such chances came true was "
        "never counted for it.",
        Unknown(sport), open=_opens(rules, _facts(league, start, scope), scope),
        provider=Finder(league), start=start, end=end,
        # A season that is over is certain at its end, so it opens with a third of it to come.
        opening=None if left or not done else done[max(0, 2 * len(done) // 3 - 1)],
        back=BACK, names={t.id: t.name for t in rules.teams},
        told=tuple(_told(league, league.points)),
        hours=False,
        rebuilt="Read from a file of scores. When each result could be known is taken to be the "
                "midnight after its day",
        lacks={"games": "a file of scores does not say how a game went. The chance of each game to "
                        "come is under Ahead and Predictions",
               "players": "a file of scores does not say who played",
               "actions": "a file of scores does not say how a game went",
               "results": "a file of scores has no more than the result of a game"},
    )  # fmt: skip


def read(path) -> list[dict]:
    """The rows of a CSV file, as the commands read them."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return [{k: v or "" for k, v in r.items() if k} for r in csv.DictReader(f)]
    except UnicodeDecodeError:
        raise Refused(f"{PurePath(path).name} is not written in UTF-8. Save it as CSV UTF-8, or open "
                      "it with statseye gui, which reads other files too") from None  # fmt: skip


__all__ = ["FEWEST", "Finder", "League", "Learned", "Own", "Refused", "place", "read"]
