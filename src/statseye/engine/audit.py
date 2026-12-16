"""What a competition's stored actions can support, game by game.

Read this before trusting a new source or archive. A game whose actions
break the rules, stop early or rebuild to the wrong score teaches a model
something false, and nothing downstream will say so.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from ..core import stamp
from .grammar import Action, Illegal, SportRules, current, scoreboard
from .grammar import first as first_shown
from .sports import Checkpoint

CHECKS = {
    "unread": "a stored action could not be read, and the event was not read while it stood",
    "illegal": "actions the sport's rules do not allow",
    "unfinished": "the actions stop before the event ends",
    "score": "the derived final score differs from the reference",
    "periods": "a derived period score differs from the reference",
    "late": "scores timed after their own period closed",
    "order": "actions timed before an earlier action",
    "hindsight": "moments of play first shown together with the result",
    "refused": "figures an in-play model could not hold",
    "excluded": "left out at registration",
}


def examine(
    rules: SportRules,
    versions: Iterable[Action],
    moments: Sequence = (),
    *,
    final: Sequence[int] | None = None,
    periods: Sequence[Sequence[int]] | None = None,
) -> dict[str, str]:
    """One game's findings, by check. Empty when nothing is wrong.

    Pass every version of the game's actions. ``final`` is a reference
    (home, away) score for the whole event and ``periods`` one such pair per
    period. The time checks need every action to carry a time of arrival,
    and take each action's first arrival, so a correction is not counted late.
    """
    versions = list(versions)
    held = current(versions)
    found = {}
    state, broken, first = rules.initial(), 0, None
    for action in held:
        reason = rules.legal(state, action)
        if reason is None:
            state = rules.apply(state, action)
            continue
        broken += 1
        first = first or f"{action.kind} at sequence {action.sequence}: {reason}"
    if broken:
        found["illegal"] = f"{broken} action(s), first {first}"
    if not rules.terminal(state):
        try:
            end = Checkpoint("regulation", float(rules.sport.regulation))
            ended = scoreboard(rules, held, end) is not None
        except (Illegal, ValueError):
            ended = False
        where = f"period {state.period}, {state.phase}" if state.period else state.phase
        found["unfinished"] = f"stops in {where}" + (", after regulation" if ended else "")
    if final is not None and (state.home, state.away) != tuple(final):
        found["score"] = f"derived {state.home}-{state.away}, reference {final[0]}-{final[1]}"
    if periods is not None:
        reference = tuple(tuple(p) for p in periods)
        if state.periods != reference:
            n = next(
                (
                    i
                    for i, (a, b) in enumerate(zip(state.periods, reference, strict=False))
                    if a != b
                ),
                min(len(state.periods), len(reference)),
            )
            ours = "-".join(map(str, state.periods[n])) if n < len(state.periods) else "none"
            theirs = "-".join(map(str, reference[n])) if n < len(reference) else "none"
            found["periods"] = f"period {n + 1}: derived {ours}, reference {theirs}"
    if all(a.available_at is not None for a in versions):
        # An action is timed by its first arrival. A later correction is not a late action.
        came: dict[str, datetime] = {}
        for action in versions:
            held_at = came.get(action.id)
            if held_at is None or action.available_at < held_at:
                came[action.id] = action.available_at
        closed = {a.period: came[a.id] for a in held if a.kind == "period_end"}
        late = sum(
            a.kind == "score" and a.period in closed and came[a.id] > closed[a.period] for a in held
        )
        if late:
            found["late"] = f"{late} score(s)"
        back, latest = 0, None
        for action in held:
            if latest is not None and came[action.id] < latest:
                back += 1
            else:
                latest = came[action.id]
        if back:
            found["order"] = f"{back} action(s)"
        hidden = [
            str(rules.sport.checkpoint(m)) for m in moments if first_shown(rules, versions, m)[1]
        ]
        if hidden:
            found["hindsight"] = ", ".join(hidden)
    return found


@dataclass(frozen=True)
class Audit:
    """An audit of one competition's actions as a ledger view held them.

    ``findings`` maps each check to the games it flagged and a short reason.
    ``checks`` lists the checks that ran: the score checks run only against
    a reference. ``bases`` counts action versions by how their time is known.
    """

    competition: str
    until: datetime
    games: int
    actions: int
    learned: int
    bases: Mapping[str, int]
    checks: tuple[str, ...]
    findings: Mapping[str, Mapping[str, str]]

    def summary(self) -> dict[str, int]:
        """Games flagged by each check that ran."""
        return {check: len(self.findings.get(check, {})) for check in self.checks}

    def flagged(self, *checks: str) -> list[str]:
        """Games with a finding in any of the named checks, or in any check at all."""
        unknown = set(checks) - set(CHECKS)
        if unknown:
            raise ValueError(f"unknown check {sorted(unknown)}. Checks: {list(CHECKS)}")
        chosen = checks or self.checks
        return sorted({e for check in chosen for e in self.findings.get(check, {})})

    def event(self, event_id: str) -> dict[str, str]:
        """One game's findings by check."""
        return {c: found[event_id] for c, found in self.findings.items() if event_id in found}

    def to_dict(self) -> dict:
        return {
            "competition": self.competition,
            "until": stamp(self.until),
            "games": self.games,
            "actions": self.actions,
            "learned": self.learned,
            "bases": dict(self.bases),
            "checks": {check: CHECKS[check] for check in self.checks},
            "findings": {c: dict(found) for c, found in self.findings.items()},
        }

    def __str__(self):
        lines = [
            f"{self.competition}: {self.games} games, {self.actions} action versions, "
            f"{self.learned} learned, {len(self.flagged())} flagged"
        ]
        for check, count in self.summary().items():
            lines.append(f"  {count:>6}  {check}: {CHECKS[check]}")
        return "\n".join(lines)


@dataclass(frozen=True)
class Coverage:
    """How much of a competition can be forecast and graded by a time.

    ``moments`` gives, for each moment some model forecasts from, the
    events ``reached`` (the feed showed them there), those shown only in
    ``hindsight``, those with a ``forecast``, and how many of these are
    ``graded`` or still ``pending`` a result. Counts that need event
    rules are None for a competition registered without them.

    ``timing`` says what those showings are worth: for each moment, the
    events reached and not in hindsight by how the feed came to show
    them, ``observed``, ``backlog``, ``delayed`` or ``unavailable``. See
    ``Sighting``. Only the observed ones are forecasts that could have
    been made in time.
    """

    competition: str
    until: datetime
    games: int | None
    finished: int | None
    excluded: int
    first: datetime | None
    last: datetime | None
    bases: Mapping[str, int]
    moments: Mapping[str, Mapping[str, int]]
    timing: Mapping[str, Mapping[str, int]] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "competition": self.competition,
            "until": stamp(self.until),
            "games": self.games,
            "finished": self.finished,
            "excluded": self.excluded,
            "first": self.first and stamp(self.first),
            "last": self.last and stamp(self.last),
            "bases": dict(self.bases),
            "moments": {m: dict(row) for m, row in self.moments.items()},
            "timing": {m: dict(row) for m, row in self.timing.items()},
        }

    def __str__(self):
        lines = [f"{self.competition} by {stamp(self.until)}"]
        if self.games is not None:
            lines.append(
                f"  {self.games} games with actions, {self.finished} finished, "
                f"{self.excluded} excluded"
            )
        for moment, row in self.moments.items():
            line = f"  {moment}: " + ", ".join(f"{n} {name}" for name, n in row.items())
            how = [f"{n} {name}" for name, n in self.timing.get(moment, {}).items() if n]
            lines.append(line + (f" ({', '.join(how)})" if how else ""))
        return "\n".join(lines)


__all__ = ["CHECKS", "Audit", "Coverage", "examine"]
