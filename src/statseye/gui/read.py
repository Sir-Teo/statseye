"""What a file holds, told before anything is learned from it.

    file = read(raw, "games.csv")
    file.kind, file.rows, file.told

The commands ``statseye sport``, ``season`` and ``race`` read the same columns and stop at the first
row that they cannot read. Here such a row is left out and told with its line, so one slip does not
cost a whole file. Of a file without one, the rows are those the commands read, to the letter. A
file is only ever bytes in memory: nothing here opens a path or writes one.
"""

import csv
import io
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from math import isfinite

from ..any_sport import YES

LARGEST = 16 * 1024 * 1024
"""Bytes of a file. Some 200,000 games fit in it."""
GAMES = ("date", "home", "away", "home_score", "away_score")
RACES = ("date", "race", "name", "place")
KINDS = {"games": GAMES, "races": RACES}
MOST = 12
"""How many lines are named of each thing that is wrong. The rest are counted."""

COLUMNS = {
    "games": [
        ("date", True, "The day it was played, as 2026-12-22."),
        ("home, away", True, "The two sides. For pairs that change, write Ann Lee / Bo Diaz."),
        ("home_score, away_score", True, "Leave both empty for a game still to come."),
        ("season", False, "Without it, the year of the date is used."),
        ("neutral", False, "1 where nobody is at home."),
        ("competition", False, "Where sides play in more than one."),
        ("on", False, "What it is played on, such as clay or grass."),
        ("long", False, "1 for a longer contest, such as best of five among best of three."),
        ("home_shots, away_shots", False,
         "Anything else that was counted, in pairs of such columns."),
        ("home_known_rank, away_known_rank", False,
         "Any number known before the game, in pairs that begin like this."),
        ("line", False, "The closing line of a past game: the margin expected for the home side."),
        ("home_odds, draw_odds, away_odds", False, "Or its closing odds, as decimals."),
        ("total_line", False, "The closing total of a past game."),
        ("home_league, away_league", False, "Which league each side comes from."),
    ],
    "races": [
        ("date", True, "The day of the race, as 2026-12-22."),
        ("race", True, "Its name. All rows of one race have the same date and name."),
        ("name", True, "Who took part, one to a row."),
        ("place", True, "A number, or DNF. Leave it empty for all in a race still to come."),
        ("season", False, "Without it, the year of the date is used."),
        ("on", False, "The kind of race, such as slalom or an oval."),
        ("team, car, nation", False, "Any other column of words is shared by who has the same."),
        ("known_grid", False, "Any number known before the race, in columns that begin like this."),
    ],
}  # fmt: skip
"""Each column with whether it is needed, and what goes in it."""

ALSO = {
    "date": "day datum match_date matchdate game_date tourney_date event_date",
    "home": "home_team hometeam home_side home_name team1 team_1 player1 player_1 team_home",
    "away": "away_team awayteam away_side away_name visitor team2 team_2 player2 player_2 opponent",
    "home_score": "fthg hg home_goals homegoals home_pts home_points homescore score1 score_1 "
                  "pts_home",
    "away_score": "ftag ag away_goals awaygoals away_pts away_points awayscore score2 score_2 "
                  "visitor_score pts_away",
    "race": "event race_name grand_prix round meeting",
    "name": "driver rider runner athlete horse skier player competitor",
    "place": "position pos rank finish result finishing_position",
}  # fmt: skip
"""Other names these columns are often given. They are offered, never taken without asking."""

WAYS = {"": "2026-12-22", "dmy": "22/12/2026", "mdy": "12/22/2026"}
"""How dates may be written."""


class Refused(ValueError):
    """A sentence that says what to do. ``more`` is what the page needs to help with it."""

    def __init__(self, said: str, **more):
        super().__init__(said)
        self.more = more


@dataclass(frozen=True)
class File:
    name: str
    kind: str
    """``games`` or ``races``."""
    rows: list[dict] = field(repr=False)
    lines: list[int] = field(repr=False)
    """The line of the file on which each of these rows ends."""
    columns: list[str]
    told: list[dict]
    """What was found wrong while reading, each with ``said`` and ``lines``."""
    also: list[str]
    """What was taken otherwise than the commands would have, in sentences."""


def _text(raw: bytes, also: list[str]) -> str:
    if len(raw) > LARGEST:
        raise Refused(f"The file is larger than {LARGEST >> 20} MB. Leave out older seasons, or "
                      "columns that are not in the table below.")  # fmt: skip
    if raw.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")):
        raise Refused("This is a spreadsheet. Open it in the program it was made with and save it "
                      "as CSV, then open that.")  # fmt: skip
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", "replace")
        also.append("The file is written in UTF-16. The commands read UTF-8 alone.")
    else:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", "replace")
            also.append("The file is not written in UTF-8, so it was read as Windows text. "
                        "Look at names with accents.")  # fmt: skip
    if "\0" in text:
        raise Refused("This is not a text file. Save the scores as CSV and open that.")
    if not text.strip("\ufeff \t\r\n"):
        raise Refused("The file is empty. "
                      "It needs a line of column names and a line for each game.")
    return text.removeprefix("\ufeff")


def _parted(text: str, also: list[str]) -> str:
    """What stands between the columns."""
    head = text.lstrip("\r\n").splitlines()[0]
    if "," in head:
        return ","
    found = max(";\t|", key=head.count)
    if not head.count(found):
        return ","
    also.append(f"Columns are parted by {'tabs' if found == chr(9) else found}, not by commas.")
    return found


def _tidy(name: str) -> str:
    return re.sub(r"[\s-]+", "_", name.strip().lower())


def _dated(text: str, way: str) -> str:
    """A date as the commands read it."""
    text = text.strip()
    if way:
        parts = re.fullmatch(r"(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{4}|\d\d)(?:[T ].*)?", text)
        if not parts:
            raise ValueError(text)
        a, b, year = map(int, parts.groups())
        day, month = (a, b) if way == "dmy" else (b, a)
        return datetime(year + 2000 * (year < 100), month, day).date().isoformat()
    datetime.fromisoformat(text)
    return text


def _guess(columns: list[str]) -> tuple[str, dict[str, str]]:
    """Which kind it most likely is, and which column may be which."""
    tidy = {_tidy(c): c for c in reversed(columns)}

    def of(kind):
        return {want: tidy[near] for want in KINDS[kind]
                for near in [next((n for n in (want, *ALSO[want].split()) if n in tidy), None)]
                if near}  # fmt: skip

    games, races = of("games"), of("races")
    return ("races", races) if len(races) > len(games) else ("games", games)


def read(raw: bytes, name: str = "", names: Mapping[str, str] | None = None, way: str = "") -> File:
    """Read a file. ``names`` tells which column is which, and ``way`` how dates are written."""
    if way not in WAYS:
        raise Refused("Dates are written as one of: " + ", ".join(WAYS.values()) + ".")
    also: list[str] = []
    text = _text(raw, also)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_parted(text, also))
    try:
        table = [(reader.line_num, row) for row in reader if row]
    except csv.Error as why:
        raise Refused(f"The file cannot be read as CSV after line {reader.line_num}: {why}. "
                      "Look for "
                      "a quotation mark that is never closed.") from None  # fmt: skip
    columns = table[0][1]
    own = _columns(columns, dict(names or {}), also)
    if twice := sorted({c for c in own if c and own.count(c) > 1}):
        raise Refused(f"Two columns are called {twice[0]}. Give one of them another name.")
    kind = "races" if set(RACES) <= set(own) and not set(GAMES) <= set(own) else "games"
    if len(table) == 1:
        raise Refused("The file has column names and nothing below them. Add a line for each "
                      f"{'race and rider' if kind == 'races' else 'game'}.")  # fmt: skip
    if missing := [c for c in KINDS[kind] if c not in own]:
        kind, near = _guess(columns)
        missing = [c for c in KINDS[kind] if c not in own]
        raise Refused(
            f"There is no column called {_and(missing, 'or')}. Say below which of your columns is "
            "which, or rename them in the file.", kind=kind, needed=list(KINDS[kind]),
            columns=[c for c in columns if c.strip()], near=near, ways=WAYS,
        )  # fmt: skip
    file = File(name, kind, [], [], [c for c in own if c], [], also)
    return _rows(file, own, columns, table[1:], way)


def _columns(columns: list[str], names: Mapping[str, str], also: list[str]) -> list[str]:
    """The names the commands know, for the columns that have them or were told to be them."""
    every = {c for some in KINDS.values() for c in some}
    if strange := sorted(set(names) - every):
        raise Refused(f"There is no such column to fill as {strange[0]}.")
    if lost := sorted(set(names.values()) - set(columns)):
        raise Refused(f"The file has no column called {lost[0]}. Choose one that it has.")
    told, own, tidied = {v: k for k, v in names.items()}, [], []
    known = every | {"season", "neutral", "competition", "on", "long", "line", "total_line"}
    for c in columns:
        if c in told:
            own.append(told[c])
            if c != told[c]:
                also.append(f"{c} is read as {told[c]}.")
        elif c in names:  # Its own name was given to another.
            own.append(f"{c} (not used)")
        elif c not in known and _tidy(c) in known and _tidy(c) not in (*columns, *names):
            own.append(_tidy(c))
            tidied.append(c)
        else:
            own.append(c)
    if tidied:
        also.append(f"{_and(tidied)} {'is' if len(tidied) == 1 else 'are'} read without capitals "
                    "and spaces.")  # fmt: skip
    return own


def _rows(file: File, own: list[str], columns: list[str], table: list[tuple[int, list[str]]],
          way: str) -> File:  # fmt: skip
    """The rows that can be read, and what is wrong with the others."""
    wrong: dict[str, list[int]] = {}
    races = file.kind == "races"
    needed = ("race", "name") if races else ("home", "away")
    seen, rows, lines, dates = set(), [], [], []

    def tell(what, line):
        wrong.setdefault(what, []).append(line)

    for line, cells in table:
        r = dict(zip(own, (*cells, *[""] * (len(own) - len(cells))), strict=False))
        r.pop("", None)
        if not any(v.strip() for v in cells):
            continue
        try:
            r["date"] = _dated(r["date"], way)
        except ValueError:
            dates.append((line, r["date"]))
            continue
        if any(not r[c].strip() for c in needed):
            tell("name", line)
            continue
        if races:
            who = r["date"], r["race"], r["name"]
            if who in seen:
                tell("twice", line)
                continue
            seen.add(who)
        else:
            scores = [_score(r[c]) for c in ("home_score", "away_score")]
            if "odd" in scores:
                tell("odd", line)
                continue
            if "word" in scores:
                tell("word", line)
            elif scores.count(None) == 1:
                tell("half", line)
            if r["home"] == r["away"]:
                tell("self", line)
        if len(cells) != len(own):
            tell("cells", line)
        rows.append(r)
        lines.append(line)
    if dates and len(dates) > len(rows):
        raise Refused(
            f"The dates cannot be read: line {dates[0][0]} has {dates[0][1].strip() or 'none'!r}. "
            f"They are to be written as {WAYS[way]}. Say below how yours are written.",
            kind=file.kind, needed=list(KINDS[file.kind]),
            columns=[c for c in columns if c.strip()],
            near={c: columns[own.index(c)] for c in KINDS[file.kind]}, ways=WAYS, way=_way(dates),
        )  # fmt: skip
    if not rows:
        raise Refused(f"No row of the file has two names and a date written as {WAYS[way]}.")
    told = []
    if dates:
        told.append(dict(said=f"{_many(len(dates), 'row')} left out, as the date cannot be read, "
                         f"such as {dates[0][1].strip() or 'none'!r}. Write it as {WAYS[way]}.",
                         lines=[line for line, _ in dates]))  # fmt: skip
    for what, said in SAID.items():
        if what in wrong:
            told.append(dict(said=_many(len(wrong[what]), "row") + said, lines=wrong[what]))
    return replace(file, rows=rows, lines=lines, told=[
        {**t, "lines": t["lines"][:MOST], "more": max(0, len(t["lines"]) - MOST)} 
        for t in told])  # fmt: skip


SAID = {
    "name": " left out, as a name is missing.",
    "twice": " left out, as the same name is in that race already.",
    "odd": " left out, as a score is no ordinary number.",
    "word": " with a word where the score should be. These count as games still to come. "
            "Take them out if they will not be played.",
    "half": " with only one of the two scores. These count as games still to come.",
    "self": " with the same side twice. Look at the names.",
    "cells": " with more or fewer cells than there are column names. Look for a comma too many.",
}  # fmt: skip


def _score(text: str):
    """None for a blank, and else whether it is a number."""
    if not text.strip():
        return None
    try:
        return "number" if isfinite(float(text)) else "odd"
    except ValueError:
        return "word"


def _way(dates: list[tuple[int, str]]) -> str:
    """How these dates may be written, where that can be seen."""
    two = re.compile(r"\s*(\d{1,2})[/.\- ](\d{1,2})[/.\- ]\d")
    parts = [m.groups() for _, d in dates if (m := two.match(d))]
    if not parts:
        return ""
    return "mdy" if any(int(b) > 12 for _, b in parts) else "dmy"


def _many(n: int, what: str) -> str:
    return f"{n:,} {what}{'' if n == 1 else 's'}"


def _and(some: list[str], word: str = "and") -> str:
    return some[0] if len(some) == 1 else f"{', '.join(some[:-1])} {word} {some[-1]}"


def summary(file: File) -> dict:
    """What was found, in numbers and names."""
    rows, races = file.rows, file.kind == "races"
    dates = sorted(_day(r) for r in rows)
    out = {"kind": file.kind, "name": file.name, "from": dates[0], "to": dates[-1],
           "told": file.told, "also": file.also, "columns": file.columns}  # fmt: skip
    if races:
        by: dict[tuple, bool] = {}
        for r in rows:
            by[r["date"], r["race"]] = by.get((r["date"], r["race"]), False) or _placed(r["place"])
        own = {"date", "race", "name", "place", "season", "on"}
        return out | {
            "races": len(by), "over": sum(by.values()), "ahead": len(by) - sum(by.values()),
            "sides": len({r["name"] for r in rows}),
            "extra": [c for c in file.columns if c not in own],
            "on": sorted({r["on"] for r in rows if r.get("on")}),
        }  # fmt: skip
    over = [_score(r["home_score"]) == _score(r["away_score"]) == "number" for r in rows]
    known = {*GAMES, "season", "neutral", "competition", "on", "long"}
    last = max((_day(r) for r, o in zip(rows, over, strict=True) if o), default="")
    ahead = [r for r, o in zip(rows, over, strict=True) if not o]
    return out | {
        "games": len(rows), "over": sum(over), "ahead": len(rows) - sum(over),
        "sides": len({r[c] for r in rows for c in ("home", "away")}),
        "extra": [c for c in file.columns if c not in known],
        "competitions": sorted({r["competition"] for r in rows if r.get("competition")}),
        "on": sorted({r["on"] for r in rows if r.get("on")}),
        "level": any(float(r["home_score"]) == float(r["away_score"])
                     for r, o in zip(rows, over, strict=True) if o),
        "neutral": all(r.get("neutral") in YES for r in rows),
        "long": any(r.get("long") in YES for r in rows),
        "late": sum(_day(r) < last for r in ahead),
        "to_come": sorted({r["competition"] for r in ahead if r.get("competition")}),
    }  # fmt: skip


def _placed(text: str) -> bool:
    try:
        return float(text or "x") == float(text)
    except ValueError:
        return False


def _day(r: dict) -> str:
    return datetime.fromisoformat(r["date"]).date().isoformat()


def everybody(file: File) -> list[str]:
    """The names that can be asked for, from A to Z."""
    return sorted({r[c] for r in file.rows for c in ("home", "away")}, key=str.casefold)


__all__ = ["COLUMNS", "File", "GAMES", "KINDS", "LARGEST", "RACES", "Refused", "WAYS",
           "everybody", "read",
           "summary"]  # fmt: skip
