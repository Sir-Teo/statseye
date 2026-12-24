"""What was said, and when: the editions kept of a competition, read as one record of forecasts.

    from statseye.engine.season.history import History

    h = History(app, selection)
    h.said("2026-01-14T17:00:00Z")      # the latest edition as of then
    h.believed("2026-01-14T17:00:00Z")  # the latest that was there by then, and how that is known
    h.game("0022500601")                # what each edition said of a game, before it was over
    h.team("DEN", "champion")           # how a chance moved, edition by edition
    h.revision("DEN", "champion")       # its largest move, and the results that came in between
    told(app, selection, ago=30)        # the edition that was the latest a month before

What the selection knows is what was said: only editions as of its cutoff
or before it are read, and only those can be asked for by name. Each is
checked as it is read, and one that is not as it was kept is refused by
the name of its file. Each says when it was kept, and one kept more than
``edition.LATE`` after the time it is as of is rebuilt: made later from
what was known then, not what was said at the time. ``believed`` goes by
when each was there, not by what it is as of. Only a receipt, written as the
edition was issued, proves it was.

Only the editions asked the way the selection is asked are read: the same
competition, what was put in, draws and seed. They are of the same forecast
too: one made with the doubt about each team is not read beside one made
without. An edition says what it said when it was kept, and nothing here
makes another. Only ``revision`` simulates anything: the seasons of the
edition before the move, made again as it was asked, to say what each
result that came in between would have done to it. It says the results came out of those seasons only where
both editions' seasons, made again, are the ones they were issued with.
A result told otherwise since, withdrawn or called off is listed apart:
the earlier seasons all have it as it was, so they cannot say what the
change does. Nothing is graded against what happened.
"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta

from ...core import instant, stamp
from ..future import Unsupported
from .application import Application, Selection
from .edition import _moved
from .horizons import CONDITIONAL, SUPPORTED, UNAVAILABLE
from .places import option


class History:
    """The editions kept of a selection's competition, asked as it is, the earliest first."""

    def __init__(self, app: Application, s: Selection):
        if app.editions is None:
            raise Unsupported("no folder of editions was given, so nothing said before is kept")
        if s.cutoff is None:
            raise Unsupported("the competition has no season here, so nothing was said of it")
        self.app, self.selection = app, s
        self.asked = _asked(s)
        self.forecast = option(app.place(s))
        try:
            found = app.editions.all(s.sport, s.competition)
        except ValueError as why:
            raise Unsupported(str(why)) from None
        alike = [r for r in found
                 if r["asked"] == self.asked and instant(r["as_of"]) <= s.cutoff]  # fmt: skip
        self.kept = [r for r in alike if r["forecast"] == self.forecast]
        self._index = {r["id"]: r for r in self.kept}
        self._read: dict[str, dict] = {}
        if not self.kept:
            raise Unsupported(f"no edition asked this way is kept from {stamp(s.cutoff)} or before: "
                              f"none with what was put in, the draws and the seed it has"
                              + (f", not counting {len(alike)} made by another forecast, with "
                                 "the doubt about each team or without it" if alike else ""))  # fmt: skip

    def id(self, team: str) -> str:
        """A team's own name for it, from its name, short name or own."""
        try:
            return self.app.place(self.selection).records.competition.team(team).id
        except KeyError:
            raise Unsupported(f"{team!r} is no team of {self.selection.competition}") from None

    def edition(self, id: str) -> dict:
        """One of these editions, by its name: none as of after the cutoff, or asked otherwise.
        ``Editions.read`` reads any kept."""
        if id not in self._index:
            raise Unsupported(f"no edition {id} asked this way is kept from "
                              f"{stamp(self.selection.cutoff)} or before")  # fmt: skip
        if id not in self._read:
            try:
                self._read[id] = self.app.editions.read(self.selection.sport,
                                                        self.selection.competition, id)  # fmt: skip
            except ValueError as why:
                raise Unsupported(str(why)) from None
        return self._read[id]

    def made(self, id: str) -> dict:
        """When one of these editions was kept, and whether it was rebuilt."""
        r = self._index[id]
        return {"kept": r["kept"], "rebuilt": r["rebuilt"]}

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

    def believed(self, at) -> dict:
        """What had been said by a time: the latest edition that was there by then, with how that
        is known.

        ``supported`` where the receipt of its issue says so, written as it was issued.
        ``conditional`` where only its store does, by when it says the edition was kept.
        ``unavailable`` where none was there. The latest as of then is named all the same, with
        when it was kept: it was made after, from what was known by then, and is a
        reconstruction of what might have been said, not what was."""
        at = _instant(at)
        before = [r for r in self.kept if instant(r["as_of"]) <= at]
        if not before:
            raise Unsupported(f"no edition asked this way is kept from {stamp(at)} or before")
        receipts, unread = self._receipts()
        told = [(r, *self._there(r, at, receipts.get(r["id"]))) for r in before]
        r, status, why = next((x for x in reversed(told) if x[1] != UNAVAILABLE), told[-1])
        self.edition(r["id"])  # Read back, and refused where it is not as it was kept.
        if unread and status != SUPPORTED:
            why += f". The receipts cannot be read: {unread}"
        return {"status": status, "why": why, "at": stamp(at), "edition": r["id"],
                "for": r["for"], "issued": r["as_of"], "kept": r["kept"],
                "rebuilt": r["rebuilt"], "receipt": receipts.get(r["id"])}  # fmt: skip

    def _receipts(self) -> tuple[dict[str, dict], str | None]:
        """The receipt of each edition issued on a schedule, by its name, and why none can be
        read, where none can. Of more than one, the earliest that is no replay's."""
        from .issue import issues

        s, found = self.selection, {}
        try:
            rows = issues(self.app.editions.folder, s.sport, s.competition)
        except ValueError as why:
            return {}, str(why)
        for row in rows:
            x = row if row["kind"] == "issued" else row["late"]
            if x is None:
                continue
            told = {"available": x["available"], "replay": row["replay"]}
            held = found.get(x["edition"])
            if held is None or (told["replay"], instant(told["available"])) < (
                    held["replay"], instant(held["available"])):  # fmt: skip
                found[x["edition"]] = told
        return found, None

    @staticmethod
    def _there(r: Mapping, at: datetime, receipt: Mapping | None) -> tuple[str, str | None]:
        """Whether an edition was there by a time, and why that is not certain, or not so."""
        if receipt and not receipt["replay"] and instant(receipt["available"]) <= at:
            return SUPPORTED, None
        if receipt and receipt["replay"]:
            return UNAVAILABLE, (f"it was issued by a replay, and kept at {r['kept']}: it is a "
                                 "reconstruction, not what was said then")  # fmt: skip
        there = receipt["available"] if receipt else r["kept"]
        if instant(there) > at:
            return UNAVAILABLE, (f"it was there only from {there}, after then: it is "
                                 + ("a reconstruction, made later from what was known then, "
                                    if r["rebuilt"] else "") + "not what was said then")  # fmt: skip
        return CONDITIONAL, (f"its store says it was kept at {r['kept']}, and no receipt says it "
                             "was there by then")  # fmt: skip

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
                           **self.made(e["id"]), **{k: row[k] for k in ("kind", "why", "chance", "margin", "seasons",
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
            last = {"edition": e["id"], "as_of": e["as_of"], **self.made(e["id"]),
                    "chance": row["chance"], "error": row["error"], "moved": moved}  # fmt: skip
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
        try:
            at = s.cutoff - timedelta(days=ago)
        except OverflowError:
            raise Unsupported(f"{ago} days before the cutoff is no time") from None
    when = _instant(at)
    e = h.said(when)
    return {"kind": "said", "at": stamp(when), **h.made(e["id"]), "edition": e,
            "believed": h.believed(when)}  # fmt: skip


def _between(h: History, team: str, what: str, was: Mapping, now: Mapping) -> dict:
    """The results that came in from one edition to the next, each put to the earlier one's
    seasons, made again as they were asked."""
    from .dashboard import _asked as asked_of
    from .edition import _told
    from .horizons import future

    one, two = (future(h.app, h.app.select({
        "sport": e["sport"], "competition": e["competition"], "cutoff": e["as_of"],
        "date": e["for"], **_select(e["asked"])})) for e in (was, now))  # fmt: skip
    seasons = one.future
    event = asked_of(seasons, team)[what]
    base = _told(seasons, event)
    said_was, said = (next(r for r in e["season"] if (r["team"], r["what"]) == (team, what))
                      for e in (was, now))  # fmt: skip
    simulations = {"from": {"kept": was["simulation"], "made": one.future.id},
                   "to": {"kept": now["simulation"], "made": two.future.id}}  # fmt: skip
    why = []
    if one.future.id != was["simulation"]:
        why.append("the earlier edition's seasons, made again from the records as they are now, "
                   "are not the ones it was issued with, so what each result did in them is not "
                   "what it did in those")  # fmt: skip
    elif base is None or said_was["chance"] is None or (
            abs(base["chance"] - said_was["chance"]) > 1e-12):  # fmt: skip
        why.append(f"the earlier edition's seasons, made again, do not give the chance it said "
                   f"of {team}")  # fmt: skip
    if two.future.id != now["simulation"]:
        why.append("the later edition's seasons, made again, are not the ones it was issued "
                   "with, so the results that came in between may not be the ones it knew")  # fmt: skip
    results, every, apart = [], None, []
    names = renamed(one.season, two.season)
    later = {old: new for new, old in names.items()}
    for kind, old, x in _came(one.season.fixtures, called(two.season, names).fixtures):
        g = x or old
        row = {"game": later.get(g.id, g.id), "kind": kind, "home": g.home, "away": g.away,
               "starts": g.starts and stamp(g.starts), "status": x and x.status,
               "result": _score(x), "was": _score(old)}  # fmt: skip
        way = None
        if kind == "result":
            try:
                way = _way(seasons, x)
            except Unsupported as error:
                row["alone"] = _apart(f"the earlier edition's seasons do not play it: {error}")
        else:
            row["alone"] = _apart(LIMITS[kind])
        if way is None:
            apart.append(g.id)  # Not in what all of them did together.
        else:
            every = way if every is None else every & way
            row["alone"] = _given(seasons, event, way, base)
        results.append(row)
    # What moved it most alone first, then the earlier game. Those that came about in none of
    # the seasons, or that the seasons cannot say, last.
    results.sort(key=lambda r: (r["alone"]["by"] is None, -abs(r["alone"]["by"] or 0.0)))
    together = None
    if every is not None:
        together = _given(seasons, event, every, base) | {"apart": apart}
    elif apart:
        together = _apart("no result that came in between can be put to the earlier seasons") | {
            "apart": apart
        }
    rest = None
    if together is not None and together["chance"] is not None:
        rest = _moved(together["chance"], said["chance"], together["error"], said["error"])
    return {"remade": not why, "why": "; ".join(why) or None, "simulations": simulations,
            "results": results, "together": together, "rest": rest}  # fmt: skip


LIMITS = {
    "corrected": "it was over at the earlier edition with the result it had then, and every one "
                 "of its seasons has that result, so none can say what the result told since does",
    "withdrawn": "it was over at the earlier edition, and its result has been withdrawn since: "
                 "every one of its seasons has that result, so none can say what withdrawing it "
                 "does",
    "called off": "it has been called off since: the earlier edition's seasons play it, so none "
                  "can say what not playing it does",
}  # fmt: skip
"""Why what came in between is not put to the earlier seasons, by what it is."""


def renamed(was, now) -> dict[str, str]:
    """The earlier name of each game a later season knows by another. A game is listed under its
    schedule's name until its day, and from then on under that of who follows it."""
    known, listed = {f.id for f in was.fixtures}, {f.id for f in now.fixtures}
    return {f.id: old for f in now.fixtures if f.id not in known
            for _, old in f.listed if old in known and old not in listed}  # fmt: skip


def called(season, names: Mapping[str, str]):
    """A season with some of its games under other names."""
    if not names:
        return season
    return replace(season, fixtures=tuple(
        replace(f, id=names[f.id]) if f.id in names else f for f in season.fixtures))  # fmt: skip


def _came(was, now) -> list[tuple]:
    """What came in from one season to a later one, the earliest first: each game over in the
    later and not in the earlier (``result``), over in both with its result told otherwise
    (``corrected``), over in the earlier only (``withdrawn``), or called off since. Each with
    the game as it was and as it is, either None where it is not listed."""
    known, listed = {x.id: x for x in was}, {x.id for x in now}
    found = []
    for x in now:
        old = known.get(x.id)
        over = old is not None and old.status == "settled"
        if x.status == "settled":
            if not over:
                found.append(("result", old, x))
            elif old.result != x.result:
                found.append(("corrected", old, x))
        elif over:
            found.append(("withdrawn", old, x))
        elif x.status == "canceled" and old is not None and old.status != "canceled":
            found.append(("called off", old, x))
    found += [("withdrawn", old, None) for old in was
              if old.id not in listed and old.status == "settled"]  # fmt: skip
    return sorted(found, key=lambda c: ((c[2] or c[1]).starts is None, (c[2] or c[1]).starts,
                                        (c[2] or c[1]).id))  # fmt: skip


def _score(x) -> dict | None:
    if x is None or x.status != "settled" or x.result is None:
        return None
    return {"winner": x.result.winner, "home": x.result.home, "away": x.result.away}


def _apart(why: str) -> dict:
    return {"share": None, "chance": None, "error": None, "by": None, "why": why}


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
