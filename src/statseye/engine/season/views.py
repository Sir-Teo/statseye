"""What each part of the application shows, read off one selection, as plain data.

Every function takes the application, a selection and what else was
asked, and returns numbers with what they rest on. None of them works
out a chance of its own: they ask the season the selection stands for.
What cannot be answered is refused with ``Unsupported``, and the reason
is shown where the answer would have been.
"""

from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ...core import instant, stamp
from ..future import Unsupported
from ..grammar import current
from ..units import units
from . import explorer
from .application import (
    EVERY,
    Application,
    Selection,
    Turned,
    World,
    _main,
    _points,
)
from .change import SeasonComparison
from .chronicle import _example, _met, shares
from .competition import REGULAR
from .dashboard import _asked, _item, _share, standing
from .explore import describe
from .questions import exits, routes
from .settle import LINE
from .timeline import Projector, _plays
from .workspace import Scenario, _changes, _clear

NEXT = 12
"""Games to come that are listed at once."""


def shell(app: Application, s: Selection) -> dict:
    """What every page needs around it: the competitions, the teams and games, and the days."""
    if app.place(s).open is None:
        return frame(app, s)
    world = app.world(s)
    return frame(app, s, world.season, world.before)


def frame(app: Application, s: Selection, season=None, before=None) -> dict:
    """The same of a season as it was read. Without ``before``, the season as it would be played
    out, what can be asked of it is left out, and nothing is projected."""
    place = app.place(s)
    body = {
        "places": [
            {"sport": p.sport, "competition": p.competition, "title": p.title,
             "season": p.open is not None}
            for p in app.places.values()
        ],
        "title": place.title, "note": place.note, "invented": place.invented,
        "rebuilt": place.rebuilt, "words": dict(place.rules.sport.concepts), "clocked": place.rules.sport.clock,
        "periods": len(place.rules.sport.periods), "people": dict(place.names), "zone": "UTC",
        "start": None, "end": None, "opening": None, "days": [], "teams": {}, "games": {},
        "field": None, "questions": [], "scenario": [], "lacks": dict(place.lacks),
        "kept": sorted(app.kept.body["scenarios"]), "watched": app.watch is not None,
        "desk": hasattr(app, "calls"), "gone": getattr(app, "past", None) is not None,
    }  # fmt: skip
    if place.open is None:
        body["teams"] = {t: {"name": place.names.get(t, t)}
                         for g in place.played.values() for t in (g.home, g.away)}  # fmt: skip
        body["games"] = {
            id: {"home": g.home, "away": g.away, "starts": g.starts and stamp(g.starts),
                 "stage": g.stage, "status": "settled", "result": None, "actions": True}
            for id, g in place.played.items()
        }  # fmt: skip
        return body
    rules = season.competition
    zone = ZoneInfo(rules.zone)
    body |= {"zone": rules.zone, "start": stamp(place.start), "end": stamp(place.end),
             "opening": stamp(place.opening or place.end),
             "teams": {t.id: {"name": place.names.get(t.id, t.name)} for t in rules.teams},
             "draws": rules.draws,
             "field": None if rules.bracket is None else rules.bracket.field}  # fmt: skip
    played = {f.stage for f in season.fixtures if f.status == "settled"}
    if not any(f.remaining for f in season.fixtures) and (
        rules.bracket is None or rules.bracket.rounds[-1] in played
    ):
        body["over"] = True  # Nothing is left to play, so what every season has is what happened.
    if not place.hours:  # Said only where it is so, and with it how the records were read.
        body |= {"hours": False, "told": list(place.told)}
    if before is not None:
        body["questions"] = list(_asked(before, rules.ids[0]))
    days: dict[str, int] = {}
    for f in season.fixtures:
        if None in f.sides:
            continue
        if f.starts is not None:
            day = f.starts.astimezone(zone).date().isoformat()
            days[day] = days.get(day, 0) + 1
        body["games"][f.id] = _game(f)
    body["days"] = sorted(days.items())
    body["scenario"] = _says(s.scenario, season, place)
    body["put"] = [[kind, id] for kind, id, _ in s.scenario.alone()]
    return body


def _game(f) -> dict:
    r = f.result
    return {
        "home": f.home, "away": f.away, "starts": f.starts and stamp(f.starts), "stage": f.stage,
        "status": f.status, "notes": list(f.notes),
        "result": None if r is None else {"winner": r.winner, "home": r.home, "away": r.away},
    }  # fmt: skip


def _says(scenario: Scenario, season, place=None) -> list[str]:
    """What was put in, in words. ``place`` has the names its entrants and its players go by."""
    names = {} if place is None else {**place.people.get("names", {}), **place.names}
    try:
        return list(scenario.says(season, names))
    except (KeyError, Unsupported, ValueError):
        return [f"{id}: not known of here" for _, id, _ in scenario.alone()]


def _put(world: World) -> list[str]:
    """Everything that was put in, in words, with the possession that went another way."""
    s, season = world.selection, world.season
    said = _says(s.scenario, season, world.place)
    if s.turned is not None:
        f, (side, _, rest) = season.fixture(s.turned.game), s.turned.way.partition(" ")
        name = lambda t: season.competition.team(t).name or t  # noqa: E731
        way = f"{rest} for {name(getattr(f, side))}" if side in ("home", "away") else s.turned.way
        game = f"{name(f.away)} at {name(f.home)}"
        said.append(f"possession {s.turned.possession} of {game} is a {way}")
    return said


def _team(world: World, team: str | None) -> str:
    """A team by any of its names, or else the one likeliest to win the title."""
    rules = world.season.competition
    if team is not None:
        return rules.team(team).id
    points, main = _points(world.future, _main(world.future)), _main(world.future)
    return max(rules.ids, key=lambda t: (points[t][main[0]] or 0, t))


def _ask(world: World, what: str | None) -> str:
    known = list(_asked(world.future, world.season.competition.ids[0]))
    if what is None:
        return _main(world.future)[0]
    if LINE.fullmatch(str(what)) and world.season.competition.ranking is not None:
        return what
    if what not in known:
        raise KeyError(f"{what!r} is not asked here. These are: {', '.join(known)}")
    return what


def _event(future, team: str, what: str):
    """Something a team may do, by its name. With a number in it, it is made here."""
    if not (found := LINE.fullmatch(what)):
        return _asked(future, team)[what]
    kind, n, row = found[1], int(found[2]), future.team(team)
    return row.wins >= n if kind == "wins" else row.seed <= n


def _told(world: World, team: str, what: str) -> dict:
    """One chance with all it rests on, and what it was before anything was put in."""
    future, event = world.future, _event(world.future, team, what)
    p, _, left = _share(future, event)
    body = {"team": team, "what": what, "chance": p, "open": left,
            "standing": standing(future, event)}  # fmt: skip
    if world.changed:
        was = _share(world.before, event)[0]
        body["was"] = was
        if None not in (p, was):
            told = world.comparison.probability(event)
            body |= {"change": told.delta, "error": told.standard_error,
                     "clear": _clear(told.delta, told.standard_error)}  # fmt: skip
    return body


# Today.


def today(app: Application, s: Selection) -> dict:
    """The day's games, what moved most since it began, and what is wrong with what is known."""
    world = app.world(s)
    season, zone = world.season, ZoneInfo(world.season.competition.zone)
    begun = datetime.combine(s.date, datetime.min.time(), tzinfo=zone)
    games = [_listed(world, f) for f in season.fixtures
             if f.starts and None not in f.sides and f.starts.astimezone(zone).date() == s.date]  # fmt: skip
    on = {g["id"] for g in games}
    games += [_listed(world, f) for f in season.fixtures
              if f.status == "in_progress" and f.id not in on]  # fmt: skip
    body = {"games": sorted(games, key=lambda g: (g["starts"] or "", g["id"])), "moved": None,
            "health": health(app, s)}  # fmt: skip
    since = max(instant(begun), world.place.start)
    if world.refused:
        return body
    if since >= s.cutoff:
        return body | {"moved": {"refused": "this day had not begun by then"}}
    before = app._known(world.place, since, s.draws, s.seed)[2]
    if before is None:
        return body | {"moved": {"refused": "there was no projection when the day began"}}
    main = _main(world.before)
    key = ("rest", world.place.key, stamp(since), s.cutoff, s.draws, s.seed)
    marks = world.projection.record["watermarks"]
    steps = app._once(key, lambda: app._moved(world.place, before, world.before, marks))
    was, now = _points(before, main), _points(world.before, main)
    rows = [
        {"team": t, "what": w, "was": was[t][w], "now": now[t][w],
         "change": now[t][w] - was[t][w], "by": _by(steps, t, w)}
        for t in now for w in main if None not in (was[t][w], now[t][w])
    ]  # fmt: skip
    rows.sort(key=lambda r: (-abs(r["change"]), r["team"], r["what"]))
    body["moved"] = {"since": stamp(since), "rows": rows[:10]}
    return body


def _odds(plan, f) -> dict | None:
    """How a game may end, by what the seasons of a simulation are played with.

    Every view takes a game's chance from here. A draw is told as one,
    so that nobody makes it part of the away side's chance.
    """
    if f.status in ("settled", "canceled"):
        return None
    try:
        home, draw, away = explorer._ended(plan.ends(f.id))
    except Unsupported:
        return None
    return {"home": home, "draw": draw, "away": away}


def _live(world: World, f) -> dict:
    live = world.projection.record["live"].get(f.id)
    if live is None:
        return {"live": None}
    silent = (world.season.cutoff - instant(live["heard"])).total_seconds()
    return {"live": {k: live[k] for k in ("home", "away", "period", "clock", "possession")},
            "silent": silent}  # fmt: skip


def _listed(world: World, f) -> dict:
    """A game as it was known, with its chance before anything was put in."""
    body = {"id": f.id, **_game(f), "chance": None, "odds": None, "live": None}
    if world.before is None:
        return body
    odds = _odds(world.before.plan, f)
    return body | {"odds": odds, "chance": odds and odds["home"], **_live(world, f)}


def _placed(world: World, id: str) -> dict:
    """A game as it is in the season that is played out, and apart from that as it was before.

    ``odds`` are the selected season's own, so a result that was put in
    is certain. ``was`` are those without anything put in, where they
    differ, and ``recorded`` is the result a scenario rewrote.
    """
    f, known = world.future.season.fixture(id), world.season.fixture(id)
    s = world.selection
    odds = _odds(world.future.plan, f)
    body = {"id": id, **_game(f), "odds": odds, "chance": odds and odds["home"], "was": None,
            "recorded": None, "put": s.scenario.force.get(id),
            "turned": s.turned is not None and s.turned.game == id, "live": None}  # fmt: skip
    if not body["turned"]:
        body |= _live(world, f)  # The score of one that was turned is no longer the one told.
    if world.changed:
        was = _odds(world.before.plan, known)
        body["was"] = was if was != odds else None
        if known.result != f.result:
            body["recorded"] = _game(known)["result"]
    return body


def _by(steps, team: str, what: str) -> list[dict]:
    """What each piece of news did to one team's chance, for those that did something."""
    found = []
    for step in steps:
        row = step["by"].get(what, {}).get(team)
        if row is not None:
            table, strength, other, error, apart = row
            found.append({"fixture": step["fixture"], "kind": step["kind"],
                          "change": table + strength, "table": table, "strength": strength,
                          "other": other, "error": error, "apart": apart,
                          "told": step.get("at"), "score": step.get("score"),
                          "winner": step.get("winner"), "sides": step.get("sides"),
                          "listed": step.get("listed", True),
                          "news": step.get("news")})  # fmt: skip
    return found


def health(app: Application, s: Selection) -> dict:
    """What is missing, late, disputed or left open, and how old the last word is."""
    world = app.world(s)
    p, records = world.projection, world.place.records
    marks = p.record["watermarks"]
    news = records.arrived(None, (s.cutoff, marks))
    day = [n for n in news if n[0] > s.cutoff - timedelta(days=1)]
    return {
        "refused": p.refused,
        "flags": [f._asdict() for f in p.flags],
        "last": stamp(news[-1][0]) if news else None,
        "records": len(news),
        "new": sum(kind != "intake" for _, kind, _ in day),
        "corrections": sum(r > 1 and kind in ("action", "result") for _, kind, r in day),
        "open": max((r["open"] for r in _open(world)), default=0.0),
        "watermarks": marks,
        "sources": [{"name": x.source, "mode": x.mode} for x in records.sources],
    }


def _open(world: World):
    if world.before is None:
        return
    for t in world.season.competition.ids:
        for event in _asked(world.before, t).values():
            yield {"open": _share(world.before, event)[2]}


# Explore.


def explore(app: Application, s: Selection) -> dict:
    """Every sport with what can be asked of it, and this competition's table."""
    place, sports = app.place(s), []
    for p in app.places.values():
        one = _exhibit(app, p, s if p is place else None)
        sports.append({"sport": p.sport, "competition": p.competition, "title": p.title,
                       "supports": explorer.supports(one)})  # fmt: skip
    body = {"sports": sports, "table": None, "why": None}
    if place.open is None:
        return body | {"why": place.lacks.get("season")}
    world = app.world(s)
    if world.refused or world.clash:
        return body | {"why": world.refused or world.clash}
    return body | table(app, s)


def _exhibit(app: Application, place, s: Selection | None) -> explorer.Exhibit:
    if place.open is None:
        return explorer.Exhibit(place.title, place.note, place.rules.sport, place.played,
                                names=place.names, invented=place.invented, lacks=place.lacks)  # fmt: skip
    cutoff = s.cutoff if s else place.opening or place.end

    def made():
        reading = place.read(cutoff)
        season, games = reading.season, {}
        provider = place.chances(season)
        for f in season.fixtures:
            if f.status in ("settled", "in_progress") and place.versions(reading, f.id):
                try:
                    policy = _plays(provider, season, f)
                except Unsupported:
                    policy = None
                games[f.id] = explorer.Played(f.home, f.away, (), place.rules, policy, f.starts)
        return explorer.Exhibit(place.title, place.note, place.rules.sport, games, season,
                                provider, place.names, place.invented, place.lacks,
                                ahead=not place.hours)  # fmt: skip

    return app._once((place.key, "exhibit", cutoff), made)


def _stands(season) -> dict[str, dict]:
    """What each side has so far, by the results known: games, points and margin."""
    rules = season.competition
    win, level, loss = rules.points or (1, 0, 0)
    # What each scored is told only where the table goes by it.
    more = ("scored",) if rules.ranking is not None and "scored" in rules.ranking.codes else ()
    now = {t: dict.fromkeys(("played", "won", "drew", "lost", "points", "margin", *more), 0)
           for t in rules.ids}  # fmt: skip
    for g in season.given:
        now[g.team]["points"] += g.points
        now[g.team]["given"] = now[g.team].get("given", 0) + g.points
    for f in season.fixtures:
        if f.result is None or f.stage != REGULAR:
            continue
        for t, sign in ((f.home, 1), (f.away, -1)):
            row, won = now[t], f.result.winner * sign
            row["played"] += 1
            row["won" if won > 0 else "lost" if won < 0 else "drew"] += 1
            row["points"] += win if won > 0 else loss if won < 0 else level
            if row["margin"] is not None:
                by = f.result.margin
                row["margin"] = None if by is None else row["margin"] + sign * by
            if row.get("scored") is not None:
                own = f.result.home if sign > 0 else f.result.away
                row["scored"] = None if own is None else row["scored"] + own
    return now


def table(app: Application, s: Selection) -> dict:
    """Where every team stands and where it is heading."""
    world = app.world(s)
    future, rules = world.future, world.season.competition
    asked = list(_asked(future, rules.ids[0]))
    ahead: Mapping = {}
    if rules.ranking is not None:
        ahead = {r["team"]: r for r in future.standings()}
    rows = []
    for t in rules.ids:
        events = _asked(future, t)
        rows.append({
            "team": t,
            **{k: ahead.get(t, {}).get(k) for k in ("won", "drew", "lost", "wins", "points")},
            "chances": {w: _share(future, events[w])[0] for w in asked},
            "was": {w: _share(world.before, events[w])[0] for w in asked}
            if world.changed else None,
        })  # fmt: skip
    if not world.place.hours:  # Said only where it is so: a league told by its results alone.
        now = _stands(world.season)
        rows = [{**r, "now": now[r["team"]]} for r in rows]
        # Those as likely to win it stand as they are heading, and then as they do in the table.
        orders = {} if rules.ranking is None else world.season.standings().orders
        at = {t: n for order in orders.values() for n, tied in enumerate(order) for t in tied}
        rows.sort(key=lambda r: (-(r["points"] or 0), -r["now"]["points"],
                                 at.get(r["team"], 0), -(r["now"]["margin"] or 0), r["team"]))  # fmt: skip
        first = _main(future)[0]
        rows.sort(key=lambda r: -(r["chances"][first] or 0))
        return {"table": rows, "asked": asked, "competition": describe(rules)}
    first = _main(future)[0]
    rows.sort(key=lambda r: (-(r["chances"][first] or 0), r["team"]))
    return {"table": rows, "asked": asked, "competition": describe(rules)}


def team(app: Application, s: Selection, team: str | None = None) -> dict:
    """One team: its chances, its games, its players and how its season may end."""
    world = app.world(s)
    id, season = _team(world, team), world.season
    asked = _asked(world.future, id)
    body = {
        "team": id,
        "chances": [_told(world, id, w) for w in asked],
        "games": [_placed(world, f.id) for f in world.future.season.fixtures if id in f.sides],
        "players": None if world.place.hours else False, "why": None,
    }  # fmt: skip
    try:
        book = app._once(("book", world.place.key, s.cutoff), lambda: world.place.book(season))
    except Unsupported as why:
        return body | {"why": str(why)}
    people = []
    for who in book.roster(id):
        games = [a for a in book.history(who) if a.played]
        people.append({"who": who, "games": len(games),
                       "seconds": sum(a.seconds or 0 for a in games) / max(1, len(games)),
                       "next": book.availability(who)["next"][:1]})  # fmt: skip
    people.sort(key=lambda p: (-p["seconds"], p["who"]))
    return body | {"players": people}


def player(app: Application, s: Selection, who: str) -> dict:
    """One player as known at the cutoff: their games, rates, absences and time on the floor."""
    world = app.world(s)
    book = app._once(("book", world.place.key, s.cutoff),
                     lambda: world.place.book(world.season))  # fmt: skip
    profile = book.profile(who)
    return {
        "who": who,
        "name": book.name(who),
        "profile": profile,
        "history": [a.to_dict() for a in book.history(who)],
        "availability": book.availability(who),
        "with_without": book.with_without(who),
        "on_off": book.on_off(who) if book.floors else None,
        "note": book.note,
        "known": stamp(world.season.cutoff),
    }


# From a chance back to what made it.


def trace(
    app: Application, s: Selection, team: str | None = None, what: str | None = None,
    back: int | None = None,
) -> dict:  # fmt: skip
    """One team's chance taken apart: what it was to begin with, and each game that moved it.

    From ``back`` days before the cutoff. 0 is the start of the season,
    and nothing is what the place says.
    """
    world = app.world(s)
    id = _team(world, team)
    main = _main(world.before) if world.before else []
    what = what or (main and main[0])
    if what not in main:
        raise Unsupported(f"only {' and '.join(main) or 'nothing'} is followed day by day")
    back = world.place.back if back is None else back or None
    whole = len(app._noons(world.place, s.cutoff))
    days, steps, opening = app._since(world, back), [], None
    for day in days:
        if "refused" in day:
            continue
        if opening is None:
            opening = {"at": day["at"], "chance": day["chances"][id][what]}
        steps += [{"from": day["from"], "at": day["at"], **row}
                  for row in _by(day.get("steps", []), id, what)]  # fmt: skip
    now = _told(world, id, what)
    before = now.get("was", now["chance"])
    held = None
    if opening and None not in (opening["chance"], before):
        held = before - opening["chance"] - sum(x["change"] for x in steps)
    return {
        "team": id, "what": what, "now": now, "before": before, "opening": opening,
        "steps": steps, "left": held, "back": back,
        "start": back is None or back + 1 >= whole,
        "line": [[d["at"], None if "refused" in d else d["chances"][id][what]] for d in days],
    }  # fmt: skip


LATER = {"worth": None, "error": None, "later": True}
"""Stands for what a game was worth until it is asked for on its own."""


def _stake(app: Application, world: World, f, team: str, what: str) -> dict:
    """What a game's result is worth to a chance: the home side winning less it losing."""
    if f.status == "settled":
        for day in app._when(world, f.id):
            for step in day.get("steps", []):
                row = step["by"].get(what, {}).get(team)
                if step["fixture"] == f.id and step["kind"] == "results":
                    if row is None:
                        return {"worth": 0.0, "error": None, "clear": False, "as_of": day["from"]}
                    if row[2] is not None:
                        # By who had won as it was told then. What a correction did is a step of
                        # its own, and changes nothing of what the game had been worth.
                        worth = (row[0] - row[2]) * step["winner"]
                        return {"worth": worth, "error": row[4], "clear": _clear(worth, row[4]),
                                "as_of": day["from"], "told": step["winner"]}  # fmt: skip
        return {"worth": None, "error": None, "why": "it cannot be put in the other way"}
    if world.before is None:
        return {"worth": None, "error": None, "why": world.refused}

    def made():
        return [world.before.scenario(force={f.id: side}) for side in (f.away, f.home)]

    s = world.selection
    lost, won = app._once(("ways", world.place.key, s.cutoff, s.draws, s.seed, f.id), made)
    try:
        told = SeasonComparison(lost, won).probability(_asked(won, team)[what])
    except Unsupported as why:
        return {"worth": None, "error": None, "why": str(why)}
    return {"worth": told.delta, "error": told.standard_error, "as_of": stamp(s.cutoff),
            "clear": _clear(told.delta, told.standard_error)}  # fmt: skip


def stake(
    app: Application, s: Selection, id: str, team: str | None = None, what: str | None = None
) -> dict:  # fmt: skip
    """What one game's result is or was worth to a chance, on its own.

    It is what ``game`` and ``outcome`` have as ``stake``. For a game
    that is over it takes the whole day it was played on, which is far
    longer than the rest, so a page asks them for ``stake="later"`` and
    for this when all else is shown.
    """
    world = app.world(s)
    f = world.season.fixture(id)
    if world.refused:
        raise Unsupported(world.refused)
    who, what = _team(world, team), what or _main(world.before)[0]
    return {"id": id, "team": who, "what": what, "stake": _stake(app, world, f, who, what)}


def _later(stake: str, f) -> bool:
    if stake not in ("now", "later"):
        raise ValueError("what a game is worth is asked for now or later")
    return stake == "later" and f.status == "settled"


def game(
    app: Application, s: Selection, id: str, team: str | None = None, what: str | None = None,
    stake: str = "now",
) -> dict:  # fmt: skip
    """One game as far as it was known: its chance all along and what each possession did.

    With ``stake="later"`` it does not wait for what a finished game was worth.
    """
    place = app.place(s)
    if place.open is None:
        return _alone(place, id)
    world = app.world(s)
    season, f = world.season, world.season.fixture(id)
    body = {"id": id, **_listed(world, f), "curve": [], "possessions": [], "why": None,
            "team": None, "what": None, "stake": None}  # fmt: skip
    if not world.refused:
        body |= {"team": _team(world, team), "what": what or _main(world.before)[0]}
        body["stake"] = LATER if _later(stake, f) else (
            _stake(app, world, f, body["team"], body["what"]))  # fmt: skip
    try:
        if actions := current(place.versions(world.reading, id)):
            if "possession" not in units(place.rules, actions).levels:
                policy = None if world.refused else _plays(_chances(app, world, f), season, f)
                told = explorer.Played(f.home, f.away, actions, place.rules, policy, f.starts,
                                       f.stage, "the records")  # fmt: skip
                return body | {"alone": explorer.game(id, told, f.result)}
        told, names = _followed(app, world, f), place.names
    except (Unsupported, ValueError) as why:
        return body | {"why": str(why)}
    state = {r.action.id: r.state for r, _ in told.rows}
    clocked = place.rules.sport.clock
    body["opened"] = told.start
    body["curve"] = [
        [place.rules.elapsed(r.state) if clocked else n, c, r.state.home, r.state.away,
         r.state.period, r.state.clock]
        for n, (r, c) in enumerate(told.rows)
    ]  # fmt: skip
    named = _Names(names)
    for moved, unit, held in told.possessions:
        after = state[held[-1].id]
        plain = [a for a in held if a.kind in PLAYED] or held[-1:]
        body["possessions"].append({
            "n": unit.number, "side": unit.side, "by": moved, "period": after.period,
            "clock": after.clock, "home": after.home, "away": after.away,
            "at": held[-1].available_at and stamp(held[-1].available_at),
            "actors": list(dict.fromkeys(x for a in plain for x in a.actors)),
            "items": [_item(named, a) for a in plain[-5:]],
        })  # fmt: skip
    return body


PLAYED = ("score", "attempt", "turnover", "foul")


class _Names:
    def __init__(self, actors):
        self.actors = actors


def _alone(place, id: str) -> dict:
    """A game of a sport with no season here, by its actions alone."""
    if id not in place.played:
        raise KeyError(f"no game {id!r} is here")
    told = explorer.game(id, place.played[id])
    return {"id": id, "home": told["home"], "away": told["away"], "alone": told,
            "why": place.lacks.get("chances"), "curve": [], "possessions": []}  # fmt: skip


def _chances(app: Application, world: World, f):
    """What a game is followed with. One that is over has no part in its own chances."""
    if f.status == "settled":
        return app._beforehand(world.place, world.season, f)
    return world.before.plan.provider if world.before else None


def _followed(app: Application, world: World, f):
    """A game's possessions, by the strengths known when it began, or now if it is still on."""
    place, s = world.place, world.selection

    def made():
        provider = _chances(app, world, f)
        if provider is None:
            raise Unsupported("there were no chances to follow it with")
        return app._follow(place, world.reading, f, provider)

    return app._once(("followed", place.key, s.cutoff, s.draws, s.seed, f.id), made)


def possession(
    app: Application, s: Selection, id: str, n: int, team: str | None = None,
    what: str | None = None,
) -> dict:  # fmt: skip
    """One possession: who was in it, what it did, and what each other end would have done.

    Everything is as of the moment it was over. Each other end is the
    game played on from where it stood when the possession began, and
    the season with it.
    """
    world = app.world(s)
    place = world.place
    turn = app._turned(place, s.cutoff, id, n)
    # The same season at that moment, with the possession as it went and the scenario kept.
    here = app.world(app.select({**s.to_dict(), "turned": None, "date": None,
                                 "cutoff": stamp(turn.over)}))  # fmt: skip
    f = here.season.fixture(id)
    body = {
        "game": id, "possession": n, "at": stamp(turn.over), "home": f.home, "away": f.away,
        "stood": _where(turn.state), "ended": _where(turn.ended),
        "wins": {"before": turn.stood.wins(), "after": turn.happened.wins(), "known": None},
        "items": [_item(_Names(place.names), a) for a in turn.held],
        "players": _present(app, world, f, turn), "ways": [], "why": None, "chance": None,
        "kept": _says(s.scenario, here.season, here.place), "put": s.scenario.force.get(id),
        "selection": here.selection.to_dict(),
    }  # fmt: skip
    if here.refused:
        return body | {"why": here.refused}
    if here.clash:
        return body | {"why": f"what was put in does not hold at that moment: {here.clash}"}
    # What came next may have been told at the same moment, such as who took the rebound. The
    # season at that moment has it, so its chance of this game is told beside the possession's.
    odds = _odds(here.before.plan, f)
    body["wins"]["known"] = odds and odds["home"]
    id_, what = _team(here, team), _ask(here, what)
    event = _asked(here.future, id_)[what]
    body |= {"team": id_, "what": what, "chance": _share(here.future, event)[0]}
    for label, way in turn.ways.items():
        row = {"way": label, "chance": way.chance, "wins": None, "after": None, "change": None,
               "error": None, "clear": False, "selection": None, "simulation": None,
               "why": None}  # fmt: skip
        body["ways"].append(row)
        try:
            # Made exactly as it is once it is chosen, so it cannot say anything else then.
            there = app.world(app.select({**here.selection.to_dict(), "date": None,
                                          "turned": Turned(id, n, label)}))  # fmt: skip
            after = there.future
            told = SeasonComparison(here.future, after).probability(event)
        except (Unsupported, ValueError, KeyError) as why:
            row["why"] = str(why.args[0] if isinstance(why, KeyError) and why.args else why)
            continue
        row |= {"wins": _odds(after.plan, after.season.fixture(id))["home"],
                "after": told.after, "change": told.delta, "error": told.standard_error,
                "clear": _clear(told.delta, told.standard_error),
                "selection": there.selection.to_dict(), "simulation": after.id}  # fmt: skip
    return body


def _where(state) -> dict:
    return {"home": state.home, "away": state.away, "period": state.period,
            "clock": state.clock, "ball": state.possession}  # fmt: skip


def _present(app: Application, world: World, f, turn) -> dict:
    """Who acted in a possession, and who was on the floor if the lineups were known by now."""
    acted = list(dict.fromkeys(x for a in turn.held for x in a.actors))
    body = {"acted": acted, "floor": None, "why": None}
    try:
        book = app._once(("book", world.place.key, world.selection.cutoff),
                         lambda: world.place.book(world.season))  # fmt: skip
    except Unsupported as why:
        return body | {"why": str(why)}
    floor = book.floors.get(f.id)
    if floor is None:
        return body | {"why": "who was on the floor is known once the game is over"}
    played = world.place.rules.elapsed(turn.state)
    body["floor"] = {side: list(floor.lineups.on(side, played) or ()) for side in ("home", "away")}
    return body


# Simulate.


def simulate(app: Application, s: Selection, team: str | None = None) -> dict:
    """The season that is left: the next games either way, and what was put in has done."""
    world = app.world(s)
    id, future = _team(world, team), world.future
    what = _main(future)[0]
    body = {
        "team": id, "what": what, "now": _told(world, id, what),
        "assumptions": list(future.plan.assumptions),
        "provider": {"name": future.plan.provider.name, "id": future.plan.provider.id,
                     "note": getattr(future.plan.provider, "note", "")},
        "changes": None, "next": [],
    }  # fmt: skip
    if world.changed:
        body["changes"] = _changes(world.comparison)
    season = future.season
    ahead = [f for f in season.remaining if None not in f.sides and f.status != "in_progress"]
    under = [f for f in season.fixtures if f.status == "in_progress"]
    ahead.sort(key=lambda f: (f.starts is None, f.starts, f.id))
    for f in [*under, *ahead][:NEXT]:
        body["next"].append({**_placed(world, f.id), "stake": _worth(app, world, f, id, what)})
    return body


def outcome(
    app: Application, s: Selection, id: str, team: str | None = None, what: str | None = None,
    stake: str = "now",
) -> dict:  # fmt: skip
    """One game as it stands in the season that was put in, and what either result would do to it.

    ``game`` tells the same game as it was. This is where one is chosen.
    """
    world = app.world(s)
    place, f = world.place, world.future.season.fixture(id)
    who, what = _team(world, team), _ask(world, what)
    body = {**_placed(world, id), "team": who, "what": what, "possessions": None}
    was = world.season.fixture(id)
    later = _later(stake, was)
    if f.status == "settled":
        # It is over, so this is what it was worth when it was played.
        body["stake"] = LATER if later else _stake(app, world, was, who, what)
    else:
        body["stake"] = _worth(app, world, f, who, what)
    actions = current(place.versions(world.reading, id))
    if actions and "possession" in units(place.rules, actions).levels:
        body["possessions"] = len(shares(place.rules, actions))
    return body


def _worth(app: Application, world: World, f, team: str, what: str) -> dict:
    """What a game to come is worth in the season as it was put in."""
    future = world.future

    def made():
        return [future.scenario(force={f.id: side}) for side in (f.away, f.home)]

    try:
        lost, won = app._once(("worth", future.id, f.id), made)
        told = SeasonComparison(lost, won).probability(_asked(won, team)[what])
    except Unsupported as why:
        return {"worth": None, "error": None, "why": str(why)}
    return {"worth": told.delta, "error": told.standard_error, "lost": told.before,
            "clear": _clear(told.delta, told.standard_error),
            "won": told.after}  # fmt: skip


def tournament(app: Application, s: Selection, team: str | None = None) -> dict:
    """The bracket: how far each team goes, and one team's routes, opponents and last games."""
    world = app.world(s)
    future, rules = world.future, world.season.competition
    if rules.bracket is None:
        raise Unsupported("this competition has no knockout rounds. Its table decides it")
    id = _team(world, team)
    rounds = list(rules.bracket.rounds)
    reach = {
        t: {w: _share(future, e)[0] for w, e in _asked(future, t).items()} for t in rules.ids
    }  # fmt: skip
    out = exits(future, id)
    found = [
        {"steps": [[x.round, x.opponent] for x in r.steps], "chance": r.chance,
         "through": r.through, "error": r.standard_error}
        for r in routes(future, id, least=20)[:6]
    ]  # fmt: skip
    return {
        "team": id, "rounds": rounds, "reach": reach, "routes": found,
        "met": _met(future, id), "example": _example(future, id),
        "exits": {"champion": out.champion, "misses": out.misses,
                  "by": [[e.opponent, e.chance, e.meets] for e in out.by[:6]]},
    }  # fmt: skip


def scenarios(app: Application, s: Selection, team: str | None = None) -> dict:
    """Every scenario kept for this competition, played at this cutoff and set side by side."""
    place, rows = app.place(s), []
    here = app.world(app.select({**s.to_dict(), "scenario": None, "turned": None}))
    id = _team(here, team)
    what = _main(here.future)[0]
    for name, held in sorted(app.kept.body["scenarios"].items()):
        if (held["sport"], held["competition"]) != place.key:
            continue
        put = {"scenario": held["changes"] or None, "turned": held["turned"]}
        try:
            one = app.select({**s.to_dict(), **put})
        except (Unsupported, ValueError, KeyError) as why:
            rows.append({"name": name, "note": held["note"], "selection": None, "simulation": None,
                         "clash": str(why), "says": [], "told": None, "moves": False})  # fmt: skip
            continue
        world = app.world(one)
        row = {"name": name, "note": held["note"], "selection": one.to_dict(),
               "simulation": world.after and world.after.id, "clash": world.clash,
               "says": _says(one.scenario, world.season, place), "told": None,
               "moves": one.cutoff != s.cutoff}  # fmt: skip
        if world.after is not None:
            row["told"] = {t: _told(world, t, what) for t in world.season.competition.ids}
        rows.append(row)
    return {"team": id, "what": what, "rows": rows,
            "now": {t: _told(here, t, what) for t in here.season.competition.ids}}  # fmt: skip


def studio(app: Application, s: Selection, team: str | None = None, path: str | None = None) -> dict:  # fmt: skip
    """Several things different at once, taken apart, with a way through the knockout rounds on
    top. See ``studio``."""
    from .studio import studio as made

    return made(app, s, team, path)


# Replay.


def night(app: Application, s: Selection) -> dict:
    """Every chance through the day looked at, as each record arrived, up to the cutoff."""
    world = app.world(s)
    place, rules = world.place, world.season.competition
    zone = ZoneInfo(rules.zone)
    games = [f for f in world.season.fixtures if f.starts and None not in f.sides
             and f.starts.astimezone(zone).date() == s.date]  # fmt: skip
    if not games:
        raise Unsupported(f"no game was to be played on {s.date}")
    first = min(f.starts for f in games) - timedelta(minutes=5)
    last = min(max(f.starts for f in games) + timedelta(hours=4), s.cutoff)
    if last <= first:
        raise Unsupported("none of its games had begun by then")
    times, at = [], first
    while at < last:
        times.append(at)
        # Without the hours of the games there is only what was before them and what came after.
        at = at + EVERY if place.hours else last
    times.append(last)

    def make(tell):
        projector = Projector(place.records, place.provider, draws=s.draws, seed=s.seed,
                              partial=place.partial)  # fmt: skip
        found = []
        for n, at in enumerate(times):
            tell(f"{n + 1} of {len(times)} projections")
            p = projector.at(at)
            row = {"at": stamp(at), "refused": p.refused, "flags": len(p.flags),
                   "live": {id: [g["home"], g["away"], g["period"], g["clock"], g["chance"]]
                            for id, g in p.record["live"].items()}}  # fmt: skip
            if not p.refused:
                future = projector.future(p)
                row["simulation"], row["chances"] = future.id, _points(future, _main(future))
            found.append(row)
        return found

    key = (place.key, "night", first, last, s.draws, s.seed)
    return {"games": [_listed(world, f) for f in games], "line": app._job(key, make)}


def season(app: Application, s: Selection) -> dict:
    """The whole season so far, a projection each noon."""
    world = app.world(s)
    return {"days": app._since(world, why=False),
            "main": _main(world.before) if world.before else []}  # fmt: skip


# Ask.


def ask(app: Application, s: Selection, question: str | None = None, at: str | None = None,
        team: str | None = None, target: str | None = None, time: str | None = None,
        given: str | None = None) -> dict:  # fmt: skip
    """A question in words, of the season as it was and as it was put in, side by side.

    With ``at``, a time or ``now``, it is asked of the prediction published by then instead, of
    its own simulated seasons and no others: see ``published.seasons``. In place of a question
    a team and a target may be given, with a time and what is given, one thing to a line: see
    ``phrases.compose``.
    """
    from . import phrases
    from .ask import World as Asked
    from .ask import ask as answer
    from .published import seasons
    from .trust import of as relied

    place, saved, world = app.place(s), None, None
    if question:
        if target:
            raise ValueError("give a question, or a team and a target, and not both")
        # None of these is part of a question that is written out, and one let go without a word
        # would be another question answered.
        if apart := [k for k, v in (("team", team), ("time", time), ("given", given)) if v]:
            how = {"team": "name the team in it", "time": "say the time in it, as in "
                   "wins(TEAM, next(3))", "given": f"write it in, as in: {question} given EVENT"}  # fmt: skip
            raise ValueError(f"a question that is written out takes no {' or '.join(apart)} beside "
                             f"it: {'; '.join(how[k] for k in apart)}")  # fmt: skip
    elif not target and (apart := [k for k, v in (("time", time), ("given", given)) if v]):
        raise ValueError(f"{' and '.join(apart)} goes with a target")
    if at:
        saved = seasons(app, s, None if at == "now" else at)
        sides = [(f"as published by {saved.record['available']}", saved.future)]
    else:
        world = app.world(s)
        if world.refused:
            raise Unsupported(world.refused)
        sides = [("as it was", world.before)]
        if world.changed:
            sides.append(("with what was put in", world.future))
    if target:
        if not team:
            raise ValueError("a target is of a team: give the team too")
        question = phrases.compose(sides[0][1].competition, team, target, time,
                                   given=(given or "").splitlines())  # fmt: skip

    def past():
        from ..analytics import history

        games = [current(place.versions(world.reading, f.id)) for f in world.season.fixtures
                 if f.status == "settled"]  # fmt: skip
        games = [g for g in games if g]
        if not games:
            return None
        return history(place.rules, games)

    def made(future):
        if world is None:
            # A prediction is of the season. Past games and players were no part of it.
            return Asked(future=future, only="a published prediction is asked of its simulated "
                         "seasons alone. Ask this of the time that is selected")  # fmt: skip
        try:
            book = app._once(("book", place.key, s.cutoff), lambda: place.book(world.season))
        except Unsupported:
            book = None
        return Asked(future=future, book=book,
                     history=app._once(("past", place.key, s.cutoff), past))  # fmt: skip

    said, sentences = phrases.examples(sides[0][1].competition)
    body = {"question": question, "prediction": saved and saved.to_dict(), "answers": [],
            "names": made(sides[0][1]).vocabulary(),
            "said": said, "sentences": sentences,
            "targets": phrases.targets(sides[0][1].competition),
            "kept": [{"name": n, **q} for n, q in sorted(app.kept.body["questions"].items())
                     if (q["selection"]["sport"], q["selection"]["competition"]) == place.key]}  # fmt: skip
    if question:
        for title, future in sides:
            told = answer(made(future), question)
            changed = world is not None and future is not world.before
            body["answers"].append({
                "of": title, "text": str(told), **told.to_dict(),
                "trust": relied(app, saved.app.place(saved.selection) if saved else place,
                                told.question.to_dict(), future.season, s if changed else None)})  # fmt: skip
    return body


# Research.


def edition(app: Application, s: Selection, day: str | None = None, days: int = 7) -> dict:
    """The edition for a day, the day after the cutoff's own by default: every game of the day,
    what each result does to the season, each team's next days and how far to trust it all.

    Where editions are kept, it says what changed since the last one kept
    before it, asked the same way of the same forecast. See ``edition``.
    """
    from .edition import changes
    from .edition import edition as made

    found = made(app, s, day=day, days=days)
    if app.editions is None:
        found["changes"]["why"] = "no editions are kept here, so there is none before it"
    else:
        # With none kept before it, what it says is what the store, reading it back, gives.
        found["changes"] = changes(found, app.editions.before(found))
    if not app.place(s).hours:
        found["next"] = True  # Of the next day with a game, and not of tomorrow.
    return found


def editions(app: Application, s: Selection) -> dict:
    """The editions kept of this competition, the earliest first, as each was issued."""
    if app.editions is None:
        return {"kept": None, "why": "no folder of editions was given"}
    try:
        kept = app.editions.all(s.sport, s.competition)
    except ValueError as why:
        return {"kept": None, "why": str(why)}
    return {"kept": [{k: r[k] for k in ("id", "as_of", "for", "kept", "rebuilt", "asked")}
                     | ({"forecast": r["forecast"]} if r["forecast"] else {})
                     for r in kept], "why": None}  # fmt: skip


def issued(app: Application, s: Selection) -> dict:
    """What became of each edition issued on a schedule into the folder of editions, due by the
    selection's cutoff, the earliest first. See ``issue``."""
    from .issue import issues

    if app.editions is None:
        return {"selection": s.id, "issues": None, "why": "no folder of editions was given"}
    try:
        found = issues(app.editions.folder, s.sport, s.competition, s.cutoff)
    except ValueError as why:
        return {"selection": s.id, "issues": None, "why": str(why)}
    return {"selection": s.id, "issues": found,
            "why": None if found else "nothing was issued on a schedule into this folder"}  # fmt: skip


def slate(app: Application, s: Selection, day: str | None = None) -> dict:
    """Each game of a day, the cutoff's own by default, as the editions issued on a schedule up
    to the cutoff left it: the last forecast of it issued before it started, with its edition
    and time, and marked stale where a later issue could not forecast it. See ``slate``."""
    from .slate import slate as made

    if app.editions is None:
        return {"selection": s.id, "for": day, "games": None,
                "why": "no folder of editions was given"}  # fmt: skip
    if day is None:
        zone = ZoneInfo(app.place(s).records.competition.zone)
        day = s.cutoff.astimezone(zone).date().isoformat()
    try:
        found = made(app.editions.folder, s.sport, s.competition, day, s.cutoff)
    except ValueError as why:
        return {"selection": s.id, "for": day, "games": None, "why": str(why)}
    return {"selection": s.id} | found


def coverage(app: Application, s: Selection) -> dict:
    """How far the editions issued on a schedule up to the cutoff reached each game before it
    started. See ``slate.coverage``."""
    from .slate import coverage as made

    if app.editions is None:
        return {"selection": s.id, "games": None, "total": None,
                "why": "no folder of editions was given"}  # fmt: skip
    try:
        return {"selection": s.id} | made(app.editions.folder, s.sport, s.competition, s.cutoff)
    except ValueError as why:
        return {"selection": s.id, "games": None, "total": None, "why": str(why)}


def published(app: Application, s: Selection, at: str | None = None, back: int = 1) -> dict:
    """What a watch had published by a time, now where none is given, exactly as it was kept,
    and what moved since the prediction ``back`` days before it. See ``published``."""
    from .published import published as made

    return made(app, s, at, back)


def timeline(app: Application, s: Selection) -> dict:
    """Every prediction of a watch there is to open, as things are now. See ``published``."""
    from .published import timeline as made

    return made(app, s)


def again(app: Application, s: Selection, which: str = "tonight", at: str | None = None) -> dict:
    """One day a watch published, made again now from the same saved input, and whether it is
    the same. See ``published``."""
    from .published import again as made

    return made(app, s, which, at)


def forecast(app: Application, s: Selection, day: str | None = None, days: int = 7) -> dict:
    """Every horizon of a selection, and its answers for a day and the days after it.

    All of it is read from the selection's own simulated seasons. See ``horizons``.
    """
    from .horizons import Forecast

    return Forecast(app, s).to_dict(day, days)


def final(app: Application, s: Selection) -> dict:
    """Where the season ends: each team's final record and places, what is proved of them, and
    the postseason round by round, from the same seasons as every other view."""
    from .horizons import Forecast

    f = Forecast(app, s)
    return {"selection": f.id, "table": f.table(), "postseason": f.postseason()}


def takes(app: Application, s: Selection, question: str, level: str | None = None,
          back: int | None = None) -> dict:  # fmt: skip
    """Results of the games left that, put in together, bring the chance of something said in
    words up to a level, such as 0.8 or 80%, or back to where it was some days before."""
    from .horizons import Forecast

    if level is not None:
        text = str(level).strip()
        try:
            level = float(text[:-1]) / 100 if text.endswith("%") else float(text)
        except ValueError:
            raise ValueError(f"{text!r} is no chance: write one as 0.8 or 80%") from None
    return Forecast(app, s).takes(question, level=level, back=back)


def history(app: Application, s: Selection, team: str | None = None, what: str = "champion",
            game: str | None = None, at: str | None = None, ago: int | None = None) -> dict:  # fmt: skip
    """What the editions kept said before the selection's cutoff: a team's chance edition by
    edition, with its largest move and the results that came in between; every forecast of a
    game; or the edition that was the latest at a time, or some days before. See ``history``."""
    from .history import told

    return {"selection": s.id, **told(app, s, team=team, what=what, game=game, at=at, ago=ago)}


def together(app: Application, s: Selection) -> dict:
    """Whether the selection's answers hold together as one simulated world, and where they are
    apart on purpose."""
    from .horizons import Forecast

    f = Forecast(app, s)
    return {"selection": f.id, **f.together()}


def centre(app: Application, s: Selection, question: str | None = None, team: str | None = None,
           what: str | None = None, game: str | None = None, day: str | None = None,
           level: str | None = None, back: int | None = None, top: str | None = None,
           days: int | None = None, at: str | None = None) -> dict:  # fmt: skip
    """Every question the selection can be asked, each with whether it can be answered and why
    not; or one of them answered, with what it rests on. See ``centre``. With ``at``, a time or
    ``now``, they are asked of the prediction published by then, of its own saved input and its
    own simulated seasons: see ``published.seasons``."""
    from . import centre as asked
    from .published import seasons

    given = {k: v for k, v in (("team", team), ("what", what), ("game", game), ("day", day),
                               ("level", level), ("back", back), ("top", top), ("days", days))
             if v is not None}  # fmt: skip
    if question is None:
        if given:
            raise ValueError(f"name a question to give it {', '.join(given)}")
    ask = lambda app, s: (asked.catalogue(app, s) if question is None else  # noqa: E731
                          asked.ask(app, s, question, **given))  # fmt: skip
    if not at:
        return ask(app, s)
    saved = seasons(app, s, None if at == "now" else at)
    key = ("centre", saved.record["name"], question, *sorted(given.items()))
    told = app._job(key, lambda tell: ask(saved.app, saved.selection))
    return told | {"prediction": saved.to_dict()}


def insight(app: Application, s: Selection, of: str = "moved", at: str | None = None,
            since: str | None = None, back: int | None = None, team: str | None = None,
            what: str | None = None, question: str | None = None, days: int | None = None,
            size: int | None = None, top: int | None = None) -> dict:  # fmt: skip
    """What moved since an earlier prediction and why, which games to come matter most, and which
    results do most together. See ``insight``."""
    from .insight import insight as told

    return told(app, s, of, at=at, since=since, back=back, team=team, what=what,
                question=question, days=days, size=size, top=top)  # fmt: skip


def predictions(app: Application, s: Selection, over: str | None = None, at: str | None = None,
                what: str | None = None, top: int | None = None) -> dict:  # fmt: skip
    """Everything predicted of a day, some days, the rest of the table, the playoffs or how the
    season ends, with what would change the picture most. See ``predictions``."""
    from .predictions import predictions as told

    return told(app, s, over, at=at, what=what, top=top)


def believe(app: Application, s: Selection, thing: str, chance: str, because: str | None = None,
            sure: str | None = None, near: str | None = None, at: str | None = None) -> dict:  # fmt: skip
    """What has to be true for a chance somebody gives to something to be right, and the results
    to come that would tell one explanation from another. See ``beliefs``."""
    from .beliefs import believe as told

    return told(app, s, thing, chance, because=because, sure=sure, near=near, at=at)


def between(app: Application, s: Selection, thing: str, one: str, two: str,
            at: str | None = None) -> dict:  # fmt: skip
    """Where two people who give a chance to the same thing are apart, and the first result to come
    that would show it. What each holds is an object: ``chance``, ``holds``, ``because``, ``sure``,
    and what they took it of. See ``between``."""
    from .between import between as told

    return told(app, s, thing, one, two, at=at)


def travel(app: Application, s: Selection) -> dict:
    """The clock of a season that is travelled, the round played on it and what was known then,
    without a forecast. See ``travel``."""
    from .travel import travel as told

    return told(app, s)


def otherwise(app: Application, s: Selection, team: str | None = None, what: str | None = None,
              learn: bool = False) -> dict:  # fmt: skip
    """A season in which some results went another way, week by week beside the season that was.
    See ``otherwise``."""
    from .otherwise import otherwise as told

    return told(app, s, team, what, learn)


def record(app: Application, s: Selection, player: str | None = None) -> dict:
    """How somebody has done over every round of a travelled season. See ``record``."""
    from .record import record as told

    return told(app, s, player)


def reveal(app: Application, s: Selection) -> dict:
    """What the season played out says of a round's question, once somebody has given a chance of
    their own. See ``travel``."""
    from .travel import reveal as told

    return told(app, s)


def follow(app: Application, s: Selection, given: str, at: str | None = None,
           what: str | None = None, days: int | None = None) -> dict:  # fmt: skip
    """What follows from one or more things that may happen, one to a line. See ``predictions``."""
    from .predictions import follow as told

    return told(app, s, given, at=at, what=what, days=days)


def predict(app: Application, s: Selection, day: str | None = None, team: str | None = None) -> dict:  # fmt: skip
    """What can be predicted now, from a game that is on to how the season ends, what somebody said
    of it, and what came. See ``predict``."""
    from .predict import predict as told

    return told(app, s, day, team)


def trust(app: Application, s: Selection) -> dict:
    """Which questions forecasts like these have answered reliably in seasons gone by, how far
    ahead, and which were never looked at. See ``trust``."""
    from .trust import board

    return board(app, s)


def research(app: Application, s: Selection) -> dict:
    """What data there is, which studies, what was checked and what may be admitted. Read only."""
    from .. import study

    data = []
    for p in app.places.values():
        row = {"sport": p.sport, "competition": p.competition, "title": p.title,
               "invented": p.invented, "planned": list(p.planned), "lacks": dict(p.lacks),
               "ledgers": [], "games": len(p.played)}  # fmt: skip
        if p.open is not None:
            for source in p.records.sources:
                held = source.ledger._db.execute(
                    "SELECT kind, count(*), sum(revision>1), min(available), max(available), "
                    "count(DISTINCT event) FROM facts WHERE scope=? GROUP BY kind ORDER BY kind",
                    (source.scope.key,),
                ).fetchall()
                row["ledgers"].append({
                    "source": source.source, "mode": source.mode,
                    "kinds": [dict(zip(("kind", "records", "corrections", "first", "last",
                                        "games"), x, strict=True)) for x in held],
                })  # fmt: skip
        data.append(row)
    return {
        "data": data,
        "earliest": stamp(study.EARLIEST),
        "studies": _studies(app.studies),
        "gates": [
            ["endpoints", "the comparison the plan named before any outcome was looked at"],
            ["calibration", "chances come true as often as said"],
            ["time", "nothing it used came after its cutoff"],
            ["fresh", "no earlier study had opened the same games"],
            ["coherence", "joint chances and intervals hold together"],
            ["real", "the games were played, and not invented"],
        ],
        "service": _service(app.service, s),
        "provider": _provider(app, s),
    }


def _provider(app: Application, s: Selection) -> dict | None:
    place = app.place(s)
    if place.open is None or place.provider is None:
        return None
    world = app.world(s)
    if world.before is None:
        return None
    p = world.before.plan.provider
    return {"name": p.name, "id": p.id, "note": getattr(p, "note", ""),
            "assumptions": list(p.assumptions)}  # fmt: skip


def _studies(folder) -> dict:
    """Every study on record in a folder, and how far it got. Nothing is opened by looking."""
    from .. import chain

    if folder is None:
        return {"why": "no folder of studies was given", "rows": []}
    path = Path(folder) / "register.jsonl"
    if not path.is_file():
        return {"why": f"{folder} holds no study", "rows": []}
    rows: dict[str, dict] = {}
    for line in chain.read(path)[0]:
        row = rows.setdefault(line["study"], {"name": line["study"], "steps": [], "made_up": None,
                                              "verdict": None})  # fmt: skip
        row["steps"].append([line["step"], line["at"]])
        if line["step"] == "sealed":
            row["made_up"] = line["made_up"]
        if line["step"] == "found":
            row["verdict"] = line["result"].get("verdict")
    return {"why": None, "rows": list(rows.values())}


def _service(folder, s: Selection) -> dict | None:
    """How a service has done, where the folder of one was given."""
    from .operations import operations

    if folder is None:
        return None
    told = operations(folder)
    return {
        "state": told.state, "projections": told.projections, "crashes": told.crashes,
        "late": told.late,
        "quantities": {k: v and vars(v) for k, v in told.quantities.items()},
    }  # fmt: skip


def blind(app: Application, s: Selection) -> dict:
    """A question that was dealt without saying who it is about, as far as it has been told.
    See ``blind``."""
    from .blind import blind as told

    return told(app, s)


def foretell(app: Application, s: Selection) -> dict:
    """What the forecast said of it, once that is to be told. See ``blind``."""
    from .blind import foretell as told

    return told(app, s)


def weekon(app: Application, s: Selection) -> dict:
    """A team on a day that was dealt, what somebody said of it then and a week on. See ``weekon``."""
    from .weekon import weekon as told

    return told(app, s)


def develop(app: Application, s: Selection, player: str | None = None) -> dict:
    """How somebody's answers have changed as they went on. See ``develop``."""
    from .develop import develop as told

    return told(app, s, player)


def weektold(app: Application, s: Selection) -> dict:
    """What the forecast said on both of those days, and what moved it. See ``weekon``."""
    from .weekon import told

    return told(app, s)


VIEWS = {
    "shell": shell, "today": today, "explore": explore, "team": team, "player": player,
    "trace": trace, "game": game, "possession": possession, "simulate": simulate,
    "outcome": outcome, "stake": stake,
    "tournament": tournament, "scenarios": scenarios, "studio": studio, "night": night, "season": season,
    "ask": ask, "forecast": forecast, "final": final, "together": together, "takes": takes, "history": history, "edition": edition,
    "editions": editions, "issued": issued, "slate": slate, "coverage": coverage,
    "research": research, "centre": centre, "published": published, "again": again,
    "timeline": timeline, "insight": insight, "predictions": predictions, "follow": follow,
    "believe": believe, "between": between, "travel": travel, "reveal": reveal,
    "otherwise": otherwise, "record": record, "blind": blind, "foretell": foretell,
    "trust": trust, "predict": predict, "weekon": weekon, "weektold": weektold, "develop": develop,
}  # fmt: skip

__all__ = ["VIEWS"]
