"""What moved since an earlier prediction and why, which games to come matter most, and which of
their results do most together.

    from statseye.engine.season.insight import insight

    insight(app, app.select(), at="now")                               # what moved in a day
    insight(app, app.select(), "why", at="now", team="BOS")            # and what moved it
    insight(app, app.select(), "games", at="now")                      # the games that matter most
    insight(app, app.select(), "together", at="now", team="BOS")       # results that go together
    insight(app, app.select(), "asked", at="now", question="chance of first(BOS)")

Each is worked out from simulated seasons alone: those of a prediction that
was published, with ``at``, or of the time selected. Nothing is compared with
what came of it, and nothing here is a grade.

Two predictions of one watch play their seasons from the same random numbers.
So a move between them is told season by season, with the error of that
difference, which is smaller than that of two simulations apart.

A move is unusual by one rule. The games in between are played over ``WAYS``
times, as the earlier prediction had them, and each time the chances are
learned again from how they came out and the season is played again. That says
how far such a stretch of games moves each chance: its ``usual`` move. One is
unusual where it is at least ``LEAST``, more than ``FAR`` times the usual, and
further than any of those times. It says that the results were out of the
ordinary, or that something else moved it, and which by ``parts``: what each
kind of news moved when it was put in. It does not say that anything is wrong.

Of many games, or many pairs of them, the one that comes first is partly the
luckiest. So each is found in one half of the seasons and told from the other,
which had no part in finding it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import timedelta
from math import sqrt

import numpy as np

from ...core import instant, stamp
from ..future import Unsupported
from ..query import Event
from .application import _main, _matchup
from .change import CAUSES, SeasonComparison, explain_changes, replay
from .competition import REGULAR
from .dashboard import SEEN
from .history import _came, _score, called, renamed
from .providers import Law
from .snapshot import Result
from .streams import uniforms

FAR = 3.0
"""Times its usual move that a move is unusual past."""
LEAST = 0.01
"""A smaller move than this is never called unusual: one point."""
WAYS = 40
"""Times the games in between are played over, to say how far such games move a chance."""
WIDTH = 30
"""Pairs kept to look for a third result from."""


# Two sides of a move.


def _outcome(future, id: str) -> np.ndarray | None:
    """1 where the home side won a game, -1 where the away side did, and 0 where neither, as in a
    draw, or a game of a round that was not needed. None where these seasons do not play it."""
    if id in future._place:
        return future._outcome(future._place[id])
    if id not in future._knocked:
        return None
    f = future.season.fixture(id)
    home, away = (future.wins_fixture(id, t).holds(future.columns) for t in f.sides)
    return home.astype(np.int8) - away.astype(np.int8)


def _alike(now, names: Mapping[str, str]):
    """The later seasons with each game under the name the earlier ones have for it, and so by
    the same random numbers as in those."""
    if not names:
        return now
    plan, at = now.plan, lambda id: names.get(id, id)
    return called(now.season, names).simulate(
        now.draws or 1, seed=plan.seed, provider=plan.provider, exact=now.exact,
        live={at(id): law for id, law in plan.live.items()}, play=[at(id) for id in plan.play],
        partial=plan.partial, batch=now._batch, workers=now._workers,
    )  # fmt: skip


def _listing(was, now):
    """The earlier seasons with each game of a later round that has been listed since. They play
    it already, as a game of its series, which is what its random numbers go by: no season comes
    out otherwise. As they were, where it has no place in their bracket."""
    known = {f.id for f in was.season.fixtures}
    new = [replace(f, status="upcoming", result=None) for f in now.season.fixtures
           if f.id not in known and f.stage != REGULAR and None not in f.sides]  # fmt: skip
    if not new or was.plan.bracket is None:
        return was
    try:
        made = replay(was, replace(was.season, fixtures=(*was.season.fixtures, *new)))
    except (Unsupported, ValueError):
        return was
    same = all(np.array_equal(made._held[k], was._held[k]) for k in ("winner", "won_by"))
    return made if same else was


def came(was, now) -> list[dict]:
    """What came in between two seasons of one competition, the earliest first: each result, with
    the chance it had in the earlier seasons, and each game under way since. The chance of a game
    of the table is the one those seasons were played with, or the one over all the strengths they
    drew from, as wherever one game is asked of."""
    from .ask import _played

    found = [(kind, old, x) for kind, old, x in _came(was.season.fixtures, now.season.fixtures)]
    known = {f.id: f for f in was.season.fixtures}
    found += [("under way", known.get(f.id), f) for f in now.season.fixtures
              if f.status == "in_progress"]  # fmt: skip
    rows = []
    for kind, old, x in found:
        g, chance, why = x or old, None, None
        if kind not in ("result", "under way"):
            why = f"it was {kind}, which no season simulated before it has"
        elif (outcome := _outcome(was, g.id)) is None:
            why = "the earlier seasons do not play it"
        elif kind == "result":
            won = x.result.winner
            way = (g.id, frozenset({g.home, g.away} if not won else {g.home if won > 0 else g.away}),
                   bool(won))  # fmt: skip
            chance = _played(was, way)
            if chance is None:
                chance = float(was._share[outcome == won].sum())
        rows.append({"game": g.id, "kind": kind, "home": g.home, "away": g.away,
                     "starts": g.starts and stamp(g.starts), "result": _score(x),
                     "was": _score(old), "chance": chance, "why": why})  # fmt: skip
    return rows


def _scored(was, f, winner: int, draw: int) -> Result:
    """A result with a score, where only the winner was drawn, as in a round after the table: one
    by which that side wins, as often as the game's own chances have it."""
    law = was.provider.law(_matchup(was.season, f))
    if not isinstance(law, Law) or law.margin is None:
        return Result(winner)
    c, here = was.competition, np.flatnonzero(law.winner == winner)
    (u,) = uniforms(was.seed, (c.sport, c.key, c.season), f.id, "score played over", draw, 1)
    order = np.cumsum(law.chance[here])
    k = here[min(int(np.searchsorted(order, u * order[-1])), len(here) - 1)]
    gap = int(law.margin[k])
    if law.home is not None:
        return Result(winner, int(law.home[k]), int(law.home[k]) - gap)
    return Result(winner, max(gap, 0), max(-gap, 0))  # A margin is all there is.


def _ended(was, draw: int, games: list[str]) -> dict:
    """How some games came out in one of the earlier seasons, each as a settled fixture."""
    told = {} if was.exact else {f.id: f for f in was.path(draw).season.fixtures}
    found = {}
    for id in games:
        f, winner = told.get(id), int(_outcome(was, id)[draw])
        if f is None or f.status != "settled":
            if not winner and id not in was._place:
                continue  # Its series was over before it.
            f = was.season.fixture(id)
            f = replace(f, status="settled", result=_scored(was, f, winner, draw),
                        basis="hypothetical")  # fmt: skip
        found[id] = f
    return found


def usual(was, now, learn, asks: Mapping, results: list[dict], tell=lambda text: None) -> tuple:
    """How far the games in between move each of some chances, over ``WAYS`` ways they may go: the
    root of the mean square of its moves, and the furthest. None and why where it cannot be told.

    Each way is one of the earlier seasons', taken evenly over them. ``learn`` makes the chances
    from a season, as the two sides' own were; where it can make them nearly and faster, it does,
    for both sides of every move here. A game still on is played to its end, so this says too
    much there and not too little."""
    games = [r["game"] for r in results if r["kind"] in ("result", "under way")]
    lost = [r for r in results if r["game"] in games and r["why"]]
    if lost:
        return None, (f"{len(lost)} of the games in between {'is' if len(lost) == 1 else 'are'} not "
                      f"to be played over: {lost[0]['why']}")  # fmt: skip
    if not games:
        return dict.fromkeys(asks, (0.0, 0.0)), None
    if learn(was.season).id != was.provider.id:
        return None, "the earlier chances were not learned from the season's results alone"
    near = lambda season: p.near() if hasattr(p := learn(season), "near") else p  # noqa: E731
    order = np.cumsum(was._share)
    draws = np.searchsorted(order, (np.arange(WAYS) + 0.5) / WAYS * order[-1])
    moves = {k: [] for k in asks}
    held: dict[tuple, dict] = {}
    try:
        base = replay(was, was.season, provider=near(was.season))
        before = {k: base.estimate(e).probability for k, e in asks.items()}
        for n, draw in enumerate(draws):
            tell(f"playing the games in between over, {n + 1} of {WAYS}")
            ended = _ended(was, int(draw), games)
            key = tuple((id, f.result) for id, f in ended.items())
            if key not in held:
                season = replace(
                    was.season, cutoff=now.season.cutoff,
                    fixtures=tuple(ended.get(f.id, f) for f in was.season.fixtures),
                )  # fmt: skip
                made = replay(was, season, provider=near(season))
                held[key] = {k: made.estimate(e).probability for k, e in asks.items()}
            for k, then in held[key].items():
                moves[k].append(then - before[k])
    except Unsupported as why:
        return None, f"the games in between cannot be played over: {why}"
    return {k: (sqrt(sum(x * x for x in v) / len(v)), max(map(abs, v)))
            for k, v in moves.items()}, None  # fmt: skip


KINDS = {
    "revisions": "a result that was corrected or withdrawn",
    "results": "the results themselves",
    "points": "points that were taken away or given",
    "schedule": "changes to the schedule",
    "rosters": "changes to the rosters",
    "live": "games that are under way",
    "provider": "the teams' chances, worked out again",
}


def moves(was, now, asks: Mapping[tuple, Event], learn,
          tell=lambda text: None) -> tuple[list[dict], list[dict], str | None]:  # fmt: skip
    """How far each of some chances moved between two futures, what moved it by kind of news, how
    far it usually would have, and whether it is unusual, the largest first; what came in
    between; and why no usual move can be told, where none can."""
    pair, names = SeasonComparison(was, now), renamed(was.season, now.season)
    later, alike = {old: new for new, old in names.items()}, _alike(now, names)
    before = _listing(was, alike)
    results = came(before, alike)
    tell("putting in each kind of news and playing the season again")
    try:
        told = explain_changes(was, alike, asks)
    except Unsupported:
        told = {}
    most, why = usual(before, alike, learn, asks, results, tell)
    rows = []
    for (team, what), event in asks.items():
        x = pair.probability(event)
        parts = [{"kind": k, "words": KINDS[k], "news": told[team, what].news[k], "by": by}
                 for k, by in _parts(told.get((team, what)))]  # fmt: skip
        row = {"team": team, "what": what, "was": x.before, "now": x.after, "by": x.delta,
               "error": x.standard_error, "clear": _clear(x.delta, x.standard_error),
               "parts": parts, "left": x.delta - sum(p["by"] for p in parts) if parts else None,
               "usual": None, "most": None, "times": None, "unusual": None,
               "because": None}  # fmt: skip
        if most is not None:
            size, far = most[team, what]
            bar = max(size, x.standard_error)
            odd = abs(x.delta) >= LEAST and abs(x.delta) > max(FAR * bar, far)
            row |= {"usual": size, "most": far, "times": abs(x.delta) / bar if bar else None,
                    "unusual": odd, "because": parts[0]["words"] if odd and parts else None}  # fmt: skip
        rows.append(row)
    rows.sort(key=lambda r: (-abs(r["by"]), r["team"], r["what"]))
    return [r | {"game": later.get(r["game"], r["game"])} for r in results], rows, why


def kinds(was, now, asks: Mapping) -> tuple[list[dict], dict]:
    """What came in between two futures, and of each of some chances, or of the averages of some
    amounts, how far it moved and what moved it, by kind of news. It is ``moves`` without how far
    each would usually have moved, which takes the games in between to be played over many times."""
    pair, names = SeasonComparison(was, now), renamed(was.season, now.season)
    later, alike = {old: new for new, old in names.items()}, _alike(now, names)
    before = _listing(was, alike)
    results = came(before, alike)
    try:
        told = explain_changes(before, alike, asks)
    except Unsupported:
        told = {}
    rows = {}
    for key, target in asks.items():
        x = pair.probability(target) if isinstance(target, Event) else pair.mean(target)
        parts = [{"kind": k, "words": KINDS[k], "news": told[key].news[k], "by": by}
                 for k, by in _parts(told.get(key))]  # fmt: skip
        rows[key] = {"was": x.before, "now": x.after, "by": x.delta, "error": x.standard_error,
                     "clear": _clear(x.delta, x.standard_error), "parts": parts,
                     "left": x.delta - sum(p["by"] for p in parts) if parts else None}  # fmt: skip
    return [r | {"game": later.get(r["game"], r["game"])} for r in results], rows


def _parts(told) -> list[tuple[str, float]]:
    """What each kind of news, or each game, moved: the mean of the two orders. Largest first."""
    if told is None:
        return []
    found = {k: (told.forward[k] + told.backward[k]) / 2 for k in told.forward}
    return sorted(found.items(), key=lambda kv: (-abs(kv[1]), kv[0]))


def _clear(by: float, error: float) -> bool:
    return abs(by) > 3 * error + 1e-12


def explained(was, now, event: Event, results: list[dict]) -> dict:
    """Why a chance moved: each kind of news, and each game's, put into the earlier season in its
    turn and all of it played again, in two orders. See ``change.explain_changes``. ``left`` is
    what they leave: a game that changed its name in between is played by other random numbers."""
    names = renamed(was.season, now.season)
    later, alike = {old: new for new, old in names.items()}, _alike(now, names)
    known = {r["game"]: r for r in results}
    x = SeasonComparison(was, now).probability(event)
    blank = dict.fromkeys(("kind", "home", "away", "starts", "result", "words", "chance"))

    def of(k: str) -> dict:
        if k in CAUSES:
            return {"game": None, **blank, "kind": k, "words": KINDS[k]}
        f = next(f for s in (alike.season, was.season) for f in s.fixtures if f.id == k)
        id = later.get(k, k)
        r = known.get(id) or {"kind": "schedule"}
        return {"game": id, **blank, "home": f.home, "away": f.away,
                "starts": f.starts and stamp(f.starts), "kind": r["kind"],
                "result": r.get("result"), "chance": r.get("chance")}  # fmt: skip

    body = {"from": x.before, "to": x.after, "by": x.delta, "error": x.standard_error,
            "clear": _clear(x.delta, x.standard_error), "renamed": len(names), "kinds": None,
            "parts": None, "left": None, "orders_apart": None, "untold": None}  # fmt: skip
    for name, by, row in (("kinds", "kind", lambda k: {"kind": k, "words": KINDS[k]}),
                          ("parts", "game", of)):  # fmt: skip
        try:
            told = explain_changes(was, alike, {None: event}, by=by)[None]
        except Unsupported as why:
            # Half of the news can make a season nobody could play.
            body["untold"] = str(why)
            continue
        parts = _parts(told)
        body[name] = [{**row(k), "by": moved, "orders": [told.forward[k], told.backward[k]]}
                      for k, moved in parts]  # fmt: skip
        body |= {"left": x.delta - sum(moved for _, moved in parts),
                 "orders_apart": told.order_dependence}  # fmt: skip
    return body


# The games to come.


def _halves(future, open_: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The seasons to find in and those to tell from, by their share: two halves, or where every
    way is followed all of them twice, as there is no luck in it."""
    share = np.where(open_, 0.0, future._share)
    if future.exact:
        return share, share
    rows = np.flatnonzero(share > 0)
    if len(rows) < 4:
        raise Unsupported("too few seasons are left to find anything in")
    first, second = np.zeros_like(share), np.zeros_like(share)
    first[rows[::2]], second[rows[1::2]] = 1.0, 1.0
    return first, second


def _ways(future, games: list) -> tuple[np.ndarray, list[tuple]]:
    """Each way each game can go as a column of the seasons, and which each is."""
    columns, names = [], []
    for f in games:
        outcome = _outcome(future, f.id)
        for way, winner in ((1, f.home), (0, None), (-1, f.away)):
            if way or (outcome == 0).any():
                columns.append(outcome == way)
                names.append((f, winner))
    return np.array(columns, float).T.reshape(future.rows, len(names)), names


def coming(future, days: int) -> list:
    """The games that start in the next days and those under way, as the simulated seasons play
    them: of the table, and of a round whose sides are known. One whose result is certain, as
    where it was put in, is left out: there is nothing to learn from it."""
    if type(days) is not int or not 1 <= days <= 366:
        raise ValueError("days is a whole number, from 1 to 366")
    now, until = future.season.cutoff, future.season.cutoff + timedelta(days=days)
    found = [f for f in future.season.fixtures
             if f.remaining and (f.id in future._place or f.id in future._knocked)
             and f.starts is not None and f.starts <= until
             and (f.status == "in_progress" or f.starts > now)]  # fmt: skip
    played = future._share > 0
    found = [f for f in found if len(np.unique(_outcome(future, f.id)[played])) > 1]
    return sorted(found, key=lambda f: (f.starts, f.id))


def consequential(future, ask: Callable[[str], Event], games: list, top: int = 10) -> list[dict]:
    """Games to come by how much of a chance changes hands between all teams on learning their
    result, on average over how it may go: of the title, the part of one title.

    Which teams each result raises is found in one half of the seasons, and how far it moves them
    is told from the other. So a game that says nothing comes out about nothing, and not ahead by
    the luck of many teams. The teams named with each are told from every season, as ``stakes``
    tells them."""
    if not games:
        raise Unsupported("no game that these seasons play starts in those days")
    events = {t: ask(t) for t in future.competition.ids}
    open_ = np.zeros(future.rows, bool)
    for e in events.values():
        open_ |= future._unknown(e.needs)
    first, second = _halves(future, open_)
    y = np.array([e.holds(future.columns) for e in events.values()], float).T
    x, names = _ways(future, games)

    def apart(share):
        w = share / share.sum()
        return w, x - w @ x, y - w @ y

    w, a, b = apart(first)
    raised = np.sign((a * w[:, None]).T @ b)
    w, a, b = apart(second)
    each = a * (b @ raised.T)
    index: dict[str, int] = {}
    for f, _ in names:
        index.setdefault(f.id, len(index))
    of = np.array([index[f.id] for f, _ in names])
    rows = []
    for k, f in enumerate(games):
        told = each[:, of == k].sum(1) / 2
        moved = float(w @ told)
        error = 0.0 if future.exact else sqrt(float(w**2 @ (told - moved) ** 2))
        rows.append({"game": f.id, "home": f.home, "away": f.away, "starts": stamp(f.starts),
                     "table": f.id in future._place, "moves": moved, "error": error,
                     "clear": _clear(moved, error)})  # fmt: skip
    rows.sort(key=lambda r: (-r["moves"], r["starts"], r["game"]))
    rows = rows[:top]
    share = np.where(open_, 0.0, future._share)
    share = share / share.sum()
    base = share @ y
    for r in rows:
        here = [(x[:, k], names[k][1]) for k in np.flatnonzero(of == index[r["game"]])]
        ways = [(float(share @ c), (share * c) @ y, winner) for c, winner in here]
        by = sum(np.abs(hits - p * base) for p, hits, _ in ways)
        r["ways"] = [{"winner": winner, "chance": p} for p, _, winner in ways]
        r["teams"] = [{"team": t, "now": float(base[i]), "by": float(by[i]),
                       "then": [float(hits[i] / p) if p else None for p, hits, _ in ways]}
                      for i, t in sorted(enumerate(events), key=lambda k: (-by[k[0]], k[1]))[:3]]  # fmt: skip
    return rows


def combined(future, event: Event, games: list, size: int = 2, top: int = 3) -> dict:
    """Results to come that, all learned, raise a chance the most, and those that lower it most;
    and for pairs, the ones that do together what neither does alone.

    Found in one half of the seasons, among combinations at least ``SEEN`` of them have, by how
    far each moves the chance past three times the error that sampling alone would give. Told
    from the other half. Each result is listed once in a list."""
    if size not in (2, 3):
        raise ValueError("a combination is of 2 results or 3")
    if len(games) < size:
        raise Unsupported(f"fewer than {size} games that these seasons play start in those days")
    first, second = _halves(future, future._unknown(event.needs))
    x, names = _ways(future, games)
    hit = event.holds(future.columns).astype(float)
    least = 0.0 if future.exact else SEEN
    base = float(first @ hit / first.sum())
    wide = sqrt(base * (1 - base))

    def counted(left):
        """Of the seasons that have each of some sets of results and each further one, how many
        there are, and the chance in them."""
        seen = (left * first[:, None]).T @ x
        hits = (left * (first * hit)[:, None]).T @ x
        with np.errstate(invalid="ignore", divide="ignore"):
            return seen, hits / seen

    of = np.array([games.index(f) for f, _ in names])
    ones, alone = counted(np.ones((future.rows, 1)))
    ones, alone = ones[0], alone[0]
    seen, then = counted(x)
    ok = (seen > 0) & (seen >= least) & (of[:, None] < of[None, :])
    bar = 0.0 if future.exact else 3 * wide
    with np.errstate(invalid="ignore", divide="ignore"):
        past = bar / np.sqrt(seen)
        found = {"raise": then - base - past, "lower": base - then - past}
        # What the two do past what each does alone, added. Its luck is that of four counts.
        more = np.abs(then - alone[:, None] - alone[None, :] + base)
        luck = bar * np.sqrt(1 / seen + 1 / ones[:, None] + 1 / ones[None, :] + 1 / first.sum())
        found["beyond"] = more - luck
    lists: dict[str, list[tuple[float, tuple[int, ...]]]] = {}
    for name, score in found.items():
        score = np.where(ok, score, -np.inf)
        best = np.argsort(-score, axis=None, kind="stable")[: max(WIDTH, 50 * top)]
        lists[name] = [(float(score.flat[k]), tuple(map(int, np.unravel_index(k, score.shape))))
                       for k in best if score.flat[k] > 0]  # fmt: skip
    if size == 3:
        for name, sign in (("raise", 1), ("lower", -1)):
            grown: dict[tuple, float] = {}
            held = [p for _, p in lists[name][:WIDTH]]
            if held:
                three, then3 = counted(np.array([x[:, i] * x[:, j] for i, j in held]).T)
                for (i, j), n, t in zip(held, three, then3, strict=True):
                    for k in np.flatnonzero((n > 0) & (n >= least) & (of != of[i]) & (of != of[j])):
                        score = sign * (t[k] - base) - bar / sqrt(n[k])
                        if score > 0:
                            grown[tuple(sorted((i, j, int(k))))] = float(score)
            lists[name] = sorted(((s, p) for p, s in grown.items()), key=lambda r: (-r[0], r[1]))
        lists.pop("beyond")
    told = {}
    for name, rows in lists.items():
        used: set[int] = set()
        told[name] = []
        for _, picked in rows:
            if len(told[name]) < top and not used & {int(of[k]) for k in picked}:
                used |= {int(of[k]) for k in picked}
                told[name].append(_told(future, second, hit, x, picked, names))
    return {"size": size, "games": len(games), "base": float(second @ hit / second.sum()), **told}


def _told(future, share, hit, x, picked, names) -> dict:
    """One combination, from the seasons that had no part in finding it."""
    w = share / share.sum()
    base = float(w @ hit)

    def mean(inside):
        n = float(w @ inside)
        if not n:
            return None, n, np.zeros(len(w))
        then = float(w @ (inside * hit)) / n
        return then, n, inside * (hit - then) / n * w - (hit - base) * w

    both = np.prod(x[:, list(picked)], axis=1)
    then, n, pull = mean(both)
    error = lambda p: 0.0 if future.exact else sqrt(float((p**2).sum()))  # noqa: E731
    singles = [mean(x[:, k]) for k in picked]
    row = {"results": [{"game": names[k][0].id, "home": names[k][0].home, "away": names[k][0].away,
                        "starts": stamp(names[k][0].starts), "winner": names[k][1], "then": s[0],
                        "table": names[k][0].stage == REGULAR}
                       for k, s in zip(picked, singles, strict=True)],
           "chance": n, "seasons": None if future.exact else round(float(share @ both)),
           "then": then, "by": None, "error": None, "clear": False, "added": None, "beyond": None,
           "beyond_error": None, "beyond_clear": False}  # fmt: skip
    if then is None or any(s[0] is None for s in singles):
        return row
    added = base + sum(s[0] - base for s in singles)
    past = error(pull - sum(s[2] for s in singles))
    return row | {"by": then - base, "error": error(pull), "clear": _clear(then - base, error(pull)),
                  "added": added, "beyond": then - added, "beyond_error": past,
                  "beyond_clear": _clear(then - added, past)}  # fmt: skip


# As the application serves it.

ASKED = {
    "moved": "What moved, and what of it is unusual",
    "why": "Why a team's chance moved",
    "games": "The games to come that matter most",
    "together": "Results to come that do most together",
    "asked": "One question, then and now",
}


@dataclass(frozen=True)
class _Side:
    future: object
    said: dict
    learn: Callable
    """Makes the chances from a season, as this side's own were."""
    app: object = None
    selection: object = None
    """Where the seasons are from: for a published prediction, what it was read from."""


def _side(app, s, at: str | None) -> _Side:
    """The seasons to work from: a published prediction's with a time, or the selection's."""
    if at is not None:
        from .published import seasons

        held = seasons(app, s, None if at == "now" else at)
        told = {k: held.to_dict()[k] for k in ("name", "latest", "cutoff", "simulation")}
        told["put_in"] = None
        return _Side(held.future, {"published": held.record["available"], **told},
                     held.app.place(held.selection).chances, held.app, held.selection)  # fmt: skip
    world = app.world(s)
    if world.before is None:
        raise Unsupported(world.refused)
    future = world.future  # With what was put in, where anything was: ``insight`` says where.
    return _Side(future, {"published": None, "name": None, "cutoff": stamp(s.cutoff),
                          "simulation": future.id, "put_in": s.scenario.to_dict() if
                          world.changed else None}, app.place(s).chances, app, s)  # fmt: skip


def _earlier(app, s, now: _Side, since: str | None, back: int | None) -> _Side:
    """The side to set it against: at a time, or some days before."""
    if since is not None and back is not None:
        raise ValueError("give a time before, or how many days back, and not both")
    back = 1 if back is None else back
    if type(back) is not int or not 1 <= back <= 366:
        raise ValueError("back is a whole number of days, from 1 to 366")
    published = now.said["published"]
    end = instant(published or now.said["cutoff"])
    want = instant(since) if since is not None else end - timedelta(days=back)
    if want >= end:
        raise ValueError("what it is set against must be earlier")
    if published is None:
        return _side(app, app.select({"sport": s.sport, "competition": s.competition,
                                      "cutoff": stamp(want), "draws": s.draws, "seed": s.seed}),
                     None)  # fmt: skip
    from .published import before

    then = before(app, s, want, now.said["name"])
    if then is None:
        raise Unsupported("no earlier prediction simulated the season")
    return _side(app, s, then)


def insight(app, s, of: str = "moved", *, at: str | None = None, since: str | None = None,
            back: int | None = None, team: str | None = None, what: str | None = None,
            question: str | None = None, days: int | None = None, size: int | None = None,
            top: int | None = None) -> dict:  # fmt: skip
    """One of ``ASKED``, with the simulated seasons it was worked out from."""
    if of not in ASKED:
        raise KeyError(f"there is no insight called {of!r}. These are: {', '.join(ASKED)}")
    takes = {"moved": ("since", "back", "top"), "why": ("since", "back", "team", "what"),
             "games": ("days", "what", "top"), "together": ("days", "team", "what", "size", "top"),
             "asked": ("since", "back", "question")}[of]  # fmt: skip
    given = {"since": since, "back": back, "team": team, "what": what, "question": question,
             "days": days, "size": size, "top": top}  # fmt: skip
    if extra := [k for k, v in given.items() if v is not None and k not in takes]:
        raise ValueError(f"{of} takes no {', '.join(extra)}. It takes {', '.join(takes)}")
    if top is not None and (type(top) is not int or not 1 <= top <= 100):
        raise ValueError("top is a whole number, from 1 to 100")
    for k in ("team", "question"):
        if k in takes and not given[k]:
            raise ValueError(f"{of} needs a {k}")
    if "since" in takes and at is None and (s.scenario or s.turned):
        raise Unsupported(f"{ASKED[of].lower()}: this sets two times side by side, each as it was "
                          "known then, and what was put in is no part of either. Take it out of "
                          "the selection; or ask the question under Ask, which sets the season "
                          "with it beside the season as it was")  # fmt: skip
    now = _side(app, s, at)
    was = _earlier(app, s, now, since, back) if "since" in takes else None
    body = {"of": of, "words": ASKED[of], "now": now.said, "was": was and was.said}

    def all_():
        """How every team's main chances moved, worked out once for all who ask."""
        name = "insight moves", was.future.id, now.future.id
        return app._job(name, lambda tell: _all(was.future, now.future, was.learn, tell))

    key = ("insight", of, now.future.id, was and was.future.id,
           *(given[k] for k in ("team", "what", "question", "days", "size", "top")))  # fmt: skip
    return body | app._job(key, lambda tell: _MAKE[of](
        tell, was and was.future, now.future, all=all_, team=team, what=what, question=question,
        days=7 if days is None else days, size=size or 2, top=top))  # fmt: skip


def _asks(future) -> dict[str, dict[str, Event]]:
    from .dashboard import _asked

    return {t: _asked(future, t) for t in future.competition.ids}


def _event(future, team: str, what: str | None) -> tuple[str, str, Event]:
    id = future.team(team).id
    known = _asks(future)[id]
    what = what or _main(future)[0]
    if what not in known:
        raise KeyError(f"{what!r} is nothing a team's chance is told of here. These are: "
                       f"{', '.join(known)}")  # fmt: skip
    return id, what, known[what]


def _all(was, now, learn, tell) -> tuple:
    asks = {(t, w): known[w] for t, known in _asks(now).items() for w in _main(now)}
    return moves(was, now, asks, learn, tell)


def _moved(tell, was, now, *, all, top, **_) -> dict:
    results, rows, why = all()
    return {"results": results, "moves": rows if top is None else rows[:top], "why": why,
            "unusual": [r for r in rows if r["unusual"]],
            "rule": {"times": FAR, "least": LEAST, "ways": WAYS}}  # fmt: skip


def _why(tell, was, now, *, all, team, what, **_) -> dict:
    id, what, event = _event(now, team, what)
    results, rows, why = all()
    row = next((r for r in rows if (r["team"], r["what"]) == (id, what)), None)
    if row is None:
        raise KeyError(
            f"a move is told of these: {', '.join(dict.fromkeys(r['what'] for r in rows))}"
        )
    tell("putting in each game's news and playing the season again")
    return {"team": id, "what": what, "move": row, "why": why, "results": results,
            **explained(was, now, event, results)}  # fmt: skip


def _games(tell, was, now, *, what, days, top, **_) -> dict:
    tell("setting each game to come against every team")
    asks = _asks(now)
    what = _event(now, now.competition.ids[0], what)[1]
    found = coming(now, days)
    return {"what": what, "days": days, "count": len(found),
            "games": consequential(now, lambda t: asks[t][what], found, top or 10)}  # fmt: skip


def _together(tell, was, now, *, team, what, days, size, top, **_) -> dict:
    tell("trying every combination of results to come")
    id, what, event = _event(now, team, what)
    found = combined(now, event, coming(now, days), size, top or 3)
    name = now.competition.team(id).name
    for rows in (found[k] for k in ("raise", "lower", "beyond") if k in found):
        for r in rows:
            r["asked"] = _question(now, id, name, what, r["results"])
    return {"team": id, "what": what, "days": days, "now_at": now.estimate(event).probability,
            **found}  # fmt: skip


def _question(future, team: str, name: str, what: str, results: list[dict]) -> str | None:
    """The same in the language of questions, where it has the words for it."""
    from .ask import Name

    called = lambda t: str(Name(future.competition.team(t).name if t.isdigit() else t))  # noqa: E731
    if what != "champion" or any(r["winner"] is None for r in results):
        return None
    given = " and ".join(f"beats({called(r['winner'])}, {Name(r['game'])})" for r in results)
    return f"chance of champion({called(team)}) given {given}"


def _then_and_now(tell, was, now, *, question, **_) -> dict:
    from .ask import World, against

    tell("asking both")
    return against(World(future=was), World(future=now), question,
                   renamed(was.season, now.season))  # fmt: skip


_MAKE = {"moved": _moved, "why": _why, "games": _games, "together": _together,
         "asked": _then_and_now}  # fmt: skip

__all__ = ["ASKED", "came", "combined", "coming", "consequential", "explained", "insight", "kinds", "moves",
           "usual"]  # fmt: skip
