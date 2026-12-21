"""What has to be true for somebody's chance to be right, where it is not the engine's.

    from statseye.engine.season.beliefs import believe

    believe(app, app.select(), "Corran wins the title", "50%")
    believe(app, app.select(), "Corran wins the title", "50%", because="Corran wins its next game")
    believe(app, app.select(), "Corran wins the title", "50%", because="Corran wins its next game",
            sure="80%", at="now")

A chance is given, and worked back from. Could one result account for the
difference, or a run of them, and how sure of it would one have to be? Which
explanations are there, what else does each of them say, and which game to come
would tell them apart?

With q the chance of a reason, a the chance of the thing with it and b without
it, the chance of the thing is q·a + (1 − q)·b. Where a and b are left as the
seasons have them, no q takes it past the larger of the two, however sure one
is. Past that, something else has to differ, and that is said.

A view is the same seasons, weighed otherwise. Those that agree on the reason
and on the thing keep their weights among themselves, so a view says no more
than it was made of. Nobody holds it until they say so: it is worked out here
from one number, and many others would fit that number too.

No view is told unless its seasons, added up by their weights, come to the very
chance that was said. One that would need seasons of a kind there are none of does
not, and is refused, with whether the rules leave no such season or only these lack it.

Each figure of the engine's is asked of ``ask``. One set beside what a view says is of
the very seasons that view is of, so that any two can be taken from each other, with
the one ``ask`` gives kept beside it. Each that rests on what is believed has the
sampling error of all that went into it. Working back divides by what a reason does,
and where that is small the error is large.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable
from math import inf, log, sqrt

import numpy as np

from ...core import stamp
from ..future import Unsupported
from .ask import _shown, read
from .ask import event as settled
from .dashboard import SEEN
from .fates import never
from .insight import _asks, _side
from .phrases import event as said
from .predictions import BARE, _all_of, _Asker, _part, _picked
from .workspace import CLEAR, _clear

RUNS = (1, 3, 5, 10, 20)
"""How many of a team's next games are looked at together, and then all that it has left. A run of
another length may do where none of these does, or sooner: no more than these is claimed."""
NEAR = 10
"""Games ahead within which two explanations are told apart."""
SURE = 0.9
"""A run that one would have to be surer of than this is not built on. Nobody is."""
FAR = 0.2
"""How far apart two views are where a result is called a good test of them."""
OTHERS = 4
"""Other teams told of, those whose chances a view moves most."""
WITHIN = 1.96

CAN, CANNOT, CLOSE, NOTHING = "can", "cannot", "close", "nothing"
"""Whether a reason alone could account for a chance: clearly, clearly not, too close to its limit
to say with these seasons, or it has no clear bearing on the thing at all."""
LEAST, SOON, DESPITE, ONCE, YOURS = "least", "soon", "despite", "once", "yours"
RULES, SEASONS, FEW, ROOM = "rules", "seasons", "few", "room"
"""Why a view is refused: the rules leave no season of a kind it needs, or only these seasons have
none, or too few would carry it, or no chance from 0 to 100% would do."""


def _reaches(x: float, least: float) -> bool:
    """Whether a figure comes to a limit, the limit itself included. One chance taken from another is
    off by rounding error, so that 70% less 65% is a hair under five points: that much is allowed,
    and no more. Nothing is rounded to what is shown."""
    return bool(x >= least - 1e-9)


_NUMBER = r"(\d+(?:\.\d+)?|\.\d+)\s*(%|percent|per cent)?"
_OVER = r"at least|no less than|more than|over|above|>=|>|≥"
_UNDER = r"at most|no more than|less than|under|below|<=|<|≤"
_WORDS = {"more likely than not": (0.5, 1.0), "less likely than not": (0.0, 0.5),
          "a coin flip": (0.5, 0.5), "coin flip": (0.5, 0.5), "a toss-up": (0.5, 0.5),
          "a toss up": (0.5, 0.5), "50/50": (0.5, 0.5), "fifty-fifty": (0.5, 0.5)}  # fmt: skip


def chance(text: str | float) -> tuple[float, float]:
    """A chance as people say one, from its least to its most: ``50%``, ``0.5``, ``40-60%``,
    ``at least 50%``, ``more likely than not``. One that could be read two ways is refused."""
    said_ = " ".join(str(text).lower().split())
    if said_ in _WORDS:
        return _WORDS[said_]
    how = "say a chance as 50%, 0.5, 40% to 60%, at least 50%, or more likely than not"

    def number(value: str, percent: str | None) -> float:
        x = float(value) / (100 if percent else 1)
        if not percent and x > 1:
            raise ValueError(f"{value} could be {value}% or something else. Say {value}%")
        if not 0 <= x <= 1:
            raise ValueError(f"{text!r} is no chance: {how}")
        return x

    if m := re.fullmatch(rf"(?:about |around |roughly |~ ?)?{_NUMBER}", said_):
        x = number(*m.groups())
        return x, x
    if m := re.fullmatch(rf"(?:between )?{_NUMBER} ?(?:-|–|to|and) ?{_NUMBER}", said_):
        a, per_a, b, per_b = m.groups()
        low, high = number(a, per_a or per_b), number(b, per_b)
        if low > high:
            raise ValueError(f"{text!r} ends below where it begins")
        return low, high
    if m := re.fullmatch(rf"({_OVER}|{_UNDER}) ?{_NUMBER}", said_):
        x = number(*m.groups()[1:])
        return (x, 1.0) if re.fullmatch(_OVER, m[1]) else (0.0, x)
    raise ValueError(f"{text!r} is not read as a chance: {how}")


def _not(event: str) -> str:
    """The opposite of something that happens, in the language."""
    if event.startswith("not ") and BARE.fullmatch(event[4:]):
        return event[4:]
    return f"not {event}" if BARE.fullmatch(event) else f"not ({event})"


def _named(asker: _Asker, event: str) -> str:
    """The same in the language, with each team by its name, for a person to read."""
    return str(_shown(read(f"chance of {event}").of, asker.rules))


# The seasons, weighed otherwise.


class _Cells:
    """The seasons in four kinds: the reason comes about or not, and the thing does or not. In
    order: both, the reason alone, the thing alone, neither. Those that leave one of the two open
    are out, and those that leave open what ``also`` needs."""

    def __init__(self, future, thing, reason, also=()):
        open_ = future._unknown(thing.needs) | future._unknown(reason.needs)
        open_ = open_ | future._unknown(also)
        share = np.where(open_, 0.0, future._share)
        if share.sum() <= 0:
            raise Unsupported("a tie leaves one of the two open in every season")
        self.future, self.share, self.made = future, share / share.sum(), (reason, thing)
        self.reason = reason.holds(future.columns).astype(bool)
        self.thing = thing.holds(future.columns).astype(bool)
        self.at = np.where(self.reason, 0, 2) + np.where(self.thing, 0, 1)
        self.p = np.bincount(self.at, self.share, 4)

    def count(self, inside: np.ndarray) -> int:
        return int((inside & (self.share > 0)).sum())


class _Unfit(Unsupported):
    """A view these seasons cannot be weighed to. ``empty`` is the kinds of season it would need
    and there are none of."""

    def __init__(self, why: str = "no chance from 0 to 100% would do", empty: tuple = ()):
        super().__init__(why)
        self.empty = empty


class _View:
    """The seasons weighed by what somebody believes. ``to`` gives how likely each of the four
    kinds then is, from how likely the seasons have them. It is a smooth function, so how much
    it makes of their sampling error can be followed through it.

    A kind there is no season of can be given no weight. A view that needs some of it is refused
    here, since what it gave it would be missing from everything it said."""

    def __init__(self, cells: _Cells, to: Callable[[np.ndarray], list]):
        self.cells, p, step = cells, cells.p, 1e-30
        with np.errstate(all="ignore"):
            q = np.array(to(p.astype(complex))).real
        if not np.isfinite(q).all() or q.min() < -1e-12 or abs(q.sum() - 1) > 1e-9:
            raise _Unfit
        self.q = np.where(np.abs(q) < 1e-12, 0.0, q)
        if empty := tuple(k for k in range(4) if self.q[k] > 0 and not p[k]):
            raise _Unfit(empty=empty)
        # How each moves with each of the four, exactly: a step along the imaginary axis has no
        # rounding error.
        self.turn = np.stack(
            [np.array(to(p + 1j * step * one)).imag / step for one in np.eye(4)], 1
        )
        self.by = np.divide(self.q, p, out=np.zeros(4), where=p > 0)
        self.weight = cells.share * self.by[cells.at]

    @property
    def effective(self) -> float:
        """How many seasons of equal weight would be worth as much."""
        return float(self.weight.sum() ** 2 / (self.weight**2).sum())

    def comes_to(self, thing: float, reason: float | None = None) -> bool:
        """Whether the seasons, added up by the weights they were given, have the thing as often as
        was said, and the reason where that was said too. No view is told that does not."""
        w, c = self.weight, self.cells
        sums = [(w.sum(), 1.0), (w[c.thing].sum(), thing)]
        sums += [] if reason is None else [(w[c.reason].sum(), reason)]
        return bool(np.isfinite(w).all() and w.min() >= 0
                    and all(abs(x - y) < 1e-9 for x, y in sums))  # fmt: skip

    def _sum(self, x: np.ndarray) -> tuple[float, np.ndarray]:
        c = self.cells
        mean = np.divide(np.bincount(c.at, c.share * x, 4), c.p, out=np.zeros(4), where=c.p > 0)
        turned = mean @ self.turn
        pull = turned[c.at] - turned @ c.p + self.by[c.at] * (x - mean[c.at])
        return float(self.q @ mean), pull * c.share

    def mean(self, x: np.ndarray, where: np.ndarray | None = None) -> tuple[float, np.ndarray]:
        """The mean of something over the seasons, or over some of them, and how far each season
        pulls it. The pulls squared and added are its variance. It is rounded where rounding error
        begins, so that one figure added up in two ways is not shown as two."""
        x = np.asarray(x, float)
        if where is None:
            value, pull = self._sum(x)
            return round(value, 13), pull
        over, pulls = self._sum(where.astype(float))
        if over < 1e-12:
            raise Unsupported("no season that this view gives any weight to has it")
        total, pull = self._sum(x * where)
        return round(total / over, 13), (pull - total / over * pulls) / over

    def error(self, pull: np.ndarray) -> float:
        return 0.0 if self.cells.future.exact else sqrt(float((pull**2).sum()))

    def figure(self, x: np.ndarray, where: np.ndarray | None = None) -> dict:
        value, pull = self.mean(x, where)
        return {"value": value, "error": self.error(pull)}


def _as_is(p):
    return [*p]


def _least(t: float):
    """Nothing is said of why. Every season with the thing gains alike, and no view with that
    chance of it is closer to what the seasons have."""
    return lambda p: [t * p[0] / (p[0] + p[2]), (1 - t) * p[1] / (p[1] + p[3]),
                      t * p[2] / (p[0] + p[2]), (1 - t) * p[3] / (p[1] + p[3])]  # fmt: skip


def _soon(t: float):
    """The whole difference is how likely the reason is."""

    def to(p):
        a, b = p[0] / (p[0] + p[1]), p[2] / (p[2] + p[3])
        q = (t - b) / (a - b)
        return [q * a, q * (1 - a), (1 - q) * b, (1 - q) * (1 - b)]

    return to


def _despite(t: float, towards: bool):
    """The reason is as likely as before and does what it did. The whole difference is in the
    seasons without it, or with it where it is the reason that takes the chance the other way.

    Turned about, it is the other explanation of that kind: the reason is as likely as before, and
    the whole difference is in what follows once it is there."""
    if towards:
        return lambda p: [p[0], p[1], t - p[0], 1 - t - p[1]]
    return lambda p: [t - p[2], 1 - t - p[3], p[2], p[3]]


def _both(s: float, t: float):
    """The reason and the thing as likely as said, and as strongly tied to each other as before:
    their odds ratio is kept. Of all views with those two chances it is the closest to what the
    seasons have.

    How likely both are together settles the rest. It has to leave no kind of season below
    nothing, and nothing in a kind there is none of, which alone settles it where there is one."""
    low, high = max(0.0, s + t - 1), min(s, t)
    only = (0.0, s, t, s + t - 1)  # What both must be for each kind in turn to have nothing.

    def to(p):
        empty = [k for k in range(4) if np.real(p[k]) <= 0]
        if empty:
            off = [k for k in empty if not low - 1e-12 <= only[k] <= high + 1e-12]
            both = only[empty[0]]
            if off or any(abs(only[k] - both) > 1e-12 for k in empty):
                raise _Unfit(empty=tuple(off or empty))
        elif high - low < 1e-12:
            both = low
        else:
            tied = p[0] * p[3] / (p[1] * p[2])
            b = 1 - s - t + tied * (s + t)
            root = np.sqrt(b * b + 4 * (1 - tied) * tied * s * t)
            # Two ways to write one number, each where nothing large is taken from its like.
            both = ((root - b) / (2 * (1 - tied)) if np.real(b) < 0 else
                    2 * tied * s * t / (b + root))  # fmt: skip
        return [both, s - both, t - both, 1 - s - t + both]

    return to


# Why there is none.


_NONE = (
    ("the two cannot both happen", "do both happen"),
    ("it cannot happen without the thing", "does it happen without the thing"),
    ("the thing cannot happen without it", "does the thing happen without it"),
    ("one of the two has to happen", "does neither happen"),
)


def _lacking(future, cells: _Cells, kinds: tuple) -> tuple[str, str]:
    """That there is no season of some kinds, in words, and whether the rules leave none or only
    these seasons have none. The first is proof that it cannot be, and the second is not."""
    r, x = cells.made
    each = (r & x, r & ~x, ~r & x, ~r & ~x)
    ruled = [never(future, each[k]) for k in kinds]
    where = "in no way the season can go" if future.exact else "in none of these seasons"
    said_ = [f"by the rules {_NONE[k][0]}" if by else f"{where} {_NONE[k][1]}"
             for k, by in zip(kinds, ruled, strict=True)]  # fmt: skip
    return RULES if all(ruled) else SEASONS, " and ".join(said_)


def _apart(future, cells: _Cells, kinds: tuple, s: float, t: float) -> tuple[str, str]:
    """Why two chances do not go together."""
    kind, why = _lacking(future, cells, kinds)
    come = f"{100 * (s + t):.4g}%"
    then = {
        (0,): f"the two chances cannot come to more than 100% together, and these come to {come}",
        (1,): "it cannot be the likelier of the two",
        (2,): "the thing cannot be the likelier of the two",
        (3,): f"the two chances cannot come to less than 100% together, and these come to {come}",
    }.get(tuple(kinds), "the two chances do not go together")
    return kind, f"{why}, so {then}" + _only(future, kind)


def _only(future, kind: str) -> str:
    """What a lack of seasons does not show."""
    return ". That no season here has it does not show that it cannot be" if (
        kind == SEASONS and not future.exact) else ""  # fmt: skip


def _proven(asker: _Asker, event: str) -> str | None:
    """Whether the standings settle something of a team however the games left go, as ``final``
    proves it: that is more than that no season has it."""
    from .final import CERTAIN, IMPOSSIBLE, _outcomes, _proofs

    future, rules = asker.future, asker.future.competition
    team = _team_of(settled(asker.world, event)[1])
    if team is None or rules.ranking is None:
        return None
    name, turn = asker.called(team), {CERTAIN: IMPOSSIBLE, IMPOSSIBLE: CERTAIN}
    group = next(g for g, ts in rules.groups(rules.ranking.level).items() if team in ts)
    outcomes, used = _outcomes(future), future.plan.used.get(group, ())
    proofs, found = _proofs(future.season, outcomes)[team], {}
    for what, _, lo, hi in outcomes[group]:
        proof = proofs[what]["proof"]
        if proof not in turn:
            continue
        same = [asker.outcome(team, what)] if what in rules.places else []
        same += [f"seed({name}) <= {hi}" if hi > 1 else f"first({name})"] if lo == 1 else []
        # Whoever has no place in the bracket is in none of its rounds.
        if (lo, hi) == (1, max(used, default=0)) and proof == IMPOSSIBLE:
            same += [f"reaches({name}, {r})" for r in future.bracket.rounds] + [f"champion({name})"]
        for text in same:
            found[settled(asker.world, text)[0]] = proof
            found[settled(asker.world, _not(text))[0]] = turn[proof]
    return found.get(event)


def _beyond(asker: _Asker, event: str) -> str:
    """Whether something that no season has, or every one, is beyond doubt, in words."""
    proof = None if asker.future.exact else _proven(asker, event)
    if proof is None:
        return "" if asker.future.exact else "That does not show that it is certain or impossible"
    return ("It is ruled out: however the games left go, the standings cannot give it"
            if proof == "impossible" else
            "It is settled: however the games left go, the standings give it")  # fmt: skip


# A reason.


def _games(future, event) -> tuple[list, str | None]:
    """The games something is settled by, the first first, and when the last of them starts. None
    where it takes more than games that are known."""
    ids = {key[1] for key in event.needs if key[0] == "fixture"}
    games = [f for f in future.season.fixtures if f.id in ids]
    if len(ids) != len(event.needs) or any(f.starts is None for f in games):
        return [], None
    games.sort(key=lambda f: (f.starts, f.id))
    return [f.id for f in games], stamp(games[-1].starts)


def _needed(t: float, a: dict, b: dict) -> dict | None:
    """How likely a reason would have to be, with every chance of it that these seasons do not
    speak against: a and b are themselves known only to within sampling error."""
    apart, over = a["value"] - b["value"], t - b["value"]
    q = over / apart
    if not 0 <= q <= 1:
        return None
    va, vb, z = a["error"] ** 2, b["error"] ** 2, WITHIN**2
    x, y, c = apart**2 - z * (va + vb), over * apart - z * vb, over**2 - z * vb
    give = sqrt(max(0.0, y * y - x * c))
    return {"value": q, "low": max(0.0, (y - give) / x), "high": min(1.0, (y + give) / x)}


def _reach(asker: _Asker, thing: str, reason: str, t: float, up: bool) -> dict:
    """How far one reason by itself could take the chance of something, what it does with it and
    without it left as the seasons have them; and how likely it would have to be."""
    future = asker.future
    made = settled(asker.world, reason)[1]
    cells = _Cells(future, settled(asker.world, thing)[1], made)
    for inside, words in ((cells.reason, "have"), (~cells.reason, "are without")):
        n = cells.count(inside)
        if not n or (not future.exact and n < SEEN):
            seasons = (
                f"{n or 'none'} of the {future.draws:,} seasons" if future.draws else "no season"
            )
            more = "" if n else _beyond(asker, reason)
            raise Unsupported(f"{'only ' if n else ''}{seasons} {words} it, too few to say what "
                              "follows from it" + (f". {more}" if more else ""))  # fmt: skip
    if not cells.p[1] and not cells.p[2]:
        raise Unsupported("in these seasons it comes about just where the thing itself does, so "
                          "it is no reason for it")  # fmt: skip
    if not cells.p[0] and not cells.p[3]:
        raise Unsupported("in these seasons it comes about just where the thing itself does not, so "
                          "it is the same said the other way round, and the two chances come to "
                          "100% together")  # fmt: skip
    a, b = asker("chance", thing, reason), asker("chance", thing, _not(reason))
    apart, error = a["value"] - b["value"], sqrt(a["error"] ** 2 + b["error"] ** 2)
    far = max(a, b, key=lambda x: x["value"] if up else -x["value"])
    room = far["value"] - t if up else t - far["value"]
    clear = _clear(apart, error)
    reach = (NOTHING if not clear else CLOSE if not _clear(room, far["error"]) else
             CAN if room > 0 else CANNOT)  # fmt: skip
    games, last = _games(future, made)
    return {"event": reason, "shown": _named(asker, reason), "opposite": _not(reason),
            "now": asker("chance", reason), "with_it": a, "without_it": b, "apart": apart,
            "apart_error": error, "reach": reach, "towards": (apart > 0) == up,
            "most": {"value": far["value"], "error": far["error"], "certain": far is a},
            "needs": _needed(t, a, b) if clear else None, "games": games, "last": last}  # fmt: skip


def _supported(future, inside: np.ndarray, known: np.ndarray) -> bool:
    least = 1 if future.exact else SEEN
    return min((inside & known).sum(), (~inside & known).sum()) >= least


def _run(asker: _Asker, team: str, n: int, left: int, thing, t: float, up: bool) -> str | None:
    """The run of a team's next games that would do and asks the least: how likely one would have
    to hold it is as near as can be to how likely it is in the seasons. Where none would do, the
    best run there are seasons enough of, or the worst."""
    future, name = asker.future, asker.called(team)
    held = future.team(team)
    won = (held.wins_left() if n == left else held.wins_next(n)).values(future.columns)
    known = (future._share > 0) & ~future._unknown(thing.needs)
    share, hit = np.where(known, future._share, 0.0), thing.holds(future.columns).astype(bool)
    found, least = None, inf
    for k in range(1, n + 1) if up else range(n - 1, -1, -1):
        inside = won >= k if up else won <= k
        if not _supported(future, inside, known):
            continue
        p = float(share[inside].sum() / share.sum())
        a, b = (float(share[x & hit].sum() / share[x].sum()) for x in (inside, ~inside))
        q = (t - b) / (a - b) if (a > b) == up and a != b else inf
        if q < 1:
            if (asks := q * log(q / p) + (1 - q) * log((1 - q) / (1 - p))) < least:
                found, least = k, asks
        elif least == inf:
            found = k
    if found is None:
        return None
    if n == 1 and n != left:
        return f"beats({name}, next)" if up else f"not beats({name}, next)"
    time = "left" if n == left else f"next({n})"
    return f"wins({name}, {time}) {'>=' if up else '<='} {found}"


def _rungs(asker: _Asker, team: str | None, thing: str, t: float, up: bool) -> list[dict]:
    """Reasons to come, the nearest first: a run of the team's next games of each length, and each
    round it has to be in for the thing to happen."""
    if team is None:
        raise Unsupported("it is not of one team, so no run of games is looked for. Say what it "
                          "would come from")  # fmt: skip
    future, event = asker.future, settled(asker.world, thing)[1]
    left, rows = len(future.team(team).games_left()), []
    tried: list[str] = []
    for n in [*(n for n in RUNS if n < left), *([left] if left else [])]:
        try:
            if run := _run(asker, team, n, left, event, t, up):
                tried.append(run)
        except Unsupported:  # Which games come next is not known.
            continue
    if future.competition.bracket is not None and future.unresolved < 1:
        known = ~future._unknown(event.needs) & (future._share > 0)
        hit = event.holds(future.columns).astype(bool) & known
        for r in future.bracket.rounds:
            step = asker.outcome(team, f"reaches {r}")
            inside = settled(asker.world, step)[1].holds(future.columns).astype(bool)
            if inside[hit].all() and _supported(future, inside, known):
                tried.append(step)
    for reason in tried:
        try:
            rows.append(_reach(asker, thing, settled(asker.world, reason)[0], t, up))
        except Unsupported:  # The thing itself, or settled.
            continue
    if not rows:
        raise Unsupported("no run of its games to come can be told apart from the thing itself, "
                          "or there are too few seasons of any")  # fmt: skip
    return rows


def _built_on(rows: list[dict]) -> dict | None:
    """The nearest reason that could account for it without one having to be all but certain:
    first of those that clearly could, then of those that may."""
    for wanted in (CAN, CLOSE):
        for r in rows:
            if r["reach"] == wanted and r["needs"]:
                q = r["needs"]["value"]
                if _reaches(SURE, q if r["towards"] else 1 - q):
                    return r
    return None


# What each view says.


def _weighed(asker: _Asker, cells: _Cells, key: str, t: float, on: dict | None,
             sure: float | None, took: list | None = None) -> tuple[_View | None, dict]:  # fmt: skip
    """One view, held to the chance that was said, and what it was made of; or why there is none.
    ``took`` is how likely each of the four kinds was in the view that somebody took as theirs.
    Over other seasons the same working would come to other numbers: they keep the ones they took."""
    future, p, row = asker.future, cells.p, {"key": key, "why": None, "no": None}
    side = on and (on["towards"] if key == DESPITE else not on["towards"])
    to = {LEAST: lambda: _least(t), SOON: lambda: _soon(t), YOURS: lambda: _both(sure, t),
          DESPITE: lambda: _despite(t, side), ONCE: lambda: _despite(t, side)}[key]()  # fmt: skip
    keeps = {YOURS: sure, DESPITE: float(p[:2].sum()), ONCE: float(p[:2].sum())}.get(key)
    try:
        if took is not None:
            to, keeps = _kept(to, p, took), took[0] + took[1]
        view = _View(cells, to)
        if not view.comes_to(t, keeps):
            raise _Unfit("its seasons do not come to the chance that was said")
    except _Unfit as why:
        if why.empty and key == YOURS:
            row["no"], row["why"] = _apart(future, cells, why.empty, sure, t)
        elif why.empty:
            row["no"], said_ = _lacking(future, cells, why.empty)
            row["why"] = f"{said_}, so none of the difference can come from there" + _only(
                future, row["no"])  # fmt: skip
        elif key in (DESPITE, ONCE):
            kept, rest = (p[0], p[2:].sum()) if side else (p[2], p[:2].sum())
            most = t > kept
            row |= {"no": ROOM, "why": "with it as likely as these seasons have it, the thing "
                    f"would come to {'at most' if most else 'at least'} "
                    f"{100 * (kept + most * rest):.1f}% that way"}  # fmt: skip
        else:
            row |= {"no": ROOM, "why": str(why)}
        return None, row
    if not future.exact and not _reaches(view.effective, SEEN):
        return None, row | {"no": FEW, "why": "it would rest on as little as "
                            f"{view.effective:.0f} seasons, fewer than {SEEN}"}  # fmt: skip
    row["effective"] = None if future.exact else view.effective
    row["comes_to"] = view.figure(cells.thing)
    return view, row | (_kinds(view) if on else {})


def _kept(to: Callable, p: np.ndarray, took: list) -> Callable:
    """The same working, moved by as much as it takes to come to what was taken. How each of the four
    moves with the seasons is as it was, so its sampling error is still counted."""
    with np.errstate(all="ignore"):
        off = np.array(took) - np.array(to(p.astype(complex))).real
    off[np.abs(off) < 1e-12] = 0.0  # Over the seasons it was taken of, nothing is moved at all.
    return lambda p: [x + by for x, by in zip(to(p), off, strict=True)]


def _took(row: dict) -> list[float]:
    """How likely each of the four kinds is in a view, from what was told of it."""
    q, a, b = (row[k]["value"] if row[k] else 0.0 for k in ("reason", "with_it", "without_it"))
    return [q * a, q * (1 - a), (1 - q) * b, (1 - q) * (1 - b)]


def _kinds(view: _View) -> dict:
    """How likely a reason is, and the thing with it and without it, in one weighing."""
    c, told = view.cells, {"reason": view.figure(view.cells.reason)}
    for k, inside in (("with_it", c.reason), ("without_it", ~c.reason)):
        some = float(view.q[:2].sum() if k == "with_it" else view.q[2:].sum()) > 1e-9
        told[k] = view.figure(c.thing, inside) if some else None
    return told


def _views(asker: _Asker, thing: str, t: float, on: dict | None, sure: float | None) -> tuple:
    """The views to set side by side, each with what it was made of, or why there is none. Where
    the thing cannot come about but for the reason, nothing can be different without it, and that
    is said. What may be different is how often it follows, which is another view and told as that."""
    world, event = asker.world, settled(asker.world, thing)[1]
    cells = _Cells(asker.future, event, settled(world, on["event"])[1] if on else event)
    keys = [LEAST] + ([] if not on else [YOURS] if sure is not None else [SOON, DESPITE])
    views, told = {}, []
    for key in keys:
        view, row = _weighed(asker, cells, key, t, on, sure)
        told.append(row)
        if view is not None:
            views[key] = view
        elif key == DESPITE:
            keys.append(ONCE)
    return cells, views, told


def _pair(views: dict) -> list[str]:
    """The two to tell apart: two ways to hold it where there are two, or one and the engine's."""
    for other in (DESPITE, ONCE):
        if SOON in views and other in views:
            return [SOON, other]
    return [[*views][-1], "engine"]


def _seasons(cells: _Cells, on: dict | None) -> dict:
    """What the very seasons that the views are of have, as they are: to set beside the views."""
    asis, future = _View(cells, _as_is), cells.future
    counted = cells.count(np.ones(future.rows, bool))
    return {"seasons": None if future.exact else counted,
            "open": int((future._share > 0).sum()) - counted,
            "chance": asis.figure(cells.thing)} | (_kinds(asis) if on else {})  # fmt: skip


def _beside(asker: _Asker, asis: _View, known: np.ndarray, ask: str, of: str, x) -> dict:
    """One figure of the engine's to set beside what views say of the same: over the very seasons
    they are of, with all that is told of it. ``asked`` is what Ask has, of every season that
    settles it. The two are one wherever no tie leaves a season open."""
    told, share = asker(ask, of), asis.cells.share > 0
    n = int((known & share).sum())
    if asker.future.exact or n == told["seasons"]:
        same = abs(asis.mean(x, known)[0] - told["value"]) < 1e-9
    else:
        same = False
    asked = {k: told[k] for k in ("value", "error", "seasons")}
    if same:
        return told | {"asked": asked}
    found = asis.figure(x, known) | {"seasons": None if asker.future.exact else n}
    if ask == "chance":
        found["with"] = int((np.asarray(x, bool) & known & share).sum())
    return told | found | {"asked": asked}


def _middle(asker: _Asker, team: str, n: int, left: int) -> str | None:
    """More of its next games won than the seasons have it win in most: the same for everybody,
    and not picked for how well it tells two views apart."""
    future, name = asker.future, asker.called(team)
    if n == 1:
        return f"beats({name}, next)" if left > 1 else f"wins({name}, left) >= 1"
    held = future.team(team)
    won = (held.wins_left() if n == left else held.wins_next(n)).values(future.columns)
    for k in range(1, n + 1):
        if _reaches(0.5, float(future._share[won >= k].sum())):
            time = "left" if n == left else f"next({n})"
            return f"wins({name}, {time}) >= {k}"
    return None


def _results(asker: _Asker, team: str | None, reasons: Iterable[dict]) -> list[str]:
    """Results to come to hold views against: the reasons they rest on, and for everybody the same
    more wins than not of the team's next games. No two are of the very same games."""
    events, taken = {}, []
    for on in reasons:
        if on["event"] not in events:
            events[on["event"]] = on["games"]
            taken.append(set(on["games"]))
    if team is not None:
        left = len(asker.future.team(team).games_left())
        for n in [n for n in RUNS if n <= min(left, NEAR)]:
            try:
                if not (e := _middle(asker, team, n, left)):
                    continue
                games = _games(asker.future, settled(asker.world, e)[1])[0]
            except Unsupported:
                continue
            if set(games) not in taken:
                events.setdefault(settled(asker.world, e)[0], games)
    return [*events]


def _tests(asker: _Asker, asis: _View, views: dict, pair: list[str], events: list[str]) -> dict:
    """Results to come on which two views differ: how likely each has them, what each would say
    of the thing after either way it goes, and how far the result itself speaks for one. All of one
    row is of the same seasons: those that settle it, and all that the views rest on."""
    future, world, cells = asker.future, asker.world, asis.cells
    sides, rows = {"engine": asis, **views}, []
    for e in events:
        made = settled(world, e)[1]
        inside, known = made.holds(future.columns).astype(bool), ~future._unknown(made.needs)
        if not _supported(future, inside, known & (cells.share > 0)):
            continue
        row = _beside(asker, asis, known, "chance", e, inside)
        got = {k: v.mean(inside, known) for k, v in sides.items()}
        got["engine"] = row["value"], got["engine"][1]
        one, two = got[pair[0]][0], got[pair[1]][0]
        gap, error = one - two, asis.error(got[pair[0]][1] - got[pair[1]][1])
        games, last = _games(future, made)
        rows.append({
            **row, "shown": _named(asker, e), "games": games, "last": last,
            "views": {k: {"value": got[k][0], "error": asis.error(got[k][1])} for k in views},
            "gap": gap, "gap_error": error, "clear": _clear(gap, error),
            "far": _clear(gap, error) and _reaches(abs(gap), FAR),
            "then": {w: {k: _then(v, known & (inside if w == "yes" else ~inside))
                         for k, v in sides.items()} for w in ("yes", "no")},
            # Were the two as likely as each other before, how likely the first is after it.
            "tells": {"yes": one / (one + two) if one + two > 1e-12 else None,
                      "no": (1 - one) / (2 - one - two) if one + two < 2 - 1e-12 else None}})  # fmt: skip
    if not rows:
        raise Unsupported("no result to come has enough seasons either way to tell them apart by")
    rows.sort(key=lambda r: (r["last"] is None, r["last"] or "", r["event"]))
    first = next((r["event"] for r in rows if r["far"]), None)
    return {"rows": rows, "first": first, "any": any(r["clear"] for r in rows)}


def _then(view: _View, inside: np.ndarray) -> dict | None:
    try:
        return view.figure(view.cells.thing, inside)
    except Unsupported:
        return None


def _also(asker: _Asker, asis: _View, views: dict, team: str | None, thing: str,
          pair: list[str] | None = None) -> dict:  # fmt: skip
    """What else each view says: the team's games and its other chances, and the other teams whose
    chance of the same it moves most. Whoever says the one says the others too. With a ``pair``,
    also how far apart those two are on each, and the other teams are those they are most apart on."""
    future, world, asks = asker.future, asker.world, _asks(asker.future)
    lead = next(iter(asks.values()))
    what = "champion" if "champion" in lead else next(iter(lead))

    def row(t: str, ask: str, of: str, values: np.ndarray, needs) -> dict:
        known = ~future._unknown(needs)
        base, pull = _beside(asker, asis, known, ask, of, values), asis.mean(values, known)[1]
        got = {k: view.mean(values, known) for k, view in views.items()}
        told = {}
        for k, (value, pulls) in got.items():
            by, error = value - base["value"], asis.error(pulls - pull)
            told[k] = {"value": value, "by": by, "by_error": error, "clear": _clear(by, error)}
        apart = {}
        if pair is not None:
            (one, pulls), (two, others) = (got[k] for k in pair)
            error = asis.error(pulls - others)
            apart = {"gap": one - two, "gap_error": error, "clear": _clear(one - two, error)}
        return {"team": t, **base, "views": told, **apart}

    own, rows = [], []
    if team is not None:
        name, left = asker.called(team), len(future.team(team).games_left())
        counts = [f"wins({name}, next({n}))" for n in RUNS if 1 < n < left and n <= NEAR]
        counts += [f"wins({name}, left)", f"wins({name})"] if left else []
        for of in counts:
            held = future.team(team)
            made = (held.wins if of == f"wins({name})" else held.wins_left() if "left" in of else
                    held.wins_next(int(re.search(r"next\((\d+)\)", of)[1])))  # fmt: skip
            own.append(row(team, "average", of, made.values(future.columns), made.needs))
        for k, e in asks[team].items():
            text = settled(world, asker.outcome(team, k))[0]
            if text == thing:
                what = k
            elif 0 < asker("chance", text)["value"] < 1:  # Else every view has it as it is.
                own.append(row(team, "chance", text, e.holds(future.columns), e.needs))
    for t, known in asks.items():
        if t != team:
            e = known[what]
            rows.append(row(t, "chance", settled(world, asker.outcome(t, what))[0],
                            e.holds(future.columns), e.needs))  # fmt: skip
    most = lambda r: (abs(r["gap"]) if pair is not None else  # noqa: E731
                      max(abs(v["by"]) for v in r["views"].values()))  # fmt: skip
    rows.sort(key=lambda r: (-most(r), r["team"]))
    return {"what": what, "own": own, "others": rows[:OTHERS], "looked": len(rows)}


def _because(asker: _Asker, thing: str, reason: str, t: float, up: bool,
             sure: float | None, low: float, high: float) -> dict:  # fmt: skip
    """What a reason that was given can do, and, with how sure one is of it, what that comes to. What
    is left to explain is how far that is from every chance that was said, so one that it falls
    within leaves nothing."""
    row = _reach(asker, thing, reason, t, up)
    a, b = row["with_it"], row["without_it"]
    told = {"sure": sure, "implied": None, "within": None, "left": None, "left_clear": None}
    if sure is not None:
        value = sure * a["value"] + (1 - sure) * b["value"]
        error = sqrt((sure * a["error"]) ** 2 + ((1 - sure) * b["error"]) ** 2)
        left = min(max(value, low), high) - value
        told |= {"implied": {"value": value, "error": error}, "within": left == 0, "left": left,
                 "left_clear": _clear(left, error)}  # fmt: skip
    return row | told


def _team_of(event) -> str | None:
    """The one team something is of, where it is of one."""
    teams = {key[1] for key in event.needs if key[0] == "team"}
    return teams.pop() if len(teams) == 1 and all(k[0] == "team" for k in event.needs) else None


def _close(low: float, high: float, figure: dict, near: float | None) -> tuple[float, bool]:
    """Of what is believed, what is nearest to what the seasons have, or to another chance that is
    given, and whether that is the same as theirs to within sampling error."""
    p = figure["value"]
    t = min(max(p if near is None else near, low), high)
    return t, not _clear(t - p, figure["error"])


def _event(asker: _Asker, thing: str) -> tuple:
    """Something that happens, as somebody says it: what it is in the language, and what it is made
    of."""
    return settled(asker.world, said(asker.rules, " ".join(thing.split())))


def _stands(asker: _Asker, d: dict, sure: float | None) -> dict[str, str]:
    """A name for exactly what somebody takes as theirs with each view, and with the chance alone: the
    seasons, what the chance is of and the games that settle it, every chance they gave, and then
    the one it was worked from, the reason with its games, how sure they are of it, and each number
    they were shown. Were any of these another, so would the name be."""
    needs = lambda e: sorted(map(repr, settled(asker.world, e)[1].needs))  # noqa: E731
    event, on = d["thing"]["event"], d["built_on"]
    asked, taken = [asker.future.id, event, needs(event), d["low"], d["high"]], {LEAST: []}
    for v in d["views"]:
        if v["key"] != LEAST and not v["why"]:
            taken[v["key"]] = [d["taken"], on["event"], needs(on["event"]),
                               sure if v["key"] == YOURS else None, _took(v)]  # fmt: skip
    return {k: hashlib.sha256(json.dumps([k, *asked, *x]).encode()).hexdigest()[:16]
            for k, x in taken.items()}  # fmt: skip


def believe(app, s, thing: str, chance_: str | float, *, because: str | None = None,
            sure: str | float | None = None, near: str | float | None = None,
            at: str | None = None) -> dict:  # fmt: skip
    """What has to be true for a chance somebody gives to something to be right: how far each
    reason alone could take it, the explanations that would do with what else each says, and the
    results to come that tell them apart. With ``because``, and how ``sure`` one is of it, what
    that reason does and what is left to explain.

    Of several chances one is worked with: the nearest to what the seasons have, or where it is said
    how sure one is of a reason, the nearest to what that reason comes to. With ``near`` it is the
    nearest to that one, such as somebody else's.

    ``stands`` names what somebody takes who takes a view, so that it can be told later whether
    what they took is what is there."""
    low, high = chance(chance_)
    if high <= 0 or low >= 1 or (low == high and low in (0, 1)):
        raise ValueError("a chance of 0 or 100% leaves nothing to weigh. To see what follows once "
                         "something has happened, follow it")  # fmt: skip
    because = because if because and because.strip() else None
    if sure is not None and because is None:
        raise ValueError("say what it is that you are sure of")
    surely = None
    if sure is not None:
        one, two = chance(sure)
        if one != two:
            raise ValueError("say how sure of the reason you are as one chance, such as 80%")
        surely = one
    if near is not None:
        near, two = chance(near)
        if near != two:
            raise ValueError("say the chance to be near to as one chance, such as 45%")
    side = _side(app, s, at)
    asker = _Asker(side.future, counted=True)
    if not thing or not thing.strip():
        raise ValueError("say what the chance is of: something that happens")
    event, made = _event(asker, thing)
    reason = None
    if because is not None:
        reason = settled(asker.world, _all_of(_picked(asker, because)))[0]

    def make(tell) -> dict:
        tell("asking what the seasons have")
        asker = _Asker(side.future, counted=True)
        now, exact = asker("chance", event), side.future.exact
        for n, words in ((now["value"], "none"), (1 - now["value"], "every one")):
            if n <= 0:
                more = _beyond(asker, event)
                raise Unsupported(f"{words} of these seasons has it, so they cannot be weighed to "
                                  "give it another chance" + (f". {more}" if more else ""))  # fmt: skip
        if not exact and min(now["with"], now["seasons"] - now["with"]) < SEEN:
            few = min(now["with"], now["seasons"] - now["with"])
            raise Unsupported(f"only {few} of {now['seasons']:,} seasons are "
                              f"{'with' if few == now['with'] else 'without'} it, too few to say "
                              "what they are like. With more seasons played there are more")  # fmt: skip
        nearest, agrees = _close(low, high, now, near)
        t = nearest
        team, on, body = _team_of(made), None, {}
        if reason is not None:
            tell("asking what the reason does")
            body["reason"] = _part(lambda: _because(asker, event, reason, t, t > now["value"],
                                                    surely, low, high))  # fmt: skip
            on = body["reason"] if not body["reason"]["why"] else None
            if on and surely is not None and near is None:
                t = min(max(on["implied"]["value"], low), high)
        up = t > now["value"]
        body = {"thing": now | {"shown": _named(asker, event)}, "team": team, "low": low,
                "high": high, "nearest": nearest, "taken": t, "up": up, "by": t - now["value"], "agrees": agrees,
                "because": reason, "reason": None, "rungs": None, "looked": None, "built_on": None,
                "seasons": None, "views": [], "pair": None, "tests": None, "also": None,
                "limits": {"clear": CLEAR, "sure": SURE, "far": FAR, "seen": SEEN}} | body  # fmt: skip
        if agrees and surely is None:
            return body | {"stands": _stands(asker, body, surely)}
        if surely is None:
            tell("looking for runs that would do")
            body["rungs"] = _part(lambda: _rungs(asker, team, event, t, up))
            left = len(asker.future.team(team).games_left()) if team is not None else 0
            body["looked"] = {"runs": [n for n in RUNS if n < left], "left": left}
            usable = on and on["needs"] and on["reach"] in (CAN, CLOSE)
            on = on if usable else _built_on(body["rungs"]["rows"])
        body["built_on"] = on and {k: on[k] for k in ("event", "shown", "towards")}
        tell("weighing the seasons by it")
        cells, views, body["views"] = _views(asker, event, t, on, surely)
        body["seasons"] = _seasons(cells, on)
        if views:
            asis, body["pair"] = _View(cells, _as_is), _pair(views)
            events = _results(asker, team, [on] if on else [])
            body["tests"] = _part(lambda: _tests(asker, asis, views, body["pair"], events))
            tell("asking what else each of them says")
            body["also"] = _part(lambda: _also(asker, asis, views, team, event))
        return body | {"stands": _stands(asker, body, surely)}

    key = "believe", side.future.id, side.selection.id, event, low, high, reason, surely, near
    return {"now": side.said, **app._job(key, make)}


__all__ = ["believe", "chance"]
