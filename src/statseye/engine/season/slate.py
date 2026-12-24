"""What was issued before each game: the last forecast of it issued before it started, and how
far the schedule's issues reached each game.

    from statseye.engine.season.slate import coverage, slate

    slate("editions/", "basketball", "nba", "2026-03-19")   # each game of a day, as left
    coverage("editions/", "basketball", "nba")              # each game, at each issue before it

Both are read from the issues kept in a folder (see ``issue``), as of a time,
and from nothing else. Every number in them is one edition's, named with
the edition and the time it is as of, and none is made from two. A game's
forecast is the last one issued before it started. Where an issue after it,
still before the start, could not forecast the game, the forecast is kept
with its own time, marked stale, beside why the later issue could not. It
is never said to be the latest. The season is the last edition's that
simulated one, for the same reason, and player forecasts are their own
edition's apart from both.

Nothing here is graded. Which games were reached is a count of what was
issued, not a finding about any forecast.
"""

from collections import Counter
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path

from ...core import instant, stamp
from .edition import Editions
from .frozen import PROJECTED
from .issue import issues

FORECAST = "forecast"


def _due(r: Mapping):
    return instant(r["due"]), r["for"], r["slot"]


def _delivered(r: Mapping) -> datetime | None:
    """When an issue's edition was there for its readers: by its receipt, or in a replay, the
    time the run that made it is taken to be at. None where it was missed."""
    if r["kind"] != "issued":
        return None
    return instant(r["noticed"] if r["replay"] else r["available"])


def _listed(said: list[dict]) -> dict[str, dict]:
    """Each game an issue named among its day's games, by its own name: the day and start the
    latest such issue gave it, every day it was named on, and the first later issue of that day
    that named it no more."""
    found: dict[str, dict] = {}
    for r in sorted(said, key=_due):
        for id, start in r["known"].items():
            g = found.setdefault(id, {"days": []})
            if r["for"] not in g["days"]:
                g["days"].append(r["for"])
            g |= {"for": r["for"], "starts": start, "since": r["due"]}
    for id, g in found.items():
        g["left"] = next((r for r in sorted(said, key=_due) if r["for"] == g["for"]
                          and instant(r["due"]) > instant(g["since"])
                          and id not in r["known"]), None)  # fmt: skip
    return found


class _Read:
    """The editions of issued records, each read once."""

    def __init__(self, folder, sport: str, competition: str):
        self.store, self.sport, self.competition, self.held = (
            Editions(folder),
            sport,
            competition,
            {},
        )

    def __call__(self, r: Mapping) -> dict:
        if r["edition"] not in self.held:
            self.held[r["edition"]] = self.store.read(self.sport, self.competition, r["edition"])
        return self.held[r["edition"]]


def _game(e: Mapping, id: str) -> dict:
    """One game as an edition has it. An issue names a game among its day's only where its
    edition has it, so it is always there."""
    return next(g for g in e["games"] if g["id"] == id)


def _players(e: Mapping, game: str) -> dict | None:
    """What an edition says of one game's player forecasts, where it has any for it."""
    if not e["players"]:
        return None
    return next((g for g in e["players"]["games"] if g["id"] == game), None)


def _unprojected(told: tuple | None, latest: Mapping | None) -> str:
    """Why a game's players were not projected before it started: what the last issue before
    it said of them, or, where none said anything, why none could."""
    if told is not None:
        return f"{told[2]['status']}: {told[2]['why']}" if told[2]["why"] else told[2]["status"]
    if latest and latest["players"] and latest["players"]["status"] == "unavailable":
        return latest["players"]["why"]
    return "no player forecast of it was there before it started"


def _from(r: Mapping, e: Mapping) -> dict:
    """The issue a thing was said in, by its edition and times, and by the name of its forecast
    where that is not the default one."""
    other = {"by": e["forecast"]} if "forecast" in e else {}
    return {"edition": e["id"], "slot": r["slot"], "as_of": e["as_of"],
            "delivered": stamp(_delivered(r)), **other}  # fmt: skip


def _left(g: Mapping) -> dict | None:
    r = g["left"]
    return None if r is None else {"slot": r["slot"], "due": r["due"]}


def slate(folder: str | Path, sport: str, competition: str, day: str,
          until: datetime | None = None) -> dict:  # fmt: skip
    """Each game of a day as the issues up to a time left it: the last forecast of it there
    before it started, the last projection of its players, whether a later edition there before
    the start could not forecast it, and the season from the last edition of the day that
    simulated one. Each game is the day's as the latest issue naming it had it; one named on
    the day once and since on another, or on none, is listed apart as moved."""
    said = issues(folder, sport, competition, until)
    listed = _listed(said)
    read = _Read(folder, sport, competition)
    issued = [r for r in sorted(said, key=_due) if r["kind"] == "issued"]
    games, moved = [], []
    for id, g in sorted(listed.items(), key=lambda kv: (kv[1]["starts"], kv[0])):
        if day not in g["days"]:
            continue
        mine = [r for r in issued if id in r["known"]]
        now = (mine[-1], read(mine[-1])) if mine else None
        if g["for"] != day or g["left"] is not None:
            moved.append({"game": id, "to": None if g["left"] else g["for"],
                          "starts": None if g["left"] else g["starts"], "left": _left(g),
                          "now": now and _from(*now) | {"kind": _game(now[1], id)["kind"]}})  # fmt: skip
            continue
        start = instant(g["starts"])
        before = [(r, read(r), _game(read(r), id)) for r in mine if _delivered(r) < start]
        forecast = next((x for x in reversed(before) if x[2]["kind"] == FORECAST), None)
        after = before[before.index(forecast) + 1 :] if forecast else before
        refused = next((x for x in reversed(after) if x[2]["kind"] != FORECAST), None)
        players = [(r, e, _players(e, id)) for r, e, _ in before]
        projected = next((x for x in reversed(players) if x[2] and x[2]["status"] == PROJECTED),
                         None)  # fmt: skip
        told = next((x for x in reversed(players) if x[2] is not None), None)
        last = _game(now[1], id) if now else None
        games.append({
            "game": id, "home": last and last["home"], "away": last and last["away"],
            "starts": g["starts"], "days": g["days"],
            "forecast": None if forecast is None else _from(*forecast[:2]) | {
                "chance": forecast[2]["chance"], "margin": forecast[2]["margin"]},
            "stale": forecast is not None and refused is not None,
            "refused": None if refused is None else _from(*refused[:2]) | {
                "kind": refused[2]["kind"], "why": refused[2]["why"]},
            "players": None if projected is None else _from(*projected[:2]) | {
                "issued": projected[2]["origin"]["issued"],
                "forecast_id": projected[2]["origin"]["forecast_id"]},
            "players_why": None if projected is not None else _unprojected(
                told, now and now[1]),
            "issues": [{"slot": r["slot"], "due": r["due"], "kind": r["kind"],
                        "said": _game(read(r), id)["kind"] if r["kind"] == "issued" else None,
                        "delivered": r["kind"] == "issued" and stamp(_delivered(r))}
                       for r in sorted(said, key=_due) if id in r["known"]
                       and instant(r["due"]) < start],
            "now": None if now is None else _from(*now) | {"kind": last["kind"]},
        })  # fmt: skip
    of_day = [(r, read(r)) for r in issued if r["for"] == day]
    simulated = next(((r, e) for r, e in reversed(of_day) if e["why"] is None), None)
    later = of_day[of_day.index(simulated) + 1 :] if simulated else of_day
    refused = next(((r, e) for r, e in reversed(later) if e["why"] is not None), None)
    season = None if not of_day else {
        "from": None if simulated is None else _from(*simulated),
        "stale": simulated is not None and refused is not None,
        "refused": None if refused is None else _from(*refused) | {"why": refused[1]["why"]},
    }  # fmt: skip
    why = None
    if not games and not moved:
        why = f"no issue of {day} was due by then" if until else f"no issue of {day} was due"
    return {"for": day, "games": games, "moved": moved, "season": season,
            "delivery": _delivery(said), "why": why}  # fmt: skip


def _delivery(said: list[dict]) -> str | None:
    """How a folder's editions are said to have been there: by their receipts, or replayed."""
    if not said:
        return None
    return "replayed" if said[0]["replay"] else "by receipt"


def _family(slot: str, slots: list[Mapping]) -> str:
    """The slot an issue is of: one before each start is named after its start."""
    for x in slots:
        if x["name"] == slot or (x.get("each") and slot.startswith(f"{x['name']}-")):
            return x["name"]
    return slot


def coverage(folder: str | Path, sport: str, competition: str,
             until: datetime | None = None) -> dict:  # fmt: skip
    """Each game any issue named, up to a time, once, by its own name, on the day the latest
    issue gave it: each issue due before it started that named it, and what became of it; when
    each edition was there, and whether before the start; whether the last one there before the
    start forecast it; what was said of its players; and, where nothing forecast it before it
    started, why. Missed issues count: every issue names the games of its day, so a day all of
    whose issues were missed is still counted, game by game. In sum, how many games had an issue
    due before their start, an edition there before it, and a forecast there before it."""
    import json

    said = issues(folder, sport, competition, until)
    root = Path(folder) / "issues" / sport / competition
    slots = json.loads((root / "schedule.json").read_text())["slots"] if said else []
    read = _Read(folder, sport, competition)
    games, by_slot = [], {}
    for id, g in sorted(_listed(said).items(), key=lambda kv: (kv[1]["starts"], kv[0])):
        start = instant(g["starts"])
        reached = []
        for r in sorted(said, key=_due):
            if id not in r["known"] or instant(r["due"]) >= start:
                continue
            row = {"for": r["for"], "slot": r["slot"], "due": r["due"], "said": "missed",
                   "edition": None, "delivered": None, "before": False, "players": None}  # fmt: skip
            if r["kind"] == "issued":
                e, at = read(r), _delivered(r)
                p = _players(e, id)
                row |= {"said": _game(e, id)["kind"], "edition": e["id"], "delivered": stamp(at),
                        "before": at < start, "players": p and p["status"]}  # fmt: skip
            reached.append(row)
            by_slot.setdefault(_family(r["slot"], slots), Counter())[row["said"]] += 1
        there = [x for x in reached if x["before"]]
        ahead = [x for x in there if x["said"] == FORECAST]
        gap = None
        if not reached:
            gap = "no issue naming it was due before it started"
        elif all(x["said"] == "missed" for x in reached):
            gap = "every issue due before it was missed"
        elif not there:
            gap = "no edition was there before it started"
        elif not ahead:
            gap = "no edition there before it started could forecast it"
        told = [x["players"] for x in there if x["players"] is not None]
        games.append({
            "game": id, "for": g["for"], "days": g["days"], "starts": g["starts"],
            "listed": g["left"] is None, "left": _left(g), "reached": reached,
            "due": bool(reached), "there": bool(there), "forecast": bool(ahead),
            "last": there[-1]["said"] if there else None,
            "projected": PROJECTED in told, "players": told[-1] if told else None, "gap": gap,
        })  # fmt: skip
    on = [g for g in games if g["listed"]]
    total = {
        "games": len(on),
        "named once and since on no day": len(games) - len(on),
        "listings": sum(len(g["days"]) for g in on),
        "with an issue due before the start": sum(g["due"] for g in on),
        "with an edition there before the start": sum(g["there"] for g in on),
        "forecast before the start": sum(g["forecast"] for g in on),
        "forecast by the last issue before the start": sum(g["last"] == FORECAST for g in on),
        "gaps": dict(sorted(Counter(g["gap"] for g in on if g["gap"]).items())),
        "players projected before the start": sum(g["projected"] for g in on),
        "players by the last issue before the start": dict(
            sorted(Counter(g["players"] or "nothing said" for g in on).items())
        ),
        "by slot": {k: dict(sorted(v.items())) for k, v in sorted(by_slot.items())},
    }
    return {"games": games, "total": total, "delivery": _delivery(said),
            "why": None if games else "nothing was issued on a schedule into this folder"}  # fmt: skip


__all__ = ["coverage", "slate"]
