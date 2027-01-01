"""A sport finds its own settings from its past games.

    from statseye.adapt import Played, fit

    past = [Played(contest, margin=3, ready=when_it_was_out), ...]     # any order
    found = fit(past)              # home=False where nobody is at home
    model = found.model()          # has learned from every game given

The start comes from the scores: how wide the margins are, and how often one is level. Each game
is then forecast from what was out before it, as it would have been, and the settings that would
have done best are looked for. Not everywhere: only along the ways in which known sports differ
from each other, and a step that would be long for a sport costs more. So 20 games are enough to
begin. The same games always give the same settings. ``Live`` looks again as results come.

Give what else you have of each game, home less away, as ``Played.measures``, such as
``{"shots": 7, "corners": -2}``. ``fit`` works out which of them show how strong a side is, and
learns from them beside the margin if that would have told past games clearly better.

Give a ``start`` of your own, with other parts, factors or measures, and each of its numbers is
looked for by itself. That needs more games, and under 1,000 your start is kept.

Where sides play in more than one competition, name it in ``Contest.where``, give all the games,
and say which one you ask about: ``fit(past, about="FA Cup")``.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import dataclass, field, replace
from itertools import islice
from math import erf, exp, isfinite, log, sqrt
from multiprocessing import parent_process
from os import cpu_count
from statistics import median
from typing import NamedTuple

import numpy as np

from . import _fast
from ._refit import GROW as GROW
from ._refit import Refits
from ._rerun import Parts, plan
from .presets import untuned
from .skill import BEND, EDGE, ON, Box, Contest, Forecast, Kind, Settings, Skill, apiece

FEWEST, MANY = 1000, 5000
NEAR, FAR = 0.12, 0.25
"""Your own start is kept under ``FEWEST`` games. A number of it may leave it by about ``NEAR``, in
logs, under ``MANY`` games, and by ``FAR`` with more."""

NAMES = ("noise", "cap", "home_drift", "out", "team sd", "team drift", "team carry")
WAYS = (
    (-0.46379053932, 0.211898189272, -0.201701945762, -0.104101833505,
     0.185299005851, -0.757413045514, 2.02339727876),
    (0.682810116662, -0.179278061695, 0.0248162916586, -0.0239976646913,
     -0.0734065674359, -0.03675537195, 0.1694872439),
    (0.0284079468392, 0.0326735881998, -0.0773358078091, -0.056821724072,
     -0.00434265510429, -0.453072049321, -0.176742432422),
    (0.0924396493772, 0.399996650752, 0.11783539186, -0.0473711095901,
     -0.0665927596259, 0.0202200208034, 0.00227575524856),
)
"""How sports differ: four directions in the logs of ``NAMES``, each as long as is usual between
sports. Worked out from ten sports in W618, tennis not among them. Three of the ten are from
SportsDataverse (sportsdataverse.org, CC BY 4.0), whose providers' own terms apply apart."""
CARE, LEAST = 2.0, 20
"""How many times over such a step is paid for, and the games under which none is taken.
Twenty held on twelve groups of histories in W647."""
PEOPLE = SIDES = (0.5, 0.5)
"""What it may be worth that a side's people, or the side itself, were seen more often before, and how unsure
that is, in units of how far apart sides are. It is not looked for: the filter learns it from each result."""
ELSEWHERE = (0.0, 0.5)
"""The same of what is besides that in having been seen in other competitions than the one asked about."""
DID = 2.0
"""How unsure the worth of all that people did before is, together, in units of how far apart sides are."""
SEEN = 50
"""The games that must tell of a game's other numbers, or of what people did, before these are used."""
ENDS = (0.2, 0.1, 0.004, 0.002)
"""How the width of a draw is learned as results come, see ``Settings.ends``. Held on English
football of 1888 to 1998 and on two kinds of cricket that last for days, in W625."""
BOLD = (0.2, 0.2, 0.004, 0.004)
"""The same where nothing ends level. Only the last of each pair is used there: how bold to be. Held on
college basketball and football, the EuroLeague and tennis in W645."""
NEWCOMER = 2.0
"""How far from the average a side that turns up later may well be, in units of how far apart
sides are. Held on cups, first divisions and state cricket in W628."""
MEET = 0.5
"""The share of the other side's level that such a side may well start with. It is looked for
together with ``NEWCOMER``. Held on old cups, leagues and college volleyball in W633."""
EDGES, LEAGUES, NEED, SCANT = 0.2, 2.0, 1.0, 95
"""For ``about``: how far the home edges of competitions are from each other, how many times as far
apart leagues are as sides may be, and by how much, in summed log loss, the other competitions must
have helped on past games before they are learned from. ``SCANT`` is the number of games of the
competition itself under which they are not. Held on rugby union, cricket and football never used
before, in W636."""

FREAK = 20.0
"""A margin over this many times the middle one is a slip of the pen, and says nothing of how wide
margins are. No true one was, in any stretch of 50 histories of sport. Held in W638."""

HOLD, CLEAR = 300.0, 3.0
"""For ``Played.measures``: how firmly their worth is held to nothing at first, for each of them, and
by how much, in summed log loss, they must have helped on past games before they are used. Tested in
W641 on sports not used to find them."""
SHARE, EASY = "share of what was scored", (30.0, 2.0)
"""What :mod:`statseye.scores` adds to these by itself, and the same two numbers for it: as every game of a
sport has it, it is held less firmly. Found in W670."""

LINED = 0.5
"""The share of past games that must carry a closing line before settings are judged by these. A line says
who was the likelier to win, and so far more than who did."""

UNDER, SHARES = 0.2, tuple(x / 10 for x in range(8))
"""For ``Contest.on``: how large a share of how far apart sides are goes by what is played on, as thought
at first, how unsure that is, and the shares looked at. Found on tennis, football, cricket, baseball and
American football in W656."""
WORTHS, TELLS = (0.1, 0.25, 0.5, 1.0), 1.0
"""For ``Contest.factors``: how unsure the worth of one is at its usual size, in units of how far apart sides
are, as looked at, and by how much, in summed log loss, it must have helped on past games before it is used. The log of how many
facts there are is added to that. Found on ranks in tennis and days of rest in nine sports in W657."""
LENGTHS, LONGER, SPREAD = (1.0, 1.1, 1.2, 1.35, 1.5), 1.2, 0.15
"""For ``Contest.long``: by how much a longer contest widens the gap, as looked at, as thought at first, and how
unsure that is, in logs. Found on tennis in W658."""

EACH = True
"""Whether sides that are nothing but their people, such as pairs, are told by these. Found in W671."""

AHEAD, WORTH = 4, (400, 64)
"""How many steps of a search are counted side by side, with the compiled loop and from so many games
and sides on. It changes the time and not the result."""


class Played(NamedTuple):
    contest: Contest
    margin: float
    ready: float
    """When the result was out, in seconds. No game asked before then learns from it."""
    line: float | None = None
    """The closing line, if there was one: the margin expected for the home side, so 4.5 where it is ahead
    by that. It is learned from afterwards, never read before. From a chance it is the usual spread of a
    margin times ``NormalDist().inv_cdf(chance)``, with a spread of 1 where only who won is told."""
    measures: Mapping[str, float] | None = None
    """What else was counted in the game, home less away. It is learned from once the result is out."""
    did: Mapping[str, Mapping[str, float]] | None = None
    """What each person did in it, such as ``{"Ann Lee": {"points": 21, "minutes": 33}}``, by the names in
    ``Contest.people``. It says how good they are when they start another game."""
    total: float | None = None
    """Combined score when recorded. A result with only a margin leaves this unset."""


def replay(games: Iterable[Played], settings: Settings, *, forget: float | None = None,
           ) -> tuple[list[tuple[Played, Forecast]], Skill]:
    """Every game forecast in time order from the results out before it, and the filter after all.
    Settings that are about one competition forecast only its games, and learn from the others."""
    asked = sorted(games, key=lambda g: (g.contest.at, g.contest.event))
    done = sorted(asked, key=lambda g: (g.ready, g.contest.event))
    if any(not g.ready > g.contest.at for g in asked):
        raise ValueError("a result is out after its contest was asked of")
    model, told, first = Skill(settings, forget), [], 0

    def learn(until):
        nonlocal first
        while first < len(done) and done[first].ready <= until:
            g = done[first]
            model.learn(g.contest, g.margin, g.line, g.measures or {}, g.did)
            first += 1

    for g in asked:
        if settings.about and g.contest.where != settings.about:
            continue
        learn(g.contest.at)
        told.append((g, model.forecast(g.contest)))
    learn(float("inf"))
    return told, model


def surprise(game: Played, told: Forecast, steps: Sequence[float] = ()) -> float:
    """The log loss of who won, averaged with that of beating each margin in ``steps``."""
    chances = told.chances
    # A contest is level when nothing is between the sides, however wide the settings make a draw.
    # Read off that width, a win by one could be called level, and a wide draw would pay.
    came = 0 if game.margin < 0 else len(chances) - 1 if game.margin > 0 else 1
    if len(chances) == 2 and game.margin == 0:
        total = -(log(chances[0]) + log(chances[1])) / 2
    else:
        total = -log(chances[came])
    for step in steps:
        p = min(1 - 1e-9, max(1e-9, told.above(step)))
        total -= log(p if game.margin > step else 1 - p)
    return total / (1 + len(steps))


@dataclass(frozen=True, slots=True)
class Fitted:
    settings: Settings
    start: Settings
    before: float
    """Mean loss of the start over the games that counted."""
    after: float
    """The same for what was found, before who was seen how often is counted. These games chose it, so
    new ones will gain less."""
    games: int
    tries: int
    _played: tuple[Played, ...] = field(repr=False)

    def model(self, forget: float | None = None) -> Skill:
        """A filter with these settings that has learned from every game given."""
        return replay(self._played, self.settings, forget=forget)[1]


def _team(games: Sequence[Played]) -> list[Played]:
    """The same games with each side's league left out, and what else was counted in them."""
    out = []
    for g in games:
        sides = [{p: w for p, w in side.items() if not p.startswith("league:")}
                 for side in (g.contest.home, g.contest.away)]
        out.append(g._replace(contest=replace(g.contest, home=sides[0], away=sides[1]), measures=None))
    return out


def _free(s: Settings) -> dict[str, tuple[Callable, Callable]]:
    """What may move: how to read each number and how to set it. None is ever nothing."""
    out = {}

    def plain(name):
        out[name] = (lambda s: getattr(s, name), lambda s, v: replace(s, **{name: v}))

    for name in ("noise", "cap", "home_drift", "long", "line"):
        if getattr(s, name) > 0 and (name != "long" or s.long != 1):
            plain(name)

    # The two spreads of one margin move together, and the width of a draw with them.
    out["out"] = (lambda s: s.out, lambda s, v: replace(
        s, out=v, stray=s.stray * v / s.out, band=s.band * v / s.out))

    def kind(name, what):
        def put(s, v):
            return replace(s, kinds={**s.kinds, name: replace(s.kinds[name], **{what: v})})
        out[f"{name} {what}"] = lambda s: getattr(s.kinds[name], what), put

    for name, k in s.kinds.items():
        for what in ("sd", "drift"):
            if getattr(k, what) > 0:
                kind(name, what)
        if 0 < k.carry < 1:  # Moved as odds, so that it stays a share.
            out[f"{name} carry"] = (
                lambda s, n=name: s.kinds[n].carry / (1 - s.kinds[n].carry),
                lambda s, v, n=name: replace(s, kinds={**s.kinds, n: replace(
                    s.kinds[n], carry=min(1 - 1e-6, v / (1 + v)))}))
    for name, sd in s.factors.items():
        if sd > 0:
            out[f"factor {name}"] = (lambda s, n=name: s.factors[n], lambda s, v, n=name: replace(
                s, factors={**s.factors, n: v}))
    for name, (worth, _) in s.measures.items():
        out[f"measure {name}"] = (lambda s, n=name: s.measures[n][1], lambda s, v, n=name: replace(
            s, measures={**s.measures, n: (s.measures[n][0], v)}))
        if worth > 0:
            out[f"worth {name}"] = (lambda s, n=name: s.measures[n][0], lambda s, v, n=name: replace(
                s, measures={**s.measures, n: (v, s.measures[n][1])}))
    return out


def begin(games: Sequence[Played], *, home: bool = True, odds: bool = False) -> Settings:
    """A start for a sport from its own scores: how wide its margins are and how often one is level.
    A score of 11113 for 5 among them does not make them all wide. With ``odds`` it is one for
    whoever has past closing lines too."""
    margins = [float(g.margin) for g in games]  # The square of a small NumPy integer does not fit in one.
    if not any(margins):
        raise ValueError("every margin is level")
    top = FREAK * median(abs(m) for m in margins if m)
    margins = [m for m in margins if abs(m) <= top]
    wide = sqrt(sum(m**2 for m in margins) / len(margins))
    return untuned(wide, draws=margins.count(0) / len(margins), home=home, odds=odds)


def _prices(games: Sequence[Played], own: Sequence[Played]) -> np.ndarray | None:
    """The chances of a loss, a level end and a win that each game's closing line gave, or -1 for all three
    where it has none. None if fewer than ``LINED`` of the ``own`` games have one."""
    has = [g for g in own if g.line is not None]
    if len(has) < max(LEAST, LINED * len(own)):
        return None
    gaps, sizes = [float(g.margin) - float(g.line) for g in has], {abs(float(g.margin)) for g in own}
    # Where all that is told is who won, a line is in units of that.
    wide = sizes.pop() if len(sizes) == 1 else sqrt(sum(x * x for x in gaps) / len(gaps))
    if not wide:
        return None

    def chances(line, half):
        lost, won = (0.5 * (1 + erf((x - half) / wide * sqrt(0.5))) for x in (-line, line))
        return lost, max(0.0, 1 - lost - won), won

    often, low, high = sum(g.margin == 0 for g in own) / len(own), 0.0, 5 * wide
    for _ in range(40 if often else 0):  # As wide a draw as makes the lines say how many there were.
        half = (low + high) / 2
        level = sum(chances(g.line, half)[1] for g in has) / len(has)
        low, high = (half, high) if level < often else (low, half)
    return np.array([(-1.0,) * 3 if g.line is None else chances(g.line, low) for g in games])


def _near(price: Sequence[float], told: Forecast) -> float:
    """The loss to be expected of a forecast if the closing line was right."""
    lost, level, won = price
    if len(told.chances) == 2:
        return -(lost + level / 2) * log(told.chances[0]) - (won + level / 2) * log(told.chances[1])
    return -sum(float(q) * log(p) for q, p in zip(price, told.chances, strict=True))


def _search(count: Callable, size: list[float], stop: float, rounds: int, ahead: int = 1):
    """The best place found by steps along one axis at a time, what ``count`` said of it, and how
    many places were asked about.

    Most steps do not help, and then nothing changes. So with ``ahead`` the next few are counted side
    by side as if none did, and those that came after one that did are thrown away. What is found
    is the same.
    """
    at, asked = [0.0] * len(size), 1
    best = first = count(at)

    def coming(i, way):
        """The steps from this one on, if none of them helps."""
        sizes = [*size]
        while True:
            for k in range(i, len(at)):
                for w in (1, -1)[way < 0:]:
                    yield (*at[:k], at[k] + w * sizes[k], *at[k + 1:])
                sizes[k] /= 2.5
                way = 1
            if max(map(abs, sizes)) < stop:
                return
            i = 0

    begun: dict[tuple, Future] = {}
    with ThreadPoolExecutor(ahead) if ahead > 1 else nullcontext() as side:
        for _ in range(rounds):
            for i in range(len(at)):
                for way in (1, -1):
                    tried = [*at]
                    tried[i] += way * size[i]
                    asked += 1
                    if side:
                        for step in islice(coming(i, way), ahead):
                            if step not in begun:
                                begun[step] = side.submit(count, [*step])
                    try:
                        got = begun.pop(tuple(tried)).result() if side else count(tried)
                    except ValueError:  # Numbers that no filter can have.
                        continue
                    if got[0] < best[0] - 1e-9:
                        at, best = tried, got
                        size[i] *= 1.5 * way  # Look the same way first next time.
                        while begun:
                            begun.popitem()[1].cancel()
                        break
                else:
                    size[i] /= 2.5
            if max(map(abs, size)) < stop:
                break
        while begun:
            begun.popitem()[1].cancel()
    return first, best, asked


def fit(games: Iterable[Played], start: Settings | None = None, *, home: bool = True,
        give: float | None = None, warm: float = 0.2, steps: Sequence[float] = (),
        rounds: int = 12, forget: float | None = None, about: str = "") -> Fitted:
    """Settings for these games. With no ``start``, along the ways in which sports differ, and
    where a contest may end level, with the width of a draw learned as results come. How strong
    a side is that turns up after the first season is found from those that did, and how much of
    the level of the first side it meets it shares.

    Where games carry ``measures``, what each is worth is found too, and ``settings.box`` holds it. They
    are left alone, and it is None, unless past games would have been told clearly better.

    How often each side was seen before is counted, and how often its people were where games name them in
    ``Contest.people``. What that is worth is learned with each result and not looked for here. So is
    what those who start did in earlier games, where ``Played.did`` tells of it.

    Where half of the games or more carry a closing ``line``, settings are judged by the chances these gave
    and not by who won, and how far to trust a line is found too.

    Where games say what they were played ``on``, how much better or worse sides are under one condition than
    under another is found last of all, and ``settings.kinds["on"]`` holds it.

    Any number known before a game may be given in ``Contest.factors``, home less away, such as the log of the
    ratio of two rankings. Those that would have told past games clearly better are used, and
    ``settings.factors`` names them. What each is worth is learned with every result.

    Where some contests are ``long``, such as those of best of five among best of three, how much more they favour
    the better side is found.

    Where every side that was seen again had the same people, as pairs do, a side is its people: each has a strength
    of their own, and ``settings.each`` says so. A new pair of two who are known is then known as well. Name the
    people of every game, and of those to come.

    With a ``start``, each of its numbers is looked for by itself, and ``give`` is how far one may
    stray before it needs good reason, as the usual size of its change in logs. Left out, it goes
    by the number of games. ``warm`` is the share of the first games that only teach. ``steps``
    are margins to judge by beside who won, which did not help.

    ``about`` names the competition asked about, as in ``Contest.where``, where ``games`` holds
    others of the same sides too. They are learned from if on past games that would have been
    clearly better, and otherwise left out, and ``settings.apart`` is 0. Where sides come from
    several leagues, give each a part such as ``league:Serie A``, known before the season. Then
    how far leagues are apart is learned as well. People are counted wherever they were seen, also
    where no side plays in both. How often a side was seen is not counted where some do, and what
    people did is read of this competition alone.
    """
    if about:
        if start is not None or steps or forget is not None:
            raise ValueError("about goes with no start, steps or forget")
        return _among(games, about, home, warm, rounds)
    games = tuple(games)
    if start is None and EACH and _fixed(games):
        found = _alone([g._replace(contest=apiece(g.contest)) for g in games], None, home, give, warm, steps, rounds, forget)
        # How often each was seen is counted as that of the parts of a side already.
        return replace(found, settings=replace(found.settings, each=True, people=()), _played=games)
    return _alone(games, start, home, give, warm, steps, rounds, forget)


def _fixed(games: Sequence[Played]) -> bool:
    """Whether sides are nothing but their people: every one seen again had the same, and some have two or more."""
    who: dict[tuple, frozenset] = {}
    for g in games:
        for side, people in zip((g.contest.home, g.contest.away), g.contest.people, strict=True):
            if not people or who.setdefault(tuple(sorted(side)), frozenset(people)) != frozenset(people):
                return False
    return 2 * len(games) - len(who) >= SEEN and max(map(len, who.values())) > 1


class Live:
    """A forecaster that goes on learning a sport, not only its sides.

    ``fit`` finds the settings once, from what is known then. This finds them again each time a
    quarter more results are out, so that the work done stays in step with the games there are.

        live = Live(past)
        live.forecast(contest)
        live.learn(Played(contest, margin, ready))   # results in the order they came out

    The first released draw in the competition triggers an extra fit before the next
    forecast. ``home`` and ``about`` are as in ``fit``.
    """

    def __init__(self, games: Iterable[Played], *, home: bool = True, about: str = ""):
        self.games, self.home, self.about = list(games), home, about
        self._refits = Refits()
        self._look()

    def _draw(self, game: Played) -> bool:
        return game.margin == 0 and (not self.about or game.contest.where == self.about)

    def _look(self) -> None:
        # A failed fit must not consume the first draw or the next growth milestone.
        schedule = replace(self._refits)
        if schedule.due(self.games, len(self.games), self._draw):
            found = fit(self.games, home=self.home, about=self.about)
            self.settings, self.model, self.looked = found.settings, found.model(), len(self.games)
        self._refits = schedule

    def learn(self, game: Played) -> None:
        """A result that is out. The settings are looked for when the next forecast is asked."""
        if not game.ready > game.contest.at:
            raise ValueError("a result is out after its contest was asked of")
        self.model.learn(game.contest, game.margin, game.line, game.measures or {}, game.did)
        self.games.append(game)

    def snapshot(self) -> Skill:
        """Refit if due and copy the filter for questions that may arrive out of order."""
        self._look()
        return deepcopy(self.model)

    def forecast(self, contest: Contest) -> Forecast:
        self._look()
        return self.model.forecast(contest)


def _among(games: Iterable[Played], about: str, home: bool, warm: float, rounds: int) -> Fitted:
    """Settings for one competition, from all its sides' games where these help."""
    games = tuple(sorted(games, key=lambda g: (g.contest.at, g.contest.event)))
    own = [g for g in games if g.contest.where == about]
    if not own:
        raise ValueError(f"no game is of {about!r}")
    alone = _alone(_team(own), None, home, None, warm, (), rounds, None)
    team = alone.settings.kinds["team"]
    # Where no side plays elsewhere too, only its people may, and there is nothing to learn of sides.
    here = {p for g in own for p in (*g.contest.home, *g.contest.away) if p.startswith("team:")}
    met = any(p in here for g in games if g.contest.where != about for p in (*g.contest.home, *g.contest.away))
    # Where one does, how often it was seen hangs on which it plays in, and is not counted.
    named = alone.settings.people and any(all(g.contest.people) for g in games if g.contest.where != about)
    beside = tuple(team.sd * x for x in ELSEWHERE if named)
    only = replace(alone, _played=games, settings=replace(
        alone.settings, about=about, apart=0.0, elsewhere=beside, sides=() if met else alone.settings.sides,
        kinds={**alone.settings.kinds, "league": Kind(0.0)}))
    if len(own) < SCANT or not met or not rounds:
        return only
    found = _alone(_team(games), None, home, None, warm, (), rounds, None, about)
    skip, side = int(warm * len(games)), found.settings.kinds["team"]
    leagues = any(p.startswith("league:") for g in games for p in (*g.contest.home, *g.contest.away))

    quick = Parts(games, about)
    can = quick.can(only.settings)

    def losses(s, late):
        if can:  # The same numbers, sooner.
            return float(quick.told(s) @ np.array([late(g.contest) for g in quick.asked], float))
        return sum(surprise(g, f) for g, f in replay(games, s)[0] if late(g.contest))

    first = (games[skip].contest.at, games[skip].contest.event)

    def count(at):
        far, (wide, new, meet, noisy) = at[0] if leagues else 0.0, at[-4:]
        sd = side.sd * exp(0.35 * wide)
        s = replace(found.settings, about=about, apart=exp(noisy), elsewhere=beside, sides=(), factors={EDGE + "*": EDGES}, kinds={
            "team": replace(side, sd=sd, new=sd * NEWCOMER * new, meet=MEET * meet),
            "league": Kind(side.sd * LEAGUES * exp(0.7 * far) if leagues else 0.0)})
        return losses(s, lambda c: (c.at, c.event) >= first) + sum(x * x for x in at) / 2, s

    ahead = min(AHEAD, cpu_count() or 1) if can and _fast.parts and len(games) >= WORTH[0] and not parent_process() else 1
    _, (_, both), tries = _search(count, [0.7] * leagues + [0.7, 0.7, 0.5, 1.0], 0.15, 8, ahead)
    # Both are judged by the same past games, after each has had some to learn from.
    since = max(own[int(warm * len(own))].contest.at, games[skip].contest.at)
    if more := _last(both, games, lambda g: g.contest.at <= since):
        both, tries = more[0], tries + more[2]
    was, now = (losses(s, lambda c: c.at > since) for s in (only.settings, both))
    judged = sum(g.contest.at > since for g in own)
    tries += alone.tries + found.tries
    if not was - now > NEED:
        return replace(only, tries=tries)
    return Fitted(both, only.settings, was / judged, now / judged, judged, tries, games)


def _did(games: Sequence[Played], sd: float) -> dict[str, tuple[float, float, float, float]]:
    """What is usual of each number that people were counted by, and how steady people are in it.

    Where games of one person differ much and people little, as in goals, it takes many games to tell who is
    good. The share of the spread that lies between people says how many (one-way analysis of variance).
    """
    if sum(bool(g.did) for g in games) < SEEN:
        return {}
    did = [(person, numbers) for g in games for person, numbers in (g.did or {}).items()]
    names = sorted({name for _, numbers in did for name in numbers})
    rows: dict[str, int] = {}
    who = np.array([rows.setdefault(person, len(rows)) for person, _ in did])
    found = {}
    for name, x in zip(names, np.array([[numbers.get(n, np.nan) for n in names] for _, numbers in did], float).T, strict=True):
        has = np.isfinite(x)
        x, one = x[has], who[has]
        if len(x) < SEEN or not x.std():
            continue
        usual, spread = float(x.mean()), float(x.std())
        n = np.bincount(one, minlength=len(rows))
        mean = np.bincount(one, x, len(rows)) / np.maximum(n, 1)
        many, again = int((n > 0).sum()) - 1, len(x) - int((n > 0).sum())
        steady = 10.0
        if again > 4 and many > 3:
            within = float(((x - mean[one]) ** 2).sum()) / again
            between = float(n @ (mean - usual) ** 2) / many
            true = (between - within) * many / (len(x) - float(n @ n) / len(x))
            steady = max(0.5, within / max(true, 1e-3 * spread**2))
        found[name] = usual, spread, steady
    return {name: (*x, DID * sd / sqrt(len(found))) for name, x in found.items()}


def _judge(s: Settings, games: Sequence[Played], skip: Callable[[Played], bool]) -> tuple[Callable[..., float], int]:
    """What counts the loss with other settings like these, over games not skipped, and the number of those.
    By the closing lines where there are enough, unless ``won`` asks for that of who won."""
    quick = Parts(games, s.about)
    price = _prices(games, quick.asked)
    if price is not None:
        place = {id(g): i for i, g in enumerate(games)}
        price = np.ascontiguousarray(price[[place[id(g)] for g in quick.asked]])
    counts = np.array([not skip(g) for g in quick.asked])

    def lost(s, won=False):
        bare, by = replace(s, people=(), sides=(), did={}, elsewhere=()), None if won else price
        if quick.can(bare):
            return float(quick.told(bare, by) @ counts)
        told = [(g, f) for g, f in replay(games, bare)[0] if not s.about or g.contest.where == s.about]
        return sum(surprise(g, f) if by is None or by[i][0] < 0 else _near(by[i], f)
                   for i, (g, f) in enumerate(told) if counts[i])

    return lost, int(counts.sum())


def _least(tries: Sequence[Settings], lost: Callable, games: Sequence[Played], extra: Sequence[float] = ()) -> tuple[Settings, float]:
    """The one of these with the least loss, and that. Counted side by side where that is worth it."""
    most = 1 if parent_process() or not _fast.parts or len(games) < WORTH[0] else min(len(tries), 2 * AHEAD, cpu_count() or 1)
    with ThreadPoolExecutor(most) if most > 1 else nullcontext() as pool:
        told = [a + b for a, b in zip((pool.map if pool else map)(lost, tries), extra or [0.0] * len(tries), strict=True)]
    best = min(range(len(tries)), key=told.__getitem__)
    return tries[best], told[best]


def _under(s: Settings, games: Sequence[Played], lost: Callable) -> tuple[Settings, int]:
    """The settings with a kind for what is played on, and how many were tried. How far apart sides are
    stays as it is."""
    team = s.kinds["team"]

    def put(share):
        kinds = {**s.kinds, "team": replace(team, sd=team.sd * sqrt(1 - share**2)), ON: Kind(team.sd * share, team.drift * share, team.carry)}
        return replace(s, kinds=kinds) if share else s

    return _least([put(x) for x in SHARES], lost, games, [((x - UNDER) / UNDER) ** 2 / 2 for x in SHARES])[0], len(SHARES)


def _known(s: Settings, games: Sequence[Played], lost: Callable) -> tuple[Settings, int]:
    """The settings with those facts of a contest that would have told past games better, and how many were
    tried. The best is taken first, and each further one has to help beside those already there."""
    size = {}
    for name in {n for g in games for n in g.contest.factors}:
        x = [v for g in games if (v := g.contest.factors.get(name, 0.0)) and (not s.about or g.contest.where == s.about)]
        if len(x) >= LEAST:
            size[name] = sqrt(sum(v * v for v in x) / len(x))
    now, tries = lost(s) if size else 0.0, 0
    need = TELLS + log(max(1, len(size)))  # One of many helps by chance more easily than one alone.
    while size:
        some = [replace(s, factors={**s.factors, n: x * s.kinds["team"].sd / u}) for n, u in sorted(size.items()) for x in WORTHS]
        best, told = _least(some, lost, games)
        tries += len(some)
        if not now - told > need:
            break
        for name in best.factors.keys() - s.factors.keys():
            del size[name]
        s, now = best, told
    return s, tries


def _last(s: Settings, games: Sequence[Played], skip: Callable[[Played], bool]) -> tuple[Settings, float, int] | None:
    """What is looked for once all else is found: the worth of facts known beforehand, of what is played on and
    of a longer contest. With it the loss of who won in each game not skipped, and how
    many settings were tried. None where no game tells of any."""
    facts, on, long = (any(getattr(g.contest, what) for g in games) for what in ("factors", "on", "long"))
    if not (facts or on or long):
        return None
    (lost, many), tries = _judge(s, games, skip), 0
    if facts:
        s, more = _known(s, games, lost)
        tries += more
    if on:
        s, more = _under(s, games, lost)
        tries += more
    if long:
        s = _least([replace(s, long=x) for x in LENGTHS], lost, games, [(log(x / LONGER) / SPREAD) ** 2 / 2 for x in LENGTHS])[0]
        tries += len(LENGTHS)
    return s, lost(s, won=True) / max(1, many), tries


def _counted(games: Sequence[Played]) -> tuple[list[str], np.ndarray, np.ndarray]:
    """The other numbers that most games have: their names, those of every game, and their usual sizes."""
    names = sorted({n for g in games for n in g.measures or ()})
    table = np.array([[(g.measures or {}).get(n, np.nan) for n in names] for g in games], float).reshape(len(games), -1)
    table[~np.isfinite(table)] = np.nan
    usual = []
    for x in table.T:
        size = np.abs(x[np.isfinite(x) & (x != 0)])
        often = np.isfinite(x).mean() >= 0.5 and len(size) > 0
        size = size[size <= FREAK * np.median(size)] if often else size
        usual.append(sqrt(float(size @ size) / np.isfinite(x).sum()) if often else 0.0)
    return [n for n, u in zip(names, usual, strict=True) if u], table[:, [u > 0 for u in usual]], np.array([u for u in usual if u])


def _weighed(seen: np.ndarray, known: np.ndarray, hold: float, names: Sequence[str] = ()) -> np.ndarray:
    """The weights by which what a game showed, its margin first, best tells what was known before it.

    The margin's own worth is free. That of the others is held back, less with more games."""
    others = seen.shape[1] - 1
    held = [HOLD * others * hold] * others
    if SHARE in names:
        held[names.index(SHARE)] = EASY[0] * hold
    w = np.linalg.solve(seen.T @ seen + np.diag([1e-6 * len(known), *held]), seen.T @ known)
    along = float(known @ seen @ w)
    if along <= 0:
        raise ValueError("these numbers say nothing of strength")
    return w * (float(known @ seen[:, 0]) / along)  # On the same footing as the margin.


def _boxed(s: Settings, games: Sequence[Played], skip: int, lost: Callable, rounds: int, ahead: int = 1) -> tuple[Settings, float, int] | None:
    """The settings with what the other numbers of a game are worth, if there are any that help.

    How strong each side was is known before a game, as far as it is, from the games before. The
    weights are those by which a game's numbers tell that best: a side's strength is in them all,
    and the luck of the day is not in what was known before. One regression finds them.
    """
    names, table, usual = _counted(games)
    if not names:
        return None
    gaps: list[float] = []
    before = lost(s, 0, gaps)
    before = lost(s, skip)
    full = np.isfinite(table).all(1)
    full[:skip] = False
    known, margin = np.array(gaps)[full], np.array([g.margin for g in games], float)[full]
    also = BEND * np.tanh(table[full] / usual / BEND)
    if len(known) < SEEN:
        return None
    free = _free(s)
    ways = [{n: x for n, x in zip(NAMES, way, strict=True) if n in free} for way in WAYS]

    def count(at):
        x = s
        for name, (read, put) in free.items():
            if by := sum(v * way[name] for v, way in zip(at, ways, strict=False) if name in way):
                x = put(x, read(s) * exp(by))
        seen = np.column_stack([x.cap * np.tanh(margin / x.scale / x.cap), also])
        w = _weighed(seen, known, exp(1.5 * at[-1]), names)
        x = replace(x, box=Box(float(w[0]), {n: (float(v), float(u)) for n, v, u in zip(names, w[1:], usual, strict=True)}, s.noise))
        loss = lost(x, skip)
        return loss + CARE * sum(v * v for v in at[:-1]) / 2 + at[-1] ** 2 / 2, loss, x

    try:
        _, (_, after, found), tries = _search(count, [0.7] * len(ways) + [1.0], 0.1, rounds, ahead)
    except ValueError:
        return None
    return (found, after, tries + 2) if before - after > (EASY[1] if names == [SHARE] else CLEAR) else (s, before, tries + 2)


def _alone(games, start, home, give, warm, steps, rounds, forget, about: str = "") -> Fitted:
    """What :func:`fit` does for contests that are all alike. With ``about`` only that
    competition's games choose the settings, though all are learned from."""
    games = tuple(sorted(games, key=lambda g: (g.contest.at, g.contest.event)))
    if len(games) < 2 or not all(isfinite(g.margin) for g in games):
        raise ValueError("give two finished games at least")
    if start is None and give is not None:
        raise ValueError("give is for a start of your own")
    if not (give is None or give > 0) or not 0 <= warm < 1 or rounds < 0:
        raise ValueError("give is above zero, warm a share below one, and rounds not below zero")
    price, own = None, start is None
    if own:
        asked = [g for g in games if not about or g.contest.where == about]
        price = _prices(games, asked)
        start = begin(asked, home=home, odds=price is not None)
        free = _free(start)
        ways = [{n: x for n, x in zip(NAMES, way, strict=True) if n in free} for way in WAYS]
        care, size, stop = [CARE] * len(ways), 0.7, 0.1
        if price is not None:  # How far to trust a line, and with it how closely sides are followed.
            ways, care = [*ways, {"line": size}, {"team drift": size}], [*care, 1.0, 1.0]
        rounds = rounds if len(games) >= LEAST else 0
    else:
        free = _free(start)
        if all(g.line is None for g in games):
            free.pop("line", None)
        if give is None:
            give = NEAR if len(games) < MANY else FAR
            rounds = rounds if len(games) >= FEWEST else 0
        ways = [{n: give} for n in free]
        care, size, stop = [1.0] * len(ways), 1.0, 0.05
    skip = int(warm * len(games))
    # Names and scores alone are replayed the quick way. The numbers are the same.
    quick = None
    if forget is None and not steps and not start.measures and [*start.kinds] == ["team"]:
        bare = [g._replace(contest=replace(g.contest, factors={}, long=False)) if g.contest.factors or g.contest.long else g for g in games] if own else games
        quick = plan(bare, about)
        if not quick and own and not about and (parts := Parts(bare, "")).can(start):
            quick = parts
    if about and not quick:
        raise ValueError("about is for sides of one team each, with a league or without")

    def lost(s, skip=skip, gaps=None, price=price):
        if quick and s.kinds["team"].sd:  # Nobody is counted while settings are looked for.
            return quick.loss(replace(s, people=(), sides=()), skip, gaps, price)
        told = replay(games, s, forget=forget)[0]
        if gaps is not None:
            gaps += [f.mean / s.scale for _, f in told]
        return sum(surprise(g, f, steps) if price is None or price[i][0] < 0 else _near(price[i], f)
                   for i, (g, f) in enumerate(told) if i >= skip)

    def count(at):
        s = start
        for name, (read, put) in free.items():
            by = sum(x * way[name] for x, way in zip(at, ways, strict=True) if name in way)
            if by:
                s = put(s, read(start) * exp(by))
        loss = lost(s)
        return loss + sum(c * x * x for c, x in zip(care, at, strict=True)) / 2, loss / (len(games) - skip), s

    # As many side by side as there is a core for, where each takes long enough to be worth it. A
    # process that was itself started to share work leaves the cores to the others.
    many = quick and _fast.kernel and len(games) >= WORTH[0] and quick.size >= WORTH[1]
    ahead = min(AHEAD, cpu_count() or 1) if many and not parent_process() else 1
    first, best, tries = _search(count, [size] * len(ways), stop, rounds, ahead)
    if own and rounds:
        found = replace(best[2], ends=ENDS if best[2].band else BOLD)
        side = found.kinds["team"]

        def met(at):
            s = replace(found, kinds={"team": replace(side, new=side.sd * NEWCOMER * at[0],
                                                         meet=MEET * at[1])})
            loss = lost(s)
            return loss + sum(x * x for x in at) / 2, loss / (len(games) - skip), s

        _, best, asked = _search(met, [1.0, 0.5], stop, rounds, ahead)
        tries += asked
        if not about and any(g.measures for g in games) and (more := _boxed(best[2], games, skip, lost, rounds, ahead)):
            tries += more[2]
            best = best[0], more[1] / (len(games) - skip), more[0]
        named = any(all(g.contest.people) for g in games)
        best = best[0], best[1], replace(best[2], people=tuple(side.sd * x for x in PEOPLE if named),
                                         sides=tuple(side.sd * x for x in SIDES),
                                         did=_did([g for g in games if not about or g.contest.where == about], side.sd) if named else {})
    before, after = first[1], best[1]
    if price is not None:
        before, after = (lost(replace(s, people=(), sides=(), did={}), price=None) / (len(games) - skip) for s in (start, best[2]))
    found = best[2]
    if own and rounds and not about and (more := _last(found, games, lambda g, first=games[skip].contest: (g.contest.at, g.contest.event) < (first.at, first.event))):
        found, after, tries = more[0], more[1], tries + more[2]
    return Fitted(found, start, before, after, len(games) - skip, tries, games)


__all__ = ["Fitted", "Live", "Played", "begin", "fit", "replay", "surprise"]
