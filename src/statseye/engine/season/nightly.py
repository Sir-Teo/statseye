"""What a watch delivered over the days it watched: every game, every answer and every gap, counted.

    from statseye.engine.season import nightly

    told = nightly.report(watch)          # as of now, or of a time
    print(nightly.text(told))             # the same, to be read

The report is made from the watch's own folder, and from the last pin it kept
for the schedule and the teams' names. It asks nothing of the service, and
writes nothing. As of a time, it is what had been written by then, as
``current.status`` reads it.

``games``
    Every distinct game the watch named, by start: when it was first there,
    how many predictions before its start forecast it, the last of those with
    its chances and how long before the start it was there, each span before
    the start in which it was not forecast and why, its players' last word,
    and when its result was read.
``schedule``
    The season's own list of the days watched, beside the games the watch
    named: each is in both, or is listed here by what it is missing from.
``tomorrow``
    The latest prediction's slate for the next day, every game of it.
``season``
    Every team's chances in the first and the last season simulated, and the
    moves between them. The two are separate simulations, so a move is clear
    only where it is three times the error of both.
``unavailable``
    Each span of predictions in which an answer was unavailable, and why.
``delivery``
    Ticks, failures, latency, gaps and outages, as ``current.delivery`` says,
    and how long each prediction took to make.
``checks``
    Every edition read back against the prediction it was made with, and
    every prediction's answers against the one simulation they name.

No forecast is set beside its result. Nothing here is graded.
"""

import re
from collections import Counter
from collections.abc import Mapping
from datetime import datetime
from itertools import groupby
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from ...core import instant, stamp
from .current import ANSWERS, Watch, _why
from .edition import _moved
from .frozen import PROJECTED

MOVES = 12
"""How many of the season's largest moves the text lists."""
STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z")


def report(watch: Watch, as_of: datetime | str | None = None) -> dict:
    """What a watch delivered, from what it had written by a time; see the module."""
    at = watch._at(as_of)
    made, checks = watch.made(at), watch.checks(at)
    if not made:
        raise ValueError(f"nothing was predicted in {watch.folder} by {stamp(at)}")
    now, cover = watch.status(at), watch.coverage(at)
    unserved, editions = [], {}
    for r in made:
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
    ran = [c["at"] for c in (*checks, *made)]
    return {
        "as_of": stamp(at), "from": min(ran, key=instant), "to": max(ran, key=instant),
        "zone": made[-1]["zone"], "sport": made[-1]["sport"],
        "competition": made[-1]["competition"],
        "delivered": cover["delivery"], "teams": teams,
        "games": [_game(g, made, editions) for g in cover["games"]], "total": cover["total"],
        "schedule": schedule, "tomorrow": _slate(made[-1], editions),
        "season": _season(made, editions),
        "players": now["answers"]["players"], "unavailable": _unavailable(made),
        "status": {n: {k: now["answers"][n][k] for k in ("status", "why", "stale", "available")}
                   for n in ANSWERS},
        "delivery": now["delivery"] | {"took": {"median": median(took), "most": max(took)}},
        "checks": {"editions": len(editions), "unserved": unserved, "apart": apart},
        "bytes": sum(p.stat().st_size for p in watch.folder.rglob("*") if p.is_file()),
    }  # fmt: skip


def _game(g: Mapping, made: list[dict], editions: Mapping) -> dict:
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
    }  # fmt: skip


def _schedule(watch: Watch, made: list[dict], cover: Mapping) -> tuple[dict, dict]:
    """The season's own list of the days watched beside the games named, and the teams' names,
    from the latest pin still kept; or why there is none to read."""
    days = {r["answers"][n]["day"] for r in made for n in ("tonight", "tomorrow")}
    last = next((r for r in reversed(made)
                 if (watch.folder / "pins" / r["inputs"]["pin"] / "pinned.json").exists()), None)  # fmt: skip
    empty = {"days": sorted(days), "listed": None, "unnamed": None, "unlisted": None}
    if last is None:
        return empty | {"why": "no pin is kept to read the schedule from"}, {}
    try:
        place = watch.opener(Path(watch.folder / "pins" / last["inputs"]["pin"]))
        season = place.read(instant(last["inputs"]["cutoff"])).season
    except (ValueError, OSError) as why:
        return empty | {"why": f"the last pin cannot be read: {why}"}, {}
    zone = ZoneInfo(last["zone"])
    listed = {f.id: {f.id, *(v for _, v in f.listed)} for f in season.fixtures
              if f.starts and f.starts.astimezone(zone).date().isoformat() in days}  # fmt: skip
    named = {g["game"]: {g["game"], *g["names"]} for g in cover["games"]}
    return {
        "days": sorted(days), "listed": len(listed),
        "unnamed": sorted(id for id, x in listed.items()
                          if not any(x & y for y in named.values())),
        "unlisted": sorted(id for id, x in named.items()
                           if not any(x & y for y in listed.values())),
        "why": None,
    }, {t.id: t.name for t in season.competition.teams}  # fmt: skip


def _slate(r: Mapping, editions: Mapping) -> dict:
    """The latest prediction's next day, every game of it."""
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
        ["Called off", t.get("called off", 0)],
        ["Named, and since on no day watched", t.get("named and since on neither day", 0)],
        ["Watched", t.get("watched", 0)],
        ["Begun before any prediction was there", t.get("last before the start: not there", 0)],
        ["With a prediction there before the start", t.get("there before the start", 0)],
        ["Forecast before the start", t.get("forecast before the start", 0)],
        ["Still forecast by the last word before it",
         t.get("last before the start: forecast", 0)],
        ["With players projected before it", t.get("players projected before the start", 0)],
        ["Forecast, and its result read since",
         t.get("forecast before the start, its result read since", 0)],
    ])]  # fmt: skip
    rows = []
    for g in told["games"]:
        f, p = g["forecast"], g["players_last"]
        rows.append([
            f"{name(g['away'])} at {name(g['home'])}", at(g["starts"]), at(g["there"]),
            f"{at(f['available'])}, {_for(f['ahead'])} before" if f else "none",
            chance(f and f["chance"]), g["forecasts"],
            "projected" if p and p["status"] == PROJECTED else "no", at(g["settled"])])  # fmt: skip
    out += ["## Every game", table(["Game", "Starts", "First there", "Last forecast before it",
                                    "Home – away", "Forecasts", "Players", "Result read"], rows)]  # fmt: skip
    slate = told["tomorrow"]
    out += [f"## The next day, {slate['day']}",
            f"From the prediction there at {at(slate['available'])}: "
            + (", ".join(f"{n} {k}" for k, n in slate["accounted"].items()) or "no game is set")
            + "." + (f" {_cap(slate['why'])}." if slate["why"] else "")]  # fmt: skip
    if slate["games"]:
        out.append(table(["Game", "Starts", "Home – away", "Word"], [
            [f"{name(g['away'])} at {name(g['home'])}", at(g["starts"]), chance(g["chance"]),
             g["kind"] + (f": {g['why']}" if g["why"] else "")] for g in slate["games"]]))  # fmt: skip
    season = told["season"]
    if season["last"] is None:
        out += ["## The season", "No season was simulated."]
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
    out += ["## Players", "\n".join(
        f"- {_cap(k)}, {x['day']}: {x['status']}" + (f", {x['why']}" if x["why"] else "") + "."
        for k in ("tonight", "tomorrow") for x in (told["players"]["days"][k],))]  # fmt: skip
    late = d["latency"]
    rows = [["Ticks written down", d["checks"]], ["Predictions", d["predictions"]],
            ["Predictions whose tick was never written down", d["unfinished"]],
            ["Time to make one", f"{_for(d['took']['median'])} at the median, "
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
            ["On disk", f"{told['bytes'] / 1e6:.0f} MB"]]  # fmt: skip
    out += ["## Delivery", table(["What", "Found"], rows)]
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


def _cap(x: str) -> str:
    return x[:1].upper() + x[1:]


def _for(seconds: float) -> str:
    """How long, in the largest unit that leaves more than one and a half of it."""
    for size, unit in ((86400, "days"), (3600, "hours"), (60, "minutes")):
        if seconds >= 1.5 * size:
            return f"{seconds / size:.1f} {unit}"
    return f"{seconds:.1f} seconds"


__all__ = ["MOVES", "report", "text"]
