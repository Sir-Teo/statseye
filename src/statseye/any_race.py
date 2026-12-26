"""Any race from a file of its results: who wins the next one, and who comes in the first three.

    statseye race                 # an invented season
    statseye race results.csv     # yours
    statseye race results.csv "Division A"   # one competition in a shared file

Use one row per starter with date (2026-12-22), race, name and one result column.
Choose place for official rankings, high_score for most points, low_score for fewest
strokes or elapsed for fastest time (seconds, M:SS.sss or H:MM:SS.sss).
Equal results tie. Write DNF for a non-finisher. Leave every result blank for a future event.
Keep only final results in that column and omit any other data learned after the start.

When a file contains several competitions, give every row a competition name
and put the one to forecast after the file name. Only its results and starters are used.

It may have the columns season and on, which tells the kind of race, such as slalom or an oval. Any other column
of words is shared by those who have the same there, such as team, car or nation. Numbers known before a race go in
columns such as known_grid. Of those from 1 to a high number, such as places on a grid, the log is taken.

Give nothing that was known only afterwards. A column that is blank for some, where that goes with how they did,
is told of first.
"""

import csv
import random
from datetime import UTC, date, datetime, timedelta
from math import isfinite, log

from statseye.finishes import field_key, result_column, selected_places
from statseye.race import LEAST, Race, Ran, doubts, fit

DAY = 86400
OWN = ("date", "race", "name", "place", "season", "on", "competition")


def invented():
    rng, day = random.Random(4), date(2023, 1, 1)
    team = {name: "Reds Blues Greens Golds".split()[i // 3] for i, name in enumerate("Ann Bo Cy Di Ed Flo Gus Hal Ida Jo Kim Lou".split())}
    fast = {name: rng.gauss(0, 1) for name in (*team, *team.values())}
    for i in range(81):
        run = {n: fast[n] + fast[t] + rng.gauss(0, 1.3) for n, t in team.items()}
        done = [n for n in sorted(run, key=run.get, reverse=True) if rng.random() < 0.9]
        for n, t in team.items():
            place = "" if i == 80 else done.index(n) + 1 if n in done else "DNF"
            yield dict(date=str(day + timedelta(days=9 * i)), race=f"Race {i + 1}", name=n, place=place, team=t)


def number(text):
    try:
        x = float(text)
    except (TypeError, ValueError, OverflowError):
        return None  # A blank, a word or a missing value. A numeric zero counts.
    return x if isfinite(x) else None


def _logs(fields, known):
    """Only completed races set the units, including the starters who dropped out."""
    if not known:
        return set()
    past = [
        r for entries in fields
        if len(entries) >= 2 and any(number(e["place"]) is not None for e in entries)
        for r in entries
    ]
    logs = set()
    for k in known:
        some = [x for r in past if (x := number(r.get(k))) is not None]
        if some and min(some) >= 1 and max(some) >= 8:
            logs.add(k)
    return logs


def read(rows, about="", *, replay=False):
    """One competition's races, with the places of who finished."""
    by, columns = {}, set()
    for r in selected_places(rows, about):
        by.setdefault(field_key(r), []).append(r)
        columns.update(k for k in r if k and k.startswith("known_"))
    known = sorted(columns)
    logs = _logs(by.values(), known)
    for (_, day, race), entries in by.items():
        if len(names := {r["name"] for r in entries}) < len(entries):
            raise SystemExit(f"someone is in {race} of {day} twice")
        if len(names) < 2:
            continue
        if all(str(r.get("place")).strip().upper() == "DNF" for r in entries):
            if replay:
                continue  # There is no winner to score.
            raise ValueError(f"Every starter in {race} on {day} has DNF. Remove this event.")
        at, first = datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp(), entries[0]
        shared = {r["name"]: [f"{k}:{v}" for k, v in r.items() if k and v and k not in OWN and k not in known] for r in entries}
        facts = {}
        for k in known:
            # A nonpositive value in a future race has no log. Leave it out.
            facts[k.removeprefix("known_")] = {
                r["name"]: log(x) if k in logs else x
                for r in entries if (x := number(r.get(k))) is not None and (k not in logs or x > 0)
            }
        yield (Race(f"{day} {race}", at, first.get("season") or day[:4], shared, facts, first.get("on") or ""),
               {r["name"]: x for r in entries if (x := number(r["place"])) is not None})


def table(told, race):
    """The twelve likeliest to win, line by line under a heading."""
    three, places = told.top(3), told.places
    yield f"{race.event}: {'chance to win':>20}{'first three':>13}{'out':>7}{'place':>7}"
    for n in sorted(told.win, key=told.win.get, reverse=True)[:12]:
        yield f"  {n:24}{told.win[n]:>10.0%}{three[n]:>13.0%}{told.out[n]:>7.0%}{places[n]:>7.1f}"


def say(told, race):
    print()
    for line in table(told, race):
        print(line)


def completed(races):
    """Finished races, with results available to learn from the following day."""
    return [Ran(race, places, race.at + DAY) for race, places in races if places]


def split(races):
    """Separate historical and upcoming races, requiring enough history to fit."""
    races = list(races)
    past = completed(races)
    if len(past) < LEAST:
        raise SystemExit(f"give at least {LEAST} races that are over")
    return past, [race for race, places in races if not places]


def look(d):
    """What may give the result away, in a line."""
    return (f"Look at {d.what}: in {d.races} races some lack it, and who has it is ahead {d.ahead:.0%} of the time. If it was "
            "written down after the race it gives the result away, and has to go")


def notes(past, found):
    """What was found of the sport, line by line."""
    yield f"{len(past):,} races of {len({n for r in past for n in r.race.entries}):,} who took part"
    apart = {k: v for k, v in found.pace.kinds.items() if k != "on"}
    yield "How much of how they differ goes by each: " + ", ".join(f"{'themselves' if k == 'own' else k} {v**2 / sum(x**2 for x in apart.values()):.0%}" for k, v in apart.items())


def coming(past, ahead):
    """The races to come in order of time, or the last one once more where there are none."""
    last = max(past, key=lambda r: r.race.at).race
    if not ahead:
        ahead = [Race("The same again", last.at + 7 * DAY, last.season, last.entries, on=last.on)]
    for field in ahead:
        if field.at // DAY <= last.at // DAY:
            raise ValueError(
                f"{field.event} has no result and is on or before the last day with results. "
                "Remove results from that day onward before forecasting this event, "
                "or enter the missing results."
            )
    return sorted(ahead, key=lambda r: r.at)


def main(path=None, about=""):
    if path:
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = csv.DictReader(f)
            result_column(rows.fieldnames or ())
            races = list(read(rows, about))
    else:
        races = list(read(invented(), about))
    past, ahead = split(races)
    upcoming = coming(past, ahead)
    for d in doubts(past):
        print(look(d))
    found = fit(past)
    for said in notes(past, found):
        print(said)
    model = found.model()
    for race in upcoming:
        say(model.forecast(race), race)
