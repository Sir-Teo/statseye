"""What a watch delivered over the days it watched: every game, every answer and every gap, counted.

    from statseye.engine.season import nightly

    told = nightly.report(watch)          # as of now, or of a time
    print(nightly.text(told))             # the same, to be read

The report is made from what the watch's own folder keeps for good: its
predictions, their receipts and editions, and the schedule each prediction
was made with. It asks nothing of the service, and writes nothing. As of a
time, it is what had been published by then, and is the same whenever it is
made, whatever came later or was taken away since. Only ``operational`` is of
now: how much the folder holds on the disk.

``games``
    Every distinct game the watch named, by start: when it was first published,
    how many predictions before its start forecast it, the last of those with
    its chances and how long before the start it was there, each span before
    the start in which it was not forecast and why, its players' last word,
    and when its result was read.
    A forecast published only once its game was under way is counted as that,
    and never as one before it.
``days``
    The same counts for each day by itself, against the games the season lists
    on that day, with its players counted apart from its games.
``schedule``
    The season's own list of the days watched, beside the games the watch
    named: each is in both, or is listed here by what it is missing from.
``slates``
    Each day that was once the next, with every game of it, as the last
    prediction to look ahead to it had it.
``season``
    Every team's chances in the first and the last season simulated, and the
    moves between them. The two are separate simulations, so a move is clear
    only where it is three times the error of both.
``unavailable``
    Each span of predictions in which an answer was unavailable, and why.
``delivery``
    Ticks, failures, latency, gaps and outages, as ``current.delivery`` says,
    and how long each prediction took to make.
``timing``
    Each prediction's own times: begun, the cutoff, the newest thing it had,
    its editions ready, and published, with the program that made it.
``checks``
    Every edition read back against the prediction it was made with, every
    prediction's answers against the one simulation they name, and the
    predictions that no longer read back as they were published.

No forecast is set beside its result. Nothing here is graded.
"""

import os
import re
from collections import Counter
from collections.abc import Mapping
from datetime import date, datetime
from itertools import groupby
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from ...core import instant, stamp
from .current import ANSWERS, CALLED_OFF, Watch, _why, manifest
from .edition import _moved
from .frozen import PROJECTED

MOVES = 12
"""How many of the season's largest moves the text lists."""
COUNTS = (
    ("Called off", "called off"),
    ("Named, and since on no day watched", "named and since on neither day"),
    ("Watched", "watched"),
    ("Begun before any prediction was there", "last before the start: not there"),
    ("Forecast only once under way", "forecast only once under way"),
    ("With a prediction there before the start", "there before the start"),
    ("Forecast before the start", "forecast before the start"),
    (
        "Perhaps forecast before it, with nothing that proves it",
        "perhaps forecast before the start",
    ),
    ("Still forecast by the last word before it", "last before the start: forecast"),
    ("With players projected before it", "players projected before the start"),
    ("Forecast, and its result read since", "forecast before the start, its result read since"),
)
"""What the text counts of the games watched, and what each is called in the coverage."""
STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z")


def report(watch: Watch, as_of: datetime | str | None = None) -> dict:
    """What a watch delivered, from what it had written by a time; see the module."""
    stood = watch.stand(as_of)
    at, made, checks = stood.at, watch.sound(stood), stood.checks
    if not made:
        raise ValueError(f"nothing was predicted in {watch.folder} by {stamp(at)}")
    now, cover = watch.status(stood), watch.coverage(stood)
    unserved, editions = [], {}
    for r in stood.made:
        for name in ("tonight", "tomorrow"):
            why = watch.served(r, name)
            if why is not None:
                unserved.append({"prediction": r["name"], "answer": name, "why": why})
                continue
            id = r["answers"][name]["edition"]
            editions[id] = watch.store.read(r["sport"], r["competition"], id)
    apart = [r["name"] for r in made
             if len({r["answers"][n]["simulation"] for n in ANSWERS if n != "players"}) > 1]  # fmt: skip
    took = [(instant(r["available"]) - instant(r["at"])).total_seconds() for r in made]
    schedule, teams = _schedule(watch, made, cover)
    listed = {n: g for r in made if r["proved"] for day in r.get("manifest", {}).get(
        "days", {}).values() for g in day for n in g["names"]}  # fmt: skip
    games = [_game(g, made, editions, listed) for g in cover["games"]]
    ran = [c["at"] for c in (*checks, *made)]
    return {
        "as_of": stamp(at), "from": min(ran, key=instant), "to": max(ran, key=instant),
        "zone": made[-1]["zone"], "sport": made[-1]["sport"],
        "competition": made[-1]["competition"],
        "delivered": cover["delivery"], "teams": teams,
        "games": games, "total": cover["total"],
        "days": [_on(day, cover, schedule, games) for day in schedule["days"]],
        "schedule": schedule, "slates": _slates(made, editions),
        "season": _season(made, editions),
        "players": now["answers"]["players"], "unavailable": _unavailable(made),
        "status": {n: {k: now["answers"][n][k] for k in ("status", "why", "stale", "available")}
                   for n in ANSWERS},
        "delivery": now["delivery"] | {"took": {"median": median(took), "most": max(took)}},
        "timing": [{"prediction": r["name"], "begun": r["at"], "cutoff": r["inputs"]["cutoff"],
                    "newest": r["inputs"]["newest"],
                    **{k: r[k] for k in ("ready", "earliest", "available", "proof", "uncertain",
                                         "because", "code")}}
                   for r in made],
        "checks": {"editions": len(editions), "unserved": unserved, "apart": apart,
                   "lost": stood.lost},
        "operational": {"read": stamp(watch.clock()), "bytes": _bytes(watch.folder)},
    }  # fmt: skip


PASSING = ("-wal", "-shm", "-journal")
"""What SQLite puts beside a ledger while any program has it open, and takes away after."""


def _bytes(folder: Path) -> int:
    """What a watch keeps on the disk: its files, with what is only there while one of its pins
    is being read left out, as that is no part of what is kept."""
    size = 0
    for root, _, files in os.walk(folder):
        for name in files:
            if not name.endswith(PASSING):
                try:
                    size += os.stat(os.path.join(root, name)).st_size
                except FileNotFoundError:
                    continue  # Taken away by the watch as this looked.
    return size


def _on(day: str, cover: Mapping, schedule: Mapping, games: list[dict]) -> dict:
    """One day by itself: the games the season lists on it, what was there for each game named
    on it before it started, and, apart, its players, with the last word on those not
    projected."""
    mine = [g for g in games if g["day"] == day and g["status"] not in CALLED_OFF and not g["left"]]
    whys = Counter(g["players_last"]["why"] if g["players_last"] else
                   "no prediction was there before it started"
                   for g in mine if not g["players"])  # fmt: skip
    return {"day": day, "listed": schedule["by"][day], "total": cover["days"].get(day) or {
                "games": 0},
            "players": {"games": len(mine), "projected": sum(1 for g in mine if g["players"]),
                        "whys": [{"why": w, "games": n} for w, n in whys.most_common()]}}  # fmt: skip


def _game(g: Mapping, made: list[dict], editions: Mapping, listed: Mapping) -> dict:
    """One game of the coverage, with what was said of it before it started."""
    starts, names = instant(g["starts"]), set(g["names"])
    said = []  # Each prediction's word on it there before the start, the earliest first.
    for r in made:
        if instant(r["available"]) >= starts:
            break
        for name in ("tonight", "tomorrow"):
            a = r["answers"][name]
            id = next((i for i in a["games"] if i in names), None)
            if id is not None:
                said.append((r, a, id, a["games"][id]))
                break
    told = [x for x in said if x[3]["kind"] == "forecast"]
    last = None
    if told:
        r, a, id, _ = told[-1]
        e = editions.get(a["edition"])
        own = next((x for x in e["games"] if x["id"] == id), None) if e else None
        last = {"available": r["available"], "edition": a["edition"],
                "ahead": (starts - instant(r["available"])).total_seconds(),
                "chance": own and own["chance"], "margin": own and own["margin"]}  # fmt: skip
    sides = [x for e in editions.values() for x in e["games"] if x["id"] in names]
    sides = sides or [listed[n] for n in g["names"] if n in listed]
    missed = []
    for key, span in groupby(enumerate(said), key=lambda x: (x[1][3]["kind"], x[1][3]["why"])):
        span = list(span)
        if key[0] != "forecast":
            n = span[-1][0] + 1
            missed.append({"from": span[0][1][0]["available"],
                           "to": said[n][0]["available"] if n < len(said) else g["starts"],
                           "kind": key[0], "why": key[1], "predictions": len(span)})  # fmt: skip
    return {
        "game": g["game"], "names": g["names"], "day": g["day"], "days": g["days"],
        "starts": g["starts"], "status": g["status"], "left": g["left"],
        "home": sides[-1]["home"] if sides else None, "away": sides[-1]["away"] if sides else None,
        "there": g["there"], "predictions": len(said), "forecasts": len(told), "forecast": last,
        "last": g["last"], "missed": missed, "players": g["players"],
        "players_last": g["players_last"], "settled": g["settled"],
        "under_way": g["under_way"], "perhaps": g["perhaps"],
    }  # fmt: skip


def _schedule(watch: Watch, made: list[dict], cover: Mapping) -> tuple[dict, dict]:
    """The season's own list of each day watched beside the games named, and the teams' names:
    each day as the last prediction to name it had it on its schedule. One watched before
    predictions kept theirs is read from the latest pin still there, or says there is none."""
    days = sorted({r["answers"][n]["day"] for r in made for n in ("tonight", "tomorrow")})
    held, why = [r["manifest"] for r in made if r["proved"] and "manifest" in r], None
    if not held:
        own, why = _pinned(watch, made, days)
        held = [own] if own else []
    by = {day: next((m["days"][day] for m in reversed(held) if day in m["days"]), None)
          for day in days}  # fmt: skip
    told = {"days": days, "by": {d: None if x is None else len(x) for d, x in by.items()},
            "listed": None, "unnamed": None, "unlisted": None, "why": why}  # fmt: skip
    if not held:
        return told, {}
    listed: dict[str, set] = {}  # One moved from a day to another since is on both, and one game.
    for day in days:
        for g in by[day] or ():
            same = next((id for id, x in listed.items() if x & set(g["names"])), g["id"])
            listed[same] = listed.get(same, set()) | set(g["names"])
    named = {g["game"]: {g["game"], *g["names"]} for g in cover["games"]}
    return told | {
        "listed": len(listed),
        "unnamed": sorted(id for id, x in listed.items()
                          if not any(x & y for y in named.values())),
        "unlisted": sorted(id for id, x in named.items()
                           if not any(x & y for y in listed.values())),
    }, held[-1]["teams"]  # fmt: skip


def _pinned(watch: Watch, made: list[dict], days: list[str]) -> tuple[dict | None, str | None]:
    """The schedule of some days from the latest pin still kept, or why there is none to read."""
    last = next((r for r in reversed(made)
                 if (watch.folder / "pins" / r["inputs"]["pin"] / "pinned.json").exists()), None)  # fmt: skip
    if last is None:
        return None, "no prediction kept its schedule, and no pin is kept to read one from"
    opener = getattr(watch, "opener", None)
    if opener is None:
        return None, "no prediction kept its schedule, and nothing was given to open a pin with"
    try:
        place = opener(watch.folder / "pins" / last["inputs"]["pin"])
        season = place.read(instant(last["inputs"]["cutoff"])).season
    except (ValueError, OSError) as why:
        return None, f"no prediction kept its schedule, and the last pin cannot be read: {why}"
    return manifest(season, ZoneInfo(last["zone"]), days), None


def _slates(made: list[dict], editions: Mapping) -> list[dict]:
    """Each day that was once the next, as the last prediction to look ahead to it had it."""
    last = {r["answers"]["tomorrow"]["day"]: r for r in made}
    return [_slate(r, editions) for _, r in sorted(last.items())]


def _slate(r: Mapping, editions: Mapping) -> dict:
    """One prediction's next day, every game of it."""
    a = r["answers"]["tomorrow"]
    e = editions.get(a["edition"])
    games = [{"game": g["id"], **{k: g[k] for k in ("home", "away", "starts", "kind", "why",
                                                    "chance", "margin")}}
             for g in (e["games"] if e else ())]  # fmt: skip
    return {"day": a["day"], "available": r["available"], "edition": a["edition"], "why": a["why"],
            "accounted": a["accounted"], "games": games}  # fmt: skip


def _season(made: list[dict], editions: Mapping) -> dict:
    """Every team's chances in the first season simulated and the last, and what moved."""
    held = [(r, editions[r["answers"]["season"]["edition"]]) for r in made
            if r["answers"]["season"]["simulation"]
            and r["answers"]["season"]["edition"] in editions]  # fmt: skip
    if not held:
        return {"simulated": 0, "simulations": 0, "first": None, "last": None, "teams": []}
    (one, was), (two, now) = held[0], held[-1]
    seen = {(x["team"], x["what"]): x for x in was["season"]}
    teams = []
    for x in now["season"]:
        w = seen.get((x["team"], x["what"]))
        if w is None or None in (w["chance"], x["chance"]):
            continue
        teams.append({"team": x["team"], "what": x["what"],
                      **_moved(w["chance"], x["chance"], w["error"], x["error"])})  # fmt: skip
    teams.sort(key=lambda t: (-abs(t["change"]), t["team"], t["what"]))
    return {"simulated": len(held), "simulations": len({e["simulation"] for _, e in held}),
            **{k: {"available": r["available"], "edition": e["id"], "simulation": e["simulation"]}
               for k, r, e in (("first", one, was), ("last", two, now))},
            "teams": teams}  # fmt: skip


def _unavailable(made: list[dict]) -> list[dict]:
    """Each span of predictions in which an answer was unavailable, with every reason given."""
    found = []
    for name in ANSWERS:
        n = 0
        for lost, span in groupby(made, key=lambda r: _why(r, name) is not None):
            span = list(span)
            n += len(span)
            if lost:
                whys = Counter(_why(r, name) for r in span)
                found.append({"answer": name, "from": span[0]["available"],
                              "to": made[n]["available"] if n < len(made) else None,
                              "predictions": len(span),
                              "whys": [{"why": w, "predictions": k} for w, k in whys.items()]})  # fmt: skip
    return found


# To be read.


def text(told: Mapping) -> str:
    """The report in words and tables, with times by the competition's clock."""
    zone = ZoneInfo(told["zone"])

    def at(x, date=True):
        if x is None:
            return "—"
        x = instant(x).astimezone(zone)
        clock = f"{x:%I:%M %p}".lstrip("0")
        return f"{x:%b} {x.day}, {clock}" if date else clock

    def name(id):
        return "to be decided" if id is None else told["teams"].get(id, id)

    def chance(c):
        if not c:
            return "—"
        draw = f", draw {c['draw']:.1%}" if c["draw"] else ""
        return f"{c['home']:.1%} – {c['away']:.1%}{draw}"

    def table(head, rows):
        rows = [[str(x).replace("|", "/") for x in r] for r in rows]
        return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head),
                          *("| " + " | ".join(r) + " |" for r in rows)])  # fmt: skip

    t, d, s = told["total"], told["delivery"], told["schedule"]
    by = "a replay: what a watch running then would have had" if told["delivered"] == (
        "replayed") else "as it was delivered, by receipt"  # fmt: skip
    out = [f"# What was predicted, {at(told['from'])} to {at(told['to'])}",
           f"{told['competition'].upper()}, by the {zone.key.split('/')[-1].replace('_', ' ')} "
           f"clock, {by}. Nothing here is graded."]  # fmt: skip
    out += ["## Counted", table(["What", "How many"], [
        ["Games the season lists on the days watched", "—" if s["listed"] is None else s["listed"]],
        ["Listed and never named by the watch",
         s["why"] or ", ".join(s["unnamed"]) or "none"],
        ["Games the watch named", t["games"]],
        *([label, t.get(key, 0)] for label, key in COUNTS),
    ])]  # fmt: skip
    out += ["## Day by day", "Each game is counted on the day it was last named on.", table(
        ["What", *(_day(x["day"]) for x in told["days"])],
        [["Games the season lists", *("—" if x["listed"] is None else x["listed"]
                                      for x in told["days"])],
         ["Games the watch named", *(x["total"]["games"] for x in told["days"])],
         *([label, *(x["total"].get(key, 0) for x in told["days"])] for label, key in COUNTS)])]  # fmt: skip
    rows = []
    for g in told["games"]:
        f, p = g["forecast"], g["players_last"]
        rows.append([
            f"{name(g['away'])} at {name(g['home'])}", at(g["starts"]), at(g["there"]),
            f"{at(f['available'])}, {_for(f['ahead'])} before" if f else "none" + (
                f"; only under way, from {at(g['under_way'])}" if g["under_way"] else ""),
            chance(f and f["chance"]), g["forecasts"],
            "projected" if p and p["status"] == PROJECTED else "no", at(g["settled"])])  # fmt: skip
    out += ["## Every game", table(["Game", "Starts", "First there", "Last forecast before it",
                                    "Home – away", "Forecasts", "Players", "Result read"], rows)]  # fmt: skip
    for slate in told["slates"]:
        out += [f"## {_day(slate['day'])}, as the next day",
                f"From the last prediction to look ahead to it, there at {at(slate['available'])}: "
                + (", ".join(f"{n} {k}" for k, n in slate["accounted"].items()) or "no game is set")
                + "." + (f" {_cap(slate['why'])}." if slate["why"] else "")]  # fmt: skip
        if slate["games"]:
            out.append(table(["Game", "Starts", "Home – away", "Word"], [
                [f"{name(g['away'])} at {name(g['home'])}", at(g["starts"]), chance(g["chance"]),
                 g["kind"] + (f": {g['why']}" if g["why"] else "")] for g in slate["games"]]))  # fmt: skip
    season = told["season"]
    if season["last"] is None:
        out += ["## The season", "No season was simulated."]
    elif season["simulations"] == 1:
        out += ["## The season", f"{season['simulated']} of {d['predictions']} predictions simulated "
                f"it, the first there at {at(season['first']['available'])}, all as one simulation: "
                "no chance moved."]  # fmt: skip
    else:
        clear = [x for x in season["teams"] if x["clear"]]
        out += ["## The season", (
            f"{season['simulated']} of {d['predictions']} predictions simulated it, "
            f"as {season['simulations']} simulations. From {at(season['first']['available'])} "
            f"to {at(season['last']['available'])}, {len(clear)} of {len(season['teams'])} "
            "chances moved by more than three times their error. The largest moves:")]  # fmt: skip
        out.append(table(["Team", "Chance of", "Then", "Now", "Moved", "Clear"], [
            [name(x["team"]), x["what"], f"{x['was']:.1%}", f"{x['now']:.1%}",
             f"{100 * x['change']:+.1f} points", "yes" if x["clear"] else "no"]
            for x in season["teams"][:MOVES]]))  # fmt: skip
    out += ["## Players", "Counted apart: no season is drawn with them. A game's are projected once, "
            "a set time before it.", table(["Day", "Games", "Projected before the start", "Of the others, the last word"], [
        [_day(x["day"]), x["players"]["games"], x["players"]["projected"],
         "; ".join(f"{w['games']}: {_short(w['why'])}" for w in x["players"]["whys"]) or "—"]
        for x in told["days"]])]  # fmt: skip
    if days := told["players"]["days"]:
        out.append("At the end:")
        out.append("\n".join(
            f"- {_cap(k)}, {x['day']}: {x['status']}" + (f", {x['why']}" if x["why"] else "") + "."
            for k in ("tonight", "tomorrow") for x in (days[k],)))  # fmt: skip
    late = d["latency"]
    rows = [["Ticks written down", d["checks"]], ["Predictions", d["predictions"]],
            ["Published only by a later tick, the one that made it stopped", d["unfinished"]],
            ["Predictions that no longer read back as published", len(told["checks"]["lost"])],
            ["Time to make and publish one", f"{_for(d['took']['median'])} at the median, "
                                 f"{_for(d['took']['most'])} at most"],
            ["From new input to its prediction", "nothing new was taken in" if late is None else
             f"{_for(late['median'])} at the median, {_for(late['most'])} at most, over "
             f"{late['took_in']}"],
            ["Ticks that failed", d["failed"]], ["Tries made again within a tick", d["retried"]],
            ["Copies refused, the service writing", d["unpinned"]],
            ["Editions read back as they were made", f"{told['checks']['editions']}, "
             f"{len(told['checks']['unserved'])} not"],
            ["Predictions whose answers are from more than one simulation",
             len(told["checks"]["apart"])],
            ["Made by", ", ".join(f"{v} ({n})" for v, n in Counter(
                _program(x["code"]) for x in told["timing"]).items())],
            [f"On disk, at {at(told['operational']['read'])}",
             f"{told['operational']['bytes'] / 1e6:.0f} MB"]]  # fmt: skip
    out += ["## Delivery", table(["What", "Found"], rows)]
    out += ["\n".join(f"- {x['name']}: {x['why']}" for x in told["checks"]["lost"])]
    spans = [("not running", x) for x in d["gaps"]]
    spans += [("service not read", x) for x in d["outages"]]
    if spans:
        out.append(table(["Out", "From", "To", "How long", "Current again"], [
            [kind, at(x["from"]), at(x["to"]), "—" if x["seconds"] is None else _for(x["seconds"]),
             "not yet" if x["recovery"] is None else f"after {_for(x['recovery'])}"]
            for kind, x in spans]))  # fmt: skip
    else:
        out.append("It was never out: no gap in its ticks, and the service was read at each.")
    out += ["\n".join(f"- {n} failed: {why}" for why, n in d["failures"].items())]
    out += ["## Not predicted, and why"]
    rows = [[x["answer"], at(x["from"]), at(x["to"]) if x["to"] else "the end", x["predictions"],
             "; ".join(_short(w["why"]) for w in x["whys"][:3])
             + (f"; and {len(x['whys']) - 3} more reasons" if len(x["whys"]) > 3 else "")]
            for x in told["unavailable"]]  # fmt: skip
    out.append(table(["Answer", "From", "To", "Predictions", "Why"], rows) if rows else
               "Every answer was there in every prediction.")  # fmt: skip
    alike: dict[tuple, list] = {}  # Games not forecast over the same span for the same reason.
    for g in told["games"]:
        for x in g["missed"]:
            alike.setdefault((x["from"], x["to"], x["kind"], x["why"] or ""), []).append(
                f"{name(g['away'])} at {name(g['home'])}")  # fmt: skip
    rows = [[", ".join(games), at(a), at(b), kind, _short(why)]
            for (a, b, kind, why), games in alike.items()]  # fmt: skip
    out.append(table(["Games, before their start", "From", "To", "Word", "Why"], rows) if rows else
               "Each game there before its start was forecast from then until it started.")  # fmt: skip
    # A reason may name a time of its own.
    return STAMP.sub(lambda m: at(m[0]), "\n\n".join(x for x in out if x)) + "\n"


def _short(why: str, n: int = 240) -> str:
    return why if len(why) <= n else why[:n].rsplit(" ", 1)[0] + "…"


def _program(code: Mapping) -> str:
    """Which program made a prediction: its commit, where it was run from one."""
    said = f"commit {code['commit'][:7]}" if code["commit"] else f"code {code['code'][:12]}"
    return said + ", changed since" * bool(code["changed"])


def _day(day: str) -> str:
    x = date.fromisoformat(day)
    return f"{x:%a} {x:%b} {x.day}"


def _cap(x: str) -> str:
    return x[:1].upper() + x[1:]


def _for(seconds: float) -> str:
    """How long, in the largest unit that leaves more than one and a half of it."""
    for size, unit in ((86400, "days"), (3600, "hours"), (60, "minutes")):
        if seconds >= 1.5 * size:
            return f"{seconds / size:.1f} {unit}"
    return f"{seconds:.1f} seconds"


__all__ = ["MOVES", "report", "text"]
