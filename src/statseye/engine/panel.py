"""What participants did over many games, as rates, spreads, windows and comparisons.

    panel = Panel.of({"2026": lines})                 # context.Line, one per game played
    jo = panel.where(participant="jo")
    jo.rate("pts", per="poss", scale=100)             # 100 x all points / all possessions
    jo.quantiles("pts", [0.25, 0.5, 0.75])
    jo.rolling("pts", window=10, per="poss", scale=100)
    panel.compare(starters, others, "pts", per="poss", scale=100)

Games of one team in one season are not independent of each other, and
neither are the games of one player. An interval here counts whole
clusters, not games: ``by`` says what repeats, and the width comes from
how much the clusters differ. With few clusters it is wide, and with one
there is none.

These are descriptions of games already played. Nothing is adjusted for
opponents, nobody is rated, and a difference between two groups is not a
cause or a forecast of one. No model reads them.
"""

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from itertools import combinations
from math import fsum, sqrt

from ..core import instant, stamp
from .past import LEVEL, _t

THIN = 10
"""With fewer clusters than this an interval is marked ``thin``: its level is only rough."""
REPEATS = ("team", "season")


@dataclass(frozen=True, slots=True)
class Entry:
    """One participant in one game."""

    participant: str
    team: str
    season: str
    event: str
    counts: Mapping[str, float]
    """What was counted, with ``seconds`` among them. A count a source lacks is absent."""
    starts: datetime | None = None
    started: bool | None = None


@dataclass(frozen=True, slots=True)
class Estimate:
    """A rate, a mean or a difference, and how far the clusters leave it open."""

    value: float | None
    n: int
    """Games that had what was needed."""
    missing: int
    """Games that did not."""
    clusters: Mapping[str, int] = field(default_factory=dict)
    """How many different teams, seasons or others they came from."""
    error: float | None = None
    low: float | None = None
    high: float | None = None
    why: str = ""
    """Why there is no interval, or no value."""

    @property
    def thin(self) -> bool:
        """Whether there are too few clusters for the interval's level to be trusted."""
        return bool(self.clusters) and min(self.clusters.values()) < THIN

    def to_dict(self) -> dict:
        return {
            "value": self.value,
            "n": self.n,
            "missing": self.missing,
            "clusters": dict(self.clusters),
            "error": self.error,
            "low": self.low,
            "high": self.high,
            "thin": self.thin,
            "why": self.why,
        }

    def __str__(self):
        if self.value is None:
            return f"none ({self.why})"
        open_ = f" ({self.why})" if self.low is None else f" {self.low:.4g} to {self.high:.4g}"
        held = ", ".join(f"{n} {name}s" for name, n in self.clusters.items())
        return f"{self.value:.4g}{open_}  n={self.n}, {held}{', thin' if self.thin else ''}"


@dataclass(frozen=True, slots=True)
class Window:
    """A participant's last few games, as they stood at one of them."""

    event: str
    starts: datetime
    n: int
    value: float | None
    """None until there are enough games, or while one of them lacks the count."""


def _counts(line) -> dict[str, float]:
    return dict(line.counts) | ({} if line.seconds is None else {"seconds": line.seconds})


def _key(entry: Entry, name: str):
    """What cluster a game is in. Teams are counted by name, through every season."""
    if name not in ("participant", "team", "season", "event"):
        raise ValueError(f"games repeat by participant, team, season or event, not {name!r}")
    return getattr(entry, name)


def _spread(pulls: Sequence[tuple[Entry, float]], by: Sequence[str]) -> tuple[float, dict]:
    """The variance of an estimate from how hard each cluster pulls on it.

    With several kinds of cluster the variance of each is added and that
    of their overlaps taken away, after Cameron, Gelbach and Miller (2011).
    Where that comes out below the largest single one, the largest stands.
    """
    sizes = {name: len({_key(e, name) for e, _ in pulls}) for name in by}
    total, alone = 0.0, []
    for k in range(1, len(by) + 1):
        for names in combinations(by, k):
            sums: dict[tuple, list[float]] = {}
            for entry, pull in pulls:
                sums.setdefault(tuple(_key(entry, n) for n in names), []).append(pull)
            g = len(sums)
            part = fsum(fsum(p) ** 2 for p in sums.values()) * (g / (g - 1) if g > 1 else 0.0)
            total += part if k % 2 else -part
            if k == 1:
                alone.append(part)
    return max(total, *alone), sizes


def _ratio(entries: Iterable[Entry], count: str, per: str | None, scale: float):
    """All of one count over all of another, and each game's pull on that."""
    held, missing = [], 0
    for e in entries:
        top, under = e.counts.get(count), 1.0 if per is None else e.counts.get(per)
        if top is None or under is None:
            missing += 1
        else:
            held.append((e, top, under))
    below = fsum(under for *_, under in held)
    if not held or below <= 0:
        return None, [], missing
    value = fsum(top for _, top, _ in held) / below
    pulls = [(e, scale * (top - value * under) / below) for e, top, under in held]
    return scale * value, pulls, missing


def _estimate(value, pulls, missing, by, level, why="nothing to count") -> Estimate:
    by = tuple(dict.fromkeys(by))
    if not by:
        raise ValueError("say what repeats: by=('team', 'season')")
    if value is None:
        return Estimate(None, 0, missing, why=why)
    variance, sizes = _spread(pulls, by)
    least = min(sizes, key=sizes.get)
    if sizes[least] < 2:
        return Estimate(value, len(pulls), missing, sizes, why=f"all of one {least}")
    error = sqrt(variance)
    half = _t(sizes[least] - 1, level) * error
    return Estimate(value, len(pulls), missing, sizes, error, value - half, value + half)


@dataclass(frozen=True, eq=False)
class Panel:
    """Participants' games, each once. Choose among them with ``where``."""

    entries: tuple[Entry, ...]
    idle: int = 0
    """Lines of no time played, which are left out of every figure."""
    cutoff: datetime | None = None
    late: int = 0
    """Lines that arrived after the cutoff, left out."""

    @classmethod
    def of(
        cls,
        seasons: Mapping[str, Iterable],
        *,
        cutoff=None,
        starts: Mapping[str, datetime] | None = None,
    ) -> "Panel":
        """A panel from each season's lines. ``starts`` says when each game began."""
        cutoff = None if cutoff is None else instant(cutoff)
        entries, seen, idle, late = [], set(), 0, 0
        for season, lines in seasons.items():
            for line in lines:
                if cutoff is not None and line.known_at > cutoff:
                    late += 1
                    continue
                key = (season, line.event, line.participant)
                if key in seen:
                    raise ValueError(f"{line.participant} has two lines for {line.event}")
                seen.add(key)
                if line.seconds == 0:
                    idle += 1
                    continue
                entries.append(
                    Entry(
                        line.participant, line.team, str(season), line.event,
                        _counts(line),
                        (starts or {}).get(line.event), line.started,
                    )
                )  # fmt: skip
        entries.sort(key=lambda e: (e.season, e.event, e.participant))
        return cls(tuple(entries), idle, cutoff, late)

    def __len__(self) -> int:
        return len(self.entries)

    def __iter__(self) -> Iterator[Entry]:
        return iter(self.entries)

    def where(self, test: Callable[[Entry], bool] | None = None, **same) -> "Panel":
        """The games for which a test holds, or with a participant, team, season or event."""
        chosen = [
            e
            for e in self.entries
            if (test is None or test(e)) and all(_key(e, k) == v for k, v in same.items())
        ]
        return Panel(tuple(chosen), self.idle, self.cutoff, self.late)

    def rate(
        self, count: str, *, per: str | None = None, scale: float = 1.0,
        by: Sequence[str] = REPEATS, level: float = LEVEL,
    ) -> Estimate:  # fmt: skip
        """All of a count over all of an exposure, so that a long game counts for more.

        Without ``per`` it is the mean for each game. A game that lacks
        either count is ``missing`` and in neither sum.
        """
        return _estimate(*_ratio(self.entries, count, per, scale), by, level)

    def _known(self, count: str, per: str | None, scale: float) -> list[float]:
        found = []
        for e in self.entries:
            top, under = e.counts.get(count), 1.0 if per is None else e.counts.get(per)
            if top is not None and under:
                found.append(scale * top / under)
        return found

    def distribution(
        self, count: str, *, per: str | None = None, scale: float = 1.0
    ) -> dict[float, int]:
        """How many games had each value."""
        values = self._known(count, per, scale)
        return {v: values.count(v) for v in sorted(set(values))}

    def quantiles(
        self, count: str, levels: Iterable[float], *, per: str | None = None, scale: float = 1.0
    ) -> list[float | None]:
        """Values that the given shares of games did not pass, between the nearest two games."""
        levels, ordered = list(levels), sorted(self._known(count, per, scale))
        if any(not 0 <= q <= 1 for q in levels):
            raise ValueError("a quantile is from 0 to 1")
        if not ordered:
            return [None] * len(levels)
        found = []
        for q in levels:
            at = q * (len(ordered) - 1)
            low = int(at)
            high = min(low + 1, len(ordered) - 1)
            found.append(ordered[low] + (at - low) * (ordered[high] - ordered[low]))
        return found

    def rolling(
        self, count: str, *, window: int, per: str | None = None, scale: float = 1.0,
        before: bool = False,
    ) -> list[Window]:  # fmt: skip
        """One participant's rate over their last ``window`` games, at each game they played.

        ``before`` leaves out the game itself, so that each value holds
        only what was over when it began. Windows run through a change
        of team or season. A game with no start time cannot be placed,
        and is refused.
        """
        if type(window) is not int or window < 1:
            raise ValueError("a window is a whole number of games above zero")
        who = {e.participant for e in self.entries}
        if len(who) > 1:
            raise ValueError("a window follows one participant. Choose one with where")
        if any(e.starts is None for e in self.entries):
            raise ValueError("a game has no start time. Give starts to Panel.of")
        held = sorted(self.entries, key=lambda e: (e.starts, e.event))
        found = []
        for i, e in enumerate(held):
            end = i if before else i + 1
            span = held[max(0, end - window) : end]
            value, pulls, missing = _ratio(span, count, per, scale)
            whole = len(span) == window and not missing
            found.append(Window(e.event, e.starts, len(pulls), value if whole else None))
        return found

    def cohorts(self, name: Callable[[Entry], object]) -> dict[object, "Panel"]:
        """The panel divided by whatever a function says of each game. None is left out."""
        held: dict[object, list[Entry]] = {}
        for e in self.entries:
            label = name(e)
            if label is not None:
                held.setdefault(label, []).append(e)
        return {
            k: Panel(tuple(v), self.idle, self.cutoff, self.late)
            for k, v in sorted(held.items(), key=lambda x: str(x[0]))
        }

    def compare(
        self, first: Callable[[Entry], bool], second: Callable[[Entry], bool], count: str, *,
        per: str | None = None, scale: float = 1.0, by: Sequence[str] = REPEATS,
        level: float = LEVEL,
    ) -> Estimate:  # fmt: skip
        """The first group's rate less the second's, by tests that no game may both pass.

        A cluster with games in both groups moves both rates, and the
        interval takes that into account.
        """
        sides = [e for e in self.entries if first(e)], [e for e in self.entries if second(e)]
        if any(second(e) for e in sides[0]):
            raise ValueError("a game is in both groups")
        (one, ours, lacks), (two, theirs, lack) = (_ratio(s, count, per, scale) for s in sides)
        if one is None or two is None:
            which = "first" if one is None else "second"
            return _estimate(None, [], lacks + lack, by, level, f"the {which} group has nothing")
        pulls = ours + [(e, -pull) for e, pull in theirs]
        return _estimate(one - two, pulls, lacks + lack, by, level)

    def table(
        self, name: Callable[[Entry], object], count: str, *, per: str | None = None,
        scale: float = 1.0, by: Sequence[str] = REPEATS, level: float = LEVEL,
    ) -> list[dict]:  # fmt: skip
        """Each cohort's rate as a row."""
        return [
            {
                "cohort": label,
                **part.rate(count, per=per, scale=scale, by=by, level=level).to_dict(),
            }
            for label, part in self.cohorts(name).items()
        ]

    def to_dict(self) -> dict:
        return {
            "kind": "description",
            "games": len(self),
            "participants": len({e.participant for e in self.entries}),
            "seasons": sorted({e.season for e in self.entries}),
            "idle": self.idle,
            "late": self.late,
            "cutoff": None if self.cutoff is None else stamp(self.cutoff),
        }


def sides(told, teams: Mapping[str, str], *, known_at, source: str, basis: str = "recorded"):
    """A line for each side of one game from its units, so teams can be read per possession.

    ``told`` is ``units(...)``. ``opportunities`` counts possessions,
    drives, sequences or service games, as the sport has them. It is left
    out of a game whose play list does not show how the ball changed
    hands throughout, which a panel then counts as missing.
    """
    from .context import Line

    if told.check():
        raise ValueError(f"{told.event.event_id}: its units do not add up")
    if not told.game.closed:
        raise ValueError(f"{told.event.event_id} is not over")
    found, rates = [], told.rates()
    played = told.game.exposure if told.measure == "seconds" else None
    for side in ("home", "away"):
        counts = {
            name: float(rates[side][name])
            for name in ("opportunities", "points", "attempts", "conversions", "held", "broken")
            if rates[side].get(name) is not None and not (told.faults and name == "opportunities")
        }
        found.append(
            Line(
                participant=teams[side], team=teams[side], event=told.event.event_id,
                seconds=played, known_at=known_at, source=source, basis=basis, counts=counts,
            )
        )  # fmt: skip
    return found


__all__ = ["Entry", "Estimate", "Panel", "Window", "sides"]
