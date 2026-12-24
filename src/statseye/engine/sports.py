"""Sport rules the shared engine needs: structure of play, draws and named moments."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from numbers import Real
from types import MappingProxyType

from ..core import Snapshot


@dataclass(frozen=True, slots=True)
class Checkpoint:
    """A named moment at which a model can issue a forecast."""

    label: str
    elapsed: float | None = None
    """Progress in the sport's own measure: regulation seconds played, or sets
    completed in a sport without a clock. None means before the start."""

    @property
    def pregame(self) -> bool:
        return self.elapsed is None

    def __str__(self):
        return self.label


PREGAME = Checkpoint("pregame")


@dataclass(frozen=True, slots=True)
class GameState:
    """The scoreboard at one moment of regulation play.

    ``elapsed`` is in the sport's own measure of progress, like a
    checkpoint's.
    """

    elapsed: float
    home: int
    away: int
    extras: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self):
        if (
            isinstance(self.elapsed, bool)
            or not isinstance(self.elapsed, Real)
            or self.elapsed < 0
            or any(type(v) is not int or v < 0 for v in (self.home, self.away))
        ):
            raise ValueError("expected elapsed seconds and nonnegative integer scores")

    @property
    def lead(self) -> int:
        return self.home - self.away

    def to_dict(self) -> dict:
        return {
            "elapsed": self.elapsed,
            "home": self.home,
            "away": self.away,
            "extras": dict(self.extras),
        }


@dataclass(frozen=True, slots=True)
class Sport:
    """Shared vocabulary with sport-specific structure.

    ``lead_matters`` records whether conditioning the rest of a game on the
    current lead helped in walk-forward tests. It is a default for the in-play
    adapter and can be overridden per model.

    ``periods`` are lengths in seconds when the sport has a ``clock``.
    Without one, each period counts 1, so progress is the number of
    periods completed and the only moments are their ends. ``level`` says
    whether the score can be level when regulation ends. When it cannot,
    the score at the end names the winner.
    """

    key: str
    unit: str
    draws: bool
    periods: tuple[int, ...]
    period_code: str
    lead_matters: bool = False
    symmetric: bool = False
    concepts: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    clock: bool = True
    level: bool = True

    def __post_init__(self):
        if not self.clock and any(length != 1 for length in self.periods):
            raise ValueError("without a clock each period counts 1")
        if self.draws and not self.level:
            raise ValueError("a sport with draws can end level")

    @property
    def regulation(self) -> int:
        return sum(self.periods)

    @property
    def structure(self) -> tuple:
        """What rules, adapters and a registration must share to be of one format."""
        return self.key, self.periods, self.clock, self.draws, self.level

    @property
    def horizon(self) -> str:
        """What a forecast of the final score runs to."""
        return "regulation" if self.level else "event"

    def checkpoint(self, text: str | Checkpoint) -> Checkpoint:
        """Parse 'pregame', 'halftime', '4Q 02:00', 'end 3Q' or a soccer minute like 60'."""
        if isinstance(text, Checkpoint):
            return text
        raw = text.strip().lower()
        if raw in ("pregame", "pre-game", "before"):
            return PREGAME
        if not self.periods:
            raise ValueError(f"{self.key} has no game clock. Only 'pregame' is defined")
        if not self.clock:
            code = re.escape(self.period_code.lower())
            ended = re.fullmatch(rf"(?:end(?: of)?|after) (?:set (\d+)|{code}(\d+)|(\d+){code})", raw)
            n = int(ended[1] or ended[2] or ended[3]) if ended else 0
            if not 1 <= n <= len(self.periods):
                raise ValueError(
                    f"{self.key} has no game clock. Its moments are 'pregame' and the end "
                    f"of a period, 'end 1{self.period_code}' to "
                    f"'end {len(self.periods)}{self.period_code}', not {text!r}"
                )
            return self._at(float(n))
        if raw in ("halftime", "half-time", "ht"):
            if len(self.periods) % 2:
                raise ValueError(f"{self.key} has {len(self.periods)} periods and no halftime")
            return Checkpoint("halftime", float(sum(self.periods[: len(self.periods) // 2])))
        code = re.escape(self.period_code.lower())
        if m := re.fullmatch(rf"end(?: of)? (?:{code}(\d+)|(\d+){code})", raw):
            n = int(m[1] or m[2])
            if not 1 <= n <= len(self.periods):
                raise ValueError(f"{self.key} has no period {n}")
            return self._at(float(sum(self.periods[:n])))
        if m := re.fullmatch(rf"(?:{code}(\d+)|(\d+){code}) (\d{{1,2}}):(\d\d)", raw):
            n = int(m[1] or m[2])
            left = 60 * int(m[3]) + int(m[4])
            if not 1 <= n <= len(self.periods) or left > self.periods[n - 1] or int(m[4]) > 59:
                raise ValueError(f"no such moment in {self.key}: {text!r}")
            return self._at(float(sum(self.periods[:n]) - left))
        if m := re.fullmatch(r"(\d{1,3})'", raw):
            seconds = 60.0 * int(m[1])
            if seconds > self.regulation:
                raise ValueError(f"minute {m[1]} is beyond regulation in {self.key}")
            return self._at(seconds)
        raise ValueError(f"unrecognized moment for {self.key}: {text!r}")

    def _at(self, elapsed: float) -> Checkpoint:
        if not self.clock:
            return Checkpoint(f"end {int(elapsed)}{self.period_code}", elapsed)
        half = len(self.periods) // 2
        if not len(self.periods) % 2 and elapsed == sum(self.periods[:half]):
            return Checkpoint("halftime", elapsed)
        start = 0
        for n, length in enumerate(self.periods, 1):
            if elapsed <= start + length:
                left = int(start + length - elapsed)
                if self.period_code == "'":
                    return Checkpoint(f"{int(elapsed // 60)}'", elapsed)
                if left == 0:
                    return Checkpoint(f"end {n}{self.period_code}", elapsed)
                return Checkpoint(
                    f"{n}{self.period_code} {left // 60:02d}:{left % 60:02d}", elapsed
                )
            start += length
        raise ValueError("moment beyond regulation")

    def state(self, value: Mapping, participants) -> GameState:
        """Read a ``game_state`` fact. Scores are keyed by participant ID."""
        score = value.get("score")
        if not isinstance(score, Mapping) or set(score) != set(participants):
            raise ValueError("game_state needs one score per scheduled participant")
        if "elapsed" in value:
            elapsed = value["elapsed"]
        else:
            n, left = value.get("period"), value.get("seconds_left")
            if type(n) is not int or not 1 <= n <= len(self.periods) or not isinstance(left, Real):
                raise ValueError("game_state needs elapsed, or period and seconds_left")
            elapsed = sum(self.periods[:n]) - left
        extras = {k: v for k, v in value.items() if k not in ("score", "elapsed")}
        return GameState(float(elapsed), score[participants[0]], score[participants[1]], extras)


def _concepts(**kw):
    return MappingProxyType(kw)


BASKETBALL = Sport(
    "basketball",
    "points",
    draws=False,
    periods=(720, 720, 720, 720),
    period_code="Q",
    # W301-307: the lead improved remaining-score forecasts in the final two minutes.
    lead_matters=True,
    symmetric=True,
    concepts=_concepts(
        opportunity="possession",
        exposure="minutes",
        conversion="shot success",
        context="lineup",
        progress="game clock",
        outcome="points",
    ),
)

SOCCER = Sport(
    "soccer",
    "goals",
    draws=True,
    periods=(2700, 2700),
    period_code="'",
    # W308: conditioning a pooled score table on the halftime lead made forecasts worse.
    lead_matters=False,
    symmetric=False,
    concepts=_concepts(
        opportunity="attack",
        exposure="minutes",
        conversion="goal conversion",
        context="formation",
        progress="match clock",
        outcome="goals",
    ),
)


FOOTBALL = Sport(
    "american-football",
    "points",
    # A regular-season game level after overtime ends as a tie.
    draws=True,
    periods=(900, 900, 900, 900),
    period_code="Q",
    # Not tested for football. Remaining scoring is pooled across leads until it is.
    lead_matters=False,
    symmetric=True,
    concepts=_concepts(
        opportunity="drive",
        exposure="snaps",
        conversion="points per drive",
        context="down, distance and field position",
        progress="game clock",
        outcome="points",
    ),
)

TENNIS = Sport(
    "tennis",
    "sets",
    draws=False,
    # No clock: a match is as long as its points. Best of three sets, and its moments
    # are the ends of sets.
    periods=(1, 1, 1),
    period_code="S",
    # Not tested for tennis. Remaining sets are pooled across leads until it is.
    lead_matters=False,
    symmetric=True,
    concepts=_concepts(
        opportunity="service point",
        exposure="points played",
        conversion="point won",
        context="server and surface",
        progress="sets and games",
        outcome="sets",
    ),
    clock=False,
    level=False,
)
TENNIS_FIVE = replace(TENNIS, periods=(1, 1, 1, 1, 1))
"""Best of five sets."""


@dataclass(frozen=True, slots=True)
class Known:
    """Everything visible about one event at one instant."""

    snapshot: Snapshot
    schedule: Mapping | None
    state: GameState | None

    @property
    def cutoff(self) -> datetime:
        return self.snapshot.cutoff

    @property
    def participants(self) -> tuple[str, ...]:
        return tuple((self.schedule or {}).get("participants", ()))

    @property
    def snapshot_id(self) -> str:
        return self.snapshot.to_dict()["snapshot_id"]

    def facts(self, kind: str | None = None):
        return [f for f in self.snapshot.facts if kind is None or f.kind == kind]

    def latest(self, kind: str, subject: str = "_") -> dict | None:
        found = [f for f in self.snapshot.facts if f.kind == kind and f.subject == subject]
        return max(found, key=lambda f: f.available_at).data if found else None


STATE_KIND = "game_state"


def known(view, event_id: str, at: datetime, *, source: str, sport: Sport) -> Known:
    """Read the ledger as it stood at ``at``. Later facts and revisions stay hidden."""
    snap = view.snapshot(event_id, at)
    schedule = next(
        (f.data for f in snap.facts if f.kind == "schedule" and f.source == source), None
    )
    state = None
    if schedule and len(schedule.get("participants", ())) == 2:
        updates = [f for f in snap.facts if f.kind == STATE_KIND and f.source == source]
        if updates:
            newest = max(updates, key=lambda f: (f.available_at, f.revision))
            state = sport.state(newest.data, schedule["participants"])
    return Known(snap, schedule, state)


class _Feed:
    """One event's scoreboard as reported so far, reduced toward one moment."""

    __slots__ = ("participants", "last", "found", "missed")

    def __init__(self):
        self.participants = None
        self.clear()

    def clear(self):
        self.last = self.found = None
        self.missed = False

    def read(self, fact, target: Checkpoint, sport: Sport) -> None:
        if fact.withdrawn:
            # A withdrawal voids every score retained so far and any decision resting on
            # them. A forecast pinned before the withdrawal still sees the earlier decision.
            if fact.kind == "schedule":
                self.participants = None
            self.clear()
        elif fact.kind == "schedule":
            self.participants = fact.data.get("participants", self.participants)
        elif not (self.found or self.missed) and self.participants and len(self.participants) == 2:
            state = sport.state(fact.data, self.participants)
            if state.elapsed == target.elapsed:
                self.found = fact.available_at, state
            elif state.elapsed < target.elapsed:
                self.last = state
            elif self.last is None:
                # Play passed the moment before the feed showed any score for it.
                self.missed = True
            else:
                last = self.last
                self.found = (
                    fact.available_at,
                    GameState(target.elapsed, last.home, last.away, last.extras),
                )


def decisions(
    view, target: Checkpoint, until: datetime, *, source: str, sport: Sport, event_id=None
) -> dict[str, tuple[datetime, GameState]]:
    """When the feed first showed each event at or beyond a moment, and the score then.

    The score at the moment is the last update at or before it. It becomes
    known once the feed confirms that play has reached that moment. Later
    corrections leave that decision unchanged. A withdrawal voids it from the
    withdrawal onward. One pass covers every event in the view's scope, in
    decision order. A malformed update raises when one event was asked for
    and otherwise leaves that event out.
    """
    feeds: dict[str, _Feed] = {}
    broken = set()
    for fact in view.changes(until):
        if (
            fact.source != source
            or fact.kind not in ("schedule", STATE_KIND)
            or (event_id is not None and fact.event_id != event_id)
            or fact.event_id in broken
        ):
            continue
        try:
            feeds.setdefault(fact.event_id, _Feed()).read(fact, target, sport)
        except ValueError:
            if event_id is not None:
                raise
            broken.add(fact.event_id)
    found = {e: f.found for e, f in feeds.items() if f.found and e not in broken}
    return dict(sorted(found.items(), key=lambda row: (row[1][0], row[0])))


def reached(view, event_id: str, target: Checkpoint, until: datetime, *, source: str, sport: Sport):
    """One event's decision time and score at a moment, or None. See ``decisions``."""
    return decisions(view, target, until, source=source, sport=sport, event_id=event_id).get(
        event_id
    )
