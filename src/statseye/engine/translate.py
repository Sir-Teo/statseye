"""Turn public play-by-play formats into actions. Pure functions, no I/O.

The sources list plays in file order, and that order is the sequence.
Their own play numbers are not always increasing. Play ``i`` of a file
becomes sequence ``100 i + 50``, which leaves room for three repairs:

- A source that omits a period's start or end gets one inferred, marked
  ``origin='inferred'``.
- A play listed after its own period's end marker is placed just before
  that marker. It keeps its own time of arrival, so a reading bounded
  before that time does not include it.
- A repeated end marker is dropped.

Neither source records when a play reached its readers. ESPN stamps each
play with a wall-clock time, kept as ``effective_at`` and used as an
estimate of arrival. Every time of arrival is therefore marked
``estimated`` unless the caller says otherwise.
"""

import re
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta

from .future import EventKey
from .grammar import SIDES, Action
from .soccer import SOCCER_RULES, SoccerRules, soccer
from .tennis import TENNIS_RULES, TennisRules, tennis

STRIDE = 100
LATE = 30
"""Most plays that may follow one period's end marker."""
NFLVERSE = (
    "play_id",
    "qtr",
    "quarter_end",
    "quarter_seconds_remaining",
    "play_type",
    "desc",
    "posteam",
    "defteam",
    "return_team",
    "touchdown",
    "td_team",
    "field_goal_result",
    "extra_point_result",
    "two_point_conv_result",
    "safety",
    "defensive_two_point_conv",
    "defensive_extra_point_conv",
    "timeout",
    "penalty",
    "drive",
    "down",
    "ydstogo",
    "yardline_100",
)
"""The nflverse play-by-play columns ``nflverse`` reads."""


def _seconds(text: str) -> float | None:
    """Read '7:06' or '15.2' as seconds left."""
    try:
        if ":" in text:
            minutes, seconds = text.split(":")
            return 60 * int(minutes) + float(seconds)
        return float(text)
    except ValueError:
        return None


class _Order:
    """Assign sequence numbers in file order, with periods opened and closed properly."""

    def __init__(self, event: EventKey, basis: str, keys: bool = False):
        self.event = event
        self.basis = basis
        self.keys = keys
        self.stamp: datetime | None = None
        """The source's own time for the row being read."""
        self.actions: list[Action] = []
        self.period = 0
        self.live = False
        self.over = False
        self._closed = 0
        self._late = 0

    def add(self, sequence, kind, period, at, *, name=None, **fields):
        if self.keys:
            # An inferred action is named for what it is: one start and one end per period.
            fields["key"] = f"{kind}-{period}" if name is None else str(name)
        self.actions.append(
            Action(
                event=self.event,
                sequence=sequence,
                kind=kind,
                period=period,
                available_at=at,
                basis=self.basis,
                effective_at=self.stamp,
                **fields,
            )
        )

    def enter(self, i, period, at):
        """Open a period before row ``i``, closing the one before it if nothing did."""
        if period <= self.period:
            return
        if self.live:
            self.add(STRIDE * i, "period_end", self.period, at, origin="inferred")
        self.add(STRIDE * i + 1, "period_start", period, at, origin="inferred")
        self.period, self.live = period, True

    def close(self, i, at, *, slot=50, **fields):
        """The period's end marker at row ``i``. A repeat is dropped."""
        if not self.live:
            return
        self.add(STRIDE * i + slot, "period_end", self.period, at, **fields)
        self.live, self._closed, self._late = False, STRIDE * i, 0

    def finish(self, i, at, **fields):
        """The end of the event at row ``i``. A repeat is dropped."""
        if self.over:
            return
        if self.live:
            self.close(i, at, slot=40, origin="inferred")
        self.add(STRIDE * i + 50, "end", self.period, at, **fields)
        self.over = True

    def place(self, i) -> int:
        """The sequence for row ``i``: its own, or just before a marker it trails."""
        if self.live:
            return STRIDE * i + 50
        if self._late >= LATE:
            raise ValueError(f"{self.event}: more than {LATE} plays after a period's end marker")
        self._late += 1
        return self._closed + 9 + self._late


def espn_basketball(
    summary: Mapping,
    event: EventKey,
    *,
    available: datetime | None = None,
    basis: str = "estimated",
    keys: bool = False,
) -> list[Action]:
    """Actions from an ESPN game summary's play list.

    Each play's wall-clock time is kept as ``effective_at`` and taken as an
    estimate of when it became available, unless ``available`` gives one
    time for the whole game. ``basis`` says how those times are known. The
    source has no period starts, so each is inferred before the period's
    first play. The per-play running score in the source is not used.

    With ``keys``, each action is keyed by the source's own play ID, so
    successive snapshots of one game can be matched play by play. An
    inferred action is keyed by its kind and period.
    """
    teams = summary["header"]["competitions"][0]["competitors"]
    sides = {team["team"]["id"]: team["homeAway"] for team in teams}
    order = _Order(event, basis, keys)
    for i, play in enumerate(summary["plays"]):
        kind = play["type"]["text"]
        stamp = play.get("wallclock")
        order.stamp = datetime.fromisoformat(stamp) if stamp else None
        at = order.stamp if available is None else available
        detail = {"type": kind, "id": play["id"]}
        if kind == "End Game":
            order.finish(i, at, detail=detail, name=play["id"])
            continue
        order.enter(i, play["period"]["number"], at)
        clock = _seconds(play["clock"]["displayValue"])
        if kind == "End Period":
            order.close(i, at, clock=clock, detail=detail, name=play["id"])
            continue
        side = sides.get(play.get("team", {}).get("id"))
        points = 0
        if play.get("scoringPlay") and side and play.get("scoreValue"):
            shared, points = "score", int(play["scoreValue"])
            detail["free_throw"] = kind.startswith("Free Throw")
            if detail["free_throw"] and "Technical" in kind:
                detail["technical"] = True
        elif play.get("shootingPlay"):
            shared = "attempt"
        elif "Turnover" in kind or kind == "Traveling":
            shared = "turnover"
        elif "Foul" in kind:
            shared = "foul"
        elif "Timeout" in kind or "Challenge" in kind:
            shared = "stoppage"
        elif kind == "Substitution":
            shared = "substitution"
        else:
            shared = "play"
        order.add(
            order.place(i),
            shared,
            order.period,
            at,
            clock=clock,
            side=side,
            points=points,
            actors=tuple(p["athlete"]["id"] for p in play.get("participants", ())),
            detail=detail,
            name=play["id"],
        )
    return sorted(order.actions, key=lambda a: a.sequence)


def espn_board(summary: Mapping) -> dict | None:
    """The scoreboard in an ESPN summary's header, read apart from its play list.

    Each side's score, the period, the seconds left in it and the
    source's own word for where the game stands: ``pre``, ``in`` or
    ``post``. None while the header gives no score. A source updates
    this and its play list separately, so the two can disagree at one
    moment, and neither is corrected to the other.
    """
    game = summary["header"]["competitions"][0]
    scores = {team["homeAway"]: team.get("score") for team in game["competitors"]}
    if scores.get("home") in (None, "") or scores.get("away") in (None, ""):
        return None
    status = game.get("status", {})
    clock = status.get("displayClock")
    return {
        "home": int(scores["home"]),
        "away": int(scores["away"]),
        "period": status.get("period"),
        "clock": None if clock is None else _seconds(str(clock)),
        "state": status.get("type", {}).get("state"),
    }


def espn_cast(summary: Mapping) -> dict:
    """Who took part in an ESPN game summary: its two sides and each team's players.

    Returns ``starts``, the scheduled start, ``neutral``, whether the
    source calls the site neutral, ``sides``, the home and away team IDs,
    ``teams``, each team's ``short`` and full ``name`` by ID, and
    ``players``: one record per athlete in the box score with ``id``,
    ``name``, ``team``, ``starter``, ``played`` and ``minutes``. A few
    athletes are listed with no minutes and not marked as having sat
    out. The source does not say whether they played, so ``played`` is
    None for them, and ``minutes`` is None for anyone without a figure.
    Every ID is the source's own. Teams and
    athletes are numbered apart, so a team and an athlete can share a
    number: keep the two kinds apart when storing them.
    """
    game = summary["header"]["competitions"][0]
    sides = {team["homeAway"]: team["team"]["id"] for team in game["competitors"]}
    if set(sides) != set(SIDES) or sides["home"] == sides["away"]:
        raise ValueError("expected one home and one away side")
    teams = {
        team["team"]["id"]: {
            "short": team["team"].get("abbreviation"),
            "name": team["team"].get("displayName"),
        }
        for team in game["competitors"]
    }
    players = []
    for group in summary.get("boxscore", {}).get("players", ()):
        team = group["team"]["id"]
        if team not in teams:
            raise ValueError(f"the box score lists team {team}, which is not a side of the game")
        for table in group.get("statistics", ()):
            column = table["names"].index("MIN") if "MIN" in table.get("names", ()) else None
            for row in table.get("athletes", ()):
                stats = row.get("stats") or ()
                told = stats[column] if column is not None and len(stats) > column else ""
                minutes = int(told) if told.isdigit() else None
                played = False if row.get("didNotPlay") else (None if minutes is None else True)
                players.append(
                    {
                        "id": row["athlete"]["id"],
                        "name": row["athlete"].get("displayName"),
                        "team": team,
                        "starter": bool(row.get("starter")),
                        "played": played,
                        "minutes": None if played is False else minutes,
                    }
                )
    return {
        "starts": datetime.fromisoformat(game["date"].replace("Z", "+00:00")),
        "neutral": bool(game.get("neutralSite")),
        "sides": sides,
        "teams": teams,
        "players": players,
    }


WYSCOUT_PERIODS = ("1H", "2H", "E1", "E2", "P")
"""The match periods of the public soccer event data set, in order. ``P`` is the kicks."""
_GOAL, _OWN_GOAL = 101, 102
_CARDS = {1701: "red", 1702: "yellow", 1703: "second yellow"}


def wyscout_format(competition: Mapping, match: Mapping) -> SoccerRules:
    """The rules a match of the public soccer event data set was played by.

    Read from where the match was played and never from how it went: a
    league match and a cup's group match may end level, and a cup
    match outside the groups goes to extra time and then to kicks. The
    data set numbers a cup's group rounds from 1 and gives its other
    matches round 0.
    """
    if competition["format"] == "Domestic league" or match["gameweek"]:
        return SOCCER_RULES
    return soccer()


def _minute(minute: int, extra: bool) -> tuple[int, float, bool]:
    """Where a substitution's listed minute falls: its period, the second its minute
    begins, and whether the minute is a half's last, which also stands for added time."""
    if minute <= 45:
        return 1, 60.0 * max(minute - 1, 0), minute == 45
    if minute <= 90 or not extra:
        return 2, 60.0 * (minute - 46), minute >= 90
    if minute <= 105:
        return 3, 60.0 * (minute - 91), minute == 105
    return 4, 60.0 * (minute - 106), minute >= 120


def wyscout_soccer(
    match: Mapping,
    events: Iterable[Mapping],
    event: EventKey,
    *,
    rules: SoccerRules = SOCCER_RULES,
    available: datetime | None = None,
    basis: str = "estimated",
    keys: bool = False,
) -> list[Action]:
    """Actions from one match of the public soccer event data set, in file order.

    ``match`` is the match's own record and ``events`` its events.
    ``rules`` say how long each period is and which period the kicks
    are, so pass the match's own from ``wyscout_format``. A goal is a
    shot or a free kick tagged as one. An own goal counts for the other
    side and names the player who put it in. A kick from the mark is an
    attempt that says whether it was scored. A card is kept in the
    action's detail, and a red or second yellow says ``sent_off``. The
    goalkeeper's own record of a goal conceded is not a second goal.

    The clock is the seconds left of the period's set length, 0 through
    added time, and ``detail["second"]`` keeps the seconds played.

    The source has no period starts or ends and no end of the match.
    Each is inferred where the period changes, and the end only for a
    match the record says was played. Substitutions are not among the
    events. The match record lists each with its minute alone, so one
    is placed within that minute: after the last thing the player going
    off did in it, or at its start. A half's last minute also stands
    for its added time. ``detail["placed"]`` says so.

    The source records no time at which anything reached its readers.
    Nothing is made up for it: an action has a time of arrival only if
    ``available`` gives one for the whole match.
    """
    sides = {str(team): data["side"] for team, data in match["teamsData"].items()}
    if sorted(sides.values()) != ["away", "home"]:
        raise ValueError(f"{event}: a match has a home side and an away side")
    other = {"home": "away", "away": "home"}
    rows = list(events)
    period_of = dict(zip(WYSCOUT_PERIODS[:-1], range(1, len(WYSCOUT_PERIODS)), strict=True))
    kicks = rules.mark if rules.mark is not None else rules.last + 1
    periods = [
        kicks if row["matchPeriod"] == "P" else period_of[row["matchPeriod"]] for row in rows
    ]
    extra = any(2 < period <= rules.last for period in periods)
    # Each substitution gets the row it follows, or the row it comes before at a period's start.
    after: dict[int, list] = {}
    before: dict[int, list] = {}
    for team, data in match["teamsData"].items():
        listed = data.get("formation", {}).get("substitutions") or ()
        for change in listed if isinstance(listed, list) else ():
            period, begins, last = _minute(int(change["minute"]), extra)
            within = [i for i, found in enumerate(periods) if found == period]
            if not within:
                raise ValueError(f"{event}: a substitution in period {period}, which has no events")
            low, high = within[0], within[-1] + 1
            first = next((i for i in within if rows[i]["eventSec"] >= begins), high)
            until = float("inf") if last else begins + 60.0
            done = [
                i
                for i in range(first, high)
                if rows[i]["eventSec"] < until and rows[i]["playerId"] == change["playerOut"]
            ]
            place = done[-1] + 1 if done else first
            second = rows[done[-1]]["eventSec"] if done else begins
            made = dict(
                period=period,
                clock=max(rules.length(period) - second, 0.0),
                side=sides[str(team)],
                actors=(change["playerIn"], change["playerOut"]),
                detail={
                    "type": "Substitution",
                    "minute": int(change["minute"]),
                    "second": second,
                    "placed": "within its minute",
                },
                name=f"substitution-{change['playerIn']}-{change['playerOut']}",
            )
            if place == low:
                before.setdefault(place, []).append(made)
            else:
                after.setdefault(place - 1, []).append(made)
    order = _Order(event, basis, keys)
    at = available
    for i, row in enumerate(rows):
        period = periods[i]
        order.enter(i, period, at)
        for n, made in enumerate(before.get(i, ())):
            order.add(STRIDE * i + 10 + n, "substitution", at=at, **made)
        tags = {tag["id"] for tag in row["tags"]}
        side = sides.get(str(row["teamId"]))
        detail = {
            "type": row["eventName"],
            "subtype": row["subEventName"],
            "id": row["id"],
            "second": row["eventSec"],
        }
        for tag, card in _CARDS.items():
            if tag in tags:
                detail["card"] = card
                if card != "yellow":
                    detail["sent_off"] = True
        shot = row["eventName"] == "Shot" or row["subEventName"] in ("Free kick shot", "Penalty")
        goal = _GOAL in tags and row["eventName"] in ("Shot", "Free Kick")
        points = 0
        if period == kicks:
            shared = "attempt" if row["subEventName"] == "Penalty" else "play"
            if shared == "attempt":
                detail["scored"] = goal
        elif _OWN_GOAL in tags and side:
            shared, points, side = "score", 1, other[side]
            detail["own_goal"] = True
        elif goal and side:
            shared, points = "score", 1
        elif shot:
            shared = "attempt"
        elif row["eventName"] == "Foul":
            shared = "foul"
        elif row["eventName"] == "Offside":
            shared = "turnover"
        elif row["eventName"] == "Interruption":
            shared = "stoppage"
        else:
            shared = "play"
        order.add(
            order.place(i),
            shared,
            period,
            at,
            clock=None if period == kicks else max(rules.length(period) - row["eventSec"], 0.0),
            side=side,
            points=points,
            actors=(row["playerId"],) if row["playerId"] else (),
            detail=detail,
            name=row["id"],
        )
        for n, made in enumerate(after.get(i, ())):
            order.add(STRIDE * i + 60 + n, "substitution", at=at, **made)
    if rows and match.get("status") == "Played":
        order.finish(len(rows), at, origin="inferred")
    return sorted(order.actions, key=lambda a: a.sequence)


def wyscout_cast(match: Mapping) -> dict:
    """Who took part in a match of the public soccer event data set.

    The same shape as ``espn_cast``: when it started, its two sides,
    and each player with their team, whether they started and whether
    they played. A player on the bench played if a substitution brought
    them on. ``on`` and ``off`` are the listed minutes they came on and
    went off, None for one who started or stayed to the end.
    """
    sides, teams, players = {}, {}, []
    for team, data in match["teamsData"].items():
        sides[data["side"]] = str(team)
        teams[str(team)] = {"side": data["side"]}
        formation = data.get("formation") or {}
        listed = formation.get("substitutions") or ()
        listed = listed if isinstance(listed, list) else ()
        on = {str(c["playerIn"]): int(c["minute"]) for c in listed}
        off = {str(c["playerOut"]): int(c["minute"]) for c in listed}
        for starter, group in ((True, "lineup"), (False, "bench")):
            for player in formation.get(group) or ():
                id = str(player["playerId"])
                players.append(
                    {
                        "id": id,
                        "team": str(team),
                        "starter": starter,
                        "played": starter or id in on,
                        "on": on.get(id),
                        "off": off.get(id),
                    }
                )
    starts = datetime.strptime(match["dateutc"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
    return {"starts": starts, "sides": sides, "teams": teams, "players": players}


def _scores(row, sides):
    """Each score on one nflverse row, as (side, points)."""
    found = []
    offense, defense = sides.get(row["posteam"]), sides.get(row["defteam"])
    if row["touchdown"] == 1 and row["td_team"]:
        found.append((sides[row["td_team"]], 6))
    if row["field_goal_result"] == "made":
        found.append((offense, 3))
    if row["extra_point_result"] == "good":
        found.append((offense, 1))
    if row["two_point_conv_result"] == "success":
        found.append((offense, 2))
    if row["safety"] == 1:
        # A safety goes against whoever held the ball: the returner's team on a kick.
        held = sides.get(row["return_team"]) or offense
        found.append(("away" if held == "home" else "home", 2))
    if row["defensive_two_point_conv"] == 1:
        found.append((defense, 2))
    if row["defensive_extra_point_conv"] == 1:
        found.append((defense, 1))
    return found


def nflverse(
    rows: Iterable[Mapping],
    event: EventKey,
    *,
    home: str,
    away: str,
    available: datetime | None = None,
    basis: str = "estimated",
) -> list[Action]:
    """Actions from one game's nflverse play-by-play rows, in file order.

    Scores come from the scoring flags, not from the running totals. The
    source has no times of arrival, so ``available`` applies to the whole
    game, on the given ``basis``. Period starts are inferred, as is the end of the last period.
    Each action carries its drive in ``groups``.
    """
    sides = {home: "home", away: "away"}
    order = _Order(event, basis)
    for i, row in enumerate(rows):
        text = row["desc"] or ""
        detail = {"type": row["play_type"] or "marker", "id": int(row["play_id"])}
        if text.startswith("END GAME"):
            order.finish(i, available, detail=detail)
            continue
        order.enter(i, int(row["qtr"]), available)
        clock = row["quarter_seconds_remaining"]
        clock = None if clock is None else float(clock)
        if row["quarter_end"] == 1:
            order.close(i, available, clock=clock, detail=detail)
            continue
        offense = sides.get(row["posteam"])
        if offense:
            detail["possession"] = offense
        for name, column in (
            ("down", "down"),
            ("distance", "ydstogo"),
            ("yardline", "yardline_100"),
        ):
            if row[column] is not None:
                detail[name] = int(row[column])
        shared = dict(
            clock=clock,
            detail=detail,
            groups={} if row["drive"] is None else {"drive": int(row["drive"])},
        )
        at = order.place(i)
        scores = _scores(row, sides)
        for j, (side, points) in enumerate(scores):
            order.add(at + j, "score", order.period, available, side=side, points=points, **shared)
        if scores:
            continue
        play = row["play_type"]
        if play in ("field_goal", "extra_point") or row["two_point_conv_result"] == "failure":
            kind = "attempt"
        elif row["penalty"] == 1 and play == "no_play":
            kind = "foul"
        elif play in (None, "no_play") or row["timeout"] == 1:
            kind = "stoppage"
        else:
            kind = "play"
        order.add(at, kind, order.period, available, side=offense, **shared)
    return sorted(order.actions, key=lambda a: a.sequence)


POINTS = {"S": True, "A": True, "R": False, "D": False}
"""Point letters: the server won it (S, or A for an ace) or lost it (R, or D for a double fault)."""


def tennis_points(
    text: str,
    event: EventKey,
    *,
    first: str,
    rules: TennisRules = TENNIS_RULES,
    available: datetime | None = None,
    every: timedelta = timedelta(0),
    basis: str = "estimated",
    keys: bool = False,
    strict: bool = False,
) -> list[Action]:
    """Actions from a match written point by point, from the server's side.

    Each letter is one point: ``S`` the server won it, ``R`` the receiver
    did, ``A`` an ace, ``D`` a double fault. ``first`` is the side that
    serves first. Who serves every later point follows from the rules, so
    the text never says. ``;`` may close a game, ``.`` a set and ``/``
    mark a change of serve inside a tiebreak. They are optional and
    checked: one that stands where the rules end no game, set or service
    turn, or that is written twice with no point between, raises
    ``ValueError``. Spaces are ignored.

    With ``strict`` every mark is required as well: a ``;`` after each
    game, a ``.`` after each set, where the ``;`` may be left out, and a
    ``/`` at each change of serve in a tiebreak. Only the end of the
    text needs none. Read a source that writes them all this way. A text
    that has lost a point or a mark is then refused, where the points
    alone could still be read as some other match.

    This is the notation of the public point-by-point archive of
    professional matches that ``pointbypoint_format`` reads the formats
    of, and the docs give the figures of a reading of it. An early end
    is not written in it: append an ``end`` action with its reason.

    ``available`` dates the first point and ``every`` each one after it.
    Without a time the actions carry none.
    """
    if first not in SIDES:
        raise ValueError("first is the side that serves first: home or away")
    state = rules.initial()
    actions, at = [], available
    marked, due = set(), None

    def reject(mark, i, why):
        raise ValueError(f"{mark!r} at position {i}: {why}")

    for i, mark in enumerate(text):
        if mark.isspace():
            continue
        if mark in ";./":
            last = actions[-1] if actions else None
            if mark in marked:
                reject(mark, i, "written twice with no point between")
            marked.add(mark)
            if mark == ";" and (last is None or any(state.extras["points"])):
                reject(mark, i, "no game has just ended")
            if mark == "." and (last is None or state.phase == "live"):
                reject(mark, i, "no set has just ended")
            if mark == "/":
                played = sum(state.extras["points"])
                if not state.extras["tiebreak"] or played % 2 == 0:
                    reject(mark, i, "the serve does not change here")
            continue
        if mark not in POINTS:
            reject(mark, i, "not a point or a separator")
        if rules.terminal(state):
            reject(mark, i, "the match has ended")
        if strict and due and due[0] not in marked:
            reject(mark, i, f"no {due[0]!r} before it, where {due[1]}")
        server = state.possession or first
        side = server if POINTS[mark] else SIDES[1 - SIDES.index(server)]
        detail = {"possession": server}
        if mark == "A":
            detail["ace"] = True
        elif mark == "D":
            detail["double_fault"] = True
        number = len(actions) + 1
        action = Action(
            event=event,
            sequence=10 * number,
            kind="score",
            period=state.period if state.phase == "live" else state.period + 1,
            side=side,
            points=1,
            detail=detail,
            available_at=at,
            basis=basis,
            key=f"p{number}" if keys else None,
        )
        state = rules.apply(state, action)
        actions.append(action)
        marked.clear()
        played = sum(state.extras["points"])
        if state.phase != "live":
            due = (".", "a set has ended")
        elif not played:
            due = (";", "a game has ended")
        elif state.extras["tiebreak"] and played % 2:
            due = ("/", "the serve changes")
        else:
            due = None
        if at is not None:
            at += every
    return actions


SLAM = re.compile(r"AustralianOpen|FrenchOpen|Wimbledon|USOpen")
CUP = re.compile(r"DavisCup|FedCup|FederationsCup")


def pointbypoint_format(tournament: str, tour: str, draw: str) -> TennisRules:
    """The scoring format of a match in the public point-by-point archive, from where it was played.

    The archive lists each match with its tournament, tour and draw, and
    its years run to early 2015. This reads the format from those alone,
    never from the points or the score: best of five sets in the main
    draw of a men's Grand Slam and in the Davis Cup, best of three
    elsewhere, and a deciding set played out with no tiebreak at the
    Australian Open, the French Open, Wimbledon, the Davis Cup and the
    Fed Cup, as their rules stood in those years. It knows nothing of
    later rule changes, and the archive files some matches under the
    wrong draw, which this cannot see.
    """
    slam, cup = SLAM.search(tournament), CUP.search(tournament)
    mens = tour == "ATP" and draw == "Main" and "Playoff" not in tournament
    five = mens and bool(slam or "DavisCup" in tournament)
    played_out = bool(cup or (slam and "USOpen" not in tournament))
    return tennis(5 if five else 3, **({"final": None} if played_out else {}))


def tennis_score(text: str) -> tuple[tuple[int, int, int | None], ...]:
    """A written score such as ``6-7(11) 6-1 7-6(3)``, set by set.

    Each set is the games of the side written first, the games of the
    other, and for a set that went to a tiebreak the points its loser
    won there, else None. Raises ``ValueError`` for anything else.
    """
    sets = []
    for part in text.split():
        found = re.fullmatch(r"(\d+)-(\d+)(?:\((\d+)\))?", part)
        if not found:
            raise ValueError(f"{part!r} is not a set score")
        sets.append((int(found[1]), int(found[2]), None if found[3] is None else int(found[3])))
    if not sets:
        raise ValueError("no set scores")
    return tuple(sets)


__all__ = [
    "NFLVERSE",
    "espn_basketball",
    "espn_cast",
    "nflverse",
    "pointbypoint_format",
    "tennis_points",
    "tennis_score",
    "wyscout_cast",
    "wyscout_format",
    "wyscout_soccer",
]
