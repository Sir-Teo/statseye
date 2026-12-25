"""A day's forecast as one edition: every game of the day, what each result may do to the season,
each team's next days, and how far all of it can be trusted. Issued once and kept as it was.

    from statseye.engine.season.edition import Editions, edition

    e = edition(app, sport="basketball", competition="nba", cutoff="2026-01-15T17:00:00Z")
    e["for"]                  # the day after the cutoff's own, by the competition's clock
    e["games"]                # every game known to start that day: forecast, or why not
    e["upsets"]               # the likeliest upsets first
    e["stakes"]               # what each result does to each side's season
    Editions(folder).keep(e)  # written once, never changed, never graded

An edition is fixed by four things, with its draws and seed, and by
nothing else:

``as_of``
    What was known: the selection's cutoff. It is also when the edition
    is issued, so asking again gives the same edition. No clock is read.
``horizon``
    The day it is for, by the competition's own clock, and the days its
    team outlook covers from that day.
``scenario``
    What was put in, in words. Every answer is conditional on it.
``questions``
    Anything else asked of it, each answered from the same seasons.

One made with the doubt about each team kept says so in ``forecast``, as
``"doubted"``. The NBA's say it since December 24, 2026, unless made with
``--exact``, and an invented league's with ``--doubt``. No other has the key.
An edition is compared only with editions of the same forecast.

Every game known to start on the day is in it, as one of ``KINDS``, with
a reason wherever there is no forecast. Nothing here is graded against
what happened, and nothing here learns anything.
"""

import json
import os
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date, datetime, timedelta
from math import sqrt
from pathlib import Path

from ...core import canonical, digest, instant, stamp
from ..future import Unsupported
from .application import Application, Selection, _main
from .dashboard import _asked
from .horizons import CONDITIONAL, UNAVAILABLE, WEEK, Forecast, _all, _won, future

FORMAT = "statseye.edition/1"
KINDS = ("forecast", "conditional", "postponed", "cancelled", "unsupported", "over")
"""What became of each game of the day in an edition.

``forecast``
    It is predicted: who wins, and by how much where that is told.
``conditional``
    It is predicted only on an assumption: it is played only if needed,
    who plays in it is not known yet, or its result was put in.
``postponed``, ``cancelled``
    As the sources have it, or as was put in. Nothing is predicted.
``unsupported``
    Nothing is predicted, and ``why`` says why.
``over``
    It was over by the time the edition is as of, with its result.
"""
QUESTIONS = 20
"""The most questions one edition answers besides."""
STAKES = 12
"""How many of the largest stakes of the day an edition lists at its top."""


def edition(
    app: Application, selection: Selection | Mapping | None = None, *,
    day: date | str | None = None, days: int = WEEK, questions: Iterable[str] = (),
    previous: Mapping | None = None, **asked,
) -> dict:  # fmt: skip
    """The edition of one selection for one day: by default the day after the cutoff's own.

    ``previous`` is an earlier edition to say what has changed since,
    such as ``Editions.before`` finds. The selection's own date is
    replaced by the day the edition is for.
    """
    if isinstance(selection, Selection) and asked:
        raise ValueError("give a selection, or what to select, not both")
    s = (
        selection
        if isinstance(selection, Selection)
        else app.select({**(selection or {}), **asked})
    )
    if type(days) is not int or not 1 <= days <= 366:
        raise ValueError("days is a whole number from 1 to 366")
    questions = list(questions)
    if len(questions) > QUESTIONS or not all(isinstance(q, str) and q.strip() for q in questions):
        raise ValueError(f"questions are up to {QUESTIONS} questions in words")
    f = future(app, replace(s, date=_target(app, s, day)))
    return _made(f, days, questions, previous)


def _target(app: Application, s: Selection, day) -> date:
    if day is not None:
        return date.fromisoformat(day) if isinstance(day, str) else day
    zone = Forecast(app, s).zone
    # What was known by the end of a day is that day's own, and the edition is for the next.
    next_ = (s.cutoff - timedelta(microseconds=1)).astimezone(zone).date() + timedelta(days=1)
    world = app.world(s)
    if world.place.hours:
        return next_
    # Many a league that somebody keeps a file of plays once a week: the next day with a game.
    days = (f.starts.astimezone(zone).date() for f in world.season.fixtures if f.starts is not None)
    return min((d for d in days if d >= next_), default=next_)


def _made(f: Forecast, days: int, questions: list[str], previous: Mapping | None) -> dict:
    from .places import option
    from .views import _put

    s, world = f.selection, f.world
    target, refused = s.date, world.refused or world.clash
    body = {
        "format": FORMAT, "id": None, "sport": s.sport, "competition": s.competition,
        "as_of": stamp(s.cutoff), "issued": stamp(s.cutoff), "for": target.isoformat(),
        "zone": f.zone.key,
        "horizon": {"for": target.isoformat(), "days": days,
                    "through": (target + timedelta(days=days - 1)).isoformat()},
        "scenario": _put(world), "questions": [],
        "asked": {"scenario": s.scenario.to_dict(), "turned": s.turned and s.turned.to_dict(),
                  "draws": s.draws, "seed": s.seed},
        "selection": s.id, "simulation": None, "why": refused or None,
        "games": [], "accounted": {}, "upsets": [], "stakes": [], "teams": [], "season": [],
        "players": None, "confidence": None, "changes": None,
    }  # fmt: skip
    if other := option(f.place):
        # Only where it has a name, so every other edition is as it always was.
        body["forecast"] = other
    horizons = {h.key: h for h in f.horizons()}
    season = world.season if refused else f.season
    listed = sorted((x for x in season.fixtures
                     if x.starts and x.starts.astimezone(f.zone).date() == target),
                    key=lambda x: (x.starts, x.id))  # fmt: skip
    body["games"] = [_account(f, x, refused) for x in listed]
    body["accounted"] = {k: n for k, n in Counter(g["kind"] for g in body["games"]).items()}
    body["players"] = _players(f, horizons["player"], listed)
    if not refused:
        body["simulation"] = f.future.id
        main = _main(f.future)
        body["upsets"] = _upsets(body["games"])
        for g in body["games"]:
            g["stakes"] = _stakes(f, g, main)
        body["stakes"] = _largest(body["games"])
        body["teams"] = _teams(f, target, days)
        body["season"] = _season(f, main)
        body["questions"] = [_question(f, q) for q in questions]
    body["confidence"] = _confidence(f, horizons, body)
    body["changes"] = changes(body, previous)
    body["id"] = _id(body)
    return body


def _id(body: Mapping) -> str:
    """An edition's name: its contents, all but what is said of the edition before it."""
    held = {k: v for k, v in body.items() if k not in ("id", "changes")}
    return digest(canonical(held))[:24]


# Every game of the day.


def _account(f: Forecast, x, refused: str | None) -> dict:
    """One game of the day, forecast or with why not."""
    from .views import _live

    put = f.selection.scenario
    row = {"id": x.id, "starts": stamp(x.starts), "home": x.home, "away": x.away,
           "stage": x.stage, "status": x.status, "kind": None, "why": None, "result": None,
           "under_way": x.status == "in_progress", "live": None, "chance": None,
           "margin": None, "score": None, "seasons": None, "put": put.force.get(x.id),
           "stakes": []}  # fmt: skip
    notes = "; ".join(x.notes)
    if x.status == "settled":
        r = x.result
        return row | {"kind": "over", "result": {"winner": r.winner, "home": r.home,
                                                 "away": r.away}}  # fmt: skip
    if x.status == "canceled":
        why = "called off by what was put in" if x.id in put.cancel else notes or "called off"
        return row | {"kind": "cancelled", "why": why}
    if x.status == "postponed":
        return row | {"kind": "postponed", "why": notes or "postponed, with no new start known"}
    if x.status == "unresolved":
        return row | {"kind": "unsupported", "why": notes or "what is known of it does not agree"}
    if refused:
        return row | {"kind": "unsupported", "why": f"no season was simulated: {refused}"}
    if None in x.sides:
        return row | {"kind": CONDITIONAL, "why": "who plays in it is not known yet"}
    game = f._game(x, f.future.plan)
    row |= {k: game[k] for k in ("chance", "margin", "score", "seasons")}
    if row["under_way"] and not (f.selection.turned and f.selection.turned.game == x.id):
        row["live"] = _live(f.world, x)["live"]
    if row["chance"] is None:
        return row | {"kind": "unsupported", "why": game["why"] or "no chance is given for it"}
    if row["put"] is not None:
        return row | {"kind": CONDITIONAL, "why": "its result is put in"}
    plays = row["seasons"] and row["seasons"]["plays"]
    if x.status == "conditional" or (plays is not None and plays < 1):
        share = "" if plays is None else f", which it is in {plays:.1%} of the seasons"
        return row | {"kind": CONDITIONAL, "why": f"it is played only if needed{share}"}
    if row["seasons"] is None:
        why = "nothing of the season rests on it, as the seasons do not play it"
        return row | {"kind": "forecast", "why": why}
    return row | {"kind": "forecast"}


def _players(f: Forecast, horizon, listed) -> dict:
    """Each game's frozen player forecast, where there are any, apart from the seasons."""
    body = {"status": horizon.status, "why": horizon.rests, "games": [], "accounted": {}}
    if f.app.frozen.get(f.place.key) is None:
        return body
    body["games"] = [f.players(x.id) for x in listed if None not in x.sides]
    body["accounted"] = dict(Counter(g["status"] for g in body["games"]))
    return body


def _upsets(games: list[dict]) -> list[dict]:
    """The games of the day by how likely the side less likely to win is to win, the likeliest
    first. A game with no favourite, or whose result was put in, is no upset."""
    found = []
    for g in games:
        if g["kind"] not in ("forecast", CONDITIONAL) or g["chance"] is None or g["put"]:
            continue
        home, away = g["chance"]["home"], g["chance"]["away"]
        if home == away:
            continue
        favourite, underdog = (g["home"], g["away"]) if home > away else (g["away"], g["home"])
        found.append({"id": g["id"], "starts": g["starts"], "favourite": favourite,
                      "underdog": underdog, "chance": min(home, away),
                      "draw": g["chance"]["draw"], "under_way": g["under_way"],
                      "if_played": g["kind"] == CONDITIONAL})  # fmt: skip
    return sorted(found, key=lambda u: (-u["chance"], u["starts"], u["id"]))


# What each result does to the season.


def _stakes(f: Forecast, g: dict, main: list[str]) -> list[dict]:
    """Each side's chance of what matters most, now and in the seasons where each result
    happens. They are the same seasons: only those in which the game went that way."""
    seasons = g["seasons"]
    if (
        g["kind"] not in ("forecast", CONDITIONAL)
        or not seasons
        or not seasons["plays"]
        or g["put"]
    ):
        return []
    future = f.future
    home, away = f.wins(g["id"], g["home"]), f.wins(g["id"], g["away"])
    ways = [("home", home), ("away", away)]
    if g["chance"]["draw"]:
        ways.append(("draw", future.plays_fixture(g["id"]) & ~home & ~away))
    given = {way: future.given(e) if future.probability(e) > 0 else None for way, e in ways}
    found = []
    for team in (g["home"], g["away"]):
        asked = _asked(future, team)
        for what in main:
            now = _told(future, asked[what])
            if now is None:
                continue
            ifs = {way: None if seasons_ is None else _told(seasons_, asked[what])
                   for way, seasons_ in given.items()}  # fmt: skip
            told = sorted((v for v in ifs.values() if v is not None), key=lambda v: v["chance"])
            swing = None
            if len(told) > 1:
                # The most the result can move it: from the way that leaves it lowest to the
                # way that leaves it highest. Those seasons are apart, so their errors add.
                lo, hi = told[0], told[-1]
                change = hi["chance"] - lo["chance"]
                error = sqrt(hi["error"] ** 2 + lo["error"] ** 2)
                swing = {"chance": change, "error": error, "clear": change > 3 * error + 1e-12}
            found.append({"team": team, "what": what, "now": now, "if": ifs, "swing": swing})
    return found


def _told(future, event) -> dict | None:
    try:
        told = future.estimate(event)
    except Unsupported:
        return None
    return {"chance": told.probability, "error": told.standard_error}


def _largest(games: list[dict]) -> list[dict]:
    """The largest stakes of the day, each a team, a question and a game, the largest first.
    What no result moves is no stake."""
    found = [{"id": g["id"], "team": r["team"], "what": r["what"], **r["swing"]}
             for g in games for r in g["stakes"] if r["swing"] and r["swing"]["chance"] > 0]  # fmt: skip
    found.sort(key=lambda r: (-r["chance"], r["id"], r["team"], r["what"]))
    return found[:STAKES]


# Each team.


def _teams(f: Forecast, target: date, days: int) -> list[dict]:
    """Each team with a game over the days looked at: the week's counts, and the run it is on."""
    rows = f.week(target, days)
    through = target + timedelta(days=days - 1)
    for row in rows:
        row["run"] = _run(f, row["team"], through)
    return rows


def _run(f: Forecast, team: str, through: date) -> dict | None:
    """The run a team is on, of wins or of losses, and the chance it is still going after every
    game it plays from now to the end of the days looked at."""
    # The season every other answer here is of. A result is never put in for a game played.
    done = sorted((x for x in f.season.fixtures
                   if team in x.sides and x.result is not None and x.starts),
                  key=lambda x: (x.starts, x.id), reverse=True)  # fmt: skip
    if not done:
        return None
    way = _won(done[0], team)
    games = 0
    for x in done:
        if _won(x, team) != way:
            break
        games += 1
    run = {"way": {1: "won", -1: "lost", 0: "drawn"}[way], "games": games, "ahead": [],
           "keeps": None, "why": None}  # fmt: skip
    future = f.future
    ahead = [x for x in future.season.fixtures
             if team in x.sides and x.result is None and x.status != "canceled" and x.starts
             and x.starts.astimezone(f.zone).date() <= through]  # fmt: skip
    run["ahead"] = [x.id for x in sorted(ahead, key=lambda x: (x.starts, x.id))]
    if not ahead:
        return run | {"why": "it has no game to come in these days"}
    if way == 0:
        return run | {"why": "a run of draws is not followed"}
    if apart := [x.id for x in ahead if not f._played(x.id)]:
        return run | {"why": f"{len(apart)} of its games are not played in these seasons"}
    keep = [(f.wins(x.id, team) if way == 1 else f._loses(x.id, team))
            | ~future.plays_fixture(x.id) for x in ahead]  # fmt: skip
    return run | {"keeps": _told(future, _all(keep))}


def _season(f: Forecast, main: list[str]) -> list[dict]:
    """Every team's chance of what matters most: what an edition after it is compared on."""
    future = f.future
    found = []
    for team in future.competition.ids:
        asked = _asked(future, team)
        found += [{"team": team, "what": w, **(_told(future, asked[w]) or
                   {"chance": None, "error": None})} for w in main]  # fmt: skip
    return found


def _question(f: Forecast, question: str) -> dict:
    try:
        told = f.ask(question)
    except (KeyError, Unsupported, ValueError) as why:
        return {"question": question, "answer": None, "why": str(why).strip("'\""), "rows": [],
                "kind": None}  # fmt: skip
    if not told["answers"]:
        return {"question": question, "answer": None, "why": "it asks nothing", "rows": [],
                "kind": None}  # fmt: skip
    # The answer of these seasons, with what was put in where anything was.
    answer = told["answers"][-1]
    return {"question": question, "answer": answer["text"], "why": None,
            "rows": answer.get("rows", []), "kind": answer.get("kind")}  # fmt: skip


# How far to trust it.


def _confidence(f: Forecast, horizons: dict, body: dict) -> dict:
    """What an edition assumes, how fresh what it was made from is, and how much its chances
    would move with other seasons drawn."""
    from .views import health

    told = health(f.app, f.selection)
    last = told["last"]
    assumes = [horizons["game"].rests]
    for key in ("season", "postseason"):
        if horizons[key].status != UNAVAILABLE:
            assumes.append(horizons[key].rests)
    if body["scenario"]:
        assumes.append(horizons["what if"].rests)
        assumes += [f"put in: {said}" for said in body["scenario"]]
    errors = [g["seasons"]["error"] for g in body["games"]
              if g["seasons"] and g["seasons"]["error"] is not None]  # fmt: skip
    errors += [r["error"] for r in body["stakes"]]
    errors += [t["run"]["keeps"]["error"] for t in body["teams"]
               if t["run"] and t["run"]["keeps"]]  # fmt: skip
    return {
        "assumes": assumes,
        "fresh": {
            "last": last,
            "silent": None if last is None else (f.selection.cutoff - instant(last)).total_seconds(),
            "records": told["records"], "new": told["new"], "corrections": told["corrections"],
            "flags": dict(sorted(Counter(x["kind"] for x in told["flags"]).items())),
            "sources": told["sources"], "watermarks": told["watermarks"],
        },
        "simulation": {"draws": f.selection.draws, "seed": f.selection.seed,
                       "id": body["simulation"], "error": max(errors, default=None)},
        "graded": False,
    }  # fmt: skip


# Since an earlier edition.


def changes(now: Mapping, before: Mapping | None) -> dict:
    """What moved from an earlier edition to this one: each game in both, and each team's
    chance of what matters most. The two are separate simulations, so a change is clear only
    where it is three times its sampling error. Two forecasts are not compared: what moved
    between them would be the change of forecast and not news."""
    if before is None:
        return {"since": None, "edition": None, "for": None, "games": [], "added": [], "gone": [],
                "teams": [], "why": "no earlier edition was given"}  # fmt: skip
    if (before["sport"], before["competition"]) != (now["sport"], now["competition"]):
        raise ValueError("an edition is compared with one of the same competition")
    if before.get("forecast") != now.get("forecast"):
        raise ValueError("an edition is compared with one made by the same forecast, and one of "
                         "these is with the doubt about each team and one without")  # fmt: skip
    if instant(before["as_of"]) >= instant(now["as_of"]):
        raise ValueError("an edition is compared with one made from what was known earlier")
    was = {g["id"]: g for g in before["games"]}
    # Of the same day, what has come to be listed for it since, and what is no longer.
    same = before["for"] == now["for"]
    added = [g["id"] for g in now["games"] if g["id"] not in was] if same else []
    gone = sorted(set(was) - {g["id"] for g in now["games"]}) if same else []
    games = []
    for g in now["games"]:
        w = was.get(g["id"])
        if w is None:
            continue
        row = {"id": g["id"], "was": w["kind"], "now": g["kind"], "home": None}
        if w["chance"] and g["chance"]:
            # A game's chance is given, not drawn, so it has no sampling error of its own.
            row["home"] = _moved(w["chance"]["home"], g["chance"]["home"], 0.0, 0.0)
        if row["home"] or row["was"] != row["now"]:
            games.append(row)
    seen = {(r["team"], r["what"]): r for r in before["season"]}
    teams = []
    for r in now["season"]:
        w = seen.get((r["team"], r["what"]))
        if w is None or w["chance"] is None or r["chance"] is None:
            continue
        teams.append({"team": r["team"], "what": r["what"],
                      **_moved(w["chance"], r["chance"], w["error"], r["error"])})  # fmt: skip
    teams.sort(key=lambda r: (-abs(r["change"]), r["team"], r["what"]))
    return {"since": before["as_of"], "edition": before["id"], "for": before["for"],
            "games": games, "added": added, "gone": gone, "teams": teams, "why": None}  # fmt: skip


def _moved(was: float, now: float, one: float | None, two: float | None) -> dict:
    error = sqrt((one or 0.0) ** 2 + (two or 0.0) ** 2)
    change = now - was
    return {"was": was, "now": now, "change": change, "error": error,
            "clear": abs(change) > 3 * error + 1e-12}  # fmt: skip


# Kept editions.


class Editions:
    """Editions as they were issued, one file each, in a folder of their own.

    Each is written once and never changed. Keeping one that is already
    kept does nothing. None is graded, and none is written anywhere
    records of what happened are kept.

    Each is checked whenever it is read: its name must be the digest of
    its contents, its file the one its name and times give, and what it
    says has changed since an earlier edition must be what comparing the
    two gives. One that fails is not read and not written over, and the
    error names its file.
    """

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)

    def _path(self, e: Mapping) -> Path:
        when = instant(e["as_of"]).strftime("%Y%m%dT%H%M%S%fZ")
        return (self.folder / e["sport"] / e["competition"] / e["for"]
                / f"{when}-{e['id']}.json")  # fmt: skip

    def keep(self, e: Mapping, *, now: datetime | None = None) -> Path:
        """Keep an edition, with when it was kept and by which code. Returns its file."""
        from ..version import running

        if e.get("format") != FORMAT:
            raise ValueError(f"an edition is of the format {FORMAT}")
        if _id(e) != e["id"]:
            raise ValueError("this edition is not as it was issued: its contents and name differ")
        path = self._path(e)
        if path.exists():
            self._same(path, e)
            return path
        now = now or datetime.now().astimezone()
        record = {"kept": stamp(now), "code": running(), "edition": e}
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f".{path.name}.{os.getpid()}.part")
        part.write_text(canonical(record) + "\n", encoding="utf-8")
        try:
            os.link(part, path)  # Never over one another program kept in the meantime.
        except FileExistsError:
            self._same(path, e)
        finally:
            part.unlink()
        return path

    def _same(self, path: Path, e: Mapping) -> None:
        """That a file already kept holds this edition, as it was kept."""
        try:
            held = json.loads(path.read_text(encoding="utf-8"))["edition"]["id"]
        except ValueError:
            held = self._record(path)  # Not whole: says why, by its file.
        except (KeyError, TypeError):
            held = None
        if held != e["id"]:
            raise ValueError(f"{path} holds another edition")
        self._compared(path, self._record(path)["edition"])

    def _record(self, path: Path) -> dict:
        """A kept file's record, once its edition is what its name and file say."""
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            e = record["edition"]
            ok = (set(record) == {"kept", "code", "edition"} and e.get("format") == FORMAT
                  and _id(e) == e["id"] and self._path(e) == path)  # fmt: skip
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise ValueError(f"{path} is not an edition as it was kept: {error}") from None
        if not ok:
            raise ValueError(f"{path} is not an edition as it was kept: its contents, its name "
                             "and its file do not agree")  # fmt: skip
        return record

    def _compared(self, path: Path, e: Mapping) -> None:
        """That what an edition says has changed is what comparing it with the one it names
        gives, as that one is kept."""
        since = e["changes"]
        if since is None:
            raise ValueError(f"{path} is not an edition as it was kept: it says nothing of "
                             "what changed")  # fmt: skip
        before = None
        if since.get("edition") is not None:
            # Its own file, by the name, day and time it gives: no other file is read.
            named = {"sport": e["sport"], "competition": e["competition"], "for": since["for"],
                     "as_of": since["since"], "id": since["edition"]}  # fmt: skip
            try:
                where = self._path(named)
            except (ValueError, TypeError, KeyError):
                where = None
            if where is None or not where.exists():
                raise ValueError(f"{path} is compared with edition {since['edition']}, which is "
                                 "not kept here")  # fmt: skip
            before = self._record(where)["edition"]
        try:
            again = changes(e, before)
        except ValueError as error:
            raise ValueError(f"{path} is not an edition as it was kept: {error}") from None
        if canonical(again) != canonical(since):
            raise ValueError(f"{path} is not an edition as it was kept: what it says has changed "
                             "is not what comparing it with the edition before gives")  # fmt: skip

    def all(self, sport: str, competition: str, day: str | None = None) -> list[dict]:
        """What is kept of a competition, the earliest first: each edition's name and times,
        whether it was made later than the time it is as of, and the name of its forecast where
        that has one. Every file is checked."""
        found = []
        root = self.folder / sport / competition
        for path in sorted(root.glob(f"{day or '*'}/*.json")):
            record = self._record(path)
            e = record["edition"]
            found.append({"id": e["id"], "as_of": e["as_of"], "for": e["for"],
                          "kept": record["kept"], "code": record["code"],
                          "rebuilt": rebuilt(e["as_of"], record["kept"]),
                          "asked": e["asked"], "forecast": e.get("forecast"),
                          "path": str(path)})  # fmt: skip
        found.sort(key=lambda r: (instant(r["as_of"]), r["for"], r["id"]))
        return found

    def find(self, sport: str, competition: str, id: str) -> Path:
        """The file an edition is kept in, by its name. No other file is read, so one that is
        broken stops none but itself."""
        if not isinstance(id, str) or not id or any(c not in "0123456789abcdef" for c in id):
            raise KeyError(f"no edition {id} is kept")
        found = sorted((self.folder / sport / competition).glob(f"*/*-{id}.json"))
        if not found:
            raise KeyError(f"no edition {id} is kept")
        if len(found) > 1:
            raise ValueError(f"edition {id} is kept more than once: " +
                             ", ".join(map(str, found)))  # fmt: skip
        return found[0]

    def at(self, path: str | Path) -> dict:
        """One kept file, checked: when it was kept, by which code, and the edition."""
        path = Path(path)
        record = self._record(path)
        self._compared(path, record["edition"])
        return record

    def read(self, sport: str, competition: str, id: str) -> dict:
        """Any edition kept of a competition, by its name: as it was kept, and checked."""
        return self.at(self.find(sport, competition, id))["edition"]

    def before(self, e: Mapping) -> dict | None:
        """The latest edition kept before one, asked the same way of the same forecast, for any
        day."""
        earlier = [r for r in self.all(e["sport"], e["competition"])
                   if (r["asked"], r["forecast"]) == (e["asked"], e.get("forecast"))
                   and instant(r["as_of"]) < instant(e["as_of"])]  # fmt: skip
        if not earlier:
            return None
        return self.read(e["sport"], e["competition"], earlier[-1]["id"])


LATE = timedelta(hours=1)
"""An edition kept more than this after the time it is as of was made later, from what was
known then: it is rebuilt, not what was said at the time."""


def rebuilt(as_of: str, kept: str) -> bool:
    """Whether an edition was kept more than ``LATE`` after the time it is as of."""
    return instant(kept) - instant(as_of) > LATE


__all__ = ["FORMAT", "KINDS", "LATE", "Editions", "changes", "edition", "rebuilt"]
