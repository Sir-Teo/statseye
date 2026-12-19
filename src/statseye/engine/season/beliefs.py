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

Each figure of the engine's is asked of ``ask``. Each that rests on what is
believed has the sampling error of all that went into it. Working back divides
by what a reason does, and where that is small the error is large.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from math import inf, log, sqrt

import numpy as np

from ...core import stamp
from ..future import Unsupported
from .ask import _shown, read
from .ask import event as settled
from .dashboard import SEEN
from .insight import _asks, _side
from .phrases import event as said
from .predictions import BARE, _all_of, _Asker, _part, _picked
from .workspace import CLEAR, _clear

RUNS = (1, 3, 5, 10, 20)
"""How many of a team's next games are looked at together, and then all that it has left."""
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
LEAST, SOON, DESPITE, YOURS = "least", "soon", "despite", "yours"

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
    order: both, the reason alone, the thing alone, neither."""

    def __init__(self, future, thing, reason):
        open_ = future._unknown(thing.needs) | future._unknown(reason.needs)
        share = np.where(open_, 0.0, future._share)
        if share.sum() <= 0:
            raise Unsupported("a tie leaves one of the two open in every season")
        self.future, self.share = future, share / share.sum()
        self.reason = reason.holds(future.columns).astype(bool)
        self.thing = thing.holds(future.columns).astype(bool)
        self.at = np.where(self.reason, 0, 2) + np.where(self.thing, 0, 1)
        self.p = np.bincount(self.at, self.share, 4)

    def count(self, inside: np.ndarray) -> int:
        return int((inside & (self.share > 0)).sum())


class _View:
    """The seasons weighed by what somebody believes. ``to`` gives how likely each of the four
    kinds then is, from how likely the seasons have them. It is a smooth function, so how much
    it makes of their sampling error can be followed through it."""

    def __init__(self, cells: _Cells, to: Callable[[np.ndarray], list]):
        self.cells, p, step = cells, cells.p, 1e-30
        self.q = np.array(to(p.astype(complex))).real
        if self.q.min() < -1e-12 or abs(self.q.sum() - 1) > 1e-9:
            raise AssertionError("a view is of chances that add up to one")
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

    def _sum(self, x: np.ndarray) -> tuple[float, np.ndarray]:
        c = self.cells
        mean = np.divide(np.bincount(c.at, c.share * x, 4), c.p, out=np.zeros(4), where=c.p > 0)
        turned = mean @ self.turn
        pull = turned[c.at] - turned @ c.p + self.by[c.at] * (x - mean[c.at])
        return float(self.q @ mean), pull * c.share

    def mean(self, x: np.ndarray, where: np.ndarray | None = None) -> tuple[float, np.ndarray]:
        """The mean of something over the seasons, or over some of them, and how far each season
        pulls it. The pulls squared and added are its variance."""
        x = np.asarray(x, float)
        if where is None:
            return self._sum(x)
        over, pulls = self._sum(where.astype(float))
        if over <= 0:
            raise Unsupported("no season that this view gives any weight to has it")
        total, pull = self._sum(x * where)
        return total / over, (pull - total / over * pulls) / over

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
    seasons without it, or with it where it is the reason that takes the chance the other way."""
    if towards:
        return lambda p: [p[0], p[1], t - p[0], 1 - t - p[1]]
    return lambda p: [t - p[2], 1 - t - p[3], p[2], p[3]]


def _both(s: float, t: float):
    """The reason and the thing as likely as said, and as strongly tied to each other as before:
    their odds ratio is kept. Of all views with those two chances it is the closest to what the
    seasons have."""

    def to(p):
        for k, left in ((1, s - t), (2, t - s)):  # One of the two never comes without the other.
            if p[k] == 0:
                both = s if k == 1 else t
                if left > 1e-12:
                    raise Unsupported(
                        "in none of these seasons does "
                        + ("the thing come about without its reason, so it cannot be the likelier"
                           if k == 2 else
                           "the reason come about without the thing, so it cannot be the likelier")
                    )  # fmt: skip
                return [both, s - both, t - both, 1 - s - t + both]
        tied = p[0] * p[3] / (p[1] * p[2])
        b = 1 - s - t + tied * (s + t)
        both = 2 * tied * s * t / (b + np.sqrt(b * b + 4 * (1 - tied) * tied * s * t))
        return [both, s - both, t - both, 1 - s - t + both]

    return to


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
                if (q if r["towards"] else 1 - q) <= SURE:
                    return r
    return None


# What each view says.


def _views(asker: _Asker, thing: str, t: float, on: dict | None, sure: float | None) -> tuple:
    """The views to set side by side, each with what it was made of, or why there is none."""
    world, event = asker.world, settled(asker.world, thing)[1]
    reason = settled(world, on["event"])[1] if on else event
    cells = _Cells(asker.future, event, reason)
    make = {LEAST: _least(t)}
    if on and sure is not None:
        make[YOURS] = _both(sure, t)
    elif on:
        make |= {SOON: _soon(t), DESPITE: _despite(t, on["towards"])}
    views, told = {}, []
    for key, to in make.items():
        row = {"key": key, "why": None}
        try:
            view = _View(cells, to)
            if not asker.future.exact and view.effective < SEEN:
                raise Unsupported(f"it would rest on as little as {view.effective:.0f} seasons, "
                                  f"fewer than {SEEN}")  # fmt: skip
            views[key] = view
            row["effective"] = None if asker.future.exact else view.effective
            if on:
                row["reason"] = view.figure(cells.reason)
                for k, inside in (("with_it", cells.reason), ("without_it", ~cells.reason)):
                    some = float(view.q[:2].sum() if k == "with_it" else view.q[2:].sum()) > 1e-9
                    row[k] = view.figure(cells.thing, inside) if some else None
        except Unsupported as why:
            row["why"] = str(why)
        told.append(row)
    return cells, views, told


def _middle(asker: _Asker, team: str, n: int, left: int) -> str | None:
    """More of its next games won than the seasons have it win in most: the same for everybody,
    and not picked for how well it tells two views apart."""
    future, name = asker.future, asker.called(team)
    if n == 1:
        return f"beats({name}, next)" if left > 1 else f"wins({name}, left) >= 1"
    held = future.team(team)
    won = (held.wins_left() if n == left else held.wins_next(n)).values(future.columns)
    for k in range(1, n + 1):
        if float(future._share[won >= k].sum()) <= 0.5:
            time = "left" if n == left else f"next({n})"
            return f"wins({name}, {time}) >= {k}"
    return None


def _tests(asker: _Asker, cells: _Cells, views: dict, pair: list[str], team: str | None,
           thing: str, on: dict | None) -> dict:  # fmt: skip
    """Results to come on which two views differ: how likely each has them, what each would say
    of the thing after either way it goes, and how far the result itself speaks for one."""
    future, world = asker.future, asker.world
    events = [on["event"]] if on else []
    if team is not None:
        left = len(future.team(team).games_left())
        for n in [n for n in RUNS if n <= min(left, NEAR)]:
            try:
                if (e := _middle(asker, team, n, left)) and not (
                    on and set(on["games"]) == set(_games(future, settled(world, e)[1])[0])
                ):
                    events.append(settled(world, e)[0])
            except Unsupported:
                continue
    asis = _View(cells, _as_is)
    sides = {"engine": asis, **views}
    rows = []
    for e in dict.fromkeys(events):
        made = settled(world, e)[1]
        inside, known = made.holds(future.columns).astype(bool), ~future._unknown(made.needs)
        if not _supported(future, inside, known & (cells.share > 0)):
            continue
        got = {k: v.mean(inside, known) for k, v in sides.items()}
        gap = got[pair[0]][0] - got[pair[1]][0]
        error = asis.error(got[pair[0]][1] - got[pair[1]][1])
        one, two = got[pair[0]][0], got[pair[1]][0]
        games, last = _games(future, made)
        rows.append({
            **asker("chance", e), "shown": _named(asker, e), "games": games, "last": last,
            "views": {k: {"value": got[k][0], "error": asis.error(got[k][1])} for k in views},
            "gap": gap, "gap_error": error, "clear": _clear(gap, error),
            "then": {w: {k: _then(v, cells, known & (inside if w == "yes" else ~inside))
                         for k, v in sides.items()} for w in ("yes", "no")},
            # Were the two as likely as each other before, how likely the first is after it.
            "tells": {"yes": one / (one + two), "no": (1 - one) / (2 - one - two)}})  # fmt: skip
    if not rows:
        raise Unsupported("no result to come has enough seasons either way to tell them apart by")
    rows.sort(key=lambda r: (r["last"] is None, r["last"] or "", r["event"]))
    first = next((r["event"] for r in rows if abs(r["gap"]) >= FAR and r["clear"]), None)
    return {"rows": rows, "first": first, "any": any(r["clear"] for r in rows)}


def _then(view: _View, cells: _Cells, inside: np.ndarray) -> dict | None:
    try:
        return view.figure(cells.thing, inside)
    except Unsupported:
        return None


def _also(asker: _Asker, cells: _Cells, views: dict, team: str | None, thing: str) -> dict:
    """What else each view says: the team's games and its other chances, and the other teams whose
    chance of the same it moves most. Whoever says the one says the others too."""
    future, world, asks = asker.future, asker.world, _asks(asker.future)
    asis, lead = _View(cells, _as_is), next(iter(asks.values()))
    what = "champion" if "champion" in lead else next(iter(lead))

    def row(t: str, ask: str, of: str, values: np.ndarray, needs) -> dict:
        known = ~future._unknown(needs)
        base, pull = asis.mean(values, known)
        told = {}
        for k, view in views.items():
            value, pulls = view.mean(values, known)
            error = asis.error(pulls - pull)
            told[k] = {"value": value, "by": value - base, "by_error": error,
                       "clear": _clear(value - base, error)}  # fmt: skip
        return {"team": t, **asker(ask, of), "views": told}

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
    rows.sort(key=lambda r: (-max(abs(v["by"]) for v in r["views"].values()), r["team"]))
    return {"what": what, "own": own, "others": rows[:OTHERS], "looked": len(rows)}


def _because(asker: _Asker, thing: str, reason: str, t: float, up: bool,
             sure: float | None) -> dict:  # fmt: skip
    """What a reason that was given can do, and what is left to explain."""
    row = _reach(asker, thing, reason, t, up)
    a, b = row["with_it"], row["without_it"]
    told = {"sure": sure, "implied": None, "left": None, "left_clear": None}
    if sure is not None:
        value = sure * a["value"] + (1 - sure) * b["value"]
        error = sqrt((sure * a["error"]) ** 2 + ((1 - sure) * b["error"]) ** 2)
        told |= {"implied": {"value": value, "error": error}, "left": t - value,
                 "left_clear": _clear(t - value, error)}  # fmt: skip
    return row | told


def _team_of(event) -> str | None:
    """The one team something is of, where it is of one."""
    teams = {key[1] for key in event.needs if key[0] == "team"}
    return teams.pop() if len(teams) == 1 and all(k[0] == "team" for k in event.needs) else None


def _close(low: float, high: float, figure: dict) -> tuple[float, bool]:
    """The end of what is believed that is nearest to what the seasons have, and whether the two
    are the same to within sampling error."""
    p = figure["value"]
    t = min(max(p, low), high)
    return t, not _clear(t - p, figure["error"])


def believe(app, s, thing: str, chance_: str | float, *, because: str | None = None,
            sure: str | float | None = None, at: str | None = None) -> dict:  # fmt: skip
    """What has to be true for a chance somebody gives to something to be right: how far each
    reason alone could take it, the explanations that would do with what else each says, and the
    results to come that tell them apart. With ``because``, and how ``sure`` one is of it, what
    that reason does and what is left to explain."""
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
    side = _side(app, s, at)
    asker = _Asker(side.future)
    if not thing or not thing.strip():
        raise ValueError("say what the chance is of: something that happens")
    event, made = settled(asker.world, said(asker.rules, " ".join(thing.split())))
    reason = None
    if because is not None:
        reason = settled(asker.world, _all_of(_picked(asker, because)))[0]

    def make(tell) -> dict:
        tell("asking what the seasons have")
        asker = _Asker(side.future)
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
        t, agrees = _close(low, high, now)
        up, team = t > now["value"], _team_of(made)
        body = {"thing": now | {"shown": _named(asker, event)}, "team": team, "low": low,
                "high": high, "taken": t, "up": up, "by": t - now["value"], "agrees": agrees, "because": reason, "reason": None,
                "rungs": None, "built_on": None, "views": [], "pair": None, "tests": None,
                "also": None, "limits": {"clear": CLEAR, "sure": SURE, "far": FAR, "seen": SEEN}}  # fmt: skip
        if reason is not None:
            tell("asking what the reason does")
            body["reason"] = _part(lambda: _because(asker, event, reason, t, up, surely))
        if agrees and surely is None:
            return body
        on = body["reason"] if reason is not None and not body["reason"]["why"] else None
        if surely is None:
            tell("looking for runs that would do")
            body["rungs"] = _part(lambda: _rungs(asker, team, event, t, up))
            usable = on and on["needs"] and on["reach"] in (CAN, CLOSE)
            on = on if usable else _built_on(body["rungs"]["rows"])
        body["built_on"] = on and {k: on[k] for k in ("event", "shown", "towards")}
        tell("weighing the seasons by it")
        cells, views, body["views"] = _views(asker, event, t, on, surely)
        if views:
            pair = [SOON, DESPITE] if {SOON, DESPITE} <= {*views} else [[*views][-1], "engine"]
            body["pair"] = pair
            body["tests"] = _part(
                lambda: _tests(asker, cells, views, pair, team, event, on))  # fmt: skip
            tell("asking what else each of them says")
            body["also"] = _part(lambda: _also(asker, cells, views, team, event))
        return body

    key = "believe", side.future.id, side.selection.id, event, low, high, reason, surely
    return {"now": side.said, **app._job(key, make)}


__all__ = ["believe", "chance"]
