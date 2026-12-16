"""How one event was collected from a live source, and what its times are worth.

A ledger of followed games holds more than their scores: when each
answer arrived, what it changed, and the source's own time for every
play. This reads that back for one event as a report. It is the
evidence for whether a forecast dated from this feed could have been
made when the ledger says, and it measures the source as much as the
collection.

    report = engine.feed_health("nba", "401910115", keep="follow-nba/kept")
    print(report)

Everything is counted from the ledger's facts, and from the follower's
poll log and kept answers when they are given. Nothing is asked of any
source, nothing is written, and no model is involved.
"""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from math import floor

from ..core import instant, stamp
from .future import EventKey
from .grammar import Action, SportRules, current, reduce, sighting
from .timing import TIMING, policy


def _quantile(ordered: Sequence[float], p: float) -> float:
    """A quantile by linear interpolation between the two nearest ranks."""
    at = p * (len(ordered) - 1)
    low = floor(at)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (at - low)


def spread(values: Iterable[float]) -> dict | None:
    """Count, least, median, 95th percentile and most of some seconds. None for none."""
    ordered = sorted(values)
    if not ordered:
        return None
    return {
        "n": len(ordered),
        "min": ordered[0],
        "median": _quantile(ordered, 0.5),
        "p95": _quantile(ordered, 0.95),
        "max": ordered[-1],
    }


def changes(versions: Iterable[Action]) -> list[tuple[datetime, str, Action]]:
    """What each stored version did, in order of arrival: inserted, corrected, moved or withdrawn.

    Counted as an intake counts a snapshot: a version after a withdrawal
    is an insertion again, and one that differs only in its place is a
    move.
    """
    by_action: dict[str, list[Action]] = {}
    for version in versions:
        by_action.setdefault(version.id, []).append(version)
    found = []
    for held in by_action.values():
        before = None
        for version in sorted(held, key=lambda a: a.revision):
            if version.withdrawn:
                did = "withdrawn"
            elif before is None or before.withdrawn:
                did = "inserted"
            elif (
                before._content() == version._content()
                and before.effective_at == version.effective_at
            ):
                did = "moved"
            else:
                did = "corrected"
            found.append((version.available_at, did, version))
            before = version
    return sorted(found, key=lambda row: (row[0], row[2].sequence, row[2].id))


def _sign(value: int) -> int:
    return (value > 0) - (value < 0)


@dataclass(frozen=True)
class FeedHealth:
    """One event's collection, as plain figures. Times are receipts unless named otherwise.

    - ``collection``: the ``first`` and ``last`` receipt and the number
      of ``snapshots`` taken, or of arrivals when the ledger holds no
      record of snapshots.
    - ``backlog``: what the first receipt already showed: its ``actions``
      and how far into the event they went, as ``elapsed`` seconds of
      play, the ``period`` and the score. An event followed from before
      its start has none.
    - ``polls``: the polls ``asked``, those ``known`` to have come to
      something by the time reported on, ``by_status``, and the share of
      the known that ``failed``. One asked by then whose answer had not
      arrived is ``in_flight``, and nothing else is said of it. One that
      failed at a time nobody wrote down is ``untimed``. None without a
      poll log.
    - ``gaps``: seconds between one receipt and the next, from the last
      one before play was first shown on.
    - ``waiting``: the same before play was first shown, when there was
      nothing yet to miss. None when nothing was received then.
    - ``delays``: seconds from the source's own time for a play to its
      first receipt, over plays first received after the backlog that
      the source reported and stamped. It holds the source's delay in
      publishing, the error of its stamps, the wait for the next poll
      and the network, and cannot say when the play happened.
      ``ahead`` counts plays stamped later than they were received.
    - ``changes``: insertions, corrections, moves and withdrawals after
      the first receipt.
    - ``scoreboard``: at each receipt, the score the actions give
      against the source's own scoreboard, where the ledger holds one.
      ``leader`` counts receipts where the two named a different leader,
      or one a tie and the other not. None without a scoreboard.
    - ``moments``: how the feed came to show each moment. See
      ``Sighting``.
    - ``final``: when the actions ``first`` showed the event over and the
      score then, when the list last changed (``settled``), the changes
      after the first showing, whether the score was ``revised``, and
      for how many seconds the feed was ``watched`` after it.
      None for an event not shown over.
    - ``reconstruction``: each kept answer reduced on its own and
      compared with what the ledger held at that receipt. None without
      the answers.
    - ``faithful``: the moments a forecast could have been made at in
      time. ``reasons`` says why each other moment is not one.
    """

    event: EventKey
    until: datetime
    basis: str
    collection: Mapping
    backlog: Mapping
    gaps: Mapping | None
    delays: Mapping | None
    changes: Mapping[str, int]
    moments: Mapping[str, Mapping]
    illegal: int
    faithful: tuple[str, ...]
    reasons: Mapping[str, str]
    polls: Mapping | None = None
    scoreboard: Mapping | None = None
    final: Mapping | None = None
    reconstruction: Mapping | None = None
    waiting: Mapping | None = None
    late: float = TIMING.late
    notes: tuple[str, ...] = field(default=())

    def to_dict(self) -> dict:
        def plain(value):
            if isinstance(value, datetime):
                return stamp(value)
            if isinstance(value, Mapping):
                return {k: plain(v) for k, v in value.items()}
            if isinstance(value, (list, tuple)):
                return [plain(v) for v in value]
            return value

        body = {name: plain(getattr(self, name)) for name in self.__dataclass_fields__}
        body["event"] = list(self.event)
        return body

    def __str__(self):
        def secs(row, *names):
            return ", ".join(f"{name} {row[name]:.1f}" for name in names) + " s"

        c, b = self.collection, self.backlog
        lines = [
            f"{self.event} by {stamp(self.until)}",
            f"  collected {stamp(c['first'])} to {stamp(c['last'])}: {c['snapshots']} "
            f"{'snapshots' if c['recorded'] else 'arrivals'}, times {self.basis}",
        ]
        if not b["actions"]:
            lines.append("  backlog: none, followed from before the first action")
        elif not b["elapsed"]:
            lines.append(
                f"  backlog: none, the first answer held {b['actions']} actions and no play had run"
            )
        else:
            lines.append(
                f"  backlog: {b['actions']} actions already there, {b['elapsed']:.0f} s of play "
                f"into period {b['period']} at {b['home']}-{b['away']}"
            )
        if self.polls is not None:
            p = self.polls
            what = ", ".join(f"{n} {name}" for name, n in p["by_status"].items())
            for name in ("in_flight", "untimed"):
                if p[name]:
                    what += f", {p[name]} {name.replace('_', ' ')}"
            lines.append(f"  polls: {p['asked']} asked ({what}), {p['failed']:.1%} failed")
        if self.waiting is not None:
            lines.append(f"  waiting for the start: {secs(self.waiting, 'median', 'p95', 'max')}")
        if self.gaps is not None:
            lines.append(f"  gaps between receipts: {secs(self.gaps, 'median', 'p95', 'max')}")
        if self.delays is not None:
            d = self.delays
            lines.append(
                f"  delay from the source's time to receipt, {d['n']} plays: "
                f"{secs(d, 'min', 'median', 'p95', 'max')}"
                + (f", {d['ahead']} stamped ahead" if d["ahead"] else "")
            )
        lines.append(
            "  after the first receipt: " + ", ".join(f"{n} {k}" for k, n in self.changes.items())
        )
        if self.scoreboard is not None:
            s = self.scoreboard
            lines.append(
                f"  scoreboard against actions at {s['compared']} receipts: {s['agree']} agree, "
                f"{s['disagree']} disagree ({s['board_ahead']} scoreboard ahead, "
                f"{s['actions_ahead']} actions ahead), {s['leader']} with a different leader or tie"
            )
        for label, row in self.moments.items():
            if row["quality"] is None:
                lines.append(f"  {label}: not shown")
                continue
            text = f"  {label}: {row['quality']}"
            if row.get("at") is not None:
                text += f" at {stamp(row['at'])}, {row['home']}-{row['away']}"
            if row.get("lag") is not None:
                text += f", {row['lag']:.1f} s after the source's time"
            if row.get("waited") is not None:
                text += f", {row['waited']:.1f} s after the receipt before"
            lines.append(text)
        if self.final is not None:
            f = self.final
            lines.append(
                f"  over at {stamp(f['first'])} {f['first_score'][0]}-{f['first_score'][1]}, "
                f"last change {stamp(f['settled'])}, {f['changes_after']} changes after, "
                f"score {'revised to ' + '-'.join(map(str, f['score'])) if f['revised'] else 'unchanged'}"
                f", watched {f['watched']:.0f} s after"
            )
        else:
            lines.append("  not shown over")
        if self.illegal:
            lines.append(f"  {self.illegal} actions the rules do not allow")
        if self.reconstruction is not None:
            r = self.reconstruction
            lines.append(
                f"  kept answers: {r['answers']} read ({r['distinct']} distinct), "
                f"{r['checksum']} failed their checksum, {r['unreadable']} unreadable, "
                f"{r['disagree']} disagree with the ledger"
            )
        lines.append("  timing-faithful: " + (", ".join(self.faithful) or "none"))
        lines += [f"    {label}: {why}" for label, why in self.reasons.items()]
        lines += [f"  note: {note}" for note in self.notes]
        return "\n".join(lines)


WHY = {
    "backlog": "already passed when collection began",
    "delayed": "shown more than {late:g} s behind",
    "hindsight": "first shown together with the result",
    "unavailable": "its times are not receipts, or the actions cannot place it",
    None: "not shown",
}


def feed_health(
    rules: SportRules,
    versions: Iterable[Action],
    *,
    moments: Sequence = (),
    snapshots: Sequence[datetime] | None = None,
    boards: Sequence[tuple[datetime, Mapping | None]] = (),
    polls: Sequence[Mapping] | None = None,
    read: Callable[[Mapping], Sequence[Action]] | None = None,
    until: datetime | None = None,
    late: float | None = None,
) -> FeedHealth:
    """Report on one event from every version of its actions.

    ``snapshots`` are the receipt times of each snapshot taken for it,
    whether or not it changed anything, as an intake records them.
    ``boards`` are the source's own scoreboards with their receipt
    times, each a mapping with ``home`` and ``away``, or None from when
    it was withdrawn. ``polls`` are the
    lines of a follower's poll log for the event, and ``read`` turns one
    of those lines into the actions of the answer it names, raising
    ``ValueError`` when the kept bytes are not what they are named for.
    ``until`` bounds everything by when it was received: of a poll whose
    answer had not arrived by then, only that it was asked is known.
    ``late`` is the most seconds a moment's showing may trail and still
    count as observed, as the default ``Timing`` has it when left out.
    """
    late = policy(TIMING, late).late
    bound = None if until is None else instant(until)
    versions = [v for v in versions if bound is None or v.available_at <= bound]
    if not versions:
        raise ValueError("no actions to report on")
    if len({v.event for v in versions}) > 1:
        raise ValueError("actions from more than one event")
    if any(v.available_at is None for v in versions):
        raise ValueError("an action without an availability time cannot be placed in time")
    event = versions[0].event
    bases = {v.basis for v in versions}
    basis = bases.pop() if len(bases) == 1 else "mixed"
    arrivals = sorted({v.available_at for v in versions})
    record = {instant(t) for t in snapshots or ()}
    record = {t for t in record if bound is None or t <= bound}
    recorded = bool(record)
    # An action that arrived was received, whether or not a record was kept of it.
    receipts = sorted(record.union(arrivals))
    notes = []
    if basis != "recorded":
        notes.append(
            "the times are not receipts, so the delays and gaps describe the source's "
            "stamps and say nothing of a collection"
        )

    # Where the event stood at each receipt, by the actions alone.
    states = {t: reduce(rules, current(versions, t), strict=False) for t in receipts}
    last = states[receipts[-1]]
    first = states[receipts[0]]
    started = [v for v in versions if v.available_at <= receipts[0] and not v.withdrawn]
    backlog = {
        "actions": len(started),
        "elapsed": float(rules.elapsed(first)),
        "period": first.period,
        "home": first.home,
        "away": first.away,
    }

    did = changes(versions)
    after = Counter(what for at, what, _ in did if at > receipts[0])
    counted = {name: after[name] for name in ("inserted", "corrected", "moved", "withdrawn")}

    firsts: dict[str, Action] = {}
    for _, what, version in did:
        if what == "inserted":
            firsts.setdefault(version.id, version)
    waits = [
        (v.available_at - v.effective_at).total_seconds()
        for v in firsts.values()
        if v.available_at > receipts[0] and v.origin == "observed" and v.effective_at is not None
    ]
    delays = spread(waits) if basis == "recorded" else None
    if delays is not None:
        delays["ahead"] = sum(w < 0 for w in waits)

    told, known = None, []
    arrived = receipts
    if polls is not None:
        polls = [p for p in polls if bound is None or _when(p["asked"]) <= bound]
        flying = untimed = 0
        for poll in polls:
            done = poll.get("received", poll.get("completed"))
            if bound is None or (done is not None and _when(done) <= bound):
                known.append(poll)
            elif done is None:
                untimed += 1
            else:
                flying += 1
        by_status = Counter(p["status"] for p in known)
        told = {
            "asked": len(polls),
            "known": len(known),
            "in_flight": flying,
            "untimed": untimed,
            "by_status": dict(by_status),
            "failed": by_status["failed"] / len(known) if known else 0.0,
            "first": _when(polls[0]["asked"]) if polls else None,
            "last": _when(polls[-1]["asked"]) if polls else None,
        }
        # An answer that arrived was a look at the source, whatever was done with it.
        arrived = sorted(_when(p["received"]) for p in known if "received" in p) or receipts
    # Until play was first shown there was nothing to miss, so that wait is no gap.
    began = next((t for t in receipts if states[t].phase != "pregame"), None)
    spans = [(a, (b - a).total_seconds(), b) for a, b in zip(arrived, arrived[1:], strict=False)]
    played = [(a, s) for a, s, b in spans if began is not None and b >= began]
    waiting = spread(s for _, s, b in spans if began is None or b < began)
    gaps = spread(s for _, s in played)
    if gaps is not None:
        gaps["longest_from"] = max(played, key=lambda span: span[1])[0]

    board = None
    shown = sorted(
        ((instant(t), None if b is None else dict(b)) for t, b in boards), key=lambda row: row[0]
    )
    if shown:
        board = dict(compared=0, agree=0, disagree=0, leader=0, board_ahead=0, actions_ahead=0)
        widest, i, held = None, 0, None
        for t in receipts:
            while i < len(shown) and shown[i][0] <= t:
                held, i = shown[i][1], i + 1
            if held is None:
                continue
            state = states[t]
            ours, theirs = (state.home, state.away), (int(held["home"]), int(held["away"]))
            board["compared"] += 1
            if ours == theirs:
                board["agree"] += 1
                continue
            board["disagree"] += 1
            apart = sum(theirs) - sum(ours)
            board["board_ahead" if apart > 0 else "actions_ahead"] += apart != 0
            different = _sign(ours[0] - ours[1]) != _sign(theirs[0] - theirs[1])
            board["leader"] += different
            size = (different, abs(theirs[0] - ours[0]) + abs(theirs[1] - ours[1]))
            if widest is None or size > widest[0]:
                widest = (size, {"at": t, "actions": list(ours), "scoreboard": list(theirs)})
        board["widest"] = None if widest is None else widest[1]

    seen = {}
    for label in moments:
        name = str(rules.sport.checkpoint(label))
        found = sighting(rules, versions, label, receipts=record or None, late=late)
        if found is None:
            seen[name] = {"quality": None}
            continue
        row = {"quality": found.quality}
        if found.moment is not None:
            row.update(
                at=found.moment.at, home=found.moment.state.home, away=found.moment.state.away
            )
        row.update(before=found.before, waited=found.waited, lag=found.lag)
        seen[name] = row
    faithful = tuple(label for label, row in seen.items() if row["quality"] == "observed")
    reasons = {
        label: WHY[row["quality"]].format(late=late)
        for label, row in seen.items()
        if row["quality"] != "observed"
    }

    final = None
    over = next((t for t in receipts if rules.terminal(states[t])), None)
    if over is not None:
        then = states[over]
        final = {
            "first": over,
            "first_score": [then.home, then.away],
            "settled": arrivals[-1],
            "changes_after": sum(at > over for at, _, _ in did),
            "score": [last.home, last.away],
            "revised": (then.home, then.away) != (last.home, last.away),
            "watched": (arrived[-1] - over).total_seconds(),
        }

    rebuilt = None
    if read is not None:
        if polls is None:
            raise ValueError("read turns poll lines into actions. Pass polls with it")
        rebuilt = dict(answers=0, distinct=0, checksum=0, unreadable=0, disagree=0)
        named = set()
        for line in known:
            if line["status"] != "taken":
                continue
            rebuilt["answers"] += 1
            named.add(line["sha256"])
            try:
                alone = reduce(rules, current(read(line)), strict=False)
            except ValueError as error:
                bad = "checksum" if "not the bytes" in str(error) else "unreadable"
                rebuilt[bad] += 1
                continue
            except (KeyError, TypeError, IndexError, AttributeError):
                rebuilt["unreadable"] += 1
                continue
            held = states.get(_when(line["received"]))
            if held is None:
                held = reduce(rules, current(versions, _when(line["received"])), strict=False)
            same = (alone.home, alone.away, alone.periods, alone.phase) == (
                held.home,
                held.away,
                held.periods,
                held.phase,
            )
            rebuilt["disagree"] += not same
        rebuilt["distinct"] = len(named)

    return FeedHealth(
        event=event,
        until=receipts[-1] if bound is None else bound,
        basis=basis,
        collection={
            "first": receipts[0],
            "last": receipts[-1],
            "snapshots": len(record) if recorded else len(receipts),
            "recorded": recorded,
        },
        backlog=backlog,
        polls=told,
        gaps=gaps,
        waiting=waiting,
        delays=delays,
        changes=counted,
        scoreboard=board,
        moments=seen,
        final=final,
        reconstruction=rebuilt,
        illegal=last.skipped,
        faithful=faithful,
        reasons=reasons,
        late=late,
        notes=tuple(notes),
    )


def _when(text: str) -> datetime:
    return instant(datetime.fromisoformat(text.replace("Z", "+00:00")))


__all__ = ["FeedHealth", "changes", "feed_health", "spread"]
