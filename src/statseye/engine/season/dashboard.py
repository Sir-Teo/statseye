"""A night replayed as one page: what the season looked like at every moment of it, and why.

    night = invented(ledger)
    projector = night.projector(draws=20_000, seed=42)
    for at in night.times(every=60):
        projector.at(at)
    save(gather(night, projector), "night")

``gather`` makes one document of numbers and ``save`` writes it as JSON
and as a page that holds it and asks no network. Nothing is worked out
in the page that is not a sum or a difference of numbers in the
document, and each number there can be followed to the simulation, the
game and the source's own action that it rests on.

Two clocks run through it. A projection is made every minute or so and
says what was known then. A few of them, the ``moments``, are also asked
everything that needs the season played again: what each game is worth,
what several together would do, and which game moved what.

Nothing in the document says how long anything took, so the same records
give the same document.
"""

import json
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np

from ...core import canonical, digest, stamp
from ..benchmark import LEAST
from ..future import Unsupported
from ..grammar import current
from ..intake import BOARD
from ..units import units
from .change import explain_changes
from .explore import _round, describe
from .night import Night
from .page import render
from .questions import exits, routes, wanted, ways
from .refresh import refresh
from .timeline import UNUSABLE, _asked, _plays

FORMAT = 1
MOMENTS = 6
TOGETHER = 5
"""Games that can be put in together. Every way they can go is played: 2 to this power."""
WAYS = 5
"""Routes kept for each team in each order."""
SEEN = 100
"""A chance that rests on fewer simulated seasons than this, for or against, is called thin."""
WIDE = 0.01
"""And so is one whose sampling error is more."""
NONE, THIN, ENOUGH = "none", "thin", "enough"

# How the parts of a margin are read: a count, what it is out of, and by how much to multiply.
PARTS = (
    ("points scored for 100 possessions", "pts", "poss", 100.0),
    ("points given up for 100 possessions", "their_pts", "their_poss", 100.0),
    ("shooting, a three counted as one and a half", "made", "fga", 100.0),
    ("the opponent's shooting", "their_made", "their_fga", 100.0),
    ("turnovers for 100 possessions", "tov", "poss", 100.0),
    ("the opponent's turnovers", "their_tov", "their_poss", 100.0),
    ("own misses got back, of 100", "oreb", "loose", 100.0),
    ("the opponent's misses it got back, of 100", "their_oreb", "their_loose", 100.0),
    ("free throws made for 100 shots", "ftm", "fga", 100.0),
    ("the opponent's free throws made", "their_ftm", "their_fga", 100.0),
)


def gather(
    night: Night, projector, *, moments: int = MOMENTS, together: Iterable[str] | None = None,
    focus: str | None = None, tell: Callable[[str], None] = lambda text: None,
) -> dict:  # fmt: skip
    """Everything the page shows of a night that was projected, as plain data.

    ``together`` names the games of the scenario laboratory. Otherwise
    they are those that move the title most. ``tell`` hears of progress.
    """
    if not projector.projections or all(p.refused for p in projector.projections):
        raise Unsupported("there is no projection of this night to show")
    if moments < 2:
        raise ValueError("a replay has a first and a last moment at least")
    rules = projector.records.competition
    if rules.draws:
        raise Unsupported("the page is for games that somebody wins")
    last = projector.projections[-1]
    reading = projector.records.read(last.at, last.record["watermarks"])
    first = next(p for p in projector.projections if not p.refused)
    asked = list(_asked(projector.future(first), rules.ids[0]))
    main = [a for a in ("champion", _field(rules)) if a in asked] or asked[:1]
    tell("following each game action by action")
    games = {id: _game(night, projector, reading, id) for id in night.games}
    body = {
        "format": FORMAT,
        "title": night.title,
        "note": night.note,
        "invented": night.invented,
        "planned": list(night.planned),
        "competition": describe(rules),
        "zone": rules.zone,
        "draws": projector.draws,
        "seed": projector.seed,
        "start": stamp(night.start),
        "end": stamp(night.end),
        "questions": asked,
        "main": main,
        "sources": [_source(s) for s in projector.records.sources],
        "provider": _provider(projector, first),
        "games": games,
        "projections": [_projection(p, games) for p in projector.projections],
        "chances": {
            team: {what: [_point(p, team, what) for p in projector.projections] for what in asked}
            for team in rules.ids
        },
        "found": [_mark(projector, *told) for told in projector.found],
        "limits": {"seen": SEEN, "wide": WIDE, "graded": LEAST},
    }
    body["moments"] = _moments(projector, moments, main, together, tell)
    body["why"], body["apart"] = _why(projector, body["moments"], main, tell)
    tell("what the games before the night show")
    body["analytics"] = _analytics(night, reading.season)
    body["trust"] = _trust(night, games)
    body["focus"] = _focus(body, focus and rules.team(focus).id)
    body = json.loads(json.dumps(_round(body), allow_nan=False))
    return {"id": digest(canonical(body)), **body}


def _field(rules) -> str:
    return "" if rules.bracket is None else f"reaches {rules.bracket.field}"


def _source(source) -> dict:
    return {"name": source.source, "mode": source.mode, "actions": source.actions or source.source}


def _provider(projector, p) -> dict:
    provider = projector.future(p).provider
    return {
        "id": provider.id,
        "name": provider.name,
        "note": getattr(provider, "note", ""),
        "assumptions": list(provider.assumptions),
    }


def _projection(p, games) -> dict:
    r = p.record
    news = [n for n in r["news"] if n["fixture"] is None or n["fixture"] in games]
    return {
        "id": p.id,
        "at": r["at"],
        "season": r["season"],
        "simulation": r["simulation"],
        "provider": r["provider"],
        "watermarks": r["watermarks"],
        "refused": r["refused"],
        "flags": r["flags"],
        "news": [{k: v for k, v in n.items() if v is not None} for n in news],
        "earlier": len(r["news"]) - len(news),
        "live": {
            id: [g["home"], g["away"], g["period"], g["clock"], g["chance"], g["actions"], g["last"]]
            for id, g in r["live"].items()
        },
    }  # fmt: skip


def _point(p, team: str, what: str):
    """A chance and the share of seasons that had no answer, or None where there is neither."""
    if p.refused:
        return None
    told = p.answer(team, what)
    if told.probability is None:
        return None
    return [told.probability, told.unresolved] if told.unresolved else told.probability


def _mark(projector, at: datetime, cause, ids) -> dict:
    place = {p.id: n for n, p in enumerate(projector.projections)}
    return {
        "at": stamp(at),
        "fixture": cause.fixture,
        "kind": cause.kind,
        "matters": cause.matters,
        "why": cause.why,
        "projections": sorted(place[id] for id in ids),
    }


# Each game, as it arrived.


def _game(night: Night, projector, reading, id: str) -> dict:
    """One game: every arrival with where it left the game, and the home side's chance then.

    Each arrival has the possession it belonged to as known when it
    came. A later one that moves it to another says so in ``regroup``,
    as the place of the earlier arrival and its possession from then on.
    """
    f = reading.season.fixture(id)
    versions, feed, key = reading.versions(id)
    body = {
        "home": f.home,
        "away": f.away,
        "starts": None if f.starts is None else stamp(f.starts),
        "source": None if feed is None else feed.actions or feed.source,
        "key": night.called.get(id, key),
        "basis": sorted({a.basis for a in versions}),
        "rows": [],
        "boards": [],
        "results": [],
        "totals": None,
        "doubts": [],
    }
    if not versions:
        return body
    season = reading.season
    if not hasattr(projector.provider, "law") and f.starts is not None:
        # Learned from a season, so as it was when the game began. Nothing later has a part in it.
        season = projector.records.read(min(f.starts, season.cutoff), reading.watermarks).season
    policy = _plays(projector._provided(season), reading.season, f)
    body["totals"], body["doubts"] = _made(feed.rules, versions)
    arrived: dict[datetime, list] = {}
    for a in versions:
        arrived.setdefault(a.available_at, []).append(a)
    held: list = []
    first: list[tuple[str, ...]] = []  # The actions each arrival was the first to tell of.
    told: list = []  # The possession each arrival belongs to, as known so far.
    for at in sorted(arrived):
        new = arrived[at]
        held += new
        row = {"at": stamp(at), "items": [_item(night, a) for a in sorted(new, key=_order)]}
        first.append(tuple(a.id for a in new if a.revision == 1))
        number = _possessions(feed.rules, held)
        if number is None:
            told.append(None)
        else:
            was = told
            told = [max((number[x] for x in ids if x in number), default=None) for ids in first]
            moved = [[n, told[n]] for n, unit in enumerate(was) if told[n] != unit]
            if moved:
                row["regroup"] = moved
        row["unit"] = told[-1]
        try:
            now = current(held)
            state = policy.begin(feed.rules, now)
            row |= {"home": state.home, "away": state.away, "period": state.period,
                    "clock": state.clock, "phase": state.phase, "ball": state.possession,
                    "chance": _wins(policy, state, now[-1])}  # fmt: skip
        except UNUSABLE as why:
            row["unreadable"] = str(why)
        body["rows"].append(row)
    for fact in feed.said(reading.season.cutoff, key, BOARD):
        said = {"withdrawn": True} if fact.withdrawn else fact.data
        body["boards"].append({"at": stamp(fact.available_at), **said})
    for fact in feed.view.changes(reading.season.cutoff, kind="result", event_id=key):
        if fact.source == feed.source:
            r = feed.claim(reading.season.cutoff, fact)
            body["results"].append({"at": stamp(fact.available_at), "revision": fact.revision,
                                    "said": None if fact.withdrawn else fact.data,
                                    "result": r and r.to_dict()})  # fmt: skip
    return body


def _order(a):
    return a.sequence, a.revision


def _wins(policy, state, last) -> float:
    quick = getattr(policy, "wins", None)
    return policy.law(state, last).wins() if quick is None else quick(state, last)


def _item(night: Night, a) -> dict:
    """One action as it was told at one arrival, and the name the source has for it."""
    said = "withdrawn" if a.withdrawn else "corrected" if a.revision > 1 else "new"
    body = {"key": a.name, "revision": a.revision, "said": said}
    if a.withdrawn:
        return body
    body |= {"kind": a.kind, "side": a.side, "points": a.points, "period": a.period,
             "clock": a.clock, "type": a.detail.get("type")}  # fmt: skip
    if a.actors:
        body["who"] = [night.actors.get(x, x) for x in a.actors]
    if a.effective_at is not None and a.effective_at != a.available_at:
        body["happened"] = stamp(a.effective_at)
    return body


def _possessions(rules, versions) -> dict[str, int] | None:
    """Which possession each action belongs to by these versions. None where they cannot be read."""
    actions = current(versions)
    try:
        level = units(rules, actions).level("possession")
    except (ValueError, TypeError):
        return None
    found, at = {}, 0
    for a in actions:
        while at < len(level) and level[at].last < a.sequence:
            at += 1
        if at < len(level) and level[at].first <= a.sequence:
            found[a.id] = level[at].number
    return found


def _made(rules, versions) -> tuple[dict | None, list[str]]:
    """What each side made of its possessions in all, as told by the end, and what is doubtful."""
    try:
        told = units(rules, current(versions))
    except (ValueError, TypeError):
        return None, []
    return {
        side: {k: v for k, v in rate.items() if isinstance(v, (int, float, type(None)))}
        for side, rate in told.rates().items()
    }, [str(x) for x in told.faults[:5]]


# The moments: what needs the season played again.


def _moments(projector, count: int, main, together, tell) -> list[dict]:
    good = [n for n, p in enumerate(projector.projections) if not p.refused]
    chosen = {good[round(k * (len(good) - 1) / (count - 1))] for k in range(count)}
    place = {p.id: n for n, p in enumerate(projector.projections)}
    wrong = [place[id] for id, told in projector.marks().items() if told.matters]
    # One that is known to have rested on something wrong, so both ways to look back can be seen.
    chosen |= set(sorted(n for n in wrong if n in set(good))[-1:])
    found = []
    for k, n in enumerate(sorted(chosen), 1):
        p = projector.projections[n]
        tell(f"asking everything of {stamp(p.at)[11:16]}, {k} of {len(chosen)}")
        found.append({"projection": n, **_moment(projector.future(p), main, together)})
    return found


def _moment(future, main, together, most: int = TOGETHER) -> dict:
    rules, season = future.competition, future.season
    made = ways(future)
    asked = {what: {t: _asked(future, t)[what] for t in rules.ids} for what in main}
    worth = {id: {"results": list(after), "by": {t: {} for t in rules.ids}}
             for id, after in made.items()}  # fmt: skip
    for what, events in asked.items():
        for team, event in events.items():
            try:
                told = wanted(future, event, made)
            except Unsupported:
                continue
            for r in told:
                worth[r.fixture]["by"][team][what] = {
                    "options": dict(r.options),
                    "swing": r.swing,
                    "error": r.standard_error,
                    "want": list(r.want),
                }
    for id, told in worth.items():
        f = season.fixture(id)
        told |= {"home": f.home, "away": f.away, "stage": f.stage,
                 "starts": stamp(f.starts), "tonight": f.status == "in_progress"}  # fmt: skip
    table = season.table()
    return {
        "standings": [
            {k: v for k, v in row.items() if k in ("group", "team", "won", "lost", "wins", "seed")}
            for row in future.standings()
        ],
        "played": {t: table[t].played for t in rules.ids},
        "places": future.seed_table() if rules.ranking else {},
        "worth": worth,
        "together": _together(future, asked, worth, together, most),
        "routes": {t: _ways(future, t) for t in rules.ids} if rules.bracket else {},
        "exits": {t: _leaves(future, t) for t in rules.ids} if rules.bracket else {},
        "standing": {
            t: {what: standing(future, event[t]) for what, event in asked.items()}
            for t in rules.ids
        },
        "audit": season.audit().to_dict(),
    }


def _ways(future, team: str) -> dict:
    found = {}
    for by in ("chance", "through"):
        try:
            told = routes(future, team, by=by, plausible=0.001 if by == "through" else 0.0)
        except Unsupported:
            return {}
        found[by] = [r.to_dict() for r in told[:WAYS]]
        found["more"] = len(told)
    return found


def _leaves(future, team: str) -> dict:
    try:
        told = exits(future, team).to_dict()
    except Unsupported:
        return {}
    return {**told, "by": told["by"][:8], "more": max(0, len(told["by"]) - 8)}


def standing(future, event) -> dict:
    """Whether an answer rests on enough simulated seasons to be read, and if not why.

    It is about sampling and ties alone. Seasons without number would
    still be no better than the chances they were played with.
    """
    try:
        told = future.estimate(event)
    except Unsupported as why:
        return {"word": NONE, "why": str(why), "draws": 0, "seasons": 0, "error": None}
    if told.draws is None:
        return {"word": ENOUGH, "why": "every way the season can go was followed",
                "draws": None, "seasons": None, "error": 0.0}  # fmt: skip
    for_, against = told.successes, told.draws - told.successes
    body = {"draws": told.draws, "seasons": for_, "error": told.standard_error}
    if told.unresolved > 0.02:
        word, why = THIN, f"ties leave {told.unresolved:.1%} of seasons without an answer"
    elif not for_ or not against:
        what = "no season has it" if not for_ else "every season has it"
        word, why = THIN, f"{what}, of {told.draws:,}. That does not prove it"
    elif min(for_, against) < SEEN:
        few = "with" if for_ < against else "without"
        word, why = THIN, f"only {min(for_, against)} seasons are {few} it, fewer than {SEEN}"
    elif told.standard_error > WIDE:
        word, why = THIN, f"its sampling error is above {100 * WIDE:g} points"
    else:
        word, why = ENOUGH, "it is settled to within sampling error"
    return {"word": word, "why": why, **body}


def _together(future, asked, worth, named, most: int = TOGETHER) -> dict | None:
    """Every way a few games can go together, with every way to leave some of them open.

    Each setting is its own intervention: the season played again from
    the same random numbers with just those results put in, as
    ``SeasonFuture.scenario`` plays it. A setting that leaves a game open
    leaves it all it had, its margin too. So no setting is worked out
    from the others, which would give a game left open a score it was
    given for being put in.
    """
    # One that nobody can turn any more goes one way only, and there is nothing to ask of it.
    open_ = [id for id, told in worth.items() if id in future._place and len(told["results"]) > 1]
    if named is not None:
        chosen = [id for id in named if id in open_]
    else:
        first = next(iter(asked))
        pull = {
            id: sum(told[first]["swing"] for told in worth[id]["by"].values() if first in told)
            for id in open_
        }
        chosen = sorted(open_, key=lambda id: (-pull[id], id))[:most]
    if not chosen:
        return None
    season, teams, plan = future.season, future.competition.ids, future.plan
    ids = sorted(chosen, key=lambda id: (season.fixture(id).starts, id))[: TOGETHER + 1]
    sides = [(season.fixture(id).home, season.fixture(id).away) for id in ids]
    went = np.stack([future._outcome(future._place[id]) < 0 for id in ids], axis=1)
    how = {"provider": plan.provider, "live": plan.live, "play": plan.play, "partial": plan.partial}

    def told(played) -> dict:
        return {what: [_share(played, events[t]) for t in teams] for what, events in asked.items()}

    base = told(future)
    plan.warm()  # Before several threads read it.

    def settings(way: tuple, played):
        """This setting, and each one that puts in more of the games after it."""
        if len(way) == len(ids):
            put = [k for k, w in enumerate(way) if w is not None]
            row = {"way": list(way), "share": float((went[:, put] == [way[k] for k in put])
                                                    .all(axis=1).mean())}  # fmt: skip
            for what, held in told(played).items():
                pairs = list(zip(base[what], held, strict=True))
                row[what] = [[p for p, _, _ in held], [_apart(*pair) for pair in pairs],
                             [left for _, _, left in held]]  # fmt: skip
            return [row]

        def put(side):
            now = (*way, side)
            if side is None:
                return settings(now, played)
            force = {id: pair[w] for id, pair, w in zip(ids, sides, now, strict=False)
                     if w is not None}  # fmt: skip
            # Only the seasons the last result changes are played again. The answer is the same.
            after, _ = refresh(played, season.scenario(force=force), **how)
            return settings(now, after)

        each = pool.map if not way else map
        return [row for rows in each(put, (None, 0, 1)) for row in rows]

    with ThreadPoolExecutor(3) as pool:
        found = settings((), future)
    return {
        "games": ids,
        "chosen": "named" if named is not None else "those that move the title most",
        "played": 3 ** len(ids),
        "teams": list(teams),
        "sets": found,
    }


def _share(future, event) -> tuple:
    """An event's share of the seasons that answer, how far each pulls it, and those that do not.

    Where a tie leaves it open in every season there is no share. That is not a share of none.
    """
    try:
        told = future.estimate(event)
    except Unsupported:
        return None, None, 1.0
    return told.probability, future._pulls(event), told.unresolved


def _apart(one: tuple, two: tuple) -> float | None:
    """The sampling error of the change from one answer to another, season by season."""
    if one[0] is None or two[0] is None:
        return None
    return float(np.sqrt(((two[1] - one[1]) ** 2).sum()))


# Which game moved what.


def _why(projector, moments, main, tell) -> tuple[list[dict], dict]:
    """Between one moment and the next, what each game moved every team's chances.

    As the projections were made, and where one of the two is known to
    have rested on something wrong, also as both would have been with it
    told as it is now. Then the sampling error between any two moments.
    The moments share their random numbers, so that error is found from
    the two themselves and never added up from the steps between them.
    """
    marks, found = projector.marks(), []
    teams = projector.records.competition.ids
    made = [projector.projections[m["projection"]] for m in moments]
    then, now = [projector.future(p) for p in made], []
    for p, future in zip(made, then, strict=True):
        if p.id in marks and marks[p.id].matters:
            try:
                future = projector.retold(p)
            except Unsupported as why:
                future = str(why)
        now.append(future)
    for k, (one, two) in enumerate(zip(moments, moments[1:], strict=False)):
        tell(f"which game moved what, {stamp(made[k].at)[11:16]} to {stamp(made[k + 1].at)[11:16]}")
        body = {"from": one["projection"], "to": two["projection"]}
        body["then"] = _moved(*then[k : k + 2], teams, main)
        if any(a is not b for a, b in zip(then[k : k + 2], now[k : k + 2], strict=True)):
            body["now"] = _moved(*now[k : k + 2], teams, main)
        found.append(body)
    return found, {"then": _errors(then, teams, main), "now": _errors(now, teams, main)}


def _errors(futures, teams, main) -> dict:
    """The sampling error of the change between any two of some futures.

    For each question and team a row for each future, with the error
    from it to each one after it.
    """
    held = [
        None if isinstance(f, str)
        else {(what, t): _share(f, _asked(f, t)[what]) for what in main for t in teams}
        for f in futures
    ]  # fmt: skip
    return {
        what: {
            t: [
                [
                    None if one is None or two is None else _apart(one[what, t], two[what, t])
                    for two in held[k + 1 :]
                ]
                for k, one in enumerate(held)
            ]
            for t in teams
        }
        for what in main
    }


def _moved(before, after, teams, main) -> dict:
    asked = {(what, t): _asked(after, t)[what] for what in main for t in teams}
    try:
        for future in (before, after):
            if isinstance(future, str):
                raise Unsupported(future)
        told = explain_changes(before, after, asked, by="game")
    except Unsupported as why:
        return {"refused": str(why)}
    names = list(next(iter(told.values())).forward)
    return {
        "games": names,
        "simulations": [before.id, after.id],
        **{
            what: {
                t: {
                    "before": e.before,
                    "after": e.after,
                    "forward": [e.forward[n] for n in names],
                    "backward": [e.backward[n] for n in names],
                    "residual": e.residual,
                    "error": e.standard_error,
                }
                for t in teams
                for e in [told[what, t]]
            }
            for what in main
        },
    }


# Before the night.


def _plain(e) -> dict:
    return {"value": e.value, "low": e.low, "high": e.high, "n": e.n, "thin": e.thin, "why": e.why}


def _analytics(night: Night, season) -> dict:
    """What each team and its players did in the games before the night. A description."""
    panel, homes = night.teams, {f.id: f.home for f in season.fixtures}
    has = set(panel.entries[0].counts) if len(panel) else set()
    body = {"games": len(panel), "cutoff": None, "teams": {}, "players": night.players is not None}
    if panel.cutoff is not None:
        body["cutoff"] = stamp(panel.cutoff)
    by = ("event",)
    for team in season.competition.ids:
        own = panel.where(team=team)
        if not len(own):
            body["teams"][team] = None
            continue
        at_home = lambda e, team=team: e.team == team and homes.get(e.event) == team  # noqa: E731
        away = lambda e, team=team: e.team == team and homes.get(e.event) != team  # noqa: E731
        told = {
            "scored": _plain(own.rate("pts", by=by)),
            "allowed": _plain(own.rate("their_pts", by=by)),
            "margin": _plain(own.rate("margin", by=by)),
            "spread": own.quantiles("margin", [0.1, 0.5, 0.9]),
            "home": _plain(panel.compare(at_home, away, "margin", by=by)),
            "rolling": [
                [stamp(w.starts), w.value, w.event] for w in own.rolling("margin", window=10)
            ],
            "parts": [],
            "players": [],
        }
        for label, count, per, scale in PARTS:
            if count in has and per in has:
                mine = own.rate(count, per=per, scale=scale, by=by)
                gap = panel.compare(
                    lambda e, t=team: e.team == t, lambda e, t=team: e.team != t,
                    count, per=per, scale=scale, by=by,
                )  # fmt: skip
                told["parts"].append({"what": label, "own": _plain(mine), "gap": _plain(gap)})
        body["teams"][team] = told
    if night.players is not None:
        _players(night, body["teams"])
    return body


def _players(night: Night, teams: dict, most: int = 10) -> None:
    """Each team's players by time played for it, with rates for 100 possessions."""
    held: dict[tuple, list] = {}
    for e in night.players:
        held.setdefault((e.team, e.participant), []).append(e)
    time: dict[str, list] = {}
    for (team, who), entries in held.items():
        seconds = sum(e.counts.get("seconds", 0.0) for e in entries)
        time.setdefault(team, []).append((-seconds, who))
    for team, told in teams.items():
        for seconds, who in sorted(time.get(team, ()))[:most] if told else ():
            own = type(night.players)(tuple(held[team, who]), cutoff=night.players.cutoff)
            rate = lambda what, own=own: _plain(  # noqa: E731
                own.rate(what, per="poss", scale=100, by=("event",))
            )
            told["players"].append(
                {"id": who, "name": night.names.get(who), "games": len(own),
                 "minutes": -seconds / 60 / len(own),
                 **{what: rate(what) for what in ("pts", "reb", "ast", "tov")}}
            )  # fmt: skip


def _trust(night: Night, games: dict) -> dict:
    """What no number of simulated seasons can settle."""
    over = sum(1 for g in games.values() if g["rows"] and g["rows"][-1].get("phase") == "final")
    if night.tested:
        tested = night.tested
    elif night.invented:
        tested = ("The chances are the ones the games were played by, so here they are right by "
                  "construction. That says nothing about any real season.")  # fmt: skip
    else:
        tested = ("Nobody has tested whether these chances come true. They are supplied, fitted to "
                  "nothing here, and not graded on this night or any other.")  # fmt: skip
    return {
        "tested": False,
        "model": tested,
        "outcomes": over,
        "needed": LEAST,
        "grading": f"{over} games ended tonight. Judging chances of games takes {LEAST} that have "
                   "nothing to do with each other, and judging a title takes as many seasons.",
    }  # fmt: skip


def _focus(body: dict, named: str | None) -> str:
    """The team to open on: the one named, or the one whose title chance moved furthest."""
    if named:
        return named
    what, best = body["main"][0], (-1.0, "")
    for team, held in sorted(body["chances"].items()):
        values = [v[0] if isinstance(v, list) else v for v in held[what] if v is not None]
        if values and max(values) - min(values) > best[0]:
            best = max(values) - min(values), team
    return best[1]


def save(body: dict, folder: str | Path) -> dict[str, Path]:
    """The document and its page in a folder. Neither needs the other, or a network."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    found = {"json": folder / "dashboard.json", "page": folder / "dashboard.html"}
    found["json"].write_text(json.dumps(body, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    found["page"].write_text(render(body, "dashboard.html"), encoding="utf-8")
    return found


__all__ = ["gather", "save", "standing"]
