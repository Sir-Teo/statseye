"""What is on record of each participant: their games, who they played with, their load and absences.

A ``Book`` holds a season's lines, availability reports and lineups as
they had arrived by the season's cutoff, and describes them:

    book.history("p1")              # every game of their team's, played or missed, and why
    book.profile("p1")              # rates with their intervals, spreads and recent form
    book.workload("p1")             # rest, games in a row and time played in a window
    book.availability("p1")         # what was said before each game, against what happened
    book.combinations("team", 5)    # every five by the time they shared, with the score in it
    book.compare("p1", "p2", "pts")

All of it describes games that are over. None of it is a forecast, a
rating or a cause. A player's numbers are also those of whoever was on
the floor with them and against them, and a coach chose when that was.
"""

import json
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import cached_property
from itertools import combinations
from pathlib import Path

from ...core import canonical, digest, stamp
from ..context import Line, Report
from ..future import Unsupported
from ..lineups import Lineups
from ..panel import Entry, Estimate, Panel
from .explore import _round
from .page import render
from .snapshot import Season

FORMAT = 1
DAYS = 7
LEAST = 600.0
"""Seconds a group must have shared before its score is set beside another's."""
GAME = ("event",)
"""What repeats in one participant's season: the game."""
CAUTION = (
    "These describe games that are over. They are not ratings or forecasts, and they do not say "
    "what caused what: teammates, opponents and the coach's choices are all in them."
)


@dataclass(frozen=True, slots=True)
class Floor:
    """Who was on the floor in one game, with each side's team and when it was known."""

    lineups: Lineups
    teams: Mapping[str, str]
    known_at: datetime
    source: str = "supplied"
    actions: tuple = field(default=(), repr=False)
    """What the lineups were read from, where it is kept."""


@dataclass(frozen=True, slots=True)
class Appearance:
    """One game of a participant's team while they were with it, whether they played or not."""

    event: str
    starts: datetime
    team: str
    opponent: str
    home: bool
    result: tuple[int, int] | None
    """Their side's score and the other side's."""
    played: bool | None
    """None where no line of the game is here for either answer."""
    started: bool | None = None
    seconds: float | None = None
    counts: Mapping[str, float] | None = None
    said: str | None = None
    """The last status reported before the game began. None where nothing was."""
    reason: str = ""
    later: str | None = None
    """The last status, where it was reported only after the game had begun."""
    placed: bool = True
    """Whether anything from then on still has them with this team. Where nothing does they may
    have left it, so the game is not counted as one they missed."""

    def to_dict(self) -> dict:
        return {
            "event": self.event, "starts": stamp(self.starts), "team": self.team,
            "opponent": self.opponent, "home": self.home,
            "result": self.result and list(self.result), "played": self.played,
            "started": self.started, "seconds": self.seconds,
            "counts": None if self.counts is None else dict(sorted(self.counts.items())),
            "said": self.said, "reason": self.reason, "later": self.later, "placed": self.placed,
        }  # fmt: skip


@dataclass(frozen=True, slots=True)
class Load:
    """A participant's work at one game: what they came into it with."""

    event: str
    starts: datetime
    rest: float | None
    """Days since they last played. None for their first game."""
    games: int
    """Games they played in the window that ends with this one."""
    seconds: float | None
    """Time they played in it. None where a game does not say."""
    row: int
    """Games in a row of their team's that they have played."""

    def to_dict(self) -> dict:
        return {"event": self.event, "starts": stamp(self.starts), "rest": self.rest,
                "games": self.games, "seconds": self.seconds, "row": self.row}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Group:
    """Some players of one team while they were all on the floor."""

    players: tuple[str, ...]
    games: int
    seconds: float
    scored: int
    conceded: int
    margin: Estimate
    """Points for less points against in a whole game's time, with the games as clusters."""
    enough: bool
    """Whether they shared enough time for the margin to be set beside another's."""

    def to_dict(self) -> dict:
        return {"players": list(self.players), "games": self.games, "seconds": self.seconds,
                "scored": self.scored, "conceded": self.conceded,
                "margin": self.margin.to_dict(), "enough": self.enough}  # fmt: skip


class Book:
    """Everything on record of a season's participants, as it stood at the season's cutoff."""

    def __init__(
        self,
        season: Season,
        *,
        lines: Iterable[Line] = (),
        reports: Iterable[Report] = (),
        floors: Iterable[Floor] = (),
        names: Mapping[str, str] | None = None,
        regulation: float | None = None,
        note: str = "",
        numbers: Mapping[str, str] | None = None,
    ):
        """``regulation`` is the length of a game in seconds, for a sport with a clock.

        ``numbers`` has who somebody is here by their number in the play
        lists, where those count people in another way.
        """
        self.season, self.names, self.note = season, dict(names or {}), note
        self.numbers = dict(numbers or {})
        self.regulation, cutoff = regulation, season.cutoff
        self.fixtures = {
            f.id: f for f in season.fixtures if f.starts is not None and None not in f.sides
        }
        self.left_out = Counter()
        """What was passed in and not used, by kind and by why."""
        kept: dict[tuple[str, str], Line] = {}
        for line in lines:
            if not self._keep("line", line.event, line.known_at, cutoff):
                continue
            if line.team not in self.fixtures[line.event].sides:
                raise ValueError(f"{line.participant}: {line.team} does not play in {line.event}")
            at = line.event, line.participant
            if at in kept:
                raise ValueError(f"{line.participant} has two lines for {line.event}")
            kept[at] = line
        self.lines = kept
        self.reports: dict[tuple[str, str], list[Report]] = {}
        for report in sorted(reports, key=lambda r: r.known_at):
            if self._keep("report", report.event, report.known_at, cutoff):
                if report.team not in self.fixtures[report.event].sides:
                    self.left_out["report of neither side"] += 1
                    continue
                held = self.reports.setdefault((report.event, report.participant), [])
                held.append(report)
        self.floors: dict[str, Floor] = {}
        self.unsound: dict[str, str] = {}
        """Games whose lineups disagree with their own play list, and why. None is counted."""
        for floor in floors:
            event = floor.lineups.event.event_id
            if not self._keep("lineup", event, floor.known_at, cutoff):
                continue
            if event in self.floors or event in self.unsound:
                raise ValueError(f"{event} has two lineups")
            if set(floor.teams.values()) != set(self.fixtures[event].sides):
                raise ValueError(f"{event} is not a game of {sorted(floor.teams.values())}")
            if floor.lineups.sound and floor.lineups.finished:
                self.floors[event] = floor
            else:
                faults = floor.lineups.faults
                self.unsound[event] = faults[0].reason if faults else "the game is not over"
        self.recorded = frozenset((e, line.team) for (e, _), line in kept.items())
        """The games and teams that have any line at all."""

    def _keep(self, kind: str, event: str, known_at, cutoff) -> bool:
        why = "late" if known_at > cutoff else "elsewhere" if event not in self.fixtures else None
        if why:
            self.left_out[f"{kind} {why}"] += 1
        return why is None

    def name(self, who: str) -> str:
        return self.names.get(who, who)

    @cached_property
    def participants(self) -> tuple[str, ...]:
        """Everybody a line, a report or a lineup names."""
        found = {who for _, who in (*self.lines, *self.reports)}
        for floor in self.floors.values():
            found.update(floor.lineups.players())
        return tuple(sorted(found))

    def _known(self, who: str) -> str:
        if who not in self.participants:
            raise KeyError(f"nothing is on record of {who!r}")
        return who

    @cached_property
    def _teams(self) -> dict[str, list[tuple[datetime, datetime, str]]]:
        """Each participant's teams, with the first and last game each was named for them in."""
        seen: dict[str, dict] = {}
        for (event, who), said in (
            *self.lines.items(), *((k, v[-1]) for k, v in self.reports.items())
        ):  # fmt: skip
            seen.setdefault(who, {})[self.fixtures[event].starts, event] = said.team
        for event, floor in self.floors.items():
            for side, team in floor.teams.items():
                for who in floor.lineups.players(side):
                    seen.setdefault(who, {})[self.fixtures[event].starts, event] = team
        found = {}
        for who, at in seen.items():
            held: list[tuple[datetime, datetime, str]] = []
            for (starts, _), team in sorted(at.items()):
                if held and held[-1][2] == team:
                    held[-1] = held[-1][0], starts, team
                else:
                    held.append((starts, starts, team))
            found[who] = held
        return found

    def team(self, who: str, at: datetime | None = None) -> str | None:
        """A participant's team at a time, as their games showed it. None before the first."""
        held = [team for since, _, team in self._teams.get(who, ()) if at is None or since <= at]
        return held[-1] if held else None

    def _placed(self, who: str, at: datetime) -> bool:
        """Whether something later, or of that game itself, still has them with the same team."""
        return any(since <= at <= until for since, until, _ in self._teams.get(who, ()))

    def roster(self, team: str) -> tuple[str, ...]:
        """Those whose last game on record was with a team."""
        return tuple(who for who in self.participants if self.team(who) == team)

    # One participant.

    def history(self, who: str) -> tuple[Appearance, ...]:
        """Every game of their team's from when they were first named for it, up to the cutoff."""
        self._known(who)
        found = []
        for f in self._past:
            team = self.team(who, f.starts)
            if team is None or team not in f.sides:
                continue
            line, home = self.lines.get((f.id, who)), f.home == team
            said, reason, later = self._said(f, who)
            played = None
            if line is not None:
                played = line.seconds is None or line.seconds > 0
            elif (f.id, team) in self.recorded:
                played = False
            result = None
            if f.result is not None and f.result.home is not None:
                result = f.result.home, f.result.away
                result = result if home else result[::-1]
            found.append(
                Appearance(
                    f.id, f.starts, team, f.away if home else f.home, home, result, played,
                    line.started if played else None, line.seconds if played else None,
                    line.counts if played else None, said, reason, later,
                    self._placed(who, f.starts),
                )
            )  # fmt: skip
        return tuple(found)

    @cached_property
    def _past(self) -> list:
        """The fixtures that had ended, or begun, by the cutoff."""
        held = [f for f in self.fixtures.values() if f.starts <= self.season.cutoff]
        held = [f for f in held if f.status not in ("canceled", "postponed")]
        return sorted(held, key=lambda f: (f.starts, f.id))

    def _said(self, f, who: str) -> tuple[str | None, str, str | None]:
        held = self.reports.get((f.id, who), ())
        before = [r for r in held if r.known_at <= f.starts]
        after = [r for r in held if r.known_at > f.starts]
        last = before[-1] if before else None
        return (
            None if last is None else last.status,
            "" if last is None else last.reason,
            after[-1].status if after else None,
        )

    @cached_property
    def panel(self) -> Panel:
        """Every line as a panel, for questions this book has no method for."""
        starts = {id: f.starts for id, f in self.fixtures.items()}
        return Panel.of({self.season.competition.season: self.lines.values()}, starts=starts)

    def exposure(self) -> tuple[str, float, str]:
        """What rates are taken over here: the count, its scale and how to say it."""
        counts = {name for e in self.panel for name in e.counts}
        if "poss" in counts:
            return "poss", 100.0, "a hundred possessions"
        if "seconds" in counts and self.regulation:
            return "seconds", self.regulation, "a whole game's time"
        if "opportunities" in counts:
            return "opportunities", 100.0, "a hundred opportunities"
        raise Unsupported("the lines have neither time played nor opportunities to count over")

    def counts(self) -> tuple[str, ...]:
        """What is counted here that can be put over the exposure."""
        per = self.exposure()[0]
        held = {name for e in self.panel for name in e.counts}
        return tuple(sorted(held - {per, "seconds", "poss", "opportunities"}))

    def profile(self, who: str, *, window: int = 10) -> dict:
        """Their games in sum: each count's rate with its interval, its spread and recent form."""
        self._known(who)
        own, (per, scale, words) = self.panel.where(participant=who), self.exposure()
        games = [a for a in self.history(who) if a.played]
        starts = [a.started for a in games if a.started is not None]
        rates = {}
        for count in self.counts():
            rates[count] = {
                "rate": own.rate(count, per=per, scale=scale, by=GAME).to_dict(),
                "each": own.rate(count, by=GAME).to_dict(),
                "spread": own.quantiles(count, [0.1, 0.5, 0.9]),
                "recent": [
                    [w.event, w.value]
                    for w in own.rolling(count, window=window, per=per, scale=scale)
                ],
            }
        return {
            "kind": "description",
            "who": who,
            "name": self.name(who),
            "team": self.team(who),
            "teams": [team for *_, team in self._teams[who]],
            "games": len(games),
            "started": sum(starts) if len(starts) == len(games) else None,
            "seconds": own.rate("seconds", by=GAME).to_dict(),
            "per": words,
            "window": window,
            "rates": rates,
        }

    def workload(self, who: str, *, days: int = DAYS) -> tuple[Load, ...]:
        """Their load at each game they played, over a window of days that ends with it.

        The window holds the games that began less than ``days`` days
        before. Rest is from the start of one game to the start of the
        next. A game missed ends a run of games in a row, and one with
        no line here does too, since nobody can say it was played.
        """
        if type(days) is not int or days < 1:
            raise ValueError("days is a whole number above zero")
        held, found, row = [], [], 0
        for a in self.history(who):
            if not a.played:
                row = 0
                continue
            row += 1
            rest = (a.starts - held[-1].starts) / timedelta(days=1) if held else None
            held.append(a)
            span = [b for b in held if a.starts - b.starts < timedelta(days=days)]
            seconds = [b.seconds for b in span]
            total = None if None in seconds else float(sum(seconds))
            found.append(Load(a.event, a.starts, rest, len(span), total, row))
        return tuple(found)

    def availability(self, who: str) -> dict:
        """What was said of them before each game, against whether they then played.

        Only what was reported before a game began counts as said. A
        game with no line for their team counts as ``unknown``, never as
        missed, and a game after the last that names them with the team
        as ``unplaced``. ``next`` is the last word on the games to come.
        """
        whole, told = self.history(who), {}
        held = [a for a in whole if a.placed]
        for a in held:
            way = {True: "played", False: "missed", None: "unknown"}[a.played]
            told.setdefault(a.said or "nothing said", Counter())[way] += 1
        ahead = []
        team = self.team(who)
        for f in self.season.fixtures:
            reports = self.reports.get((f.id, who))
            if reports and f.starts and f.starts > self.season.cutoff and team in f.sides:
                last = reports[-1]
                ahead.append({"event": f.id, "starts": stamp(f.starts), "status": last.status,
                              "reason": last.reason, "known_at": stamp(last.known_at)})  # fmt: skip
        reasons = Counter(a.reason for a in held if a.played is False and a.reason)
        return {
            "kind": "description",
            "games": len(held),
            "played": sum(a.played is True for a in held),
            "missed": sum(a.played is False for a in held),
            "unknown": sum(a.played is None for a in held),
            "unplaced": len(whole) - len(held),
            "unsaid": sum(a.played is False and a.said is None for a in held),
            "said": {k: dict(sorted(v.items())) for k, v in sorted(told.items())},
            "reasons": dict(reasons.most_common()),
            "next": sorted(ahead, key=lambda r: (r["starts"], r["event"])),
        }

    # Several participants.

    def combinations(
        self, team: str, size: int, *, having: Sequence[str] = (), least: float = LEAST
    ) -> tuple[Group, ...]:
        """Every group of players a team had on the floor together, the most time first.

        They are in the order of the time they shared and not of how they
        did: the best of many short spells is mostly luck.
        """
        self.season.competition.team(team)
        if self.regulation is None:
            raise Unsupported("a group's score is set over time, and no length of a game is given")
        if type(size) is not int or size < 1:
            raise ValueError("a group has a whole number of players above zero")
        having, held = frozenset(having), {}
        for event, _, stint in self._stints(team):
            if size > len(stint.players):
                continue
            for group in combinations(stint.players, size):
                if having <= set(group):
                    at = held.setdefault(group, {}).setdefault(event, [0.0, 0, 0])
                    at[0] += stint.seconds
                    at[1] += stint.scored
                    at[2] += stint.conceded
        found = []
        for group, games in held.items():
            seconds, scored, conceded = (sum(g[i] for g in games.values()) for i in range(3))
            margin = self._margins(team, games).rate(
                "margin", per="seconds", scale=self.regulation, by=GAME
            )
            found.append(Group(group, len(games), float(seconds), scored, conceded, margin,
                               seconds >= least))  # fmt: skip
        return tuple(sorted(found, key=lambda g: (-g.seconds, g.players)))

    def _stints(self, team: str):
        for event, floor in sorted(self.floors.items()):
            for side, name in floor.teams.items():
                if name == team:
                    yield from ((event, side, s) for s in floor.lineups.of(side))

    def _margins(self, label: str, games: Mapping[str, Sequence]) -> Panel:
        season = self.season.competition.season
        return Panel(tuple(
            Entry(label, label, season, event,
                  {"seconds": float(s), "margin": float(scored - conceded)})
            for event, (s, scored, conceded) in sorted(games.items())
        ))  # fmt: skip

    def on_off(self, who: str) -> dict:
        """Their team's score in a whole game's time with them on the floor, off it, and between.

        Over the games they played for the team they are with, by the
        lineups. Their teammates and opponents were not the same in both.
        """
        team = self.team(self._known(who))
        if self.regulation is None:
            raise Unsupported("a score on and off is set over time, and no length is given")
        sides = {"on": {}, "off": {}}
        took_part = {e for e, _, s in self._stints(team) if who in s.players}
        for event, _, stint in self._stints(team):
            if event in took_part:
                at = sides["on" if who in stint.players else "off"]
                held = at.setdefault(event, [0.0, 0, 0])
                held[0] += stint.seconds
                held[1] += stint.scored
                held[2] += stint.conceded
        both = Panel(tuple(e for way, g in sides.items() for e in self._margins(way, g)))
        how = dict(per="seconds", scale=self.regulation, by=GAME)
        return {
            "kind": "description",
            "games": len(took_part),
            **{way: both.where(participant=way).rate("margin", **how).to_dict() for way in sides},
            "difference": both.compare(
                lambda e: e.participant == "on", lambda e: e.participant == "off", "margin", **how
            ).to_dict(),
        }

    def with_without(self, who: str) -> dict:
        """Their team's margin in the games they played against the games they missed."""
        games = {
            a.event: a for a in self.history(who) if a.played is not None and a.result and a.placed
        }
        season = self.season.competition.season
        panel = Panel(tuple(
            Entry(a.team, a.team, season, a.event, {"margin": float(a.result[0] - a.result[1])})
            for a in games.values()
        ))  # fmt: skip
        played = lambda e: games[e.event].played is True  # noqa: E731
        missed = lambda e: games[e.event].played is False  # noqa: E731
        return {
            "kind": "description",
            "with": panel.where(played).rate("margin", by=GAME).to_dict(),
            "without": panel.where(missed).rate("margin", by=GAME).to_dict(),
            "difference": panel.compare(played, missed, "margin", by=GAME).to_dict(),
        }

    def compare(self, first: str, second: str, count: str) -> Estimate:
        """One participant's rate less another's, with the games they share taken into account."""
        if self._known(first) == self._known(second):
            raise ValueError("name two participants")
        if count not in self.counts():
            raise ValueError(f"{count!r} is not counted here. Counted: {', '.join(self.counts())}")
        per, scale, _ = self.exposure()
        return self.panel.compare(
            lambda e: e.participant == first, lambda e: e.participant == second, count,
            per=per, scale=scale, by=GAME,
        )  # fmt: skip

    def to_dict(self) -> dict:
        """What the book holds, and what was left out of it."""
        return {
            "season": self.season.id,
            "cutoff": stamp(self.season.cutoff),
            "participants": len(self.participants),
            "lines": len(self.lines),
            "reports": sum(map(len, self.reports.values())),
            "lineups": len(self.floors),
            "unsound": dict(sorted(self.unsound.items())),
            "left_out": dict(sorted(self.left_out.items())),
            "sources": sorted({line.source for line in self.lines.values()}
                              | {r.source for held in self.reports.values() for r in held}
                              | {f.source for f in self.floors.values()}),
            "note": self.note,
        }  # fmt: skip


# One document.

SHOWN = 40
"""Groups of each size kept for a team, those that shared the most time."""
PAIRED = 10
"""Players of a team set against each other, those who played most."""


def gather(book: Book, *, teams: Iterable[str] | None = None, focus: str | None = None,
           days: int = DAYS, title: str = "Who played, and with whom") -> dict:  # fmt: skip
    """Everything the page shows of some teams' participants, as plain data."""
    rules = book.season.competition
    named = [focus] if teams is None and focus else rules.ids if teams is None else teams
    ids = [rules.team(t).id for t in named]
    if focus is not None and rules.team(focus).id not in ids:
        raise ValueError("the page opens on one of the teams it shows")
    people, squads = {}, {}
    for team in ids:
        roster = [who for who in book.roster(team) if any(a.played for a in book.history(who))]
        time = {who: sum(a.seconds or 0 for a in book.history(who)) for who in roster}
        roster.sort(key=lambda who: (-time[who], who))
        for who in roster:
            people[who] = {
                "profile": book.profile(who),
                "history": [a.to_dict() for a in book.history(who)],
                "workload": [x.to_dict() for x in book.workload(who, days=days)],
                "availability": book.availability(who),
                "with_without": book.with_without(who),
                "on_off": book.on_off(who) if book.floors else None,
            }
        pairs = [
            {"first": one, "second": two,
             "by": {c: book.compare(one, two, c).to_dict() for c in book.counts()}}
            for one, two in combinations(roster[:PAIRED], 2)
        ]  # fmt: skip
        size = max((floor.lineups.size for floor in book.floors.values()), default=0)
        groups = {}
        for many in sorted({size, 3, 2} - {0}, reverse=True) if size else ():
            if many <= size:
                every = book.combinations(team, many)
                groups[str(many)] = {
                    "every": len(every), "shown": [g.to_dict() for g in every[:SHOWN]],
                }  # fmt: skip
        squads[team] = {"roster": roster, "pairs": pairs, "groups": groups}
    body = {
        "format": FORMAT,
        "title": title,
        "note": book.note,
        "caution": CAUTION,
        "competition": {"key": rules.key, "season": rules.season, "sport": rules.sport},
        "zone": rules.zone,
        "book": book.to_dict(),
        "days": days,
        "least": LEAST,
        "per": book.exposure()[2],
        "regulation": book.regulation,
        "counts": list(book.counts()),
        "focus": rules.team(focus).id if focus else ids[0],
        "teams": {t.id: t.name or t.id for t in rules.teams},
        "names": {who: book.name(who) for who in _mentioned(people, squads)},
        "squads": squads,
        "people": people,
    }
    body = json.loads(json.dumps(_round(body)))
    return {"id": digest(canonical(body)), **body}


def _mentioned(people: Mapping, squads: Mapping) -> list[str]:
    found = set(people)
    for squad in squads.values():
        for group in squad["groups"].values():
            found.update(who for g in group["shown"] for who in g["players"])
    return sorted(found)


def save(body: Mapping, folder: str | Path) -> dict[str, Path]:
    """The document and its page in a folder. Neither needs a network."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    made = {name: folder / name for name in ("people.json", "people.html")}
    text = json.dumps(body, separators=(",", ":"), sort_keys=True, allow_nan=False)
    made["people.json"].write_text(text + "\n", encoding="utf-8")
    made["people.html"].write_text(render(body, "people.html"), encoding="utf-8")
    return made


# An invented season, with everybody who played in it.

FIRST = ("Ada", "Bram", "Cleo", "Dov", "Esme", "Finn", "Gaia", "Hugo", "Iris")
LAST = {"alder-bay": "Arden", "brinmouth": "Boothe", "corran": "Calder", "dunmere": "Drake"}
TURNS = (
    "012345678", "012563478", "056781234", "013672458", "012345678", "023581467",
    "156780234", "012374568", "012345678", "014672358", "023581467", "012345678",
)  # fmt: skip
"""Who is wanted on the floor in each stretch of four minutes, the first five who are there."""


def invented(*, games: int = 12, known: int | None = None, seed: int = 3) -> Book:
    """Four invented teams of nine, with lineups, lines and reports of who was missing.

    Put in on purpose: a player out for three games, one listed as
    questionable who plays, one who is missing with nothing said, one
    ruled out only after the game began, one who changes teams, and one
    whom nothing names any more. ``known`` is how many of each team's
    games had been played by the cutoff, all of them unless given.
    """
    from ..context import lines as timed
    from ..future import EventKey
    from ..lineups import lineups
    from ..rules import BASKETBALL_RULES
    from ..trajectory import play
    from . import synthetic
    from .snapshot import Listing, freeze
    from .story import Attacks

    base = synthetic.four()
    ids = base.competition.ids
    if type(games) is not int or games < 9:
        raise ValueError("each team plays at least nine games, so that what was put in happens")
    known = games if known is None else known
    if type(known) is not int or not 1 <= known <= games:
        raise ValueError("known is how many of the games had been played")
    rules = replace(base.competition, games=games)
    provider = Attacks.rated(base.provider.rating, home=2.5, note="invented")
    each = synthetic.rounds(ids)[:3]
    said, listings, made = dict(source="invented", basis="synthetic"), [], []
    squads = {t: [f"{t}-{n}" for n in range(1, 10)] for t in ids}
    names = {f"{t}-{n}": f"{FIRST[n - 1]} {LAST[t]}" for t in ids for n in range(1, 10)}
    total = rules.games
    reports, held = [], []
    moved = "dunmere-4"
    for number in range(total):
        starts = synthetic.START + timedelta(days=2 * number + number // 4)
        pairs = [(b, a) if number // 3 % 2 else (a, b) for a, b in each[number % 3]]
        if number == total // 2:
            squads["dunmere"].remove(moved)
            squads["alder-bay"].insert(6, moved)  # The last of ten is wanted no more.
        for k, (home, away) in enumerate(pairs):
            id = f"game-{number + 1:02}-{k + 1}"
            listing = Listing(id=id, home=home, away=away, starts=starts, **said)
            if number >= known:
                listings.append(listing)
                continue
            cutoff = starts + timedelta(hours=12)
            out = set()

            def report(who, status, reason, hours, id=id, starts=starts):
                team = next(t for t, squad in squads.items() if who in squad)
                reports.append(Report(participant=who, team=team, event=id, status=status,
                                      reason=reason, known_at=starts - timedelta(hours=hours),
                                      **said))  # fmt: skip

            if "corran" in (home, away):
                if 3 <= number <= 5:
                    out.add("corran-1")
                    report("corran-1", "questionable", "ankle", 20)
                    report("corran-1", "out", "ankle", 4)
                elif number == 6:
                    report("corran-1", "questionable", "ankle", 5)
                elif number == 8:
                    out.add("corran-3")
            if "brinmouth" in (home, away) and number == 7:
                out.add("brinmouth-2")
                report("brinmouth-2", "out", "illness", -1)
            event = EventKey(rules.sport, rules.key, rules.season, id)
            from .providers import Matchup

            told = play(BASKETBALL_RULES, provider.policy(Matchup(home, away, "regular")), event,
                        seed=seed, slot=f"{id} as it was played")  # fmt: skip
            there = {"home": [p for p in squads[home] if p not in out],
                     "away": [p for p in squads[away] if p not in out]}  # fmt: skip
            actions, first, counts = _cast(told.actions, there, seed, rules, id)
            over = starts + timedelta(hours=3)
            floor = Floor(lineups(BASKETBALL_RULES, actions, first),
                          {"home": home, "away": away}, over, "invented", tuple(actions))  # fmt: skip
            held.append(floor)
            made += [
                replace(line, counts=counts[line.participant])
                for line in timed(floor.lineups, floor.teams, known_at=over, **said)
            ]
            listings.append(replace(listing, result=told.result))
    season = freeze(rules, listings, cutoff, origin={"synthetic": "people", "seed": seed})
    return Book(
        season, lines=made, reports=reports, floors=held, names=names,
        regulation=BASKETBALL_RULES.sport.regulation,
        note="Every player, game and absence here is made up. Who shot was drawn by lot, so no "
             "difference between two players means anything.",
    )  # fmt: skip


def _cast(actions, squads, seed, rules, id):
    """Played actions given players: who was on the floor, who came on for whom, and who shot."""
    from ..rules import BASKETBALL_RULES
    from .streams import uniforms

    where = (rules.sport, rules.key, rules.season)
    luck = iter(uniforms(seed, where, id, "who did it", 0, len(actions)))

    def wanted(side, turn):
        order = (int(c) for c in TURNS[turn % len(TURNS)])
        return [squads[side][n] for n in order if n < len(squads[side])][:5]

    on = {side: wanted(side, 0) for side in squads}
    first, turn = {side: list(five) for side, five in on.items()}, 0
    counts = {p: {"pts": 0.0, "shots": 0.0, "lost": 0.0} for s in squads.values() for p in s}
    rows, length = [], BASKETBALL_RULES.length(1)

    def add(action, **more):
        rows.append(replace(action, sequence=len(rows) + 1, groups={}, **more))

    for action in actions:
        if action.kind in ("score", "attempt", "turnover") and action.side:
            who = on[action.side][int(5 * next(luck))]
            own = counts[who]
            own["pts"] += action.points
            own["lost" if action.kind == "turnover" else "shots"] += 1
            add(action, actors=(who,))
        else:
            add(action)
        if action.kind in ("period_end", "end") or action.clock is None:
            if action.kind != "period_start":
                continue
        left = length if action.clock is None else action.clock
        due = min(3 * (min(action.period, 4) - 1) + int((length - left) // 240), 11)
        if due > turn:
            turn = due
            for side in ("home", "away"):
                five = wanted(side, turn)
                enters = [p for p in five if p not in on[side]]
                leaves = [p for p in on[side] if p not in five]
                for one, other in zip(enters, leaves, strict=True):
                    add(action, kind="substitution", side=side, points=0, actors=(one, other),
                        detail={}, clock=left)  # fmt: skip
                on[side] = five
    return rows, first, counts


# The NBA, from files already here. Nothing is fetched.


def basketball(data, year, *, plays=(), as_of=None) -> Book:
    """An NBA season's players from the local archive, with lineups from saved play lists.

    The archive and the play lists number players differently. A line of
    seven counts that one player of a side has in both is the same
    player, and a number that comes out as two people is not used.
    """
    from ..context import lines as timed
    from ..future import EventKey
    from ..lineups import lineups
    from ..rules import BASKETBALL_RULES
    from ..translate import espn_basketball, espn_cast
    from . import nba
    from .night import ZONE, _saved, _sides

    season = nba.archive(data, year, as_of=as_of)
    folders = [plays] if isinstance(plays, (str, Path)) else list(plays)
    by_day: dict = {}
    for f in season.fixtures:
        if f.status == "settled" and f.starts is not None:
            by_day.setdefault(f.starts.astimezone(ZONE).date(), {})[f.sides] = f
    told, votes, called = [], {}, {}
    boxes = _boxes(data, year)
    for date, games in sorted(by_day.items()):
        saved = {}
        for folder in folders:
            try:
                for summary in _saved(Path(folder), date).values():
                    saved.setdefault(_sides(summary), summary)
            except FileNotFoundError:
                continue
        for sides, summary in saved.items():
            if sides in games:
                f = games[sides]
                told.append((f, summary))
                for number, source, name in _same(summary, f, boxes):
                    votes.setdefault(source, Counter())[number] += 1
                    called[number] = name
    who = {source: next(iter(v)) for source, v in votes.items() if len(v) == 1}
    twice = Counter(who.values())
    who = {source: number for source, number in who.items() if twice[number] == 1}
    lines = {(x.event, x.participant): x for x in nba.player_lines(data, year)}
    floors, skipped = [], Counter()
    for f, summary in told:
        cast = espn_cast(summary)
        side_of = {team: side for side, team in cast["sides"].items()}
        first = {"home": [], "away": []}
        for player in cast["players"]:
            if player["starter"]:
                first[side_of[player["team"]]].append(who.get(player["id"], player["id"]))
        if {len(v) for v in first.values()} != {5}:
            skipped["no five starters"] += 1
            continue
        event = EventKey("basketball", "nba", str(year), f.id)
        actions = [
            replace(a, actors=tuple(who.get(p, p) for p in a.actors))
            for a in espn_basketball(summary, event)
        ]
        known = f.starts + nba.RELEASE
        floor = Floor(lineups(BASKETBALL_RULES, actions, first),
                      {"home": f.home, "away": f.away}, known, "ESPN play list", tuple(actions))  # fmt: skip
        floors.append(floor)
        if floor.lineups.sound and floor.lineups.finished:
            for line in timed(floor.lineups, floor.teams, known_at=known, source="x"):
                at = f.id, line.participant
                if at in lines:
                    lines[at] = replace(lines[at], started=line.started)
    return Book(
        season, lines=lines.values(), reports=nba.injury_reports(data, year), floors=floors,
        names=called, regulation=BASKETBALL_RULES.sport.regulation, numbers=who,
        note="Real players, from files saved after the games. A line counts as known twelve hours "
             "after its game began. Players the play lists and the archive could not be matched "
             "on are shown by number.",
    )  # fmt: skip


def _boxes(data, year) -> dict:
    """The archive's players by game, team and seven counts."""
    import duckdb

    from .night import BOX

    held: dict[tuple, list] = {}
    with duckdb.connect(config={"threads": 1}) as db:
        for game, team, player, *counts in db.execute(
            f"SELECT game_id, team_id, player_id, {', '.join(BOX)} FROM read_parquet(?)",
            [str(Path(data) / f"player_game_logs-{int(year)}.parquet")],
        ).fetchall():
            held.setdefault((game, team, tuple(counts)), []).append(player)
    return held


def _same(summary, f, boxes):
    """Players with the same seven counts in both sources: the archive's number, ESPN's, a name."""
    from ..translate import espn_cast
    from .night import _box

    ids: dict[str, list] = {}
    for player in espn_cast(summary)["players"]:
        ids.setdefault(player["name"], []).append(player["id"])
    for team, name, counts in _box(summary):
        found = boxes.get((f.id, team, counts), ())
        if len(found) == 1 and any(counts) and len(ids.get(name, ())) == 1:
            yield found[0], ids[name][0], name


__all__ = ["Appearance", "Book", "Floor", "Group", "Load", "basketball", "gather", "invented",
           "save"]  # fmt: skip
