"""What was said, and when: the editions kept of a competition, read as one record of forecasts.

    from statseye.engine.season.history import History

    h = History(app, selection)
    h.said("2026-01-14T17:00:00Z")      # the edition that was the latest then
    h.game("0022500601")                # what each edition said of a game, before it was over
    h.team("DEN", "champion")           # how a chance moved, edition by edition
    h.revision("DEN", "champion")       # its largest move, and the results that came in between
    told(app, selection, ago=30)        # the edition that was the latest a month before

What the selection knows is what was said: only editions as of its cutoff
or before it are read.

Only the editions asked the way the selection is asked are read: the same
competition, what was put in, draws and seed. An edition says what it
said when it was kept, and nothing here makes another. Only ``revision``
simulates anything: the seasons of the edition before the move, made
again as it was asked, to say what each result that came in between would
have done to it. Nothing is graded against what happened.
"""

from collections.abc import Mapping
from datetime import datetime, timedelta

from ...core import instant, stamp
from ..future import Unsupported
from .application import Application, Selection
from .edition import _moved


class History:
    """The editions kept of a selection's competition, asked as it is, the earliest first."""

    def __init__(self, app: Application, s: Selection):
        if app.editions is None:
            raise Unsupported("no folder of editions was given, so nothing said before is kept")
        if s.cutoff is None:
            raise Unsupported("the competition has no season here, so nothing was said of it")
        self.app, self.selection = app, s
        self.asked = _asked(s)
        found = app.editions.all(s.sport, s.competition)
        self.kept = [r for r in found
                     if r["asked"] == self.asked and instant(r["as_of"]) <= s.cutoff]  # fmt: skip
        self._read: dict[str, dict] = {}
        if not self.kept:
            raise Unsupported(f"no edition asked this way is kept from {stamp(s.cutoff)} or before: "
                              f"none with what was put in, the draws and the seed it has")  # fmt: skip

    def id(self, team: str) -> str:
        """A team's own name for it, from its name, short name or own."""
        try:
            return self.app.place(self.selection).records.competition.team(team).id
        except KeyError:
            raise Unsupported(f"{team!r} is no team of {self.selection.competition}") from None

    def edition(self, id: str) -> dict:
        if id not in self._read:
            self._read[id] = self.app.editions.read(self.selection.sport,
                                                    self.selection.competition, id)  # fmt: skip
        return self._read[id]

    def editions(self) -> list[dict]:
        """Every edition read, the earliest first. Of two as of the same time, the one for the
        earlier day first, then by name."""
        return [self.edition(r["id"]) for r in self.kept]

    def said(self, at) -> dict:
        """The edition that was the latest at a time: the last one as of then or before it."""
        at = _instant(at)
        before = [r for r in self.kept if instant(r["as_of"]) <= at]
        if not before:
            raise Unsupported(f"no edition asked this way is kept from {stamp(at)} or before")
        latest = instant(before[-1]["as_of"])
        # Editions made from the same knowledge for several days: the one for the latest day.
        return self.edition([r for r in before if instant(r["as_of"]) == latest][-1]["id"])

    def game(self, id: str) -> dict:
        """What each edition said of a game, until one said it was over or called off."""
        points, starts, done = [], None, None
        for e in self.editions():
            row = next((g for g in e["games"] if g["id"] == id), None)
            if row is None:
                continue
            starts = row["starts"]
            if row["kind"] in ("over", "cancelled"):
                done = done or {"edition": e["id"], "as_of": e["as_of"], "kind": row["kind"]}
                continue
            points.append({"edition": e["id"], "as_of": e["as_of"], "for": e["for"],
                           **{k: row[k] for k in ("kind", "why", "chance", "margin", "seasons",
                                                  "home", "away", "starts")}})  # fmt: skip
        if not points and done is None:
            raise Unsupported(f"no edition asked this way lists {id}")
        started = starts and instant(starts)
        last = [p for p in points if started is None or instant(p["as_of"]) < started]
        before = last[-1] if last else None
        if before is not None:
            before = before | {"confidence": self.edition(before["edition"])["confidence"]}
        return {"game": id, "starts": starts, "said": points, "before": before, "done": done}

    def team(self, team: str, what: str = "champion") -> dict:
        """A team's chance of one of the things every edition says of every team, such as the
        title, as each edition said it, and how far it moved from the one before. A move is clear where it is more than three times the error
        of the two together, as ``edition.changes`` says."""
        team = self.id(team)
        said = sorted({r["what"] for e in self.editions() for r in e["season"]})
        if what not in said:
            raise Unsupported(f"these editions say each team's chance of {' and '.join(said)}, "
                              f"not {what}")  # fmt: skip
        points, last = [], None
        for e in self.editions():
            row = next((r for r in e["season"] if r["team"] == team and r["what"] == what), None)
            if row is None:
                continue
            if last is not None and instant(last["as_of"]) == instant(e["as_of"]):
                continue  # The same knowledge, for another day: the same seasons.
            moved = None
            if last is not None and None not in (last["chance"], row["chance"]):
                moved = _moved(last["chance"], row["chance"], last["error"], row["error"])
            last = {"edition": e["id"], "as_of": e["as_of"], "chance": row["chance"],
                    "error": row["error"], "moved": moved}  # fmt: skip
            points.append(last)
        if not points:
            raise Unsupported(f"no edition asked this way says anything of {team}")
        return {"team": team, "what": what, "said": points}

    def revision(self, team: str, what: str = "champion") -> dict:
        """The largest move of a team's chance from one edition to the next, and the results that
        came in between, each with what the earlier edition's own seasons said it would do."""
        team = self.id(team)
        told = self.team(team, what)
        moves = [(i, p) for i, p in enumerate(told["said"]) if p["moved"] is not None]
        if not moves:
            raise Unsupported(f"only one edition asked this way says anything of {team}")
        # The largest first, then the earliest.
        i, p = max(moves, key=lambda m: (abs(m[1]["moved"]["change"]), -m[0]))
        was, now = told["said"][i - 1], p
        found = _between(self, team, what, self.edition(was["edition"]),
                         self.edition(now["edition"]))  # fmt: skip
        return {"team": team, "what": what, "from": was, "to": now, **found}


def told(app: Application, s: Selection, *, team: str | None = None, what: str = "champion",
         game: str | None = None, at: str | None = None, ago: int | None = None) -> dict:  # fmt: skip
    """One of the four answers, as the application serves it: a team's chance edition by edition
    with its largest move, every forecast of a game, or the edition that was the latest at a time
    or some days before the selection's cutoff."""
    asked = [k for k, v in (("team", team), ("game", game), ("at", at), ("ago", ago))
             if v is not None]  # fmt: skip
    if len(asked) != 1:
        raise Unsupported("ask of a team, a game, a time or how many days before, and one of them")
    h = History(app, s)
    if game is not None:
        return {"kind": "game", **h.game(game)}
    if team is not None:
        id = h.id(team)
        found = h.team(id, what)
        try:
            revision = h.revision(id, what)
        except Unsupported as why:
            revision = {"why": str(why)}
        return {"kind": "team", **found, "revision": revision}
    if ago is not None:
        if type(ago) is not int or ago < 1:
            raise Unsupported("ago is a whole number of days, 1 or more")
        at = s.cutoff - timedelta(days=ago)
    when = _instant(at)
    e = h.said(when)
    return {"kind": "said", "at": stamp(when), "edition": e}


def _between(h: History, team: str, what: str, was: Mapping, now: Mapping) -> dict:
    """The results that came in from one edition to the next, each put to the earlier one's
    seasons, made again as they were asked."""
    from .dashboard import _asked as asked_of
    from .edition import _told
    from .horizons import future

    one, two = (future(h.app, h.app.select({
        "sport": e["sport"], "competition": e["competition"], "cutoff": e["as_of"],
        "date": e["for"], **_select(e["asked"])})) for e in (was, now))  # fmt: skip
    remade = one.selection.id == was["selection"]
    came = _came(one.season.fixtures, two.season.fixtures)
    seasons = one.future
    event = asked_of(seasons, team)[what]
    base = _told(seasons, event)
    results, every = [], None
    for x in came:
        way = _way(seasons, x)
        every = way if every is None else every & way
        results.append({"game": x.id, "home": x.home, "away": x.away,
                        "starts": x.starts and stamp(x.starts),
                        "result": {"winner": x.result.winner, "home": x.result.home,
                                   "away": x.result.away},
                        "alone": _given(seasons, event, way, base)})  # fmt: skip
    # What moved it most alone first, then the earlier game. Those that came about in none of
    # the seasons last.
    results.sort(key=lambda r: (r["alone"]["by"] is None, -abs(r["alone"]["by"] or 0.0)))
    together = None if every is None else _given(seasons, event, every, base)
    said = next(r for r in now["season"] if (r["team"], r["what"]) == (team, what))
    rest = None
    if together is not None and together["chance"] is not None:
        rest = _moved(together["chance"], said["chance"], together["error"], said["error"])
    return {
        "remade": remade,
        "why": None if remade else (
            "the records known at the earlier edition's time have been told otherwise since: its "
            "seasons are made again from them as they are now, and differ from those it was "
            "issued with"),
        "results": results,
        "together": together,
        "rest": rest,
    }  # fmt: skip


def _came(was, now) -> list:
    """The games over in one season and not in an earlier one, or over in both with their
    result told otherwise, the earliest first."""
    known = {x.id: x for x in was}
    found = [x for x in now if x.status == "settled" and not (
        x.id in known and known[x.id].status == "settled" and known[x.id].result == x.result)]  # fmt: skip
    return sorted(found, key=lambda x: (x.starts is None, x.starts, x.id))


def _way(seasons, x):
    """The seasons in which a game went the way it did."""
    w = x.result.winner
    if w == 0:
        return (seasons.plays_fixture(x.id) & ~seasons.wins_fixture(x.id, x.home)
                & ~seasons.wins_fixture(x.id, x.away))  # fmt: skip
    return seasons.wins_fixture(x.id, x.home if w == 1 else x.away)


def _given(seasons, event, way, base: Mapping) -> dict:
    """The chance in the seasons where it went that way, and how far that is from all of them.
    The seasons are a share of the same ones, so the move is not of two apart."""
    from .edition import _told

    share = seasons.probability(way)
    if share == 0:
        return {"share": 0.0, "chance": None, "error": None, "by": None,
                "why": "it came about in none of the earlier edition's seasons"}  # fmt: skip
    told = _told(seasons.given(way), event)
    return {"share": share, **told, "by": told["chance"] - base["chance"], "why": None}


def _asked(s: Selection) -> dict:
    return {"scenario": s.scenario.to_dict(), "turned": s.turned and s.turned.to_dict(),
            "draws": s.draws, "seed": s.seed}  # fmt: skip


def _select(asked: Mapping) -> dict:
    return {k: v for k, v in asked.items() if v is not None and v != {}}


def _instant(at) -> datetime:
    if isinstance(at, datetime):
        return instant(at)
    try:
        return instant(datetime.fromisoformat(str(at).replace("Z", "+00:00")))
    except ValueError:
        raise Unsupported(f"{at!r} is no time: write one as 2026-01-14T17:00:00Z") from None


__all__ = ["History", "told"]
