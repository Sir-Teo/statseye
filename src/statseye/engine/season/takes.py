"""What it would take: results of the games left that, put in together, bring a chance up to a level.

    from statseye.engine.season.takes import takes

    den = future.team("DEN")
    takes(future, den.makes_playoffs, 0.80)                  # to a chance of 80%
    f.takes("playoffs(DEN)", back=1)                         # back to where it was a day before

The results are found in half of the simulated seasons, the even-numbered
ones: at each step, of every way each game left can go, the one that
raises the chance most for how unlikely it is, among the seasons with the
results already chosen. A way is taken only where it raises the chance by
more than two standard errors: those of the gap between the seasons in
which it came about and those in which it did not. That is a
stated rule, so the combination is one way there, not the only one, and
not proved the likeliest. Where every season puts the chance below the
level, at least one way is looked for, even where the search's half
alone is above it by luck. Where none is taken it says whether none
raised it by more than chance alone, or some did in too few seasons to
tell.

Then the combination is put in and every season is played again from its
own random numbers. What is said of it is said from the other half, which
the search never looked at, so the search's luck is not in it: the chance
once the results are put in, and how far that moves it from now, season
by season. Where every way the season can go is counted there is no luck
to keep apart: all of them are searched, and the chances before and after
are exact.

Where each season draws its own strengths, a result chosen in the seasons
is also news of how strong a side is. What is said after is of the
results alone.
"""

from math import log, sqrt

import numpy as np

from ..future import Unsupported

MOST = 6
"""Results put together at most."""
FLOOR = 200
"""Seasons a way must be found in before it is chosen."""
Z = 2.0
"""How many standard errors a way must raise the chance by, where seasons are sampled."""
RULE = ("in the even-numbered seasons, at each step, of every way each game left can go, the one "
        "that raises the chance most for how unlikely it is, among the seasons with the results "
        "already chosen")  # fmt: skip


def takes(future, target, level: float, *, games=None, most: int = MOST, floor: int = FLOOR):
    """Results of the games left that, put in together, bring the chance of ``target`` to
    ``level``, each with its own chance, and the chance once all are put in and played again."""
    from .questions import _open, _put

    if future.conditions:
        raise Unsupported("put results into the whole sample, before any condition")
    if not 0 < level <= 1:
        raise ValueError("a level is a chance above 0 and at most 1")
    now = future.estimate(target)
    body = {"level": level, "now": _said(now.probability, now.standard_error), "rule": RULE,
            "steps": [], "combination": None, "after": None, "before": None, "moved": None,
            "seasons": None,
            "reached": now.probability >= level, "why": None, "kind": "intervention"}  # fmt: skip
    if body["reached"]:
        return body | {"why": "it is there already, so nothing need be put in"}
    plan, season = future.plan, future.season
    named = None if games is None else set(games)
    open_ = [k for k, g in enumerate(plan.games)
             if (named is None or g.id in named) and _open(future, season.fixture(g.id))]  # fmt: skip
    if named is not None and (unknown := named - {plan.games[k].id for k in open_}):
        raise Unsupported(f"{min(unknown)} is not a game of the table still to come between two "
                          "known sides")  # fmt: skip
    share, exact = future._share, future.exact
    known = (share > 0) & ~future._unknown(target.needs)
    half = np.arange(future.rows) % 2
    search, said = (known, known) if exact else (known & (half == 0), known & (half == 1))
    hit = target.holds(future.columns)
    ways = (1, -1, 0) if future.competition.draws else (1, -1)
    chosen, kept, at = [], search, _weighted(share, hit, search)
    first, thin = at, 0
    # Every season puts it below the level, so at least one way is looked for, even where the
    # search's half alone is at the level by luck.
    while len(chosen) < most and (at < level or not chosen):
        best, thin = _best(future, open_, chosen, kept, share, hit, at, floor, ways, exact)
        if best is None:
            break
        k, way, here, p, then = best
        g = plan.games[k]
        chosen.append((k, way))
        body["steps"].append({"game": g.id, "home": g.home, "away": g.away,
                              "starts": g.starts and g.starts.isoformat(),
                              "result": _result(g, way), "chance": float(p),
                              "then": float(then)})  # fmt: skip
        kept, at = here, then
    if not chosen:
        why = "no way a game left can go raises it by more than chance alone"
        if first >= level:
            why += (f": in the half of the seasons searched it is at {first:.1%} already, while in "
                    f"all of them it is at {now.probability:.1%}, below the level, and the two "
                    "differ by chance")  # fmt: skip
        return body | {"why": why + _thin(thin, floor)}
    put = {plan.games[k].id: None if way == 0 else _result(plan.games[k], way)
           for k, way in chosen}  # fmt: skip
    after = _put(future, season.scenario(force=put))
    every = share > 0
    for k, way in chosen:
        every &= future._outcome(k) == way
    if exact:
        # Every way is counted both times, but the ways themselves differ: nothing is paired.
        a = after.estimate(target).probability
        then, before = _said(a, 0.0), body["now"]
        moved, rows = {"by": a - before["chance"], "error": 0.0}, known
    else:
        rows = said & (after._share > 0) & ~after._unknown(target.needs)
        then, before, moved = _paired(after._share, target.holds(after.columns), hit, rows)
    body |= {"combination": _share(share, every, exact), "after": then, "before": before,
             "moved": moved, "seasons": int(rows.sum()), "reached": then["chance"] >= level}  # fmt: skip
    if not body["reached"]:
        if at >= level:
            body["why"] = ("the seasons in which these came about reach it, but put in and played "
                           "again, the seasons the search did not look at do not")  # fmt: skip
        elif len(chosen) == most:
            body["why"] = f"{most} results are put together at most, and these fall short"
        else:
            body["why"] = ("no further way a game left can go raises it by more than chance alone"
                           + _thin(thin, floor))  # fmt: skip
    if plan.drawn:
        body["note"] = ("each season draws its own strengths, so a result chosen in the seasons "
                        "is also news of how strong a side is. What is said after is of the "
                        "results alone")  # fmt: skip
    return body


def _best(future, open_, chosen, kept, share, hit, at, floor, ways, exact):
    """The way a game can go that raises the chance most for how unlikely it is, or None, and
    how many ways raise it but came about in too few seasons to be weighed."""
    taken = {k for k, _ in chosen}
    total, best, score, thin = share[kept].sum(), None, None, 0
    for k in open_:
        if k in taken:
            continue
        out = future._outcome(k)
        for way in ways:
            here = kept & (out == way)
            n = int(here.sum())
            if n == 0:
                continue
            weight = share[here].sum()
            then = _chance(float(share[here] @ hit[here]) / weight)
            if not exact and n < floor:
                thin += then > at
                continue
            p = weight / total
            if then <= at or (not exact and then - at <= Z * _error(share, hit, kept, here, p)):
                continue
            # Where two raise it as much for how unlikely they are: the earlier game, home first.
            key = ((then - at) / max(-log(p), 1e-12), -k, way)
            if score is None or key > score:
                best, score = (k, way, here, float(p), then), key
    return best, thin


def _thin(thin: int, floor: int) -> str:
    if not thin:
        return ""
    ways = "way raises" if thin == 1 else "ways raise"
    return (f"; {thin} {ways} it, but each came about in fewer than {floor} of the seasons "
            "searched, too few to tell from chance")  # fmt: skip


def _error(share, hit, kept, here, p) -> float:
    """The sampling error of how far a way raises the chance: (1 - p) times the gap between the
    seasons in which it came about and those in which it did not."""
    rest = kept & ~here
    n, m = int(here.sum()), int(rest.sum())
    if m == 0:
        return float("inf")
    one, two = _weighted(share, hit, here), _weighted(share, hit, rest)
    return (1 - p) * sqrt(one * (1 - one) / n + two * (1 - two) / m)


def _paired(share, after, before, rows) -> tuple[dict, dict, dict]:
    """The chance after, the chance now, and how far it moved, over the same seasons."""
    w = share[rows] / share[rows].sum()
    a, b = after[rows].astype(float), before[rows].astype(float)
    n = 1 / float((w**2).sum())
    pa, pb, d = _chance(float(w @ a)), _chance(float(w @ b)), float(w @ (a - b))
    spread = float(w @ (a - b - d) ** 2)
    error = lambda p: sqrt(p * (1 - p) / n)  # noqa: E731
    return _said(pa, error(pa)), _said(pb, error(pb)), {"by": d, "error": sqrt(spread / n)}


def _weighted(share, hit, kept) -> float:
    return _chance(float(share[kept] @ hit[kept]) / float(share[kept].sum()))


def _chance(x: float) -> float:
    """A weighted share, kept between 0 and 1 where adding up the weights went a little past."""
    return min(max(x, 0.0), 1.0)


def _result(game, way: int) -> str | None:
    return {1: game.home, -1: game.away, 0: None}[way]


def _said(chance: float, error: float) -> dict:
    return {"chance": chance, "error": error}


def _share(share, held, exact: bool) -> dict:
    """How often all of the results come about in the seasons, with its sampling error: none
    where every way was counted."""
    some = share[share > 0]
    p = _chance(float(share[held].sum() / some.sum()))
    n = float(some.sum() ** 2 / (some**2).sum())
    return {"chance": p, "error": 0.0 if exact else sqrt(p * (1 - p) / n)}
