"""What happened in past games, read from their actions by any sport's rules.

These are descriptions of history, not forecasts. Nothing here fits or
scores a model. Every figure comes from the derived state after each
action, so the same code serves any sport with event rules. Bound a
reading with ``until`` and it uses only the actions that had arrived by
then, and only the games those actions showed had ended.
"""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from functools import cached_property

from ..core import instant, stamp
from .future import EventKey
from .grammar import Action, SportRules, _passed, current
from .sports import Sport


def _sign(value: int) -> int:
    return (value > 0) - (value < 0)


@dataclass(frozen=True)
class Summary:
    """One game's scoring story. Leads and runs count the home side first."""

    event: EventKey
    finished: bool
    final: tuple[int, int]
    regulation: tuple[int, int] | None
    """The score when regulation ended, or None if the actions do not reach it."""
    periods: tuple[tuple[int, int], ...]
    scores: tuple[int, int]
    """Scoring actions by each side."""
    lead_changes: int
    """Times the lead passed from one side to the other."""
    ties: int
    """Times the score became level after the first score."""
    largest_lead: tuple[int, int]
    longest_run: tuple[int, int]
    """Most points each side scored without reply."""
    comeback: int
    """The largest deficit the winner faced. Zero without a winner."""
    led: tuple[float, float, float] | None
    """Regulation seconds with the home side ahead, the away side ahead and
    the score level. None when a score carries no clock."""
    skipped: int
    """Actions the rules did not allow, passed over."""
    worm: tuple[tuple[float, int, int, int], ...]
    """After each score: regulation seconds played, period, home, away.

    The time is the furthest the game had been shown to reach, so a score
    logged with an earlier clock than the action before it is placed there
    and the times never run backwards."""
    spans: tuple[float, ...]
    """Regulation seconds played when each regulation period ends."""
    won: int | None = None
    """The winner as the sport's rules name it: 1, -1 or 0. None reads it from the score."""
    early: str | None = None
    """How the event ended before running its course, such as ``retired``. None when it did not."""
    reached: float = 0.0
    """How far play got in the sport's own measure: regulation seconds, or periods completed."""

    @property
    def whole(self) -> bool:
        """Whether the event ran its course. One that ended early has no final score:
        ``final`` is then only the score where play stopped, and for an event that
        was never played it is nothing at all."""
        return self.early is None

    @property
    def winner(self) -> int:
        """1 for the home side, -1 for the away side, 0 for a draw, no result or an unfinished game."""
        if self.won is not None:
            return self.won
        return _sign(self.final[0] - self.final[1]) if self.finished else 0

    @property
    def overtime(self) -> bool:
        return len(self.periods) > len(self.spans)

    def at(self, elapsed: float) -> tuple[int, int]:
        """The score once that much regulation time had been played.

        This is the score ``scoreboard`` gives for the same moment. A score
        timed exactly at a moment inside a period counts. At a period
        boundary the score is the one the period ended with, so a score
        at the first instant of the next period, or in overtime, does not.
        """
        edge = elapsed in self.spans
        done = sum(span <= elapsed for span in self.spans)
        home = away = 0
        for played, period, h, a in self.worm:
            if played > elapsed or (played == elapsed and edge and period > done):
                break
            home, away = h, a
        return home, away

    def to_dict(self) -> dict:
        return {
            "event": list(self.event),
            "finished": self.finished,
            "winner": self.winner,
            "early": self.early,
            "final": list(self.final) if self.whole else None,
            "stopped_at": None if self.whole else list(self.final),
            "regulation": self.regulation and list(self.regulation),
            "periods": [list(p) for p in self.periods],
            "overtime": self.overtime,
            "scores": list(self.scores),
            "lead_changes": self.lead_changes,
            "ties": self.ties,
            "largest_lead": list(self.largest_lead),
            "longest_run": list(self.longest_run),
            "comeback": self.comeback,
            "led": self.led and list(self.led),
            "skipped": self.skipped,
        }


def summarize(
    rules: SportRules, actions: Iterable[Action], *, cutoff: datetime | None = None
) -> Summary:
    """One game's story from its actions as accepted at a cutoff.

    Pass any versions of the game's actions. Corrections that had arrived
    by the cutoff are applied. An action the rules do not allow is passed
    over and counted.
    """
    actions = list(actions)
    if not actions:
        raise ValueError("no actions to summarize")
    sport = rules.sport
    spans, played = [], 0.0
    for length in sport.periods:
        played += float(length)
        spans.append(played)
    state, skipped = rules.initial(), 0
    worm, timed = [], True
    counts = [0, 0]
    reach = 0.0
    regulation = None
    full = float(sport.regulation)
    for action in current(actions, cutoff):
        if rules.legal(state, action) is not None:
            skipped += 1
            continue
        board = (state.home, state.away)
        state = rules.apply(state, action)
        reach = max(reach, rules.elapsed(state))
        if action.kind == "score":
            counts[action.side != "home"] += 1
            timed = timed and action.clock is not None
            # In a sport scored in levels most points leave the score where it was.
            if (state.home, state.away) != board:
                worm.append((reach, state.period, state.home, state.away))
        if regulation is None and _passed(rules, state, full):
            regulation = (state.home, state.away)
    finished = rules.terminal(state)
    changes = ties = 0
    leads, runs, run = [0, 0], [0, 0], [0, 0]
    behind = [0, 0]
    leader = held = 0
    before = (0, 0)
    ahead = [0.0, 0.0, 0.0]
    clock = 0.0
    for at, _, home, away in worm:
        ahead[(2, 0, 1)[held]] += at - clock
        clock = at
        scorer = 0 if home > before[0] else 1
        run[scorer] += (home - before[0]) + (away - before[1])
        run[1 - scorer] = 0
        runs[scorer] = max(runs[scorer], run[scorer])
        lead = home - away
        leads[0], leads[1] = max(leads[0], lead), max(leads[1], -lead)
        behind[0], behind[1] = max(behind[0], -lead), max(behind[1], lead)
        now = _sign(lead)
        if now == 0 and held != 0:
            ties += 1
        if now != 0 and leader != 0 and now != leader:
            changes += 1
        if now != 0:
            leader = now
        held, before = now, (home, away)
    ahead[(2, 0, 1)[held]] += min(reach, spans[-1]) - clock
    final = (state.home, state.away)
    winner = {"home": 1, "away": -1, None: 0}[rules.winner(state)]
    early = None
    if finished and not rules.complete(state):
        early = str(state.extras.get("ended", "early"))
    return Summary(
        event=actions[0].event,
        finished=finished,
        final=final,
        regulation=regulation,
        periods=state.periods,
        scores=(counts[0], counts[1]),
        lead_changes=changes,
        ties=ties,
        largest_lead=(leads[0], leads[1]),
        longest_run=(runs[0], runs[1]),
        comeback=0 if winner == 0 else behind[winner < 0],
        led=(ahead[0], ahead[1], ahead[2]) if timed else None,
        skipped=skipped,
        worm=tuple(worm),
        spans=tuple(spans),
        won=winner,
        early=early,
        reached=reach,
    )


def _mean(values) -> float | None:
    values = list(values)
    return sum(values) / len(values) if values else None


@dataclass(frozen=True)
class History:
    """The finished games of one competition, and what they add up to."""

    sport: Sport
    until: datetime | None
    games: tuple[Summary, ...]
    unfinished: tuple[EventKey, ...]
    """Games the actions had not shown ending. They are left out of every figure."""
    origin: tuple[Mapping, ...] = ()
    """Where the games came from: one record per ledger view an engine read."""
    filters: tuple = ()
    """The conditions ``where`` has applied, in order."""
    unknown: int = 0
    """Games ``where`` left out because a condition could not judge them."""
    pool: int | None = None
    """Finished games before any ``where``. None when none was applied."""

    def __len__(self) -> int:
        return len(self.games)

    def where(self, *conditions) -> "History":
        """The games that meet every condition, as a history of their own.

        Build conditions from the fields in ``statseye.engine.past``, such as
        ``lead("halftime") >= 10``. A game a condition cannot judge, because
        it lacks the value, is left out and counted in ``unknown``.
        """
        from .past import _condition, settled

        tests = [settled(_condition(c), self.sport) for c in conditions]
        if not tests:
            raise ValueError("where needs at least one condition")
        judges = [test.bind(self.sport) for test in tests]
        kept, unknown = [], 0
        for game in self.games:
            held = [judge(game) for judge in judges]
            if False in held:
                continue
            if None in held:
                unknown += 1
                continue
            kept.append(game)
        return replace(
            self,
            games=tuple(kept),
            filters=(*self.filters, *tests),
            unknown=self.unknown + unknown,
            pool=len(self.games) if self.pool is None else self.pool,
        )

    def group_by(self, *fields):
        """Split the games by one or more fields, ready to ``describe``."""
        from .past import Groups

        return Groups(self, fields)

    def describe(self, *measures, level: float = 0.95):
        """Describe these games by rates and means, each with its size and interval.

        Pass measures from ``statseye.engine.past`` such as ``win_rate``, or
        fields: a number is described by its mean and a flag by its rate.
        The answer carries the question's definition and where the games
        came from. It describes the past and forecasts nothing.
        """
        from .past import _describe

        return _describe(self, (), measures, level)

    def values(self, field) -> list:
        """One field's value for each game, in order. None where a game lacks it."""
        read = field.bind(self.sport)
        return [read(game) for game in self.games]

    def count(self, name: str) -> Counter:
        """How often each value of one summary figure occurred, such as ``lead_changes``."""
        return Counter(getattr(game, name) for game in self.games)

    @cached_property
    def _totals(self) -> dict:
        # A game that ended early still has a winner. Its score and its story stop where
        # play did, so only games that ran their course enter the figures of whole games.
        every, games = self.games, [g for g in self.games if g.whole]
        timed = [g.led for g in games if g.led is not None]
        return {
            "games": len(every),
            "unfinished": len(self.unfinished),
            "ended_early": len(every) - len(games),
            "home_wins": sum(g.winner > 0 for g in every),
            "away_wins": sum(g.winner < 0 for g in every),
            "draws": sum(g.winner == 0 for g in games),
            "overtime": sum(g.overtime for g in games),
            "home_points": _mean(g.final[0] for g in games),
            "away_points": _mean(g.final[1] for g in games),
            "lead_changes": _mean(g.lead_changes for g in games),
            "ties": _mean(g.ties for g in games),
            "largest_lead": _mean(max(g.largest_lead) for g in games),
            "longest_run": _mean(max(g.longest_run) for g in games),
            "comeback": _mean(g.comeback for g in games if g.winner),
            "winner_trailed": sum(g.comeback > 0 for g in games),
            "share_led_home": _mean(t[0] / sum(t) for t in timed if sum(t)),
            "share_level": _mean(t[2] / sum(t) for t in timed if sum(t)),
            "skipped": sum(g.skipped for g in every),
        }

    def totals(self) -> dict:
        """Counts and per-game means across the finished games.

        A game that ended early counts among the games and for its winner,
        if it has one. The means are of games that ran their course.
        """
        return dict(self._totals)

    def by_period(self) -> list[tuple[float, float]]:
        """Mean points by each side in each regulation period."""
        regular = len(self.sport.periods)
        played = [g for g in self.games if g.whole and len(g.periods) >= regular]
        return [
            (_mean(g.periods[n][0] for g in played), _mean(g.periods[n][1] for g in played))
            for n in range(regular if played else 0)
        ]

    def standing(self, moment) -> dict[int, dict[str, int]]:
        """How games that stood at each lead at a moment of regulation went on to end.

        Keyed by the home side's lead at the moment. ``home``, ``away`` and
        ``level`` count the side ahead when regulation ended, and
        ``home_wins`` the games the home side won in the end. This is a
        count of the past. It carries no forecast and no uncertainty.
        """
        checkpoint = self.sport.checkpoint(moment)
        if checkpoint.pregame:
            raise ValueError("a standing needs a moment of play")
        table: dict[int, dict[str, int]] = {}
        for game in self.games:
            if game.regulation is None:
                continue
            home, away = game.at(checkpoint.elapsed)
            row = table.setdefault(
                home - away, {"games": 0, "home": 0, "away": 0, "level": 0, "home_wins": 0}
            )
            ended = _sign(game.regulation[0] - game.regulation[1])
            row["games"] += 1
            row[("level", "home", "away")[ended]] += 1
            row["home_wins"] += game.winner > 0
        return dict(sorted(table.items()))

    def table(self) -> list[dict]:
        """One row per finished game."""
        return [game.to_dict() for game in self.games]

    def to_dict(self) -> dict:
        return {
            "sport": self.sport.key,
            "until": stamp(self.until) if self.until else None,
            "totals": self.totals(),
            "by_period": [list(p) for p in self.by_period()],
            "unfinished": [list(e) for e in self.unfinished],
            "where": [test.name for test in self.filters],
            "unknown": self.unknown,
            "origin": [dict(o) for o in self.origin],
        }


def history(
    rules: SportRules,
    games: Iterable[Iterable[Action]] | Mapping[object, Iterable[Action]],
    *,
    until: datetime | None = None,
) -> History:
    """Summarize many games of one sport, each from any versions of its actions.

    With ``until``, only the actions that had arrived by then count, and
    every action needs a time of arrival.
    """
    bound = None if until is None else instant(until)
    lists = games.values() if isinstance(games, Mapping) else games
    done, open_ = [], []
    for actions in lists:
        actions = list(actions)
        if bound is not None:
            if any(a.available_at is None for a in actions):
                raise ValueError("a bounded history needs each action's time of arrival")
            actions = [a for a in actions if a.available_at <= bound]
        if not actions:
            continue
        summary = summarize(rules, actions)
        if summary.finished:
            done.append(summary)
        else:
            open_.append(summary.event)
    return History(
        sport=rules.sport,
        until=bound,
        games=tuple(sorted(done, key=lambda g: g.event)),
        unfinished=tuple(sorted(open_)),
    )


def join(*histories: History) -> History:
    """Several histories of one sport as one, such as a competition's seasons.

    Each must be whole, with no ``where`` applied, and no game may appear
    twice. The joined history is bounded by the latest of their bounds, or
    unbounded if any of them is.
    """
    if not histories:
        raise ValueError("join at least one history")
    sport = histories[0].sport
    if any(h.sport.key != sport.key for h in histories):
        raise ValueError("histories of different sports cannot be joined")
    if any(h.filters for h in histories):
        raise ValueError("join whole histories, then choose games with where")
    games = sorted((g for h in histories for g in h.games), key=lambda g: g.event)
    unfinished = sorted(e for h in histories for e in h.unfinished)
    events = [g.event for g in games] + unfinished
    if len(set(events)) != len(events):
        raise ValueError("the same game appears in more than one history")
    bounds = [h.until for h in histories]
    return History(
        sport=sport,
        until=None if None in bounds else max(bounds),
        games=tuple(games),
        unfinished=tuple(unfinished),
        origin=tuple(o for h in histories for o in h.origin),
    )


__all__ = ["History", "Summary", "history", "join", "summarize"]
