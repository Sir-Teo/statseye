"""Turn two public play-by-play formats into actions. Pure functions, no I/O.

Both sources list plays in file order, and that order is the sequence.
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

from collections.abc import Iterable, Mapping
from datetime import datetime

from .future import EventKey
from .grammar import Action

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


__all__ = ["NFLVERSE", "espn_basketball", "nflverse"]
