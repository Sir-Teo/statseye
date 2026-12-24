"""Whether a selection's answers hold together, as one simulated world, and where they are apart.

    from statseye.engine.season.horizons import future

    f = future(app, cutoff="2026-01-15T17:00:00Z", draws=4_000, seed=42)
    f.together()     # each check, whether it holds, and what was looked at

Every answer about a game, a day, a week, the table and the postseason is
read from the same simulated seasons. That is what makes them one world:
a game the home side wins in one season is a win in that season's table,
and the table sends that season's teams into its bracket. This looks, in
every season, at whether it is so:

- each team's wins are the games it wins
- each place of a group is one team's
- each tie is played by whoever the table and the earlier ties send, and
  won by one of them
- each game left is won about as often as its chance says
- what may come next in a game under way adds up to its chance now, which
  is the chance the seasons play it by

Some answers come from another model and are kept apart on purpose: the
frozen per-game player forecasts are never played in the seasons. Those
are said to be apart, with the reason, and are not checked as one.

Nothing here is graded against what happened.
"""

from math import fsum, sqrt
from statistics import NormalDist

import numpy as np

from ..future import Unsupported
from .bracket import Bye, Entrant, Loser, Seed

HOLDS, FAILS, APART, NOT_ASKED = "holds", "does not hold", "apart", "not asked"
ONCE_IN = 1_000
"""A gap between a game's chance and the seasons is too large past what chance alone would give
one time in this many, over all the games looked at together."""
EXACT = 1e-9


def together(f) -> dict:
    """Each check of one selection's simulated world, whether it holds, and what it looked at."""
    body = {"status": "unavailable", "why": None, "simulation": None, "holds": None,
            "checks": []}  # fmt: skip
    world = f.world
    refused = world.refused or world.clash
    if refused:
        return body | {"why": f"no season was simulated: {refused}"}
    future = f.future
    checks = [_wins(future), _places(future), _bracket(future), _games(future), _next(f),
              _players(f)]  # fmt: skip
    holds = all(c["status"] != FAILS for c in checks)
    return body | {"status": "supported", "simulation": future.id, "holds": holds,
                   "checks": checks}  # fmt: skip


def _check(key: str, what: str, status: str, looked: str, why: str | None = None, **more):
    return {"key": key, "what": what, "status": status, "looked": looked, "why": why, **more}


def _rows(future) -> np.ndarray:
    """The seasons that count: all of them, but where a condition kept only some."""
    return future._share > 0


def _wins(future) -> dict:
    what = "each team's wins are the games it wins"
    if future.competition.ranking is None:
        return _check("wins", what, NOT_ASKED, "", "it has no table")
    plan, held, rows = future.plan, future._held, _rows(future)
    now = future._now
    wins = np.tile(np.array([now[t].won for t in plan.teams]), (future.rows, 1))
    drew = np.tile(np.array([now[t].drew for t in plan.teams]), (future.rows, 1))
    for k, g in enumerate(plan.games):
        out = future._outcome(k).astype(int)
        home, away = plan.at[g.home], plan.at[g.away]
        wins[:, home] += out == 1
        wins[:, away] += out == -1
        drew[:, home] += out == 0
        drew[:, away] += out == 0
    bad = (wins != held["wins"]).any(1) | (drew != held["drew"]).any(1)
    wrong = int((bad & rows).sum())
    looked = (f"{int(rows.sum()):,} seasons, {len(plan.teams)} teams, {len(plan.games)} games "
              "left")  # fmt: skip
    return _check("wins", what, FAILS if wrong else HOLDS, looked, wrong=wrong)


def _places(future) -> dict:
    what = "each place of a group is one team's"
    rules, held, rows = future.competition, future._held, _rows(future)
    if rules.ranking is None or "seed" not in held:
        return _check("places", what, NOT_ASKED, "", "it has no table")
    wrong = np.zeros(future.rows, bool)
    level = np.zeros(future.rows, bool)
    for members in rules.groups(rules.ranking.level).values():
        at = [future.plan.at[t] for t in members]
        tied = held["tied"][:, at].any(1)
        order = np.sort(held["seed"][:, at].astype(int), axis=1)
        wrong |= ~tied & (order != np.arange(1, len(at) + 1)).any(1)
        level |= tied
    looked = (f"{int((rows & ~level).sum()):,} seasons with no team level with another on "
              "everything the rules look at")  # fmt: skip
    wrong = int((wrong & rows).sum())
    return _check("places", what, FAILS if wrong else HOLDS, looked, wrong=wrong)


def _bracket(future) -> dict:
    what = ("each tie is played by whoever the table and the earlier ties send, and won by one "
            "of them")  # fmt: skip
    if future.plan.bracket is None:
        return _check("bracket", what, NOT_ASKED, "", "this competition has no knockout rounds")
    plan, held, rows = future.plan, future._held, _rows(future)
    bracket, at = plan.bracket, plan.at
    shut = held["open"]
    index = {tie.key: t for t, tie in enumerate(bracket.ties)}
    wrong = np.zeros(future.rows, bool)
    for t, tie in enumerate(bracket.ties):
        sides = []
        for name, side in (("a", tie.a), ("b", tie.b)):
            if isinstance(side, Bye):
                expect = np.full(future.rows, -1)
            elif isinstance(side, Seed):
                expect = _holder(future, side.group, side.place)
            elif isinstance(side, Entrant):
                expect = np.full(future.rows, at[side.team])
            else:
                u = index[side.tie]
                expect = held["winner"][:, u].astype(int)
                if isinstance(side, Loser):
                    a, b = held["a"][:, u].astype(int), held["b"][:, u].astype(int)
                    expect = np.where(expect == a, b, a)
            got = held[name][:, t].astype(int)
            if not isinstance(side, Bye):
                wrong |= ~shut & (got != expect)
            sides.append(got)
        winner = held["winner"][:, t].astype(int)
        present = (sides[0] >= 0) | (sides[1] >= 0)
        wrong |= ~shut & present & (winner != sides[0]) & (winner != sides[1])
    looked = (f"{int((rows & ~shut).sum()):,} seasons whose bracket no tie leaves open, "
              f"{len(bracket.ties)} ties")  # fmt: skip
    wrong = int((wrong & rows).sum())
    return _check("bracket", what, FAILS if wrong else HOLDS, looked, wrong=wrong)


def _holder(future, group: str, place: int) -> np.ndarray:
    """Who holds a place of a group in each season, or -1 where teams level share it."""
    rules, held = future.competition, future._held
    at = np.array([future.plan.at[t] for t in rules.groups(rules.ranking.level)[group]])
    here = (held["seed"][:, at] == place) & ~held["tied"][:, at]
    return np.where(here.any(1), at[here.argmax(1)], -1)


def _games(future) -> dict:
    what = "each game left is won about as often as its chance says"
    plan, rows, share = future.plan, _rows(future), future._share
    gaps = []
    for k, g in enumerate(plan.games):
        if g.id in plan.forced:
            continue  # Its result was put in.
        try:
            law = None if plan.pace and g.id not in plan.live else plan.ends(g.id)
        except Unsupported:
            if not plan.drawn:
                raise
            law = None
        if law is None:
            return _check("games", what, APART, "", (
                "each season draws its own strengths, so a game is won in the seasons as often as "
                "the strengths drawn say, and nothing here gives its law over all of them"))  # fmt: skip
        p = float(law.chance[law.winner == 1].sum())
        q = float(share @ (future._outcome(k) == 1))
        if future.exact:
            gaps.append((abs(q - p), g.id, p, q, None))
        elif 0 < p < 1:
            z = (q - p) / sqrt(p * (1 - p) / int(rows.sum()))
            gaps.append((abs(z), g.id, p, q, z))
    if not gaps:
        return _check("games", what, NOT_ASKED, "", "no game is left to play by its chance")
    worst = max(gaps)
    shown = {"game": worst[1], "chance": worst[2], "seasons": worst[3]}
    if future.exact:
        status = HOLDS if worst[0] <= EXACT else FAILS
        return _check("games", what, status, f"{len(gaps)} games, every way counted",
                      worst=shown | {"gap": worst[0]})  # fmt: skip
    line = NormalDist().inv_cdf(1 - 1 / (2 * ONCE_IN * len(gaps)))
    status = HOLDS if worst[0] <= line else FAILS
    looked = (f"{len(gaps)} games; the largest gap is {worst[0]:.2f} standard errors, and past "
              f"{line:.2f} chance alone gives one time in {ONCE_IN:,}")  # fmt: skip
    return _check("games", what, status, looked,
                  worst=shown | {"gap": worst[4]}, line=line)  # fmt: skip


def _next(f) -> dict:
    what = ("what may come next in a game under way adds up to its chance now, which is the "
            "chance the seasons play it by")  # fmt: skip
    season, live = f.world.season, f.future.plan.live
    under = [x.id for x in season.fixtures if x.status == "in_progress"]
    if not under:
        return _check("next", what, NOT_ASKED, "", "no game is under way at this time")
    found, reasons = [], []
    for id in under:
        try:
            told = f.next(id)
        except Unsupported as why:
            reasons.append(f"{id}: {why}")
            continue
        mixed = fsum(w["chance"] * w["wins"] for w in told["ways"])
        total = fsum(w["chance"] for w in told["ways"])
        played = live[id].wins() if id in live else None
        apart = max(abs(mixed - told["wins"]), abs(total - 1),
                    0.0 if played is None else abs(played - told["wins"]))  # fmt: skip
        found.append({"game": id, "now": told["wins"], "next": mixed, "seasons": played,
                      "gap": apart})  # fmt: skip
    if not found:
        return _check("next", what, NOT_ASKED, "", "; ".join(reasons))
    status = HOLDS if max(x["gap"] for x in found) <= EXACT else FAILS
    looked = f"{len(found)} of {len(under)} games under way"
    return _check("next", what, status, looked, "; ".join(reasons) or None, games=found)


def _players(f) -> dict:
    what = "players are forecast apart from the seasons"
    if f.app.frozen.get(f.place.key) is None:
        return _check("players", what, NOT_ASKED, "",
                      "no frozen per-game player forecasts were given")  # fmt: skip
    return _check(
        "players",
        what,
        APART,
        "",
        "the frozen model's per-game forecasts are shown beside the seasons, never in them: no "
        "player is played in the seasons, and the model's own game chance is not theirs",
    )
