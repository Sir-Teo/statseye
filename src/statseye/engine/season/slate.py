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

from ...core import instant
from .edition import Editions
from .frozen import PROJECTED
from .issue import issues

FORECAST = "forecast"


def _read(folder: str | Path, sport: str, competition: str, said: list[dict]) -> list[tuple]:
    """Each issued record with its edition, the earliest due first."""
    store = Editions(folder)
    return [(r, store.read(sport, competition, r["edition"])) for r in said
            if r["kind"] == "issued"]  # fmt: skip


def _players(e: Mapping, game: str) -> dict | None:
    """What an edition says of one game's player forecasts, where it has any for it."""
    if not e["players"]:
        return None
    return next((g for g in e["players"]["games"] if g["id"] == game), None)


def _unprojected(told: tuple | None, latest: Mapping) -> str:
    """Why a game's players were not projected before it started: what the last issue before
    it said of them, or, where none said anything, why none could."""
    if told is not None:
        return f"{told[2]['status']}: {told[2]['why']}" if told[2]["why"] else told[2]["status"]
    if latest["players"] and latest["players"]["status"] == "unavailable":
        return latest["players"]["why"]
    return "no player forecast of it was issued before it started"


def _from(r: Mapping, e: Mapping) -> dict:
    """The issue a thing was said in, by its edition and time."""
    return {"edition": e["id"], "slot": r["slot"], "as_of": e["as_of"]}


def _starts(read: list[tuple]) -> dict[str, dict]:
    """Each game of a day as the latest issue that lists it has it: its start as known last."""
    found = {}
    for _, e in read:
        for g in e["games"]:
            found[g["id"]] = g
    return found


def _before(start: str | None, r: Mapping) -> bool:
    """Whether an issue is as of before a start: one with no start known is before."""
    return start is None or instant(r["due"]) < instant(start)


def slate(folder: str | Path, sport: str, competition: str, day: str,
          until: datetime | None = None) -> dict:  # fmt: skip
    """Each game of a day as the issues up to a time left it: the last forecast of it issued
    before it started, the last projection of its players, whether a later issue before the
    start could not forecast it, and the season from the last edition that simulated one."""
    said = [r for r in issues(folder, sport, competition, until) if r["for"] == day]
    read = _read(folder, sport, competition, said)
    if not read:
        why = (
            f"no edition of {day} was issued by then"
            if until
            else f"no edition of {day} was issued"
        )
        return {"for": day, "games": [], "season": None, "why": why}
    known = _starts(read)
    games = []
    for id, last in sorted(known.items(), key=lambda kv: (kv[1]["starts"] or "", kv[0])):
        before = [(r, e, g) for r, e in read if _before(last["starts"], r)
                  for g in e["games"] if g["id"] == id]  # fmt: skip
        forecast = next((x for x in reversed(before) if x[2]["kind"] == FORECAST), None)
        after = before[before.index(forecast) + 1 :] if forecast else before
        refused = next((x for x in reversed(after) if x[2]["kind"] != FORECAST), None)
        players = [(r, e, _players(e, id)) for r, e, _ in before]
        projected = next((x for x in reversed(players) if x[2] and x[2]["status"] == PROJECTED),
                         None)  # fmt: skip
        told = next((x for x in reversed(players) if x[2] is not None), None)
        games.append({
            "game": id, "home": last["home"], "away": last["away"], "starts": last["starts"],
            "forecast": None if forecast is None else _from(*forecast[:2]) | {
                "chance": forecast[2]["chance"], "margin": forecast[2]["margin"]},
            "stale": forecast is not None and refused is not None,
            "refused": None if refused is None else _from(*refused[:2]) | {
                "kind": refused[2]["kind"], "why": refused[2]["why"]},
            "players": None if projected is None else _from(*projected[:2]) | {
                "issued": projected[2]["origin"]["issued"],
                "forecast_id": projected[2]["origin"]["forecast_id"]},
            "players_why": None if projected is not None else _unprojected(told, read[-1][1]),
            "issues": [{"slot": r["slot"], "as_of": e["as_of"], "kind": g["kind"]}
                       for r, e, g in before],
            "now": {"edition": read[-1][1]["id"], "kind": last["kind"]},
        })  # fmt: skip
    simulated = next(((r, e) for r, e in reversed(read) if e["why"] is None), None)
    later = read[read.index(simulated) + 1 :] if simulated else read
    refused = next(((r, e) for r, e in reversed(later) if e["why"] is not None), None)
    season = {
        "from": None if simulated is None else _from(*simulated),
        "stale": simulated is not None and refused is not None,
        "refused": None if refused is None else _from(*refused) | {"why": refused[1]["why"]},
    }
    return {"for": day, "games": games, "season": season, "why": None}


def _family(slot: str, slots: list[Mapping]) -> str:
    """The slot an issue is of: one before each start is named after its start."""
    for x in slots:
        if x["name"] == slot or (x.get("each") and slot.startswith(f"{x['name']}-")):
            return x["name"]
    return slot


def coverage(folder: str | Path, sport: str, competition: str,
             until: datetime | None = None) -> dict:  # fmt: skip
    """Each game of every day issued, up to a time: what each issue of its day due before it
    started said of it, or that the issue was missed; whether the last of them forecast it; and
    whether its players were projected before it started, and what the last issue that said
    anything of them said. In sum, how many games each slot reached, and how many were reached
    before their start at all."""
    import json

    said = issues(folder, sport, competition, until)
    root = Path(folder) / "issues" / sport / competition
    slots = json.loads((root / "schedule.json").read_text())["slots"] if said else []
    days: dict[str, list[dict]] = {}
    for r in said:
        days.setdefault(r["for"], []).append(r)
    games, by_slot = [], {}
    for day, records in sorted(days.items()):
        read = _read(folder, sport, competition, records)
        editions = {r["edition"]: e for r, e in read}
        for id, last in sorted(_starts(read).items(),
                               key=lambda kv: (kv[1]["starts"] or "", kv[0])):  # fmt: skip
            reached = []
            for r in records:
                if not _before(last["starts"], r):
                    continue
                family = _family(r["slot"], slots)
                if r["kind"] == "missed":
                    reached.append({"slot": r["slot"], "due": r["due"], "said": "missed",
                                    "edition": None, "players": None})  # fmt: skip
                else:
                    e = editions[r["edition"]]
                    g = next((g for g in e["games"] if g["id"] == id), None)
                    p = _players(e, id)
                    reached.append({"slot": r["slot"], "due": r["due"],
                                    "said": g["kind"] if g else "not listed",
                                    "edition": e["id"], "players": p and p["status"]})  # fmt: skip
                by_slot.setdefault(family, Counter())[reached[-1]["said"]] += 1
            ahead = [x for x in reached if x["said"] == FORECAST]
            gap = None
            if not reached:
                gap = "no issue of its day was due before it started"
            elif not ahead:
                gap = ("every issue before it was missed" if all(x["said"] == "missed"
                       for x in reached) else "no issue before it could forecast it")  # fmt: skip
            told = [x["players"] for x in reached if x["players"] is not None]
            games.append({
                "game": id, "for": day, "starts": last["starts"], "reached": reached,
                "forecast": bool(ahead), "last": reached[-1]["said"] if reached else None,
                "projected": PROJECTED in told, "players": told[-1] if told else None, "gap": gap,
            })  # fmt: skip
    total = {
        "games": len(games),
        "forecast before the start": sum(g["forecast"] for g in games),
        "forecast by the last issue before the start": sum(g["last"] == FORECAST for g in games),
        "players projected before the start": sum(g["projected"] for g in games),
        "players by the last issue before the start": dict(
            sorted(Counter(g["players"] or "nothing said" for g in games).items())
        ),
        "by slot": {k: dict(sorted(v.items())) for k, v in sorted(by_slot.items())},
    }
    return {"games": games, "total": total,
            "why": None if games else "nothing was issued on a schedule into this folder"}  # fmt: skip


__all__ = ["coverage", "slate"]
