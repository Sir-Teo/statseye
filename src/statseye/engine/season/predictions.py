"""Every prediction one simulated future holds, by when it comes true; which of it would change the
picture most; and what follows from any of it, through the rest of the season.

    from statseye.engine.season.predictions import follow, predictions

    predictions(app, app.select(), "tomorrow")              # every game of it, and what matters
    predictions(app, app.select(), "season", at="now")      # of the last published prediction
    follow(app, app.select(), "Corran wins its next game")  # and what would follow

Everything told has an ``event`` beside it: the same in the language of
questions. ``follow`` takes one or more of them, so anything that is listed can
be picked, and what would follow from it is told of the seasons that have it.

No figure is worked out here that ``ask`` has words for. It is asked, so the
two cannot differ. What ``ask`` has no words for is how far a result would move
the whole picture: the share of the title, or of what else is asked, that would
be in other hands. That is half of what all teams' chances move by, added up
without their signs, so luck alone would always make it look large. Which teams
a result helps is therefore found in one half of the seasons, and how much is
told from the other, which had no part in finding it.

To learn that something happened is not to make it happen. What follows is told
of the seasons in which it does, as they are.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from datetime import date, timedelta
from itertools import combinations
from math import pi, sqrt
from zoneinfo import ZoneInfo

import numpy as np

from ...core import stamp
from ..future import Unsupported
from .ask import SAMPLED, Name, World, ask
from .ask import event as settled
from .competition import REGULAR
from .dashboard import SEEN
from .horizons import UNAVAILABLE, Forecast, _apart
from .insight import _asks, _event, _halves, _outcome, _side, _ways, consequential
from .phrases import event as said
from .settle import LINE
from .workspace import _clear

DAYS = {"today": (0, 0), "tomorrow": (1, 1), "3 days": (0, 2), "week": (0, 6),
        "2 weeks": (0, 13), "month": (0, 29)}  # fmt: skip
"""The first and the last day of each window of days, counted from the cutoff's own."""
OVER = {
    "today": "The rest of today", "tomorrow": "Tomorrow", "3 days": "Three days, from today",
    "week": "Seven days, from today", "2 weeks": "Two weeks, from today",
    "month": "Thirty days, from today", "table": "The rest of the table",
    "playoffs": "The playoffs", "season": "How the season ends",
}  # fmt: skip
"""What can be looked over, the nearest first. A day is the competition's own."""
TOP = 5
"""How many of the games, and of the combinations, that would change most are told."""
LOOKED = 60
"""Games whose results are tried together: those that would change most by themselves."""
SLICE = 64
"""Games held in memory at one time."""
WIDTH = 30
"""Pairs of results kept to look for a third from."""
TWICE = 2
"""Times one result may be in the combinations listed. One strong result would fill the list."""
TINY = 1e-9
MEETINGS = 8
"""Pairs of teams told of each round, the likeliest."""


BARE = re.compile(r"\w+\([^()]*\)")


class _Asker:
    """Asks ``ask``, once for each thing, of one simulated future.

    ``counted`` is for whoever weighs the seasons one against another: there every figure is a
    count of them, also of one game, whose chance is known beforehand and told beside it as
    ``direct``. Two figures that are set against each other are then of one kind.
    """

    def __init__(self, future, *, counted: bool = False):
        self.counted = counted
        self.future, self.world = future, World(future=future)
        self.rules, self.held = future.competition, {}
        self.reads: dict[str, list] = {}
        """Which games each thing asked was read as, where it does not name them."""

    def called(self, team: str) -> str:
        return str(Name(self.rules.team(team).name if team.isdigit() else team))

    def __call__(self, what: str, of: str, given: str | None = None) -> dict:
        """One figure, with its error and what it rests on. With something given, also what it is
        without it and how far that moves it."""
        key = what, of, given
        if key not in self.held:
            text = f"{what} of {of}" + (f" given {given}" if given else "")
            (row,) = ask(self.world, text).rows
            support = row["support"]
            self.reads[of] = row.get("reads") or []
            found = {"event" if what == "chance" else "of": of, "value": row["value"],
                     "error": row["error"], "with": support["with"], "seasons": support["answered"],
                     "word": support["word"], "why": support["why"], "how": row.get("how")}  # fmt: skip
            if self.counted and (count := row.get("sampled")):
                found |= {"value": count["value"], "error": count["error"], "how": SAMPLED,
                          "direct": row["value"]}  # fmt: skip
            if given:
                w = row["without"]
                found |= {"was": w["value"], "by": w["by"], "by_error": w["error"],
                          "clear": w["clear"]}  # fmt: skip
            self.held[key] = found
        return dict(self.held[key])

    # The words of things.

    def result(self, f, winner: str | None) -> str:
        """One way a game can go. Where neither side wins it, it is drawn or not played."""
        sides = [f"beats({self.called(t)}, {Name(f.id)})" for t in f.sides]
        return f"not {sides[0]} and not {sides[1]}" if winner is None else (
            sides[0] if winner == f.home else sides[1])  # fmt: skip

    def outcome(self, team: str, what: str) -> str:
        """One of a team's main chances: ``champion``, ``reaches final``, the name of some of the
        table's places, such as ``relegated``, or one with a number in it (``settle.LINE``)."""
        team = self.called(team)
        if found := LINE.fullmatch(what):
            return (f"wins({team}) >= {found[2]}" if found[1] == "wins"
                    else f"seed({team}) <= {found[2]}")  # fmt: skip
        if what.startswith("reaches "):
            return f"reaches({team}, {Name(what[8:])})"
        return f"champion({team})" if what == "champion" else f"finishes({team}, {Name(what)})"


def _all_of(events: Iterable[str]) -> str:
    """All of some things, in the language. Each but a bare one in its own brackets."""
    events = list(events)
    return events[0] if len(events) == 1 else " and ".join(
        e if BARE.fullmatch(e) else f"({e})" for e in events)  # fmt: skip


# How far the whole picture would move.


class _Picture:
    """Every team's chance of one thing, as the seasons have it, in two halves: one to find in
    and one to tell from."""

    def __init__(self, future, ask_: Callable[[str], object]):
        self.future, events = future, [ask_(t) for t in future.competition.ids]
        open_ = np.zeros(future.rows, bool)
        for e in events:
            open_ |= future._unknown(e.needs)
        first, second = _halves(future, open_)
        self.count = float(first.sum())
        self.y = np.array([e.holds(future.columns) for e in events], float).T
        self.first, self.second = first / first.sum(), second / second.sum()
        self.base = self.first @ self.y
        apart = self.y - self.base
        self.cov = (apart * self.first[:, None]).T @ apart

    def told(self, inside: np.ndarray) -> dict | None:
        """How much of it would be in other hands in the seasons that have something: which teams
        gain found in one half, and how much told from the other."""
        n, w = float(self.first @ inside), self.second
        left = float(w @ inside)
        if not n or not left:
            return None
        gains = np.sign((self.first * inside) @ self.y / n - self.base)
        hit = self.y @ gains / 2
        base, then = float(w @ hit), float(w @ (inside * hit)) / left
        pull = inside * (hit - then) / left * w - (hit - base) * w
        error = 0.0 if self.future.exact else sqrt(float((pull**2).sum()))
        return {"shift": then - base, "shift_error": error,
                "shift_clear": _clear(then - base, error)}  # fmt: skip

    def scores(self, left: np.ndarray, x: np.ndarray) -> tuple[np.ndarray, ...]:
        """Of the seasons that have each of some sets of results and each further one, in the half
        to find in: how far the picture moves, less what sampling alone would show; three times
        the error of that; and their share. Nothing, and no end of error, where they are too few."""
        seen = (left * self.first[:, None]).T @ x
        few = seen * self.count < (TINY if self.future.exact else SEEN)
        n = np.where(few, np.nan, seen)
        then = np.stack([(left * (self.first * y)[:, None]).T @ x / n for y in self.y.T])
        apart = then - self.base[:, None, None]
        size, give = np.abs(apart).sum(0) / 2, np.zeros(n.shape)
        if not self.future.exact:
            n, way = n * self.count, np.sign(apart)
            spread = (way * np.tensordot(self.cov, way, 1)).sum(0) / 4
            luck = sqrt(2 / pi) * np.sqrt(np.diag(self.cov)).sum() / 2
            size, give = size - luck / np.sqrt(n), 3 * np.sqrt(np.maximum(spread, 0) / n)
        return np.where(few, 0.0, size), np.where(few, np.inf, give), seen


def _combinations(picture: _Picture, games: list, top: int) -> tuple[list[tuple], dict]:
    """Sets of two or three results of different games that would move the picture the most, each
    result of which adds to what the others do, by more than sampling error. And how many were
    tried, with the least that any result would have had to add to be seen."""
    x, names = _ways(picture.future, games)
    of = np.array([games.index(f) for f, _ in names])
    size, give, seen = picture.scores(x, x)
    found: dict[tuple, float] = {}
    tried, needed = 0, []

    def weigh(ways: tuple, moves: float, error: float, share: float, parts: list[tuple]) -> None:
        """Keep a set where it moves the picture, and by more than it does without any one of its
        results. The seasons with all of them are among those with all but one, so the error of
        the difference is smaller than that of either."""
        nonlocal tried
        tried += 1
        each = [error * sqrt(max(0.0, 1 - share / seen[k])) for k in parts]
        needed.append(max(each))
        if moves - error > TINY and all(moves - max(0.0, size[k]) - e > TINY
                                        for k, e in zip(parts, each, strict=True)):  # fmt: skip
            found[ways] = float(moves - error)

    here = np.argwhere((of[:, None] < of[None, :]) & np.isfinite(give))
    pairs = sorted(map(tuple, here.tolist()), key=lambda k: (-size[k], k))
    for i, j in pairs:
        weigh((i, j), size[i, j], give[i, j], seen[i, j], [(i, i), (j, j)])
    if pairs := pairs[:WIDTH]:
        more, error, share = picture.scores(np.array([x[:, i] * x[:, j] for i, j in pairs]).T, x)
        done = set()
        for n, (i, j) in enumerate(pairs):
            for k in np.flatnonzero((of != of[i]) & (of != of[j]) & np.isfinite(error[n])):
                ways = tuple(sorted((i, j, int(k))))
                if ways not in done:
                    done.add(ways)
                    weigh(ways, more[n, k], error[n, k], share[n, k], [*combinations(ways, 2)])
    picked: list[tuple] = []
    for ways, _ in sorted(found.items(), key=lambda r: (-r[1], len(r[0]), r[0])):
        used = [k for p in picked for k in p]
        near = any(len({*ways} & {*p}) > 1 for p in picked)
        if not near and all(used.count(k) < TWICE for k in ways):
            picked.append(ways)
        if len(picked) == top:
            break
    told = [(tuple(names[k] for k in ways), np.prod(x[:, list(ways)], axis=1)) for ways in picked]
    return told, {"tried": tried, "least": min(needed, default=None)}


def _moved(asker: _Asker, what: str, event: str, inside: np.ndarray, most: int = 3) -> list[dict]:
    """The teams whose chance something moves most, as ``ask`` tells it from every season."""
    future, asks = asker.future, _asks(asker.future)
    apart = {}
    for t in future.competition.ids:
        e = asks[t][what]
        share = np.where(future._unknown(e.needs), 0.0, future._share)
        hit = e.holds(future.columns)
        n = float(share @ inside)
        apart[t] = abs(float(share @ (inside * hit)) / n - float(share @ hit) / share.sum()) if n else 0.0  # fmt: skip
    order = sorted(apart, key=lambda t: (-apart[t], t))[:most]
    return [
        {"team": t, **asker("chance", asker.outcome(t, what), event)} for t in order if apart[t]
    ]


# What is looked over.


def _today(future) -> date:
    return future.season.cutoff.astimezone(ZoneInfo(future.competition.zone)).date()


def _within(future, over: str) -> list:
    """Every game to come, or under way, of one window, by when it starts. One that began the day
    before and is not over is of today."""
    season, now = future.season, _today(future)
    left = [f for f in season.fixtures if f.remaining]
    if over in DAYS:
        low, high = (now + timedelta(days=n) for n in DAYS[over])
        left = [f for f in left if f.starts is not None and (
            low <= season.day(f) <= high or (low == now and f.status == "in_progress"))]  # fmt: skip
    elif over in ("table", "playoffs"):
        left = [f for f in left if (f.stage == REGULAR) == (over == "table")]
    return sorted(left, key=lambda f: (f.starts is None, f.starts and f.starts.timestamp(), f.id))


def _windows(future) -> list[dict]:
    """Each window there is, with its days, how many games it has, and why one cannot be told."""
    now, rows = _today(future), []
    for key, words in OVER.items():
        why, games = None, None if key == "season" else len(_within(future, key))
        if key == "playoffs" and future.competition.bracket is None:
            why = "this competition has no round after its table"
        elif key == "table" and not games:
            why = "no game of the table is left"
        days = [(now + timedelta(days=n)).isoformat() for n in DAYS[key]] if key in DAYS else None
        rows.append({"over": key, "words": words, "days": days, "games": games, "why": why})
    return rows


def _drawn(future, f) -> bool:
    """Whether the seasons play a game and it can go more than one way in them."""
    if f.id not in future._place and f.id not in future._knocked:
        return False
    return len(np.unique(_outcome(future, f.id)[future._share > 0])) > 1


def _games(asker: _Asker, fixtures: list, moves: Mapping[str, dict]) -> list[dict]:
    """Every game, each way it can go with its chance, and how much changes hands on it; or why
    nothing can be said of one."""
    future, rows = asker.future, []
    for f in fixtures:
        row = {"game": f.id, "home": f.home, "away": f.away, "starts": f.starts and stamp(f.starts),
               "day": f.starts and future.season.day(f).isoformat(), "stage": f.stage,
               "table": f.id in future._place, "under_way": f.status == "in_progress",
               "ways": [], "why": None, **dict.fromkeys(("moves", "error", "clear"))}  # fmt: skip
        if f.id in future._place or f.id in future._knocked:
            ways = [k for k, side in ((1, f.home), (0, None), (-1, f.away))
                    if k or (_outcome(future, f.id) == 0).any()]  # fmt: skip
            for k in ways:
                winner = {1: f.home, -1: f.away}.get(k)
                row["ways"].append({"winner": winner,
                                    **asker("chance", asker.result(f, winner))})  # fmt: skip
            row |= {k: moves[f.id][k] for k in ("moves", "error", "clear")} if f.id in moves else {}
        else:
            row["why"] = _apart([f.id], future).removeprefix(f"{f.id}: ")
        rows.append(row)
    return rows


def _part(make: Callable[[], object]) -> dict:
    """One part, or why there is none."""
    try:
        made = make()
        return {"why": None, **(made if isinstance(made, dict) else {"rows": made})}
    except Unsupported as why:
        return {"why": str(why), "rows": []}


def _weighed(future, ask_: Callable[[str], object], games: list) -> list[dict]:
    """``consequential`` of any number of games, some at a time: each is told by itself, and all
    that are left of a table, each way it can go in each season, is more than need be held."""
    rows = [r for k in range(0, len(games), SLICE)
            for r in consequential(future, ask_, games[k : k + SLICE], SLICE)]  # fmt: skip
    return sorted(rows, key=lambda r: (-r["moves"], r["starts"], r["game"]))


def _changing(asker: _Asker, picture: _Picture, what: str, games: list, moves: list[dict],
              top: int) -> list[dict]:  # fmt: skip
    """The games that change the picture most on average, with what each way they can go does."""
    by, rows = {f.id: f for f in games}, []
    for m in moves[:top]:
        f, ways = by[m["game"]], []
        x, names = _ways(asker.future, [f])
        for k, (_, winner) in enumerate(names):
            event = asker.result(f, winner)
            told = asker("chance", event)
            if told["value"]:
                ways.append({"winner": winner, **told, **(picture.told(x[:, k]) or {}),
                             "teams": _moved(asker, what, event, x[:, k])})  # fmt: skip
        rows.append({k: m[k] for k in ("game", "home", "away", "starts", "table", "moves", "error",
                                       "clear")} | {"ways": ways})  # fmt: skip
    return rows


def _surprising(asker: _Asker, picture: _Picture, what: str, games: list, moves: list[dict],
                top: int) -> dict:  # fmt: skip
    """The results that, all come about, would leave the picture furthest from what it is now."""
    if len(games) < 2:
        raise Unsupported("there is one game that can still go either way, and a combination "
                          "takes two")  # fmt: skip
    by, rows = {f.id: f for f in games}, []
    looked = sorted((by[m["game"]] for m in moves[:LOOKED]), key=lambda f: (f.starts, f.id))
    found, told = _combinations(picture, looked, top)
    for ways, inside in found:
        event = _all_of(asker.result(f, winner) for f, winner in ways)
        x, names = _ways(asker.future, [f for f, _ in ways])
        alone = [picture.told(x[:, names.index(way)]) for way in ways]
        rows.append({
            "results": [{"game": f.id, "home": f.home, "away": f.away, "starts": stamp(f.starts),
                         "table": f.id in asker.future._place, "winner": winner,
                         "event": asker.result(f, winner), "alone": a and a["shift"]}
                        for (f, winner), a in zip(ways, alone, strict=True)],
            **asker("chance", event), **(picture.told(inside) or {}),
            "teams": _moved(asker, what, event, inside)})  # fmt: skip
    return {"rows": rows, "games": len(looked), **told}


def _unlikely(asker: _Asker, picture: _Picture, games: list, rows: list[dict],
              top: int) -> list[dict]:  # fmt: skip
    """The single results least expected, one of a game, and how far each would move the picture."""
    by, found = {f.id: f for f in games}, []
    for r in rows:
        if r["game"] in by and (ways := [w for w in r["ways"] if w["value"]]):
            w = min(ways, key=lambda w: w["value"])
            x, names = _ways(asker.future, [by[r["game"]]])
            inside = x[:, [winner for _, winner in names].index(w["winner"])]
            found.append({k: r[k] for k in ("game", "home", "away", "starts", "table")}
                         | w | (picture.told(inside) or {}))  # fmt: skip
    return sorted(found, key=lambda r: (r["value"], r["starts"], r["game"]))[:top]


def _teams(asker: _Asker, over: str, fixtures: list) -> list[dict]:
    """What each team does over a window: its games of the table, how many it is to win, and the
    chance it wins every one, or none."""
    future, rows = asker.future, []
    games = [f for f in fixtures if f.id in future._place]
    if not games:
        raise Unsupported("no game of the table is in it")
    for t in future.competition.ids:
        if n := sum(t in f.sides for f in games):
            # They are its next games: the window begins now.
            time = "left" if over == "table" else f"next({n})"
            wins = f"wins({asker.called(t)}, {time})"
            rows.append({"team": t, "games": n, "wins": asker("average", wins),
                         "all": asker("chance", f"{wins} = {n}"),
                         "none": asker("chance", f"{wins} = 0")})  # fmt: skip
    return sorted(rows, key=lambda r: (-r["wins"]["value"], r["team"]))


def _next(asker: _Asker, round: str) -> Callable[[str], str]:
    """Winning a round, as the language says it: being in the one after it, or the title."""
    rounds = asker.future.bracket.rounds
    later = [r for r in rounds[rounds.index(round) + 1 :]]
    return lambda t: asker.outcome(t, f"reaches {later[0]}" if later else "champion")


def _likely(chances: Mapping[str, Mapping[str, float]]) -> list[tuple[str, str]]:
    """The pairs of teams with the most of something, whichever side of the bracket each is on."""
    pairs = [(a, b) for a, row in chances.items() for b, v in row.items() if a < b and v > TINY]
    return sorted(pairs, key=lambda k: (-chances[k[0]][k[1]], k))[:MEETINGS]


def _rounds(asker: _Asker) -> list[dict]:
    """Each round to come: who is in it, who is likeliest to meet, and how it goes if they do."""
    future = asker.future
    if future.competition.bracket is None:
        raise Unsupported("this competition has no round after its table")
    if future.unresolved >= 1:
        raise Unsupported("a tie leaves the bracket open in every season")
    found = []
    for r in future.bracket.rounds:
        reach = [{"team": t, **asker("chance", asker.outcome(t, f"reaches {r}"))}
                 for t in future.competition.ids]  # fmt: skip
        pairs = _likely(future.matchup_matrix(r))
        through, meetings = _next(asker, r), []
        for a, b in pairs:
            meet = f"meets({asker.called(a)}, {asker.called(b)}, {Name(r)})"
            meetings.append({"a": a, "b": b, **asker("chance", meet)})
        for m in meetings:
            then = asker("chance", through(m["a"]), m["event"])
            m["a_wins"] = {k: then[k] for k in ("event", "value", "error", "word", "why")}
        found.append({"round": r, "field": r == future.bracket.field, "meetings": meetings,
                      "reach": sorted((x for x in reach if x["value"]),
                                      key=lambda x: (-x["value"], x["team"]))})  # fmt: skip
    return found


def _ends(asker: _Asker) -> dict:
    """How the season ends for every team: its wins, and each of its main chances."""
    future = asker.future
    keys = list(_asks(future)[future.competition.ids[0]])
    rows = []
    for t in future.competition.ids:
        (count,) = ask(asker.world, f"average of wins({asker.called(t)})").rows[0]["counts"]
        rows.append({"team": t, "won": count["so_far"], "left": count["left"],
                     "wins": asker("average", f"wins({asker.called(t)})"),
                     "chances": {w: asker("chance", asker.outcome(t, w)) for w in keys}})  # fmt: skip
    lead = "champion" if "champion" in keys else keys[0]
    rows.sort(key=lambda r: (-r["chances"][lead]["value"], -r["wins"]["value"], r["team"]))
    return {"columns": keys, "rows": rows}


def _numbers(top, days=None) -> None:
    for name, n, most in (("top", top, 20), ("days", days, 366)):
        if n is not None and (type(n) is not int or not 1 <= n <= most):
            raise ValueError(f"{name} is a whole number, from 1 to {most}")


def _soonest(future) -> str:
    """The shortest window of days with a game in it, or how the season ends where there is none."""
    return next((k for k in DAYS if _within(future, k)), "season")


def predictions(app, s, over: str | None = None, *, at: str | None = None, what: str | None = None,
                top: int | None = None) -> dict:  # fmt: skip
    """Everything predicted of one window: every game, what would change the picture of the title
    most, or of ``what`` else, which results together would surprise most, what each team does
    over it, and each round or how the season ends where that is what is looked over."""
    from .trust import window

    if over is not None and over not in OVER:
        raise KeyError(f"nothing is looked over as {over!r}. These are: {', '.join(OVER)}")
    _numbers(top)
    side = _side(app, s, at)
    future = side.future
    if over is None:  # A file of a league that plays once a week has seldom a game tomorrow.
        over = "tomorrow" if side.app.place(side.selection).hours else _soonest(future)
    what = _event(future, future.competition.ids[0], what)[1]

    def make(tell) -> dict:
        tell("reading every game")
        asker, asks = _Asker(future), _asks(future)
        windows = _windows(future)
        body = {"over": over, "words": OVER[over], "what": what, "windows": windows, "games": [],
                "counts": None, "later": None, "changing": None, "surprising": None, "unlikely": None,
                "teams": None,
                "rounds": None, "ends": None}  # fmt: skip
        if over == "season":
            tell("asking how the season ends for every team")
            body["ends"] = _ends(asker)
        else:
            fixtures = _within(future, over)
            games = [f for f in fixtures if f.starts is not None and _drawn(future, f)]
            moves, picture, none = (
                [],
                None,
                "no game in it can still go either way in these seasons",
            )
            if games:
                tell("setting each game against every team")
                try:
                    moves = _weighed(future, lambda t: asks[t][what], games)
                    picture = _Picture(future, lambda t: asks[t][what])
                except Unsupported as why:
                    none = str(why)
            body["games"] = _games(asker, fixtures, {m["game"]: m for m in moves})
            told = sum(bool(g["ways"]) for g in body["games"])
            body["counts"] = {"games": len(fixtures), "told": told, "not": len(fixtures) - told}
            if not fixtures and over in DAYS:
                body["later"] = next((w["over"] for w in windows if w["over"] in DAYS
                                      and w["games"]), None)  # fmt: skip

            def need(make_):
                if picture is None:
                    raise Unsupported(none)
                return make_(asker, picture, what, games, moves, top or TOP)

            body["changing"] = _part(lambda: need(_changing))
            tell("trying results together")
            body["surprising"] = _part(lambda: need(_surprising))
            body["unlikely"] = _part(lambda: need(
                lambda a, p, _what, g, _moves, n: _unlikely(a, p, g, body["games"], n)))  # fmt: skip
            if over not in ("today", "tomorrow", "playoffs"):
                tell("asking what each team does over it")
                body["teams"] = _part(lambda: _teams(asker, over, fixtures))
            if over == "playoffs":
                tell("asking who meets in each round")
                body["rounds"] = _part(lambda: _rounds(asker))
        body["apart"] = [{"horizon": h.key, "what": h.asks, "why": h.rests}
                         for h in Forecast(side.app, side.selection).horizons()
                         if h.status == UNAVAILABLE]  # fmt: skip
        return body

    key = "predictions", future.id, side.selection.id, over, what, top
    known = window(app, side.app.place(side.selection), future.season, over,
                   () if over == "season" else _within(future, over),
                   side.selection if side.said["put_in"] else None)  # fmt: skip
    return {"now": side.said, **app._job(key, make), "trust": known}


# What follows.


def _picked(asker: _Asker, given: str) -> list[str]:
    """Each thing given, one to a line, in words or in the language, in its settled form. The same
    thing twice is one."""
    found: dict[str, str] = {}
    for line in given.splitlines():
        if line := line.strip():
            text = said(asker.rules, line)
            found.setdefault(settled(asker.world, text)[0], text)
    if not found:
        raise ValueError("say what to follow: something that happens, one to a line")
    return list(found.values())


def follow(app, s, given: str, *, at: str | None = None, what: str | None = None,
           days: int | None = None) -> dict:  # fmt: skip
    """What follows from one or more things, as the seasons that have them all go on: every
    team's wins and places, each round, the title, who meets, what it says of other games, and
    which games matter most from there."""
    _numbers(None, days)
    side = _side(app, s, at)
    future = side.future
    what = _event(future, future.competition.ids[0], what)[1]
    first = _Asker(future)
    picked = _picked(first, given)
    event, days = _all_of(picked), 7 if days is None else days

    def make(tell) -> dict:
        tell("finding the seasons that have it")
        asker, (_, holds) = _Asker(future), settled(first.world, event)
        held = future.given(holds)  # Refused where no season has it.
        body = {"given": [asker("chance", x) | {"reads": asker.reads[x]} for x in picked], "event": event, "what": what,
                "days": days, "both": asker("chance", event)}  # fmt: skip
        tell("asking every team's season again")
        groups = []
        for title, words, of in _groups(asker):
            rows = [{"team": t, **asker(*of(t), event)} for t in future.competition.ids]
            rows = [r for r in rows if r["by"]]
            rows.sort(key=lambda r: (-abs(r["by"]), r["team"]))
            groups.append({"key": title, "words": words, "unit": of(future.competition.ids[0])[0],
                           "rows": rows, "clear": sum(r["clear"] for r in rows)})  # fmt: skip
        body["groups"] = groups
        tell("asking who meets")
        body["meetings"] = _part(lambda: _met(asker, held, event))
        tell("asking what it says of other games")
        body["others"] = _part(lambda: _others(asker, held, event, days))
        body["next"] = _part(lambda: _from_there(asker, held, what, days))
        return body

    return {
        "now": side.said,
        **app._job(("follow", future.id, side.selection.id, event, what, days), make),
    }


def _groups(asker: _Asker) -> list[tuple]:
    """Each part of the season, the nearest first, and what is asked of every team in it."""
    keys = list(_asks(asker.future)[asker.future.competition.ids[0]])
    found = [("wins", "Games it wins", lambda t: ("average", f"wins({asker.called(t)})"))]
    for k in sorted(keys, key=lambda k: (k == "champion", k.startswith("reaches "))):
        found.append((k, k, lambda t, k=k: ("chance", asker.outcome(t, k))))
    return found


def _met(asker: _Asker, held, event: str) -> list[dict]:
    """The pairs whose chance to meet after the table it moves most."""
    future = asker.future
    if future.competition.bracket is None:
        raise Unsupported("this competition has no round after its table")
    if future.unresolved >= 1:
        raise Unsupported("a tie leaves the bracket open in every season")
    rows = []
    for r in future.bracket.rounds:
        now, then = future.matchup_matrix(r), held.matchup_matrix(r)
        pairs = _likely({a: {b: abs(then[a][b] - p) for b, p in row.items()}
                         for a, row in now.items()})  # fmt: skip
        rows += [{"round": r, "a": a, "b": b, **asker(
            "chance", f"meets({asker.called(a)}, {asker.called(b)}, {Name(r)})", event)}
            for a, b in pairs]  # fmt: skip
    rows = [r for r in rows if r["by"]]
    return sorted(rows, key=lambda r: (-abs(r["by"]), r["round"], r["a"], r["b"]))[:MEETINGS]


def _ahead(future, days: int) -> list:
    """The games of the next days, from the cutoff, that these seasons play either way."""
    until = future.season.cutoff + timedelta(days=days)
    return [f for f in _within(future, "season") if f.starts is not None and f.starts <= until
            and (f.status == "in_progress" or f.starts > future.season.cutoff)
            and _drawn(future, f)]  # fmt: skip


def _others(asker: _Asker, held, event: str, days: int) -> dict:
    """Games still open in those seasons whose chances it moves clearly, of all looked at."""
    games = _ahead(held, days)
    if not games:
        raise Unsupported("no other game of those days can still go either way")
    rows = [{"game": f.id, "home": f.home, "away": f.away, "starts": stamp(f.starts),
             **asker("chance", asker.result(f, f.home), event)} for f in games]  # fmt: skip
    rows.sort(key=lambda r: (-abs(r["by"]), r["game"]))
    return {"looked": len(games), "rows": [r for r in rows if r["clear"]]}


def _from_there(asker: _Asker, held, what: str, days: int) -> list[dict]:
    """The games that matter most in the seasons that have it, each way with its words."""
    if not held.exact and int((held._share > 0).sum()) < 2 * SEEN:
        raise Unsupported(f"fewer than {2 * SEEN} seasons have it, too few to find in one half "
                          "and tell from the other")  # fmt: skip
    asks, games = _asks(held), _ahead(held, days)
    rows = consequential(held, lambda t: asks[t][what], games, TOP)
    by = {f.id: f for f in games}
    for r in rows:
        for w in r["ways"]:
            w["event"] = asker.result(by[r["game"]], w["winner"])
    return rows


__all__ = ["OVER", "follow", "predictions"]
