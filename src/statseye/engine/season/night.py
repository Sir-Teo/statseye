"""A whole night of games to replay, with everything that was known about it and when.

    with Ledger(path) as ledger:
        night = archived(ledger, "2026-04-12", data=".data/nba", plays=".data/realtime/plays")
        projector = night.projector(draws=20_000, seed=42)
        for at in night.times(every=120):
            projector.at(at)

``invented`` makes one up and needs no data: eight games at once, played
by the same chances that are used to project them, with the things that
go wrong on a real night put in. ``archived`` puts a real one together
from saved files, with no network.

Both write into a new ledger that is theirs alone, and refuse one that
holds anything. The source of an archived night says when each play
happened and not when anyone could read of it, so every time of arrival
there is an estimate.
"""

import gzip
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ...core import Fact, Scope, stamp
from ..context import Line
from ..future import EventKey, Unsupported
from ..grammar import current, reduce, refused
from ..intake import BOARD
from ..panel import Panel
from ..rules import BASKETBALL_RULES
from ..trajectory import Attack, play
from ..translate import espn_basketball, espn_board, espn_cast
from .competition import REGULAR
from .providers import Strengths
from .snapshot import Season
from .story import Attacks
from .timeline import Projector, Records, Source, _plays

ZONE = ZoneInfo("America/New_York")
BEFORE, AFTER = timedelta(minutes=5), timedelta(minutes=5)
"""How long before the first game the replay begins, and after the last word it ends."""


@dataclass(frozen=True)
class Night:
    """The records of one night, the chances to project it with, and what came before it."""

    records: Records
    provider: object
    games: tuple[str, ...]
    """The night's fixtures, by when they were to begin."""
    start: datetime
    end: datetime
    """When the first game was to begin, and the last word of any arrived."""
    title: str
    note: str
    invented: bool
    teams: Panel
    """Every team's games before the night, with what it scored and gave up."""
    players: Panel | None = None
    names: Mapping[str, str] = field(default_factory=dict)
    """What to call a participant of ``players``. One that is missing goes by its ID."""
    actors: Mapping[str, str] = field(default_factory=dict)
    """The same for those named in the actions, whose source has IDs of its own."""
    called: Mapping[str, str] = field(default_factory=dict)
    """The ID a game has with the source of its actions, where that is another."""
    planned: tuple[str, ...] = ()
    """What was made to go wrong, in an invented night."""
    tested: str = ""
    """What to say of the chances, where they are not the usual ones of such a night."""

    def times(self, every: float = 120.0) -> list[datetime]:
        """The moments to project, this many seconds apart."""
        if not every > 0:
            raise ValueError("every is a number of seconds above zero")
        found, at, last = [], self.start - BEFORE, self.end + AFTER
        while at < last:
            found.append(at)
            at += timedelta(seconds=every)
        return [*found, last]

    def projector(self, **how) -> Projector:
        return Projector(self.records, self.provider, **how)


def _empty(ledger) -> None:
    if ledger.watermark:
        raise ValueError("a night to replay goes into a new ledger of its own")


# Made up.

TAKES = 2.6
"""Seconds on the wall for a second on the game clock, stoppages and all."""
PAUSES = {1: 150.0, 2: 900.0, 3: 150.0}
"""Seconds between periods."""


def invented(
    ledger, season: Season | None = None, *, provider=None, seed: int = 7, games: int | None = None
) -> Night:
    """The next day of an invented season, played once and written down as if it were followed.

    Each action arrives a little after it happens. What goes wrong, as
    far as there are games for it:

    - a three is taken back to two a quarter of an hour later, and a name
      on another action is changed
    - nothing is heard of a game for twelve minutes, and at its end the
      source's scoreboard has the other side winning until a result comes
    - a game begins twenty-five minutes late with no word of why
    - a scoreboard differs on the score of a finished game, not on who won

    ``games`` brings that many of the next games together into one night,
    no team in two of them, for a season whose days have fewer.
    """
    from .synthetic import nba_format, strengths

    _empty(ledger)
    if season is None:
        season = nba_format(150)
        provider = provider or Attacks.rated(
            strengths().rating, home=2.5, note="invented, and the same that play the games"
        )
    if provider is None:
        ids = season.competition.ids
        provider = Attacks(
            {t: Attack(0.4 - 0.008 * i, 0.12, 0.13) for i, t in enumerate(ids)},
            home=0.015, note="invented, and the same that play the games",
        )  # fmt: skip
    rules = season.competition
    scope = Scope(rules.sport, rules.key, rules.season)
    open_ = sorted((f for f in season.remaining if f.starts), key=lambda f: (f.starts, f.id))
    if not open_:
        raise Unsupported("the season has no game left to play")
    first, busy = open_[0].starts, set()
    if games is None:
        chosen = [f for f in open_ if f.starts.date() == first.date()]
    else:
        chosen = []
        for f in open_:
            if len(chosen) < games and not busy & set(f.sides):
                chosen.append(replace(f, starts=first))
                busy |= set(f.sides)
        if games > len(chosen):
            # Those first in line can stand in the way of the rest. Look for any that fit.
            chosen = [replace(f, starts=first) for f in _apart(open_, games, rules.ids)]
        if not 0 < games == len(chosen):
            raise Unsupported(f"there are not {games} games left that no team plays two of")
    # Tipped off in turns, as a league does.
    tonight = {f.id: f.starts + timedelta(minutes=30 * (n // 3)) for n, f in enumerate(chosen)}
    known, facts, ends, planned = season.cutoff - timedelta(days=30), [], [], []
    said = dict(scope=scope, source="invented", basis="recorded")
    for f in season.fixtures:
        starts = tonight.get(f.id, f.starts)
        told = {"participants": list(f.sides), "starts_at": stamp(starts), "status": "scheduled"}
        facts.append(Fact(event_id=f.id, kind="schedule", revision=1, received_at=known,
                          value=told, **said))  # fmt: skip
        if f.result is not None:
            facts.append(
                _result(f, f.result.home, f.result.away, f.starts + timedelta(hours=3), said)
            )
    for n, (id, starts) in enumerate(tonight.items()):
        f = season.fixture(id)
        at = starts + timedelta(minutes=25 if n == 2 else 4)
        told = play(BASKETBALL_RULES, _plays(provider, season, f),
                    EventKey(scope.sport, scope.competition, scope.season, id),
                    seed=seed, slot=f"{id} as it was played")  # fmt: skip
        rows = _written(told.actions, at)
        ended = told.state
        if n == 0:
            rows, ended = _retold(rows)
            planned.append(f"{id}: a three is taken back to two a quarter of an hour later, and "
                           "another action is given another name")  # fmt: skip
        elif n == 1:
            gap = rows[len(rows) // 3].available_at
            back = gap + timedelta(minutes=12)
            rows = [
                replace(a, available_at=back) if gap < a.available_at < back else a for a in rows
            ]
            planned.append(f"{id}: nothing is heard for twelve minutes")
        elif n == 2:
            planned.append(f"{id}: it begins twenty-five minutes late, with no word of why")
        over, home, away = max(a.available_at for a in rows), ended.home, ended.away
        board = {"home": home, "away": away, "state": "post"}
        if n == 1:
            board |= {"home": away, "away": home}
            planned.append(f"{id}: its scoreboard has the other side winning, until a result comes")
        elif n == 3:
            board["home" if home > away else "away"] += 1
            planned.append(f"{id}: its scoreboard is a point out at the end")
        facts += [a.fact("invented") for a in rows]
        facts.append(
            Fact(event_id=id, kind=BOARD, revision=1, received_at=over, value=board, **said)
        )
        ends.append(over + timedelta(minutes=9))
        facts.append(_result(f, home, away, ends[-1], said))
    ledger.append(facts, provenance={"writer": "statseye invented night", "simulated": True})
    source = Source(ledger, scope, "invented", rules=BASKETBALL_RULES)
    return Night(
        Records(rules, [source]), provider, tuple(tonight), min(tonight.values()), max(ends),
        title="An invented night",
        note="Every team, player and result here is made up, and so is every chance. The games "
             "were played once by the chances they are projected with, so those are right by "
             "construction. No real season is that kind to its forecasts.",
        invented=True,
        teams=_table(season, "invented", "synthetic"),
        planned=tuple(planned),
    )  # fmt: skip


def _apart(fixtures, games: int, teams) -> list:
    """That many fixtures with no team in two of them, or none if there are not so many."""
    between: dict[str, dict[str, object]] = {t: {} for t in teams}
    for f in reversed(fixtures):
        between[f.home][f.away] = between[f.away][f.home] = f

    def fill(free: frozenset, idle: int) -> list | None:
        if len(free) <= idle:
            return []
        # Whoever has the fewest left to meet first, so that a dead end is met early.
        team = min(sorted(free), key=lambda t: len(between[t].keys() & free))
        for other in sorted(between[team].keys() & free, key=lambda t: (len(between[t]), t)):
            if (rest := fill(free - {team, other}, idle)) is not None:
                return [between[team][other], *rest]
        return fill(free - {team}, idle - 1) if idle else None

    idle = len(teams) - 2 * games
    return sorted((idle >= 0 and fill(frozenset(teams), idle)) or [], key=lambda f: f.id)


def _result(f, home, away, at, said) -> Fact:
    score = {f.home: home, f.away: away}
    return Fact(
        event_id=f.id, kind="result", revision=1, received_at=at, value={"score": score}, **said
    )


def _written(actions, starts: datetime) -> list:
    """Played actions as a source would list them, each with when it happened and arrived."""
    rows, begun, length = [], starts, 720.0
    for a in actions:
        if a.kind == "period_start":
            length = BASKETBALL_RULES.length(a.period)
            if rows:
                begun = rows[-1].effective_at + timedelta(seconds=PAUSES.get(a.period - 1, 150.0))
        spent = 0.0 if a.kind == "period_start" else length - (a.clock or 0.0)
        at = begun + timedelta(seconds=TAKES * spent)
        if rows and a.kind == "end":
            at = rows[-1].effective_at
        rows.append(
            replace(a, groups={}, key=f"a{a.sequence}", effective_at=at,
                    available_at=at + timedelta(seconds=12))
        )  # fmt: skip
    return rows


def _retold(rows: list) -> tuple[list, object]:
    """The rows with a three that is later told as a two, and where the game then ended.

    One is chosen without which the game still ends as the rules allow,
    and the same side wins it.
    """
    won, late = reduce(BASKETBALL_RULES, rows).lead > 0, timedelta(minutes=15)
    threes = [a for a in rows if a.points == 3]
    for three in threes[len(threes) // 3 :]:
        told = replace(three, points=2, revision=2, available_at=three.available_at + late)
        state, skipped = refused(BASKETBALL_RULES, current([*rows, told]))
        if not skipped and BASKETBALL_RULES.terminal(state) and (state.lead > 0) == won:
            break
    else:
        raise Unsupported("no three of this game could have been a two. Use another seed")
    other = next(a for a in rows if a.kind == "attempt" and a.sequence > three.sequence)
    named = replace(
        other, actors=("another name",), revision=2, available_at=other.available_at + late
    )
    return [*rows, told, named], state


# Put together from files.


def archived(
    ledger, day: str, *, data, plays, scale: float = 13.0, home: float = 2.0,
    provider: Callable | None = None,
) -> Night:  # fmt: skip
    """A past night of the NBA from the local archive and the saved play lists.

    ``day`` is the league's own date. ``data`` has the archive's tables
    and ``plays`` one file for each game, as ESPN answered after it. The
    season is the one the archive had settled when the night began. The
    chances are the repository's rating filter read off then, turned into
    possessions by a formula.
    """
    from . import nba

    _empty(ledger)
    date = datetime.fromisoformat(day).date()
    year = date.year + (date.month >= 9)
    noon = datetime(date.year, date.month, date.day, 12, tzinfo=ZONE).astimezone(UTC)
    season = nba.archive(data, year, as_of=noon)
    tonight = {
        f.sides: f for f in season.remaining
        if f.starts is not None and f.starts.astimezone(ZONE).date() == date and None not in f.sides
    }  # fmt: skip
    if not tonight:
        raise Unsupported(f"the archive has no game to play on {day}")
    rules, scope = season.competition, Scope("basketball", "nba", str(year))
    said = dict(scope=scope, source="archive", basis="estimated", revision=1)
    facts, called, ends = [], {}, []
    for f in season.fixtures:
        facts.append(Fact(event_id=f.id, kind="schedule", ready_at=season.cutoff - timedelta(days=1),
                          value={"participants": list(f.sides), "starts_at": stamp(f.starts),
                                 "status": "scheduled", "neutral": f.neutral}, **said))  # fmt: skip
        if f.result is not None:
            facts.append(Fact(event_id=f.id, kind="result", ready_at=f.starts + nba.RELEASE,
                              value={"score": {f.home: f.result.home, f.away: f.result.away}},
                              **said))  # fmt: skip
    actors = {}
    for name, summary in _saved(Path(plays), date).items():
        f = tonight.get(_sides(summary))
        if f is None:
            continue
        if f.id in called:
            raise ValueError(f"two saved games are {f.away} at {f.home}: {called[f.id]} and {name}")
        key = EventKey(scope.sport, scope.competition, scope.season, f.id)
        actions = espn_basketball(summary, key, keys=True)
        if any(a.available_at is None for a in actions):
            raise ValueError(f"{name} has plays with no time, so none can be replayed as it came")
        over = max(a.available_at for a in actions)
        actors |= {p["id"]: p["name"] for p in espn_cast(summary)["players"]}
        facts += [a.fact("archive") for a in actions]
        board = espn_board(summary)
        if board is not None:
            facts.append(Fact(event_id=f.id, kind=BOARD, ready_at=over, value=board, **said))
        called[f.id] = name
        ends.append(over)
    lacking = [f.id for f in tonight.values() if f.id not in called]
    if lacking:
        raise Unsupported(f"{plays} has no play list for {', '.join(sorted(lacking))} on {day}")
    ledger.append(facts, provenance={"writer": "statseye archived night", "day": day})
    if provider is None:
        strengths = Strengths.learned(season, scale=scale, home=home)
        made = Attacks.rated(
            strengths.rating, home=home,
            note=f"{strengths.note}, as possessions. Its doubt about each team is left out",
        )  # fmt: skip
    else:
        made = provider(season)
    source = Source(
        ledger, scope, "archive", stage=lambda id, value: nba.stage(id),
        rules=BASKETBALL_RULES, mode="historical",
    )  # fmt: skip
    starts = {f.id: f.starts for f in season.fixtures if f.starts is not None}
    lines = [x for x in nba.player_lines(data, year) if nba.stage(x.event)[1]]
    games = sorted(tonight.values(), key=lambda f: (f.starts, f.id))
    return Night(
        Records(rules, [source]), made, tuple(f.id for f in games), games[0].starts, max(ends),
        title=f"The NBA on {date:%-d %B %Y}",
        note="Real games, replayed from files saved after them. The source says when each play "
             "happened and not when it could be read, so every time of arrival is an estimate, "
             "and what it corrected during the night is not in it. The chances are supplied and "
             "have not been tested.",
        invented=False,
        teams=Panel.of(
            {str(year): [x for x in nba.team_lines(data, year) if nba.stage(x.event)[1]]},
            cutoff=season.cutoff, starts=starts,
        ),
        players=Panel.of({str(year): lines}, cutoff=season.cutoff, starts=starts),
        names=_names(Path(plays), date, season.fixtures, data, year),
        actors=actors,
        called=called,
    )  # fmt: skip


def _saved(folder: Path, date) -> dict[str, dict]:
    """Each saved game of a day by the name of its file, as the day's own list has them."""
    listed = folder / f"{date:%Y%m%d}.gz"
    if not listed.is_file():
        raise FileNotFoundError(f"{folder} has no list of the games of {date}: {listed.name}")
    names = [event["id"] for event in _read(listed)["events"]]
    return {n: _read(folder / f"{n}.gz") for n in names if (folder / f"{n}.gz").is_file()}


def _read(path: Path) -> dict:
    return json.loads(gzip.decompress(path.read_bytes()))


LOOKED = 12
"""How many days back box scores are read to find out what to call a player."""
BOX = {
    "pts": "PTS",
    "reb": "REB",
    "ast": "AST",
    "stl": "STL",
    "blk": "BLK",
    "tov": "TO",
    "pf": "PF",
}


def _names(folder: Path, date, fixtures, data, year: int) -> dict[str, str]:
    """What to call each of the archive's players, who have only a number there.

    From the box scores of the days before: a line of seven counts that
    one player of a side has in both places is the same player. It is
    used for nothing but to show a name.
    """
    import duckdb

    by_day: dict[tuple, str] = {}
    for f in fixtures:
        if f.starts is not None:
            by_day[f.starts.astimezone(ZONE).date(), f.sides] = f.id
    held: dict[tuple, list] = {}
    with duckdb.connect(config={"threads": 1}) as db:
        for game, team, player, *counts in db.execute(
            f"SELECT game_id, team_id, player_id, {', '.join(BOX)} FROM read_parquet(?)",
            [str(Path(data) / f"player_game_logs-{year}.parquet")],
        ).fetchall():
            held.setdefault((game, team, tuple(counts)), []).append(player)
    found: dict[str, str] = {}
    for back in range(LOOKED + 1):
        day = date - timedelta(days=back)
        try:
            saved = _saved(folder, day)
        except FileNotFoundError:
            continue
        for summary in saved.values():
            sides = _sides(summary)
            game = by_day.get((day, sides))
            for team, name, counts in _box(summary) if game else ():
                players = held.get((game, team, counts), ())
                if len(players) == 1:
                    found.setdefault(players[0], name)
    return found


def _box(summary):
    """Each line of a box score: the team by the archive's ID, the name and seven counts."""
    for group in summary.get("boxscore", {}).get("players", ()):
        team = _team(group["team"]["abbreviation"])
        lines = {}
        for table in group["statistics"]:
            for row in table["athletes"]:
                told = dict(zip(table["names"], row.get("stats") or (), strict=False))
                if all(told.get(n, "").isdigit() for n in BOX.values()):
                    counts = tuple(int(told[n]) for n in BOX.values())
                    lines.setdefault(counts, []).append(row["athlete"]["displayName"])
        for counts, names in lines.items():
            if len(names) == 1:
                yield team, names[0], counts


def _team(name: str) -> str | None:
    from ...nba_feeds import ALIASES
    from .nba import TEAMS

    name = ALIASES.get(name, name)
    return next((id for id, (short, *_) in TEAMS.items() if short == name), None)


def _sides(summary) -> tuple[str | None, str | None]:
    held = {
        side["homeAway"]: _team(side["team"]["abbreviation"])
        for side in summary["header"]["competitions"][0]["competitors"]
    }
    return held.get("home"), held.get("away")


def _table(season: Season, source: str, basis: str) -> Panel:
    """Each team's settled games as lines, so that they can be read as rates and spreads."""
    lines, starts = [], {}
    for f in season.fixtures:
        if f.status != "settled" or not f.counts or f.stage != REGULAR or f.result.home is None:
            continue
        starts[f.id] = f.starts
        for team, own, other in (
            (f.home, f.result.home, f.result.away),
            (f.away, f.result.away, f.result.home),
        ):
            lines.append(
                Line(participant=team, team=team, event=f.id, seconds=None,
                     known_at=f.known_at or f.starts, source=source, basis=basis,
                     counts={"pts": float(own), "their_pts": float(other),
                             "margin": float(own - other)})
            )  # fmt: skip
    return Panel.of({season.competition.season: lines}, cutoff=season.cutoff, starts=starts)


__all__ = ["Night", "archived", "invented"]
