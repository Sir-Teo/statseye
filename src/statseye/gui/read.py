"""What a file holds, told before anything is learned from it.

    file = read(raw, "games.csv")
    file.kind, file.rows, file.told

The commands ``statseye sport``, ``season`` and ``race`` read the same columns. The page can
report and skip malformed rows. Invalid measurements stop the conversion, since ignoring
one can change every place in an event. A file is only ever bytes in memory.
"""

import csv
import io
import re
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from heapq import nsmallest
from math import isfinite

from .. import duels, finishes, result_csv, who_played
from ..any_sport import YES
from ..result_csv import tidy as _tidy

LARGEST = 16 * 1024 * 1024
"""Bytes of a file. Some 200,000 games fit in it."""
GAMES = ("date", "home", "away", "home_score", "away_score")
MATCH_RULES = {"score": "Highest score wins", **{k: finishes.MEASURES[k] for k in duels.PAIRS}}
MATCH_RESULTS = {f"{side}_{rule}" for side in ("home", "away") for rule in MATCH_RULES}
RACES = ("date", "race", "name", "place")
KINDS = {"games": GAMES, "races": RACES}
MOST = 12
"""How many lines are named of each thing that is wrong. The rest are counted."""

COLUMNS = {
    "games": [
        ("date", True, "The day it was played, as 2026-12-22."),
        ("home, away", True, "The two sides. For pairs that change, write Ann Lee / Bo Diaz."),
        ("home_score, away_score", None, "Higher score wins. Also use 1 and 0 for a known winner."),
        ("home_low_score, away_low_score", None, "Fewer strokes or penalties win. Outcomes only."),
        ("home_elapsed, away_elapsed", None, "Faster time wins. Use seconds, M:SS or H:MM:SS. Outcomes only."),
        ("season", False, "Without it, the year of the date is used."),
        ("neutral", False, "1 where nobody is at home."),
        ("competition", False, "Where sides play in more than one."),
        ("on", False, "What it is played on, such as clay or grass."),
        ("long", False, "1 for a longer contest, such as best of five among best of three."),
        ("home_shots, away_shots", False,
         "Anything else that was counted, in pairs of such columns."),
        ("home_known_rank, away_known_rank", False,
         "Any number known before the game, in pairs that begin like this."),
        ("home_players, away_players", False,
         "Who started, as Ann Lee;Bo Diaz. Not who came on later. Used where that helped before."),
        ("line", False, "The closing line of a past game: the margin expected for the home side."),
        ("home_odds, draw_odds, away_odds", False, "Or its closing odds, as decimals."),
        ("total_line", False, "The closing total of a past game."),
        ("home_league, away_league", False,
         "Which league each side comes from. Used where one competition of several is chosen."),
    ],
    "races": [
        ("date", True, "The day of the race, as 2026-12-22."),
        ("race", True, "Its name. All rows of one race have the same date and name."),
        ("name", True, "Who took part, one to a row."),
        ("place", None, "Official finishing place. Use this when a tiebreak decides the winner."),
        ("high_score", None, "Highest wins, such as points or weight lifted."),
        ("low_score", None, "Lowest wins, such as strokes or penalties."),
        ("elapsed", None, "Fastest wins. Use seconds, M:SS or H:MM:SS with optional decimals."),
        ("competition", False, "Keep competitions separate. Give a label on every row or leave all blank."),
        ("season", False, "Without it, the year of the date is used."),
        ("on", False, "The kind of race, such as slalom or an oval."),
        ("team, car, nation", False, "Any other column of words is shared by who has the same."),
        ("known_grid", False, "Any number known before the race, in columns that begin like this."),
    ],
}  # fmt: skip
"""For each column, True means required and None means choose one result column."""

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
    "place": finishes.ALIASES,
}  # fmt: skip
"""Other names these columns are often given. They are offered, never taken without asking."""
LINE_UPS = {f"{side}_{name}" for side in ("home", "away") for name in
            ("lineup", "line_up", "lineups", "starters", "starting", "starting_lineup", "xi", "team_sheet", "player", "roster", "squad")}  # fmt: skip
"""Names under which who played may stand. Whether it is who started only its owner knows, so it is told and not taken."""
SCORES = {"score", "scores", "result", "goals", "points", "pts", "runs", "ft", "full_time", "final",
          "final_score", "ft_score", "ft_result"}  # fmt: skip
"""What a column is called that has both scores in it, as 2-1, or that is there once for each."""

WAYS = {"": "2026-12-22", "dmy": "22/12/2026", "mdy": "12/22/2026"}
"""How dates may be written. One with its month as a word, or with its year first, needs no telling."""
MONTHS = ("january february march april may june july august september october november "
          "december").split()  # fmt: skip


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
    ranked_by: str = ""
    """Which result was converted to places or match outcomes, if any."""
    preview: dict | None = None
    """One example of the conversion, kept apart from rows sent to the model."""
    previews: dict[str, dict] = field(default_factory=dict, repr=False)
    """The latest conversion in each competition with a completed event."""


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


def _table(text: str, between: str) -> list[tuple[int, list[str]]]:
    """Each row with the line it ends on, the column names first."""
    reader, table, before = csv.reader(io.StringIO(text, newline=""), delimiter=between, strict=True), [], 0
    unclosed = ("A quotation mark in the row that begins on line {} is not closed there, so the rows "
                "after it run into one cell. Close it or take it out, then open the file again.")
    try:
        for row in reader:
            begun, before = before + 1, reader.line_num
            if row:
                table.append((before, row))
            wide = max(1, len(table[0][1] if table else row) - 1)
            if before > begun and any(line.count(between) >= wide for cell in row
                                      for line in cell.splitlines()[1:]):  # fmt: skip
                raise Refused(unclosed.format(begun))
    except csv.Error as exc:
        if "unexpected end" in str(exc) or "limit" in str(exc):
            raise Refused(unclosed.format(before + 1)) from None
        raise Refused(f"Check the quotes and delimiters on line {before + 1}.") from None
    return table


def _check_timestamp(text: str) -> None:
    when = datetime.fromisoformat(text)
    # A sign immediately after the date looks like a UTC offset. Python
    # would instead read it as a separator followed by a local time.
    if len(text) > 8 and re.match(r"(?:\d{4}-\d\d-\d\d|\d{8})[+-]", text):
        raise ValueError(text)
    # Python normalizes offsets such as +01:60 to +02:00. A changed offset
    # can move a kickoff across the cutoff for a prospective forecast.
    if when.tzinfo is not None and not re.search(
        r"(?:Z|[+-]\d{2}(?::?[0-5]\d){0,2}(?:[.,]\d+)?)$", text
    ):
        raise ValueError(text)


def _dated(text: str, way: str) -> tuple[str, str]:
    """A date as the commands read it, and how it was written: ``short`` with a year of two digits,
    ``word`` or ``told`` where they would not have read it, and else nothing."""
    text = text.strip()
    try:
        _check_timestamp(text)
        return text, ""
    except ValueError:
        pass
    rest = r"(?P<clock>[T ].*)?"
    if m := re.fullmatch(rf"(\d{{4}})([-/. ])(\d{{1,2}})\2(\d{{1,2}}){rest}", text):
        year, month, day = m[1], int(m[3]), int(m[4])
        way = ""
    elif m := (
        re.fullmatch(rf"(?:[a-z]+\.?,? +)?(?P<d>\d{{1,2}})(?:st|nd|rd|th)?[-/. ]*(?P<m>[a-z]{{3,9}})"
                     rf"\.?,?[-/. ]*(?P<y>\d{{4}}|\d\d){rest}", text, re.I)
        or re.fullmatch(rf"(?:[a-z]+\.?,? +)?(?P<m>[a-z]{{3,9}})\.? *(?P<d>\d{{1,2}})"
                        rf"(?:st|nd|rd|th)?(?:, *| +)(?P<y>\d{{4}}|\d\d){rest}", text, re.I)
    ):  # fmt: skip
        found = [n for n, name in enumerate(MONTHS, 1) if name.startswith(m["m"].lower())]
        if not found:
            raise ValueError(text)
        year, month, day = m["y"], found[0], int(m["d"])
        way = ""
    elif way and (m := re.fullmatch(rf"(\d{{1,2}})[-/. ](\d{{1,2}})[-/. ](\d{{4}}|\d\d){rest}", text)):
        a, b, year = int(m[1]), int(m[2]), m[3]
        day, month = (a, b) if way == "dmy" else (b, a)
    else:
        raise ValueError(text)
    full = int(year)
    if len(year) == 2:  # Nobody has games to come of more than a year from now.
        full += 2000 if full + 2000 <= date.today().year + 1 else 1900
    value = date(full, month, day).isoformat()
    if clock := m["clock"]:
        # Normalize the date alone. Never discard a kickoff or a UTC offset.
        value += re.sub(r"^([T ])(\d):", r"\g<1>0\2:", clock)
        _check_timestamp(value)
    return value, "short" if len(year) == 2 else "told" if way else "word"


def _readable(text: str, way: str) -> bool:
    try:
        return bool(_dated(text, way))
    except ValueError:
        return False


def _way(dates: list[str], way: str = "") -> str | None:
    """How most of these dates are written, or None if in no way that is known."""
    dates = [d for d in dates if d.strip()]
    can = {w: sum(_readable(d, w) for d in dates) for w in dict.fromkeys((way, *WAYS))}
    best = max(can, key=can.get)
    return best if dates and 2 * can[best] > len(dates) else None


def _pair(cell: str) -> tuple[str, str] | None:
    """Both scores of a cell such as 2-1. Of one that is empty or a dash, both are empty."""
    if m := re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*[-:\u2013\u2212]\s*(\d+(?:\.\d+)?)\s*", cell):
        return m[1], m[2]
    return ("", "") if cell.strip() in ("", "-", ":", "\u2013") else None


class _Form:
    """What the page needs to ask which column is which: all of them with a value of each."""

    def __init__(self, heads: list[str], rows: list[tuple[int, list[str]]]):
        self.heads = heads
        self.columns = [c if heads.count(c) == 1 or not c.strip() else f"{c} (column {i})"
                        for i, c in enumerate(heads, 1)]  # fmt: skip
        """The column names, each only once."""
        self.rows = rows
        self.result = "place"
        self.pair = "score"

    def needed(self, kind: str) -> tuple[str, ...]:
        if kind == "games":
            return (*GAMES[:3], f"home_{self.pair}", f"away_{self.pair}")
        return (*RACES[:-1], self.result)

    def cells(self, column: str) -> list[str]:
        i = self.columns.index(column)
        return [row[i] for _, row in self.rows if len(row) > i]

    def paired(self, column: str) -> bool:
        """Whether both scores are in this column, as 2-1."""
        told = [_pair(c) for c in self.cells(column) if c.strip()]
        return bool(told) and 2 * sum(bool(p and p[0]) for p in told) > len(told)

    def guess(self) -> tuple[str, dict[str, str]]:
        """Which kind it most likely is, and which column may be which."""
        tidy = {_tidy(h): c for h, c in reversed([*zip(self.heads, self.columns, strict=True)])}

        def of(kind):
            return {want: tidy[near] for want in self.needed(kind)
                    for near in [next((n for n in (want, *ALSO.get(want, "").split()) if n in tidy), None)]
                    if near}  # fmt: skip

        games, races = of("games"), of("races")
        if self.pair == "score" and not {"home_score", "away_score"} & set(games):
            for name in SCORES & set(tidy):
                some = [c for h, c in zip(self.heads, self.columns, strict=True)
                        if _tidy(h) == name]  # fmt: skip
                if len(some) == 2 or len(some) == 1 and self.paired(some[0]):
                    games |= dict(home_score=some[0], away_score=some[-1])
                    break
        return ("races", races) if len(races) > len(games) else ("games", games)

    def ask(self, said: str, kind: str, near: Mapping[str, str], way: str | None,
            sure: bool = False) -> Refused:  # fmt: skip
        """``sure`` is whether all of it was found, so that a glance is enough."""
        such = {c: next((x.strip()[:40] for x in self.cells(c) if x.strip()), "")
                for c in self.columns if c.strip()}  # fmt: skip
        extra = {}
        if kind == "games":
            known = all(c in near for c in self.needed(kind)[-2:])
            extra = dict(match_rules=MATCH_RULES, match_rule=self.pair if known else "")
        if kind == "races":
            # A generic "result" or "score" column says nothing about which way to rank it.
            heading = _tidy(near.get(self.result, ""))
            known = self.result != "place" or heading in (
                "place", "position", "pos", "rank", "finishing_position"
            )
            extra = dict(
                rules={"place": "Official place", **finishes.MEASURES},
                rule=self.result if known else "",
            )
            if not known:
                sure = False
                if self.result in near:
                    said = "Choose how to rank the result and check the other columns."
        return Refused(said, kind=kind, needed=list(self.needed(kind)), columns=list(such), such=such,
                       near=dict(near), ways=WAYS, way=way or "", sure=sure, **extra)  # fmt: skip


def read(
    raw: bytes, name: str = "", names: Mapping[str, str] | None = None, way: str = "",
    *, blank_as_dnf: bool = False,
) -> File:
    """Read a file. ``names`` tells which column is which, and ``way`` how dates are written."""
    if way not in WAYS:
        raise Refused("Dates are written as one of: " + ", ".join(WAYS.values()) + ".")
    also: list[str] = []
    text = _text(raw, also)
    (_, heads), *rows = _table(text, _parted(text, also))
    form, names = _Form(heads, rows), dict(names or {})
    own = _columns(form, names, also)
    try:
        # The form distinguishes duplicate headings by position. Check both the
        # original and the mapped pair so no result is silently overwritten.
        duels.rule(_tidy(c) for c in heads)
        form.pair = duels.rule(own) or "score"
    except ValueError as exc:
        raise Refused(str(exc)) from None
    if names.get("home_score") and names["home_score"] == names.get("away_score"):
        own, rows = _split(form, own, names, way, also)
    form.result = next((c for c in own if c in finishes.RESULTS), "place")
    near = {}
    if set(form.needed("games")) <= set(own):
        kind = "games"
    elif set(form.needed("races")) <= set(own):
        kind = "races"
    else:
        kind, near = form.guess()
        if names:
            kind = _kind(names)
            near = {k: v for k, v in near.items() if k in form.needed(kind) and v not in names.values()}
    if kind == "races":
        try:
            # Keep the original headings for unselected columns. Even a heading
            # displaced by a manual mapping could otherwise reveal a second result.
            chosen = {v: k for k, v in names.items() if k in finishes.RESULTS}
            finishes.check_headings(
                chosen.get(c, h) for c, h in zip(form.columns, heads, strict=True)
            )
        except ValueError as exc:
            raise Refused(str(exc)) from None
    if not rows:
        raise Refused("The file has column names and nothing below them. Add a line for each "
                      f"{'race and rider' if kind == 'races' else 'game'}.")  # fmt: skip
    needed = form.needed(kind)
    if missing := [c for c in needed if c not in own]:
        near = {c: c for c in needed if c in own} | near | names
        how = _way(form.cells(near["date"]), way) if "date" in near else None
        sure = not set(needed) - set(near) and how is not None
        if not near and sum(bool(h.strip()) for h in heads) < len(needed) - 1:
            raise Refused("The first line of the file has to be the column names, such as date, "
                          "home and away. Take out whatever stands above them.")  # fmt: skip
        raise form.ask(
            "Your columns have names of their own. Is this which is which?" if sure else
            f"There is no column called {_and(missing, 'or')}. Say below which of your columns is "
            "which, or rename them in the file.", kind, near, how or way, sure,
        )  # fmt: skip
    file = File(name, kind, [], [], [c for c in own if c], [], also)
    file = _rows(file, own, form, rows, way, names)
    if kind != "races":
        return file
    try:
        labels = finishes.competitions(file.rows)
        checked = finishes.checked_results(file.rows, file.lines, blank_as_dnf=blank_as_dnf)
    except finishes.IncompleteResults as exc:
        missing = set(exc.lines)
        affected = [
            (line, *finishes.field_key(row), row["name"])
            for row, line in zip(file.rows, file.lines, strict=True) if line in missing
        ]
        raise Refused(
            "Some events have both results and blank entries.",
            blank_results=len(exc.lines), lines=exc.lines[:MOST], events=exc.events, affected=affected,
        ) from None
    except ValueError as exc:
        raise Refused(str(exc)) from None
    file.also.extend(checked.notes())
    ranked = checked.places
    file = replace(file, rows=ranked, lines=checked.lines)
    if form.result == "place":
        if any(a.get("place") != b["place"] and b["place"] != "DNF"
               for a, b in zip(checked.rows, ranked, strict=True)):
            file.also.append("Places such as T1 and 1st are read as 1. Equal places tie.")
        return file
    file.also.append(f"{finishes.MEASURES[form.result]}. Equal results share a place.")
    columns = ["place" if c == form.result else c for c in file.columns]
    previews = _previews(checked.rows, ranked, form.result)
    return replace(
        file, columns=columns, ranked_by=form.result,
        preview=next(iter(previews.values()), None) if len(labels) <= 1 else None,
        previews=previews,
    )


def _starters(rows: list[dict]) -> list[dict]:
    """As in any_race.read, only fields with at least two starters count."""
    sizes = Counter(map(finishes.field_key, rows))
    if 1 not in sizes.values():
        return rows
    return [r for r in rows if sizes[finishes.field_key(r)] >= 2]


def _previews(raw: list[dict], ranked: list[dict], column: str) -> dict[str, dict]:
    """Find each competition's latest completed event without rescanning the file for each."""
    latest = {}
    for r in _starters(ranked):
        if r["place"] == "1":
            label, at, event = finishes.field_key(r)
            latest[label] = max(latest.get(label, ()), (_on(at), at, event))
    fields = defaultdict(list)
    for source, r in zip(raw, ranked, strict=True):
        label, at, event = finishes.field_key(r)
        if label in latest and r["place"].isdigit() and latest[label][1:] == (at, event):
            fields[label].append((int(r["place"]), r["name"], source[column].strip()))
    return {
        label: dict(
            date=day,
            event=event,
            finishers=len(fields[label]),
            leaders=nsmallest(10, fields[label]),
        )
        for label, (day, _, event) in latest.items()
    }


def _kind(names: Mapping[str, str]) -> str:
    return "games" if set(names) <= set(GAMES) | MATCH_RESULTS else "races"


def _columns(form: _Form, names: Mapping[str, str], also: list[str]) -> list[str]:
    """The names the commands know, for the columns that have them or were told to be them."""
    columns, every = form.columns, {*GAMES, *MATCH_RESULTS, *RACES, *finishes.MEASURES}
    if strange := sorted(set(names) - every):
        raise Refused(f"There is no such column to fill as {strange[0]}.")
    if lost := sorted(set(names.values()) - set(columns)):
        raise Refused(f"The file has no column called {lost[0]}. Choose one that it has.")
    told, own, tidied, renamed = {v: k for k, v in names.items()}, [], [], []
    for c in told:
        wants = [k for k, v in names.items() if v == c]
        if len(wants) > 1 and set(wants) != {"home_score", "away_score"}:
            kind = _kind(names)
            raise form.ask(f"{c} was chosen for {_and(wants)}. Choose another column for "
                           f"{'one' if len(wants) == 2 else 'all but one'} of them.",
                           kind, names, None)  # fmt: skip
    known = every | {"season", "neutral", "competition", "on", "long", "line", "total_line", *who_played.COLUMNS}
    for c in columns:
        if c in told:
            own.append(told[c])
            if names.get("home_score") == names.get("away_score") == c or c == told[c]:
                continue
            (tidied if _tidy(c) == told[c] else renamed).append(c)
        elif c in names:  # Its own name was given to another.
            own.append(f"{c} (not used)")
        elif c not in known and _tidy(c) in known and _tidy(c) not in (*columns, *names):
            own.append(_tidy(c))
            tidied.append(c)
        else:
            own.append(c)
    if (some := [c for c in columns if _tidy(c) in LINE_UPS and c not in told and not who_played.counted(form.cells(c))]) and not set(who_played.COLUMNS) & set(own):
        also.append(f"{_and(some)} {'is' if len(some) == 1 else 'are'} not read as who played. Where that is who started, name by name "
                    "with ; between them, call the columns home_players and away_players.")  # fmt: skip
    if renamed:
        also.append(f"{_and(renamed)} {'is' if len(renamed) == 1 else 'are'} read as "
                    f"{_and([told[c] for c in renamed])}.")  # fmt: skip
    if tidied:
        tidied = [c.strip() for c in tidied]
        also.append(f"{_and(tidied)} {'is' if len(tidied) == 1 else 'are'} read without capitals "
                    "and spaces.")  # fmt: skip
    return own


def _split(form: _Form, own: list[str], names: Mapping[str, str], way: str, also: list[str]):
    """The columns and rows with the one that has both scores made two."""
    c = names["home_score"]
    if not form.paired(c):
        raise form.ask(f"{c} was chosen for both scores, and its cells are not written as 2-1. Put "
                       "the home score and the away score in two columns.", "games", names, way)
    i, rows = form.columns.index(c), []
    for line, cells in form.rows:
        if len(cells) > i:
            cells = [*cells[:i], *(_pair(cells[i]) or (cells[i], "")), *cells[i + 1 :]]
        rows.append((line, cells))
    also.append(f"{c} has both scores in it, as 2-1. The first is read as that of the home side.")
    return [*own[:i], "home_score", "away_score", *own[i + 1 :]], rows


def _rows(file: File, own: list[str], form: _Form, table: list[tuple[int, list[str]]], way: str,
          names: Mapping[str, str]) -> File:  # fmt: skip
    """The rows that can be read, and what is wrong with the others."""
    wrong: dict[str, list[int]] = {}
    races = file.kind == "races"
    needed = ("race", "name") if races else ("home", "away")
    numbers = [c for c in _used(own, file.kind) if c not in ("home_league", "away_league")]
    measured = not races and form.pair != "score"
    if measured:
        numbers = [c for c in numbers if c not in MATCH_RESULTS and c not in ("line", "total_line")]
    if races:
        numbers = [c for c in numbers if c.startswith("known_")]
    if who_played.told([dict(zip(own, cells, strict=False)) for _, cells in table]):
        numbers = [c for c in numbers if c not in who_played.COLUMNS]
    seen, rows, lines, dates, short, words = {}, [], [], [], [], []

    def tell(what, line):
        wrong.setdefault(what, []).append(line)

    for line, cells in table:
        if not any(v.strip() for v in cells):
            continue
        try:
            result_csv.check_width(cells, own, line)
        except ValueError as exc:
            raise Refused(str(exc)) from None
        r = dict(zip(own, cells, strict=True))
        r.pop("", None)
        try:
            as_was, (r["date"], how) = r["date"], _dated(r["date"], way)
        except ValueError:
            dates.append((line, r["date"]))
            continue
        if how == "short":
            short.append(int(r["date"][:4]))
        elif how == "word":
            words.append((as_was.strip(), r["date"]))
        if any(not r[c].strip() for c in needed):
            if races:
                raise Refused(f"Check line {line}. Give the event and entrant names for every starter.")
            tell("name", line)
            continue
        if races:
            if "competition" in r:
                r["competition"] = finishes.competition(r)
            who = (*finishes.field_key(r), r["name"])
            if who in seen:
                i = seen[who]
                if rows[i] != r:
                    raise Refused(
                        f"Conflicting entries for one starter on lines {lines[i]} and {line}. "
                        "Check the event, competition and result. Keep one row per starter."
                    )
                tell("twice", line)
                continue
            seen[who] = len(rows)
        if not races and r["home"] == r["away"]:
            tell("self", line)
        for c in numbers:
            if _score(r[c]) == "odd":
                tell(f"bare {c}", line)
                r[c] = ""
        rows.append(r)
        lines.append(line)
    if dates:
        every = [cells[own.index("date")] for _, cells in table if len(cells) > own.index("date")]
        best, bad = _way(every, way), dates[0][1].strip() or "none"
        near = {c: form.columns[own.index(c)] for c in form.needed(file.kind) if c in own} | dict(names)
        if best is None and len(dates) > len(rows):
            raise form.ask(f"Dates such as {bad!r} cannot be read. In your spreadsheet, have that "
                           "column written as 2026-12-22 and save it again. Or say below which other "
                           "column has the dates.", file.kind, near, way)  # fmt: skip
        fits = best not in (None, way) and all(_readable(d, best) for d in every if d.strip())
        if best not in (None, way) and (fits or len(dates) > len(rows)):
            raise form.ask(f"The dates cannot be read yet: line {dates[0][0]} has {bad!r}. Is that "
                           f"written as {WAYS[best]}?", file.kind, near, best, True)  # fmt: skip
    if races and dates:
        raise Refused(
            f"Check the date on line {dates[0][0]}. Write it as {WAYS[way]}. "
            "Leaving out a starter could change the winner."
        )
    if not rows:
        raise Refused(f"No row of the file has two names and a date written as {WAYS[way]}.")
    if short:
        a, b = min(short), max(short)
        file.also.append(f"Years written with two digits are read as {a if a == b else f'{a} to {b}'}.")
    if words:
        file.also.append("Dates such as {} are read as {}.".format(*words[0]))
    told = []
    if dates:
        told.append(dict(said=f"{_many(len(dates), 'row')} left out, as the date cannot be read, "
                         f"such as {dates[0][1].strip() or 'none'!r}. Write it as {WAYS[way]}.",
                         lines=[line for line, _ in dates]))  # fmt: skip
    for what, said in SAID.items():
        if what in wrong:
            told.append(dict(said=_many(len(wrong[what]), "row") + said, lines=wrong[what]))
    for c in numbers:
        if on := wrong.get(f"bare {c}"):
            told.append(dict(said=f"{_many(len(on), 'row')} with no ordinary number in {c}. "
                             "That cell is read as empty.", lines=on))  # fmt: skip
    if not races:
        file, rows = _match_results(file, rows, lines, form.pair)
    if hands := None if races else who_played.read(rows):
        told += [dict(said=f"{_many(len(on), 'row')} {what}.", lines=[lines[i] for i in on]) for what, on in hands.wrong]
    return replace(file, rows=rows, lines=lines, told=[
        {**t, "lines": t["lines"][:MOST], "more": max(0, len(t["lines"]) - MOST)} 
        for t in told])  # fmt: skip


def _match_results(file: File, rows: list[dict], lines: list[int], rule: str) -> tuple[File, list[dict]]:
    """Keep one example for inspection and only outcomes for the model."""
    try:
        scored = duels.as_scores(rows, lines)
    except ValueError as exc:
        raise Refused(str(exc)) from None
    if rule == "score":
        return file, scored
    keys = {f"{side}_{rule}": f"{side}_score" for side in ("home", "away")}
    columns = [keys.get(c, c) for c in file.columns]
    done = (i for i, r in enumerate(scored) if r["home_score"])
    last = max(done, key=lambda i: _on(rows[i]["date"]), default=None)
    preview = None
    if last is not None:
        latest, outcome = rows[last], scored[last]
        preview = dict(
            date=_on(latest["date"]),
            sides=[(latest[s], latest[f"{s}_{rule}"].strip()) for s in ("home", "away")],
            winner=next((latest[s] for s in ("home", "away") if outcome[f"{s}_score"] == "1"), ""),
        )
    file.also.append(
        f"{MATCH_RULES[rule]}. StatsEye uses wins, draws and losses only. Equal results draw."
    )
    return replace(file, columns=columns, ranked_by=rule, preview=preview), scored


SAID = {
    "name": " left out, as a name is missing.",
    "twice": " left out, as the same name is in that race already.",
    "self": " with the same side twice. Look at the names.",
}  # fmt: skip


def _score(text: str):
    """None for a blank, and else whether it is a number."""
    if not text.strip():
        return None
    try:
        return "number" if isfinite(float(text)) else "odd"
    except ValueError:
        return "word"


def _many(n: int, what: str) -> str:
    return f"{n:,} {what}{'' if n == 1 else 's'}"


def _and(some: list[str], word: str = "and") -> str:
    return some[0] if len(some) == 1 else f"{', '.join(some[:-1])} {word} {some[-1]}"


def _used(columns: list[str], kind: str) -> list[str]:
    """The columns that something is learned from, beside those every file has."""
    if kind == "races":
        return [c for c in columns if c and c not in (*RACES, "season", "on", "competition")]
    have = set(columns)

    def used(c):
        for ours, theirs in (("home_", "away_"), ("away_", "home_")):
            if c.startswith(ours) and theirs + c.removeprefix(ours) in have:
                return c not in GAMES
        return c in ("line", "total_line") or c == "draw_odds" and {"home_odds", "away_odds"} <= have

    return [c for c in columns if used(c)]


def _fields(rows: list[dict]) -> dict:
    """Count each field once, including when competitions share a race name and date."""
    by: dict[tuple, bool] = {}
    for row in rows:
        key = finishes.field_key(row)
        by[key] = by.get(key, False) or _score(row["place"]) == "number"
    over = sum(by.values())
    return _days([(_on(day), done) for (_, day, _), done in by.items()]) | {
        "races": len(by), "over": over, "ahead": len(by) - over,
        "sides": len({r["name"] for r in rows}),
        "on": sorted({r["on"] for r in rows if r.get("on")}),
    }


def summary(file: File) -> dict:
    """What was found, in numbers and names. ``from`` and ``to`` are the days of the first and the
    last score, and ``until`` is the last day of what is still to come."""
    rows, races = file.rows, file.kind == "races"
    out = {"kind": file.kind, "name": file.name, "told": file.told, "also": file.also,
           "columns": file.columns, "extra": _used(file.columns, file.kind), "unused": []}  # fmt: skip
    if races:
        groups = {label: [] for label in finishes.competitions(rows)}
        rows = _starters(rows)
        out |= _fields(rows)
        if groups:
            for row in rows:
                groups[finishes.competition(row)].append(row)
            out["competitions"] = list(groups)
            out["by_competition"] = {label: _fields(group) for label, group in groups.items()}
        if file.ranked_by:
            out["ranked_by"] = file.ranked_by
            if len(groups) <= 1:
                out["preview"] = file.preview
            for label in groups:
                out["by_competition"][label]["preview"] = file.previews.get(label)
        return out
    if file.ranked_by:
        out.update(ranked_by=file.ranked_by, preview=file.preview)
    out["on"] = sorted({r["on"] for r in rows if r.get("on")})
    over = [_score(r["home_score"]) == _score(r["away_score"]) == "number" for r in rows]
    out |= _days([(_on(r["date"]), o) for r, o in zip(rows, over, strict=True)])
    ahead = [r for r, o in zip(rows, over, strict=True) if not o]
    finished = [r.get("competition") or "" for r, o in zip(rows, over, strict=True) if o]
    competitions = sorted({r["competition"] for r in rows if r.get("competition")})
    if len(competitions) < 2:  # There is none to choose, and leagues take one that is chosen.
        out["extra"] = [c for c in out["extra"] if c not in ("home_league", "away_league")]
    if players := who_played.told(rows):
        out["extra"] = [c for c in out["extra"] if c not in who_played.COLUMNS]
    known = {*GAMES, "season", "neutral", "competition", "on", "long", *out["extra"], *(who_played.COLUMNS if players else ())}
    return out | {
        "games": len(rows), "over": sum(over), "ahead": len(ahead),
        "sides": len({r[c] for r in rows for c in ("home", "away")}),
        "unused": [c.removesuffix(" (not used)") for c in file.columns if c not in known],
        "competitions": competitions, "seasons": _seasons(rows),
        "scored_competitions": sorted(set(finished) - {""}),
        "unlabelled_results": finished.count(""),
        "level": any(float(r["home_score"]) == float(r["away_score"])
                     for r, o in zip(rows, over, strict=True) if o),
        "neutral": all(r.get("neutral") in YES for r in rows),
        "long": any(r.get("long") in YES for r in rows), "players": players,
        "late": sum(_on(r["date"]) <= out["to"] for r in ahead),
        "to_come": sorted({r["competition"] for r in ahead if r.get("competition")}),
        "unnamed": sum(not r.get("competition") for r in ahead) if competitions else 0,
    }  # fmt: skip


def _seasons(rows: list[dict]) -> list[str]:
    """Every season of the file by its label, the latest first."""
    last: dict[str, str] = {}
    for r in rows:
        label = r.get("season") or r["date"][:4]
        last[label] = max(last.get(label, ""), _on(r["date"]))
    return sorted(last, key=lambda s: (last[s], s), reverse=True)


def _days(some: list[tuple[str, bool]]) -> dict[str, str]:
    over, ahead = ([day for day, o in some if o == so] for so in (True, False))
    return {"from": min(over, default=""), "to": max(over, default=""),
            "until": max(ahead, default="")}  # fmt: skip


def _on(when: str) -> str:
    return datetime.fromisoformat(when).date().isoformat()


def everybody(file: File) -> list[str]:
    """The names that can be asked for, from A to Z."""
    return sorted({r[c] for r in file.rows for c in ("home", "away")}, key=str.casefold)


__all__ = ["COLUMNS", "File", "GAMES", "KINDS", "LARGEST", "RACES", "Refused", "WAYS",
           "everybody", "read",
           "summary"]  # fmt: skip
