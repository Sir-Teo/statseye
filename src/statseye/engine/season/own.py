"""A competition of the application from somebody's own file of scores, in any sport of two sides.

    from statseye.engine.season.own import place

    mine = place(rows, points="3-1-0")
    app = Application([mine])

``rows`` are those of the file that ``statseye sport`` and ``statseye season`` read, each as a
mapping from the headings of its columns. The games of one season of one competition become the
season that is shown. Every other game of the file is learned from.

The chances are those of ``statseye sport``. The sport's own settings are found from the file, and
the chance told of a game is the one that command tells. The table goes by points, then by the sum
of the margins, then by lot, as in ``statseye season``. ``level`` gives other rules for sides that
are level, and ``adjust`` points that no game gave.

Only what was known at the moment that is looked at has a part in anything. The scores of all later
games are taken out of the file before anything is learned from it, and that goes for the settings
too: they are found again from the results known by then. That takes a second or more for each set of
results, so what was found is kept, and no view finds it a second time.

A file tells the day of a game, no hour and no time zone. So its own dates are the clock, shown as
UTC. A result counts as known at the midnight that ends its day, and a game to come is taken to begin in the last second of its day. Nothing is
written to a disk here. Each thread has its records in memory.
"""

import csv
import re
import threading
from collections import Counter, OrderedDict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import Future
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from difflib import get_close_matches
from math import isfinite, sqrt
from pathlib import PurePath

import numpy as np

from ... import any_season, any_sport, duels
from ...adapt import Fitted
from ...check import doubts
from ...core import Fact, Scope, canonical, digest, stamp
from ...doubt import LUCK, Wider, learn
from ...ledger import Ledger
from ...scores import Found, Scored, Scores, Told
from ...scores import fit as fit_scores
from ...skill import Contest
from ..future import Unsupported
from ..sports import Sport
from .application import Place
from .competition import Competition, Team
from .providers import MOST, Law, Matchup, Provider, phi
from .ranking import Ranking
from .scored import Scoring, nodes
from .snapshot import Given
from .streams import Lately, normal
from .timeline import Records, Source

FEWEST = 20
"""Results without which no settings are found."""
KNOWN = timedelta(days=30)
"""How long before its first game the schedule of a season is taken to have been known."""
BACK = 7
"""Days a chance is followed back if nobody says. Each day with results takes a fit of its own."""
KEPT = 96
"""Sets of results whose chances are kept."""
ENDS = 2**27
"""Bytes of margins of played out games that are kept."""
WAYS = 2**26
"""Bytes kept of what games may end by, given their margins."""
MODELS = 8
"""Sets of settings for which the last model is kept, so that it only has to learn what is new."""
SPORT = "your file"
NEEDED = ("date", "home", "away", "home_score", "away_score")
RICH = 1000
"""The most points a win can be worth. The columns of a table hold no more."""
FAR = 60
"""Days that a lone last result comes after all others for its date to be asked about."""
BREAK = 45
"""Days without a game that part one season from the next, where the file has no column for it."""
PLAIN = ("date", "season", "home", "away", "neutral", "long", "on", "competition", "home_league",
         "away_league")  # fmt: skip
"""Columns told before a game. Those that begin with home_known_ or away_known_ are too."""
PARTS = {
    "each_other": ("each other", "head to head"),
    "margin": ("margin", "margins", "goal difference", "point difference"),
    "scored": ("scored", "goals scored", "goals for", "points scored", "points for"),
    "wins": ("wins", "games won"),
    "lot": ("lot", "lots"),
}
"""What can part sides that are level on points, by the names of ``ranking`` and in the words for
each. The first word is the one that is told."""
AWAY = ("away goals", "goals away", "scored away", "each other away")
"""Rules of other tables that are not here."""
SAID = {"each_other": "by the points a game in the games between those who are level",
        "margin": "by the sum of the margins", "scored": "by what each scored in all games",
        "wins": "by the games won"}  # fmt: skip
SIGNED = re.compile(r"[+\-−–]\d[\d.,]*")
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
    if max(map(abs, found)) > RICH:
        raise Refused(f"no more than {RICH} points can be given for a game here, and {points} has "
                      "more")  # fmt: skip
    if not found[0] > found[2]:
        raise Refused("a win has to be worth more than a loss")
    if not found[0] >= found[1] >= found[2]:
        raise Refused("a level game is worth no more than a win and no less than a loss")
    return tuple(int(p) for p in found)


def _parting(level: str) -> tuple[str, ...]:
    """What parts sides that are level, in order. It always ends in a lot, and is empty where
    nothing was said."""
    found: list[str] = []
    for said in level.split(",") if level.strip() else ():
        word = " ".join(said.casefold().replace("_", " ").replace("-", " ").split())
        if word in AWAY:
            raise Refused(f"{word} cannot part sides that are level here. What is scored counts in "
                          "all games alike, at home and away: write scored")  # fmt: skip
        if word in ("goals", "points"):
            raise Refused(f"{word} can be read two ways. Write margin for those scored less those "
                          "let in, or scored for all that were scored")  # fmt: skip
        code = next((k for k, words in PARTS.items() if word in words), None)
        if code is None:
            raise Refused(f"{said.strip()[:40] or 'nothing'!r} is no rule for sides that are level. "
                          "Choose from each other, margin, scored and wins, in their order and with "
                          "commas between them, such as: margin, scored")  # fmt: skip
        if code in found:
            raise Refused(f"{PARTS[code][0]} is there twice among the rules for sides that are level")
        if "lot" in found:
            raise Refused("a lot parts any two sides, so no rule can come after it")
        found.append(code)
    return tuple(found if not found or "lot" in found else [*found, "lot"])


def _readable(rows: Sequence[Mapping], lines: Sequence[int]) -> None:
    """Refuse what nothing can be read from, with the row."""
    # Somewhere on earth it is already tomorrow.
    ahead = datetime.now(UTC) + timedelta(days=1)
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
        for c in ("home_score", "away_score"):
            score = any_sport.number(r, c)
            if score is not None and not isfinite(score):
                raise Refused(f"line {n} has the score {r[c].strip():.40}, which is no number. "
                              "Leave both scores empty for a game still to come")  # fmt: skip
        if any_sport.score(r) is not None and _day(r) > ahead:
            raise Refused(f"line {n} has a score and the date {_day(r):%Y-%m-%d}, which is still "
                          "to come. Look at its date")  # fmt: skip


@dataclass(frozen=True)
class Known:
    """The results something rests on: which games of the file, by their place in it, and the scores
    of those that somebody put in another way than the file has them."""

    games: frozenset[int]
    put: frozenset[tuple[int, int, int]] = frozenset()
    """The game, and the scores of its two sides."""

    def __contains__(self, i: int) -> bool:
        return i in self.games

    def __len__(self) -> int:
        return len(self.games)


@dataclass(frozen=True)
class Learned:
    """What was found of the sport from some results: its settings, and how unsure strengths are."""

    both: Found | None
    """Of who wins and how much is scored. None where only who wins is learned."""
    found: Fitted
    wider: Wider
    results: int
    counts: Found | tuple[tuple[float, float], ...] | None = None
    """What ``scored.Scoring`` is made from, where a table goes by what is scored."""


class League:
    """A file, and the one season of one competition in it that is asked about."""

    def __init__(self, rows: Iterable[Mapping], *, points: str = "1-0-0", competition: str = "",
                 season: str = "", lines: Sequence[int] | None = None,
                 tell: Callable[[str], None] | None = None, level: str = "",
                 adjust: str | Iterable[str] = ()):  # fmt: skip
        rows = [dict(r) for r in rows]
        self.lines = list(lines or range(2, len(rows) + 2))
        try:
            rows = duels.as_scores(rows, self.lines)
        except ValueError as exc:
            raise Refused(str(exc)) from None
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
        self.parting = _parting(level)
        """What parts sides that are level, where somebody said so."""
        if "margin" in self.parting and not self.scores:
            raise Refused(f"margins cannot part sides that are level. {self._unscored()}")
        self.scored = "scored" in self.parting
        """Whether the table goes by what each side scored, so that scores are played out too."""
        if self.scored and not self.scores:
            raise Refused(f"what was scored cannot part sides that are level. {self._unscored()}")
        self.given = self._adjusted(adjust.splitlines() if isinstance(adjust, str) else adjust)
        self._held: OrderedDict[tuple, Future] = OrderedDict()
        self.ends = Lately(ENDS)
        self.ways: OrderedDict[tuple, object] = OrderedDict()
        self.room = 0
        """The bytes that ``ways`` holds, counted as they come and go. A sum over all would be slow."""
        self._models: OrderedDict[int, tuple[Learned, list[Scored], Scores]] = OrderedDict()
        self._lock = threading.Lock()
        # What is told only once a game is over has no part in what an earlier day is called.
        self._bare = digest(canonical([
            {k: v for k, v in self.rows[i].items()
             if k in PLAIN or k.startswith(("home_known_", "away_known_"))} | {"n": i}
            for i in self.mine]))  # fmt: skip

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
        found = ahead[0] if ahead else seasons[-1]
        if (years := self._over(found)) is not None:
            raise Refused(
                f"the file has no column season, so the year of the date is taken, and the table "
                f"of {found} would leave out the games of the same months in {_some(years)}. Where "
                "a season runs over New Year, give all its games the same word in a column season, "
                f"such as {years[0]}-{found[2:]}. If {found} is a season of its own, choose it by "
                "name"
            )
        return found

    def _over(self, year: str) -> list[str] | None:
        """The other years that a season runs into, where only the year of the date tells them
        apart: games without a long break between them, over New Year and for less than a year."""
        if any(r.get("season") for r in self.rows):
            return None
        days = sorted({self.days[i] for i, g in enumerate(self.games)
                       if g.contest.where == self.where})  # fmt: skip
        runs = [[days[0]]]
        for day in days[1:]:
            if day - runs[-1][-1] >= timedelta(days=BREAK):
                runs.append([])
            runs[-1].append(day)
        for run in runs:
            years = sorted({f"{d:%Y}" for d in run})
            if year in years and len(years) > 1 and run[-1] - run[0] < timedelta(days=350):
                return [y for y in years if y != year]
        return None

    def _sound(self) -> None:
        """Refuse a season that cannot be shown truly, with what to do about it."""
        games, told = [self.games[i] for i in self.mine], self.season
        if any(g.contest.people[0] for g in games):
            raise Refused('every side is written as two people with " / " between them, and such '
                          "pairs change partners, so there is no table of them. statseye sport "
                          "tells who wins a match of them. If these are fixed teams, write them "
                          "without the spaces")  # fmt: skip
        first: dict[str, tuple[str, int]] = {}
        for i in self.mine:
            for name in any_sport.names(self.games[i].contest):
                was, n = first.setdefault(" ".join(name.split()), (name, i))
                if was != name:
                    raise Refused(f"line {self.lines[i]} has {name[:80]!r} and line "
                                  f"{self.lines[n]} has {was[:80]!r}. Write one side "
                                  "one way")  # fmt: skip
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
        final = max(over, key=lambda i: self.days[i])
        last, held = self.days[final], {}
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
                    f"{min(days):%Y-%m-%d}, and no result since. Gone by means before the last "
                    f"result, which is of {last:%Y-%m-%d} on line {self.lines[final]}. If that date "
                    "is wrong, put it right. If it has withdrawn, take out its games without a score, "
                    "and its results too where the competition struck them off. If its "
                    "games were put off, give them their new dates"
                )

    def keep(self, key: tuple, found) -> None:
        """Keeps what one game may end by, given its margin, and lets go of the oldest past ``WAYS``."""
        with self._lock:
            if (old := self.ways.pop(key, None)) is not None:
                self.room -= old.below.nbytes
            self.ways[key] = found
            self.room += found.below.nbytes
            while self.room > WAYS and len(self.ways) > 1:
                self.room -= self.ways.popitem(last=False)[1].below.nbytes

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

    def _unscored(self) -> str:
        """Why scores cannot part sides that are level, also where they are there but all wins alike."""
        won = {frozenset(any_sport.number(self.rows[i], f"{s}_score") for s in ("home", "away"))
               for i, g in enumerate(self.games) if g.margin}  # fmt: skip
        if len(won) > 1 and "whole" not in self.why:
            return "Every win in the file is by the same margin, so it is taken to tell only who won"
        return self.why

    def _adjusted(self, lines: Iterable[str]) -> tuple[Given, ...]:
        """Points that no game gave, each written as ``Everton -8 2024-02-26``. It is read from the
        right, so a name may have spaces, commas and numbers in it. Those with a day are known at
        the midnight that ends it, as a result is, and those without one from the start."""
        found: dict[tuple, Given] = {}
        names = {" ".join(x.split()): x for x in self.names}
        for line in lines:
            if not (words := line.rstrip().rstrip(",").split()):
                continue
            said = f"{' '.join(words)!r:.100}"
            how = "Write the side, the points with their sign and the day it was decided, such as " \
                  f"{next(iter(names)):.40} -3 2024-02-26"  # fmt: skip
            day, last = None, words[-1]
            if not SIGNED.fullmatch(last):
                try:
                    day = datetime.strptime(last, "%Y-%m-%d").replace(tzinfo=UTC)
                    words.pop()
                except ValueError:
                    signs = [n for n, w in enumerate(words) if n and SIGNED.fullmatch(w)]
                    if signs and " ".join(words[:-1]) not in names:
                        wrong = " ".join(words[signs[-1] + 1:])
                        raise Refused(f"{said} has the date {wrong:.40}, which cannot be read. "
                                      "Write dates as 2024-02-26") from None  # fmt: skip
            if words:  # A comma may stand after the points, and after the side.
                words[-1] = words[-1].rstrip(",")
            if len(words) < 2 or not re.fullmatch(r"[+\-−–]?\d[\d.,]*", words[-1]):
                raise Refused(f"{said} does not have a side and its points. {how}")
            number = words.pop().replace("−", "-").replace("–", "-")
            if number[0] not in "+-":
                raise Refused(f"{said} does not say whether the points were taken away or given. "
                              f"Write -{number} or +{number}")  # fmt: skip
            if not re.fullmatch(r"[+-]\d+", number):
                raise Refused(f"points are taken and given in whole numbers, and {said} has others")
            # So many digits are too many for int to read.
            points = int(number) if len(number.lstrip("+-0")) < 9 else 0
            if not 0 < abs(points) <= RICH:
                raise Refused(f"{said}: between 1 and {RICH} points can be taken or given")
            name = " ".join(words)
            if name not in names:
                name = name.rstrip(" ,")
            if name not in names:
                plain = {x.casefold(): x for x in names}
                near = [plain[x] for x in get_close_matches(name.casefold(), plain, 3, 0.5)]
                raise Refused(f"{name[:80]!r} takes no part in the season {self.season:.40}. "
                              + (f"Near to it {'is' if len(near) == 1 else 'are'} " if near else
                                 "The sides are ")
                              + _some(n[:80] for n in near or names))  # fmt: skip
            # Somewhere on earth it is already tomorrow.
            if day is not None and day > datetime.now(UTC) + timedelta(days=1):
                raise Refused(f"{said} has a day that is still to come. Points count from the day it "
                              "was decided")  # fmt: skip
            key = name, day
            if key in found:
                raise Refused(f"{name:.80} has points twice {f'on {last}' if day else 'without a day'}"
                              ". Write them as one number")  # fmt: skip
            found[key] = Given(self.names[names[name]], points, day and day + timedelta(days=1))
        beginning = datetime.min.replace(tzinfo=UTC)
        return tuple(sorted(found.values(), key=lambda g: (g.known_at or beginning, g.team)))

    def told(self) -> list[datetime]:
        """Every midnight at which something of the season became known, the earliest first: its
        results, and after the last of them points that were taken or given."""
        done = sorted({self.ready(i) for i in self.mine if self.games[i].margin is not None})
        late = {g.known_at for g in self.given if g.known_at and (not done or g.known_at > done[-1])}
        return done + sorted(late)

    # What was known, and what was learned from it.

    def ready(self, i: int) -> datetime:
        """When a game's result counts as known: at the midnight that ends its day."""
        return self.days[i] + timedelta(days=1)

    def result(self, i: int) -> tuple[int | None, int | None, int | None]:
        """How a game of the season ended: who won, and by which scores where they can be shown."""
        g = self.games[i]
        if g.margin is None:
            return None, None, None
        both = None, None
        if self.scores:
            both = (int(any_sport.number(self.rows[i], f"{s}_score")) for s in ("home", "away"))
        return (g.margin > 0) - (g.margin < 0), *both

    def beside(self, at: datetime) -> frozenset[int]:
        """The games of other seasons and competitions whose results were known by then."""
        own = set(self.mine)
        return frozenset(i for i, g in enumerate(self.games) if i not in own
                         and g.margin is not None and self.ready(i) <= at)  # fmt: skip

    def known(self, season, beside: frozenset[int] | None = None) -> Known:
        """Which results a season as it was read rests on: its own, as they stand there, and those
        of all other games whose day was over, or of ``beside`` alone."""
        mine, put = set(), set()
        for f in season.fixtures:
            if f.result is None or f.id not in self.index:
                continue
            i, r = self.index[f.id], f.result
            mine.add(i)
            if (r.winner, r.home, r.away) != self.result(i):
                # Where only who won is told, a win stands in the file as 1 and 0.
                put.add((i, r.home, r.away) if r.home is not None else
                        (i, int(r.winner > 0), int(r.winner < 0)))  # fmt: skip
        beside = self.beside(season.cutoff) if beside is None else beside
        return Known(frozenset(mine) | beside, frozenset(put))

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

    def stands(self, known: Known) -> list[dict]:
        """The rows as they were when only these results were known: every other score is taken out,
        and those that somebody put in another way stand as they were put in."""
        put = {i: {"home_score": str(a), "away_score": str(b)} for i, a, b in known.put}
        blank = {"home_score": "", "away_score": ""}
        return [r | put.get(i, {}) if i in known else r | blank for i, r in enumerate(self.rows)]

    def read(self, known: Known) -> any_sport.File:
        """The file as it was when only these results were known."""
        return any_sport.split(self.stands(known))

    def learned(self, known: Known) -> Learned:
        """The sport's settings from these results alone, as ``statseye sport`` finds them."""

        def make():
            if len(known) < FEWEST:
                raise Unsupported(f"{len(known)} results of the file were known then, and {FEWEST} "
                                  "are needed to find what this sport is like")  # fmt: skip
            file = self.read(known)
            self.tell(f"finding what this sport is like from {len(known):,} results")
            try:
                both, found = any_sport.learned(file, self.about)
                counts = (both or self._counts(file)) if self.scored else None
                return Learned(both, found, learn(file.past, found.settings), len(known), counts)
            except ValueError as why:
                raise Unsupported(f"nothing could be learned from the {len(known):,} results that "
                                  f"were known then: {why}") from why  # fmt: skip

        return self._once(("learned", known), make)

    def alone(self, file: any_sport.File) -> list[Scored]:
        """The games of this competition alone, and of their sides nothing but who they are. Where a file has
        several, how much is scored is learned from these, as leagues differ in it."""
        return [Scored(g._replace(contest=self.bare(g.contest)), *t)
                for g, t in zip(file.past, file.sums, strict=True) if g.contest.where == self.where]  # fmt: skip

    @staticmethod
    def only(side: Mapping[str, float]) -> dict[str, float]:
        """Of a side who it is, without its league."""
        return {k: w for k, w in side.items() if k.startswith("team:")}

    def bare(self, c: Contest) -> Contest:
        return replace(c, home=self.only(c.home), away=self.only(c.away))

    def _counts(self, file: any_sport.File) -> Found | tuple[tuple[float, float], ...]:
        """How much is scored, where it was not learned with who wins, or past margins and totals as they are."""
        games = self.alone(file)
        if len(games) >= FEWEST and len({g.total for g in games}) > 2:
            return fit_scores(games)
        some = games if len(games) >= FEWEST else [
            Scored(g, *t) for g, t in zip(file.past, file.sums, strict=True)]  # fmt: skip
        return tuple((g.game.margin, g.total) for g in some)

    def scoring(self, held: Learned) -> Scoring:
        """Where scores land, by the settings of ``held``."""
        return self._once(("scoring", id(held)), lambda: (held, Scoring(held.counts)))[1]

    def model(self, held: Learned, games: Sequence[Scored]) -> Scores:
        """What has learned from these games with settings that tell of scores too, as ``Found.model`` gives it. Not to be changed.

        Results mostly come in one by one, with the settings as they were. So where the last model with
        these settings learned the first of these games and no others, a copy of it learns the rest."""
        order = sorted(games, key=lambda g: (g.game.ready, g.game.contest.event))
        with self._lock:
            _, before, model = self._models.get(id(held), (held, [], None))
        if model is None or order[: len(before)] != before:
            model = replace(held.both, games=tuple(order)).model()
        elif len(order) > len(before):
            model = deepcopy(model)
            for g in order[len(before) :]:
                model.learn(g)
        with self._lock:  # ``held`` is kept with it, so no other can have its id.
            self._models[id(held)] = held, order, model
            self._models.move_to_end(id(held))
            while len(self._models) > MODELS:
                self._models.popitem(last=False)
        return model

    def provider(self, known: Known, held: Learned | None = None) -> "Own":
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

    def __init__(self, league: League, known: Known, held: Learned):
        self.league, self.known, self.held = league, known, held
        self._name = object()  # Stands for these chances among the margins kept, and does not hold on to them.
        file, s = league.read(known), held.found.settings
        if held.both is None:
            self.model = replace(held.found, _played=tuple(file.past)).model()
        else:
            games = tuple(Scored(g, *t) for g, t in zip(file.past, file.sums, strict=True))
            self.model = league.model(held, games)
        self.last = max(file.past, key=lambda g: g.contest.at).contest
        self.seen = any_sport.last_seen(file.past)
        self.scores, self.wider = league.scores, held.wider
        self.teams = tuple(sorted(league.names.values()))
        self.at = {t: k for k, t in enumerate(self.teams)}
        # The units of a known factor depend on which scores are visible. Use the same
        # reading as the model, matching by event since fixture ids omit the time of day.
        contests = {g.contest.event: g.contest for g in file.past}
        contests.update((c.event, c) for c in file.ahead)
        self._fixtures = {
            id: contests[league.games[i].contest.event] for i, id in league.ids.items()
        }
        every = [(id, self._fixtures[id]) for i, id in league.ids.items() if i not in known]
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
        self.goals = league.scored
        """Whether both sides' scores are drawn beside the margins."""
        if self.goals:
            self._scoring(file)
        self.assumptions = (
            "each game's chance is what statseye sport tells of it from the results known",
            "each season draws all strengths once, from what is known of them, and lets them drift",
            "each game's luck is its own",
            "no result of these seasons teaches anything about a side",
            *(("each margin that is drawn gets a score that goes with it. How much a side scores is as "
               "much in doubt in all its games",) if self.goals else ()),
        )  # fmt: skip

    @property
    def _skill(self):
        return self.model.winner if isinstance(self.model, Scores) else self.model

    def _sides(self, c: Contest) -> tuple[str, str]:
        return tuple(self.league.names[x] for x in any_sport.names(c))

    def _pending(self, c: Contest) -> Contest:
        """A postponed first fixture of a new season must not restart drift in the past."""
        return replace(c, at=self.last.at) if c.at < self.last.at else c

    def _ask(self, model, c: Contest) -> tuple:
        """What is told of who wins, and how much wider than the strengths the gap is here."""
        c = self._pending(c)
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
            c, days = self._fixtures[id], 0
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

    def _scoring(self, file: any_sport.File) -> None:
        """Gets ready what is told of how much is scored, of every game to come."""
        league, held = self.league, self.held
        self._lands, self._sums = league.scoring(held), {}
        if not isinstance(held.counts, Found):
            self._counts = None
            return
        self._counts = self.model if held.both is not None else (
            replace(held.counts, games=tuple(league.alone(file))).model())  # fmt: skip
        ahead, total = deepcopy(self._counts), deepcopy(self._counts.total)
        for id, c in self.coming.items():
            self._sums[id, c.at] = self._summed(ahead, id, c)
        total.move(self.begins, league.season)
        cov = total.joint([league.only(league.parts[t]) for t in self.teams])[1]
        # What is not known of how much each side scores, in points a game.
        self._apart = cov
        n = len(self.teams)
        self._sway = np.linalg.cholesky(cov + 1e-9 * np.eye(n) * max(1e-9, np.trace(cov)))

    def _summed(self, model: Scores, id: str, c: Contest, starts=None) -> Told:
        c = self._pending(c)
        if self.held.both is not None:
            return model.forecast(c)
        return Told(self.forecast(id, starts=starts)[0], model.forecast(self.league.bare(c)).total)

    def _ways(self, id: str, starts):
        """What both sides may have scored in a game, given its margin, and by how much the doubt that all
        games of its sides share may shift that."""
        league, c = self.league, self._fixtures[id]
        if self._counts is None:
            return self._lands.ways(None, 0.0), 0.0
        if starts is not None:
            c = replace(c, at=c.at + (starts - league.days[league.index[id]]).days * any_sport.DAY)
        a, b = (self.at[t] for t in self._sides(c))
        doubt = sqrt(max(0.0, self._apart[a, a] + self._apart[b, b] + 2 * self._apart[a, b]))
        key = self._name, id, c.at
        with league._lock:
            found = league.ways.get(key)
        if found is None:
            if (told := self._sums.get((id, c.at))) is None:
                told = self._sums[id, c.at] = self._summed(deepcopy(self._counts), id, c, starts)
            found = self._lands.ways(told, doubt)
            league.keep(key, found)
        return found, doubt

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
        c = self._fixtures[id]
        a, b = (self.at[t] for t in self._sides(c))
        days = max(0.0, (c.at - self.begins) / any_sport.DAY)
        shared = self._cov[a, a] + self._cov[b, b] - 2 * self._cov[a, b] + 2 * self.drift**2 * days
        plain = max(0.0, told.close**2 - told.doubt**2)
        return sqrt(max(told.close**2 - times**2 * shared, LUCK * plain))

    def ended(self, run, fixture, winner: int | None) -> np.ndarray:
        """The margin of one game in each season, or that of a result which was put in. One scenario
        after another asks for the same ones, so they are kept a while."""
        c = run.plan.season.competition
        key = (self._name, c.sport, c.key, c.season, run.plan.seed, run.start, run.count,
               fixture.id, fixture.starts, winner)  # fmt: skip
        some = getattr(run, "index", None)
        if some is None:
            return self.league.ends.get(key, lambda: self._ended(run, fixture, winner))
        whole = self.league.ends.get(key)
        return self._ended(run, fixture, winner) if whole is None else whole[some]

    def _ended(self, run, fixture, winner: int | None) -> np.ndarray:
        """What :meth:`ended` tells, worked out."""
        id = fixture.id
        told, wide = self.forecast(id, starts=fixture.starts)
        c = self._fixtures[id]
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
            one, two = (np.full(len(edge), phi(x)) if np.isinf(x) else
                        np.array([phi((x - e) / luck) for e in edge]) for x in (low, high))  # fmt: skip
            at = one + run.uniform(id, "outcome") * (two - one)
            gap = edge + luck * normal(np.clip(at, 1e-12, 1 - 1e-12))
            gap, way = np.where(np.sign(gap) == winner, gap, 0.0), np.full(len(edge), winner)
        size = np.clip(np.rint(np.abs(gap)), 1, MOST)
        return (way * size).astype(np.int16)

    def scored(self, run, fixture, winner: int | None, gap: np.ndarray) -> np.ndarray:
        """What the home side scored in one game in each season, where ``ended`` gave these margins. It takes
        random numbers of its own, so the margins are what they are without it."""
        c = run.plan.season.competition
        key = (self._name, "scored", c.sport, c.key, c.season, run.plan.seed, run.start, run.count,
               fixture.id, fixture.starts, winner)  # fmt: skip
        some = getattr(run, "index", None)
        if some is None:
            return self.league.ends.get(key, lambda: self._scored(run, fixture, gap))
        whole = self.league.ends.get(key)
        return self._scored(run, fixture, gap) if whole is None else whole[some]

    def _scored(self, run, fixture, gap: np.ndarray) -> np.ndarray:
        ways, doubt = self._ways(fixture.id, fixture.starts)
        z = np.zeros(run.rows)
        if doubt:
            if (sway := run.__dict__.get("_sway")) is None:
                some = [run.normal(f"scoring {t}", "scored") for t in self.teams]
                sway = run._sway = np.stack(some, axis=1) @ self._sway.T
            a, b = (self.at[t] for t in fixture.sides)
            z = (sway[:, a] + sway[:, b]) / doubt
        home = ways.home(gap, nodes(z), run.uniform(fixture.id, "scored"))
        return home.astype(np.int32)

    def to_dict(self) -> dict:
        s, rows = self.held, self.league.stands(self.known)
        told = [sorted(self.known.games), s.found.settings.to_dict(), repr(s.both and s.both.sport),
                # Told alike with and without the compiled loop, which may differ in the last digits.
                [float(f"{x:.10g}") for x in (s.wider.times, s.wider.doubt)], self.league.about,
                [rows[i] for i in sorted(self.known.games)]]  # fmt: skip
        return {"provider": self.name, "file": self.league._bare, "learned": digest(canonical(told)),
                "results": len(self.known), "margins": self.scores,
                **({"scored": True} if self.goals else {}),
                "note": f"settings found from {s.results} results"}  # fmt: skip


class Finder:
    """From a season as it was read to its chances. ``Place.provider`` of a file."""

    __qualname__ = "own"

    def __init__(self, league: League):
        self.league = league
        self.winners = not league.scores
        """Whether it learns from who won alone, as the file tells no more."""

    def __call__(self, season) -> Own:
        return self.league.provider(self.league.known(season))

    def keeping(self, before: Own) -> Callable:
        """The same with the settings another provider has, so that what a result taught of the sides
        is told apart from what it changed in the settings. It also takes no fit. Results of other
        competitions that came in since are left to ``elsewhere``."""
        beside = before.known.games - set(self.league.mine)
        return lambda season: self.league.provider(self.league.known(season, beside), before.held)

    def elsewhere(self, before: Own, season) -> Own | None:
        """The same with the results of other competitions and seasons that came in since, or None
        where there are none."""
        if self.league.beside(season.cutoff) <= before.known.games:
            return None
        return self.league.provider(self.league.known(season), before.held)


# The records, and the place.


def _facts(league: League, begins: datetime, scope: Scope) -> list[Fact]:
    """The schedule and the results as a source would have told them."""
    said, found = dict(scope=scope, source="file", basis="estimated"), []
    done = league.told()
    for i in league.mine:
        g, id = league.games[i], league.ids[i]
        home, away = (league.names[x] for x in any_sport.names(g.contest))
        value = {"participants": [home, away], "status": "scheduled", "neutral": g.contest.neutral,
                 "starts_at": stamp(league.ready(i) - timedelta(seconds=1))}  # fmt: skip
        found.append(Fact(event_id=id, kind="schedule", ready_at=begins - KNOWN, value=value,
                          revision=1, **said))  # fmt: skip
        if g.margin is None:
            # Nobody could tell it was put off before a later day of the season had its results.
            if (later := next((t for t in done if t > league.ready(i)), None)) is not None:
                found.append(Fact(event_id=id, kind="schedule", ready_at=later,
                                  value=value | {"status": "postponed"}, revision=2, **said))  # fmt: skip
            continue
        if league.scores:
            result = {"score": dict(zip((home, away), league.result(i)[1:], strict=True))}
        else:
            result = {"winner": home if g.margin > 0 else away if g.margin < 0 else None}
        found.append(Fact(event_id=id, kind="result", ready_at=league.ready(i), value=result,
                          revision=1, **said))  # fmt: skip
    return found


def _opens(rules: Competition, facts: Sequence[Fact], scope: Scope,
           given: tuple[Given, ...] = ()) -> Callable[[], Records]:  # fmt: skip
    """Opens the records in memory. Each thread gets a copy of its own, and none is on a disk."""
    with Ledger(":memory:") as ledger:
        ledger._db.execute("PRAGMA temp_store=MEMORY")
        ledger.append(list(facts), provenance={"writer": "statseye own file"})
        held = ledger._db.serialize()

    def made() -> Records:
        mine = Ledger(":memory:")
        mine._db.execute("PRAGMA temp_store=MEMORY")
        mine._db.deserialize(held)
        return Records(rules, [Source(mine, scope, "file", mode="historical")], given=given)

    return made


def _told(league: League, points: tuple) -> Iterable[str]:
    """What there is to say of how the file was read."""
    games = [league.games[i] for i in league.mine]
    yield ("The file has the day of a game, no hour and no time zone. A result counts as known at the "
           "midnight that ends its day, on a clock that has the file's own dates and is shown as UTC")  # fmt: skip
    yield ("At every moment what this sport is like is found again from the results known by then "
           "alone. No later score has a part in it")  # fmt: skip
    order = league.parting or (("margin", "lot") if league.scores else ("lot",))
    left = [*(["games between those who are level"] if "each_other" not in order else []),
            *(["points taken away"] if not league.given else []), "play-offs"]  # fmt: skip
    left = f"{', '.join(left[:-1])} and {left[-1]}" if len(left) > 1 else left[0]
    yield ("The table goes by points, "
           f"{''.join(f'then {SAID[c]}, ' for c in order[:-1])}then by lot. "
           f"{left[0].upper()}{left[1:]} are not in it")  # fmt: skip
    if "each_other" in order:
        yield ("Where sides are level, what counts is the points each took a game in its games "
               "against the others of them. Where one of them has played none of the others yet, that "
               "rule is passed over. Once a rule parts some of them, the rules begin again for those "
               "still level, among them alone")  # fmt: skip
    if "scored" in order:
        yield ("Each game to come is played out by its margin, and then gets a score that goes with "
               "it. The chances of who wins are the same as without that")  # fmt: skip
    if len(order) > 1 and "margin" not in order and league.scores:
        yield "Margins part nobody here, as they are not among the rules that were given"
    called = {id: " ".join(x.split()) for x, id in league.names.items()}
    for g in league.given:
        n = abs(g.points)
        yield (f"{n} {'point' if n == 1 else 'points'} {'is' if n == 1 else 'are'} "
               f"{'taken from' if g.points < 0 else 'given to'} {called[g.team]:.80}, "
               + (f"known from the midnight that ends {g.known_at - timedelta(days=1):%Y-%m-%d}. "
                  "Earlier days do not know it" if g.known_at else
                  "taken to be known from the start of the season, as no day was given"))  # fmt: skip
    if league.given:
        yield ("Points taken or given count in the table alone. They are in no game between two "
               "sides and change nobody's strength")  # fmt: skip
    yield (f"A win is worth {points[0]}, "
           f"{f'a level game {points[1]}, ' if league.level else ''}a loss {points[2]}")  # fmt: skip
    if not league.scores:
        yield f"{league.why}, so no margin is told and none parts sides that are level on points"
    if not any(r.get("season") for r in league.rows):
        yield "The season is the year of the date, as the file has no column season"
    else:
        bare: dict[str, list[int]] = {}
        for i, r in enumerate(league.rows):
            if not r.get("season"):
                bare.setdefault(league.games[i].contest.season, []).append(league.lines[i])
        for year, lines in list(bare.items())[:5]:
            one = len(lines) == 1
            yield (f"{len(lines)} {'game has' if one else 'games have'} no season, the first on "
                   f"line {lines[0]}, and {'was' if one else 'were'} taken to be of {year}, the year "
                   f"of {'its' if one else 'their'} date. {'It is' if one else 'They are'} "
                   f"{'' if year == league.season else 'not '}in this table")  # fmt: skip
    if all(g.contest.neutral for g in games):
        yield ("Nobody plays at home in this file. A at B only says that B stands in the column home, "
               "and a home win is a win of B")  # fmt: skip
    done = [i for i in league.mine if league.games[i].margin is not None]
    pending = [g.contest for g in games if g.margin is None]
    last = max((t - timedelta(days=1) for t in league.told()), default=None)
    known = [i for i, g in enumerate(league.games)
             if last and g.margin is not None and league.days[i] <= last]  # fmt: skip
    if warning := any_season.postponed([league.games[i] for i in known], pending):
        yield "In the latest view, " + warning.removesuffix(".")
    # A later points adjustment can also leave pending games behind the table date.
    played_through = max((league.days[i] for i in known), default=None)
    late = [i for i in league.mine
            if last and league.games[i].margin is None and league.days[i] < last
            and (played_through is None or league.days[i] > played_through)]  # fmt: skip
    if late:
        yield (f"{len(late)} {'game has' if len(late) == 1 else 'games have'} no score and a date "
               "gone by. They are taken to be put off and still to be played")  # fmt: skip
    if len(done) > 1:
        *_, before, final = sorted(done, key=lambda i: league.days[i])
        if (far := (league.days[final] - league.days[before]).days) >= FAR:
            yield (f"Line {league.lines[final]} has a score and the date "
                   f"{league.days[final]:%Y-%m-%d}, {far} days after every other result of the "
                   "season. Look at its date")  # fmt: skip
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
        yield ("What follows is what looks wrong in the whole file as it is now, whatever day is "
               "looked at")  # fmt: skip
        yield from (any_sport.look(d) for d in wrong[:5])
        if len(wrong) > 5:
            yield f"{len(wrong) - 5} more things look wrong in the file. statseye season names them"


def place(rows: Iterable[Mapping], *, points: str = "1-0-0", competition: str = "",
          season: str = "", name: str = "", lines: Sequence[int] | None = None,
          tell: Callable[[str], None] | None = None, level: str = "",
          adjust: str | Iterable[str] = ()) -> Place:  # fmt: skip
    """The competition a file of scores is of, ready for the application.

    ``points`` are for a win, a level game and a loss, as in ``statseye season``. ``competition``
    and ``season`` are needed where the file has several. ``name`` is what the file is called.
    ``lines`` are the lines the rows stand on in the file, for refusals to name. ``tell`` is told
    what takes long. ``level`` is what parts sides that are level on points, such as
    ``each other, margin``, and ends in a lot also where that is not said. ``adjust`` has the points
    that were taken away or given, each such as ``Everton -8 2024-02-26``. Raises
    ``Refused`` with a sentence that says what to do.
    """
    league = League(rows, points=points, competition=competition, season=season, lines=lines,
                    tell=tell, level=level, adjust=adjust)  # fmt: skip
    ids = sorted(league.names.values())
    called = {id: x for x, id in league.names.items()}
    held = " ".join((league.where or PurePath(name).stem or "Your league").split())
    key, label = _called([held])[held], " ".join(league.season.split())
    label = _called([label])[label]
    rules = Competition(
        sport=SPORT, key=key, season=label, version="file-1",
        teams=tuple(Team(t, " ".join(called[t].split()) or t) for t in ids),
        draws=league.level, points=league.points,
        ranking=Ranking(order="points", two=(how := league.parting or (
            ("margin", "lot") if league.scores else ("lot",))), many=how),
        places={"champion": (1,), "last": (len(ids),)},
        # Points that were taken away are not named here: a day before them has these rules too.
        notes=(f"the rules are as they were given: {', '.join(('points', *(PARTS[c][0] for c in how)))}"
               if league.parting else "the rules are those of statseye season: points, "
               f"{'margins, ' if league.scores else ''}lot",),
    )  # fmt: skip
    done = sorted(league.ready(i) for i in league.mine if league.games[i].margin is not None)
    first = min(league.days[i] for i in league.mine)
    over = sorted(league.ready(i) for i, g in enumerate(league.games) if g.margin is not None)
    left = [i for i in league.mine if league.games[i].margin is None]
    start = first if done else min(first, max((t for t in over if t <= first), default=first))
    end = max([start, *league.told()])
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
        Unknown(sport), open=_opens(rules, _facts(league, start, scope), scope, league.given),
        provider=Finder(league), start=start, end=end,
        # A season that is over is certain at its end, so it opens with a third of it to come, or
        # later where there are no chances yet.
        opening=None if left or not done else
        max(done[max(0, 2 * len(done) // 3 - 1)], over[FEWEST - 1]),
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


def read(path) -> tuple[list[dict], list[int]]:
    """The rows of a CSV file, as the commands read them, and the line each begins on."""
    rows, lines, last = [], [], 0
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            try:
                headings = reader.fieldnames or ()
                for r in reader:
                    last = reader.line_num
                    cells = [x for v in r.values() for x in (v if isinstance(v, list) else [v])]
                    lines.append(last - sum((x or "").count("\n") for x in cells))
                    rows.append({k: v or "" for k, v in r.items() if k})
            except csv.Error as why:
                raise Refused(
                    f"line {last + 1} cannot be read as CSV: "
                    + ("a quote is opened and not closed. Close it" if "limit" in str(why)
                       else f"{why}. Put it right")
                    + ", or open the file with statseye gui"
                ) from None  # fmt: skip
    except UnicodeDecodeError:
        raise Refused(f"{PurePath(path).name} is not written in UTF-8. Save it as CSV UTF-8, or open "
                      "it with statseye gui, which reads other files too") from None  # fmt: skip
    try:
        duels.rule(headings)
    except ValueError as why:
        raise Refused(str(why)) from None
    return rows, lines


__all__ = ["FEWEST", "Finder", "League", "Learned", "Own", "Refused", "place", "read"]
