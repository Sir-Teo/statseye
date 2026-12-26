"""Any race from a file of its results: who wins the next one, and who comes in the first three.

    statseye race                 # an invented season
    statseye race results.csv     # yours
    statseye race results.csv "Division A"   # one competition in a shared file

Use one row per starter with date (2026-12-22), race, name and one result column.
Choose place for official rankings, high_score for most points, low_score for fewest
strokes or elapsed for fastest time (seconds, M:SS.sss or H:MM:SS.sss).
Equal results tie. Write DNF for a starter who did not finish. Omit non-starters or
write DNS. Leave every result blank for an event you want to forecast.
If your file uses blanks for non-finishers, add --blank-as-dnf only after checking
that every blank in an event with finishers means DNF. All-blank events stay unscored.
Keep only final results in that column and omit any other data learned after the start.

Each blank field is forecast from results on earlier dates only. At least ten earlier
events are needed. With no blank fields, the last field is forecast again a week later.

When a file contains several competitions, give every row a competition name
and put the one to forecast after the file name. Only its results and starters are used.

It may have the columns season and on, which tells the kind of race, such as slalom or an oval. Any other column
of words is shared by those who have the same there, such as team, car or nation. Numbers known before a race go in
columns such as known_grid. Of those from 1 to a high number, such as places on a grid, the log is taken.

Give nothing that was known only afterwards. A column that is blank for some, where that goes with how they did,
is told of first.
"""

import random
from collections import Counter
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from math import isfinite, log
from typing import NamedTuple

from statseye import result_csv
from statseye.finishes import (
    IncompleteResults,
    checked_results,
    field_key,
    result_column,
    selected_places,
)
from statseye.race import LEAST, Field, Race, Ran, doubts, fit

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


def _fields(rows, replay=False):
    """Group starters and check each field before deciding which results are available."""
    by = {}
    for r in rows:
        by.setdefault(field_key(r), []).append(r)
    for (_, day, race), entries in by.items():
        if len(names := {r["name"] for r in entries}) < len(entries):
            raise SystemExit(f"someone is in {race} of {day} twice")
        if len(names) < 2:
            continue
        if all(str(r.get("place")).strip().upper() == "DNF" for r in entries):
            if replay:
                continue  # There is no winner to score.
            raise ValueError(f"Every starter in {race} on {day} has DNF. Remove this event.")
        yield entries


def read(rows, about="", *, replay=False):
    """One competition's races, with the places of who finished."""
    yield from _read(list(_fields(selected_places(rows, about), replay)))


@dataclass(frozen=True, kw_only=True)
class ListedRace(Race):
    """Keep the source columns separate even when both contain spaces."""

    when: str
    title: str


def _read(fields):
    known = sorted({k for entries in fields for r in entries for k in r if k and k.startswith("known_")})
    logs = _logs(fields, known)
    for entries in fields:
        _, day, race = field_key(entries[0])
        at, first = datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp(), entries[0]
        shared = {r["name"]: [f"{k}:{v}" for k, v in r.items() if k and v and k not in OWN and k not in known] for r in entries}
        facts = {}
        for k in known:
            # A nonpositive value in a future race has no log. Leave it out.
            facts[k.removeprefix("known_")] = {
                r["name"]: log(x) if k in logs else x
                for r in entries if (x := number(r.get(k))) is not None and (k not in logs or x > 0)
            }
        listed = ListedRace(
            f"{day} {race}", at, first.get("season") or day[:4], shared, facts,
            first.get("on") or "", when=day, title=race,
        )
        yield listed, {r["name"]: x for r in entries if (x := number(r["place"])) is not None}


def _percent(chance: float) -> str:
    if 0 < chance < 0.0001:
        return "<0.01%"
    if 0.9999 < chance < 1:
        return ">99.99%"
    return f"{chance:.2%}"


def table(told, race, *, limit=12):
    """List favourites first. The command shows twelve and the app copies the entire field."""
    three, places, out = told.top(3), told.places, told.out
    yield f"{race.event}: {'chance to win':>20}{'first three':>13}{'out':>10}{'place':>7}"
    names = sorted(told.win, key=told.win.get, reverse=True)
    for n in names[:limit]:
        yield (
            f"  {n:24}{_percent(told.win[n]):>10}{_percent(three[n]):>13}"
            f"{_percent(out[n]):>10}{places[n]:>7.1f}"
        )
    if limit is not None and len(names) > limit:
        yield f"Showing {limit} of {len(names)} starters."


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


class ForecastBatch(NamedTuple):
    """Predictions and skipped events sharing the same available results."""

    through: str
    fields: list[tuple[Race, Field]]
    again: bool
    notes: list[str]
    skipped: list[dict]
    warnings: list[str]


def _day(entries):
    return datetime.fromisoformat(entries[0]["date"]).date().isoformat()


def _finished(entries):
    return any(number(row["place"]) is not None for row in entries)


def _batch(fields, tell):
    races = list(_read(fields))
    past = completed(races)
    ahead = [r for r, places in races if not places]
    through = max((datetime.fromtimestamp(r.race.at, UTC).date().isoformat() for r in past), default="")
    if len(past) < LEAST:
        if not ahead:
            raise ValueError(f"give at least {LEAST} races that are over")
        unit = "event" if len(past) == 1 else "events"
        reason = f"Found {len(past)} earlier {unit}. At least {LEAST} are needed."
        skipped = [
            dict(event=r.event, date=datetime.fromtimestamp(r.at, UTC).date().isoformat(), reason=reason)
            for r in sorted(ahead, key=lambda r: r.at)
        ]
        return ForecastBatch(through, [], False, [], skipped, [])
    upcoming = coming(past, ahead)
    if tell:
        tell(f"Learning from {len(past):,} events through {through}")
    found = fit(past)
    model = found.model()
    # Count everyone who started, even when they never recorded a place.
    starts = Counter(name for result in past for name in result.race.entries)
    told = []
    for race in upcoming:
        appearances = {name: starts[name] for name in race.entries}
        told.append((race, replace(model.forecast(race), appearances=appearances)))
    warnings = [look(d) for d in doubts(past)]
    return ForecastBatch(through, told, not ahead, list(notes(past, found)), [], warnings)


def forecasts(rows, about="", tell=None, *, blank_as_dnf=False) -> list[ForecastBatch]:
    """Fit once per overlapping event date, and once for all later events.

    Keep the original order within and between fields. Place conversions are local
    to one field, but the units of known facts must be chosen after slicing.
    """
    checked = checked_results(rows, about=about, blank_as_dnf=blank_as_dnf)
    return _forecasts(checked.places, tell)


def _forecasts(places, tell=None):
    fields = [(_day(entries), _finished(entries), entries) for entries in _fields(places)]
    last = max((day for day, done, _ in fields if done), default="")
    targets = {day for day, done, _ in fields if not done}
    batches = []
    for day in sorted(d for d in targets if d <= last):
        selected = [
            entries for when, done, entries in fields if (when < day if done else when == day)
        ]
        batches.append(_batch(selected, tell))
    if not targets or max(targets) > last:
        latest = [entries for day, done, entries in fields if done or day > last]
        batches.append(_batch(latest, tell))
    return batches


def _headings(columns, line):
    try:
        result = result_column(columns)
    except ValueError as exc:
        raise ValueError(f"Check the headings on line {line}. {exc}") from None
    if missing := [key for key in ("date", "race", "name") if key not in columns]:
        raise ValueError(f"Missing {', '.join(missing)} in the header on line {line}.")
    return result


def main(path=None, about="", *, blank_as_dnf=False):
    if path:
        rows, lines, _ = result_csv.load(path, _headings)
    else:
        rows, lines = list(invented()), None
    try:
        checked = checked_results(rows, lines, about=about, blank_as_dnf=blank_as_dnf)
    except IncompleteResults as exc:
        raise ValueError(
            f"{exc} Only use --blank-as-dnf if all {len(exc.lines)} affected "
            "entries are non-finishers."
        ) from None
    batches = _forecasts(checked.places)
    for note in checked.notes():
        print(note)
    if not any(b.fields for b in batches):
        raise ValueError("\n".join(f"{s['event']} skipped. {s['reason']}" for b in batches for s in b.skipped))
    for batch in batches:
        for skip in batch.skipped:
            print(f"{skip['event']} skipped. {skip['reason']}")
        if not batch.fields:
            continue
        print(f"Using results through {batch.through}.")
        for said in batch.warnings + batch.notes:
            print(said)
        for race, told in batch.fields:
            say(told, race)
