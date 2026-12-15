"""Checks every adapter must pass before its forecasts can be trusted in a replay.

Three properties protect a historical forecast. A reading bounded at a time
must not change when information arrives later. An engine that grew step by
step must read the same as one rebuilt from scratch. A replay of many events
must return what asking about each event alone returns. A simulator has a
fourth: the same event, seed and draw count must return the same games.

Scores derived from actions have a check of their own, ``moments_hold``: a
derived score must be reproducible at the time it claims to have been
available. A league registered with event rules is taught from its actions,
so the first two checks also cover what its models learn from corrections,
including a correction a model has to refuse. ``own_game_hidden`` adds that
no forecast for an event may rest on that event's own later play.

These compare an engine with itself, so an adapter that is wrong the same
way everywhere, or that never answers, passes them. Keep known-answer tests
and expected forecast counts beside them.

The helpers compare complete readings and raise ``AssertionError`` naming
the first values that differ. Feed them facts from your own generator. See
tests/test_engine_conformance.py for generated soccer histories.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime

from ..core import Fact, instant, stamp
from .api import Engine
from .future import EventKey, Unsupported
from .grammar import FACT, Action, Illegal, decision, scoreboard
from .query import Event, Quantity

Build = Callable[[Sequence[Fact]], Engine]


def _answer(future, question):
    try:
        if isinstance(question, Event):
            return future.probability(question)
        return future.distribution(question).to_dict()
    except Unsupported as error:
        return f"unsupported: {type(error).__name__}"


def _described(future, questions) -> dict:
    p = future.provenance
    return {
        "event": list(p.event),
        "forecast_id": future.forecast_id,
        "as_of": stamp(p.as_of) if p.as_of else None,
        "checkpoint": p.checkpoint,
        "models": [list(m) for m in p.models],
        "answers": {q.label: _answer(future, q) for q in questions},
    }


def _fixed(read: dict) -> dict:
    """Turn one-shot iterables into lists, so several readings can share them."""
    return {
        name: list(value)
        if name in ("moments", "questions", "events") and value is not None
        else value
        for name, value in read.items()
    }


def reading(
    engine: Engine,
    key: str,
    cutoff: datetime,
    *,
    moments: Iterable[str] = ("pregame",),
    questions: Iterable[Event | Quantity] = (),
    events: Iterable | None = None,
    outcomes: Mapping | None = None,
) -> dict:
    """Everything a reader bounded at the cutoff can learn about one competition.

    For each moment: the events with a decision, each forecast's identity,
    decision time and answers, and the scorecard. Each event is asked about
    on its own. When the engine lists the events itself, the replay of all
    of them and its scorecard are read as well and must agree with the
    single answers, or ``AssertionError`` is raised.

    Pass ``events`` for an adapter that stores no list of its own. An event
    without a decision by the cutoff then reads as None.
    """
    cutoff = instant(cutoff)
    questions = list(questions)
    named = None if events is None else list(events)
    body = {}
    for moment in list(moments):
        listed = engine.events(key, moment, until=cutoff) if named is None else named
        forecasts, decided = {}, []
        for event in listed:
            try:
                future = engine.event(key, event).forecast(moment, at=cutoff)
            except Unsupported:
                forecasts[str(event)] = None
                continue
            decided.append(event)
            forecasts[str(event)] = _described(future, questions)
        record = {"forecasts": forecasts}
        if questions:
            card = engine.score(
                key, questions, as_of=moment, until=cutoff, events=decided, outcomes=outcomes
            )
            record["scores"] = card.summary()
        if named is None:
            # The replay of every event takes its own path through the engine.
            batch = engine.replay(key, as_of=moment, until=cutoff)
            record["replay"] = [_described(future, questions) for future in batch]
            _same(
                record["replay"],
                list(forecasts.values()),
                f"the {moment} replay and single forecasts disagree at {stamp(cutoff)}",
            )
            if questions:
                card = engine.score(key, questions, as_of=moment, until=cutoff, outcomes=outcomes)
                _same(
                    card.summary(),
                    record["scores"],
                    f"the {moment} scorecard differs when its events are listed at {stamp(cutoff)}",
                )
        body[moment] = record
    return body


def batch_replay(engine: Engine, key: str, cutoff: datetime, **read) -> dict:
    """Check that replaying every event equals asking about each one alone.

    Covers the forecasts and the scorecard, for each moment. ``reading``
    applies the same check, so the other helpers include it. Returns the
    reading.
    """
    if read.get("events") is not None:
        raise ValueError("the engine must list the events itself for this check")
    return reading(engine, key, cutoff, **read)


def differences(first, second, path: str = "reading") -> list[str]:
    """Where two readings differ, as readable paths. Values must match exactly."""
    if isinstance(first, Mapping) and isinstance(second, Mapping):
        found = []
        for name in sorted(first.keys() | second.keys(), key=str):
            if name not in first or name not in second:
                side = "second" if name not in first else "first"
                found.append(f"{path}[{name!r}] exists only in the {side}")
            else:
                found += differences(first[name], second[name], f"{path}[{name!r}]")
        return found
    if isinstance(first, list) and isinstance(second, list) and len(first) == len(second):
        found = []
        for i, (a, b) in enumerate(zip(first, second, strict=True)):
            found += differences(a, b, f"{path}[{i}]")
        return found
    return [] if first == second else [f"{path}: {first!r} != {second!r}"]


def _same(first, second, claim: str) -> None:
    found = differences(first, second)
    if found:
        shown = "\n  ".join(found[:8])
        raise AssertionError(f"{claim}. {len(found)} difference(s):\n  {shown}")


def temporal_invariance(
    build: Build, facts: Sequence[Fact], cutoff: datetime, *, key: str, **read
) -> dict:
    """Check that facts available after the cutoff leave a bounded reading unchanged.

    ``build`` turns a list of facts into a registered engine. It is called
    once with every fact and once with only those available at or before the
    cutoff. A fact counts by when it became available, not by the time it
    describes. Returns the reading.
    """
    cutoff = instant(cutoff)
    facts, read = list(facts), _fixed(read)
    early = [f for f in facts if f.available_at <= cutoff]
    cut = reading(build(early), key, cutoff, **read)
    full = reading(build(list(facts)), key, cutoff, **read)
    later = len(facts) - len(early)
    _same(cut, full, f"{later} fact(s) available after {stamp(cutoff)} changed the reading")
    return cut


def incremental_replay(
    grow: Callable[[Sequence[Fact]], Engine],
    build: Build,
    facts: Sequence[Fact],
    cutoffs: Iterable[datetime],
    *,
    key: str,
    **read,
) -> list[dict]:
    """Check that an engine grown step by step equals one rebuilt from scratch.

    ``grow`` receives only the facts that became available since the last
    step and returns an engine over everything fed so far. After the final
    step every earlier cutoff is read again from the grown engine. It must
    still return what was read at the time.
    """
    times = sorted({instant(t) for t in cutoffs})
    facts, read = list(facts), _fixed(read)
    readings, engine, last = [], None, None
    for at in times:
        new = [f for f in facts if f.available_at <= at and (last is None or f.available_at > last)]
        engine = grow(new)
        grown = reading(engine, key, at, **read)
        scratch = reading(build([f for f in facts if f.available_at <= at]), key, at, **read)
        _same(grown, scratch, f"the grown engine and a rebuild disagree at {stamp(at)}")
        readings.append(grown)
        last = at
    for at, before in zip(times, readings, strict=True):
        _same(before, reading(engine, key, at, **read), f"growth changed history at {stamp(at)}")
    return readings


def own_game_hidden(
    build: Build,
    facts: Sequence[Fact],
    cutoff: datetime,
    *,
    key: str,
    rules,
    source: str | None = None,
    **read,
) -> dict:
    """Check that no forecast for an event rests on what that event went on to do.

    Reads every fact at the cutoff. Then, for each event forecast from a
    moment of play, builds an engine whose ledger holds that event's actions
    only as far as the one that showed the moment, and asks again. The
    answers, the decision time and the model must be the same. A model
    taught the event's own result fails here, and so does a moment listed
    although the feed first showed it together with the result. ``source``
    names the action source when the ledger holds more than one. Returns
    the reading.
    """
    cutoff = instant(cutoff)
    facts, read = list(facts), _fixed(read)
    questions = read.get("questions") or []
    full = reading(build(list(facts)), key, cutoff, **read)
    kept = ("as_of", "checkpoint", "models", "answers")
    for moment, record in full.items():
        if rules.sport.checkpoint(moment).pregame:
            continue
        for before in record["forecasts"].values():
            if before is None:
                continue
            event = EventKey(*before["event"])
            own = {
                i: Action.of(f)
                for i, f in enumerate(facts)
                if f.kind == FACT
                and EventKey.of(f.scope, f.event_id) == event
                and (source is None or f.source == source)
            }
            arrived = [a for a in own.values() if a.available_at <= cutoff]
            shown = decision(rules, arrived, moment)
            if shown is None:
                raise AssertionError(f"{event} has a {moment} forecast the feed never showed")
            # The shortest run of the event's own actions that shows the same moment. An
            # action counts from the earliest place any version of it has held.
            low: dict[str, int] = {}
            for a in own.values():
                if not a.withdrawn:
                    low[a.id] = min(low.get(a.id, a.sequence), a.sequence)
            places = sorted({low[a.id] for a in arrived if a.id in low})
            through = next(
                s
                for s in places
                if decision(rules, [a for a in arrived if low.get(a.id, s) <= s], moment) == shown
            )
            hidden = {i for i, a in own.items() if low.get(a.id, through) > through}
            engine = build([f for i, f in enumerate(facts) if i not in hidden])
            try:
                again = _described(engine.event(key, event).forecast(moment, at=cutoff), questions)
            except Unsupported:
                again = None
            _same(
                {name: before[name] for name in kept},
                again and {name: again[name] for name in kept},
                f"the {moment} forecast for {event} changes when its own later play is hidden",
            )
    return full


def moments_hold(
    rules,
    actions: Iterable[Action],
    checkpoints: Iterable,
    cutoffs: Iterable[datetime | None] = (None,),
) -> dict:
    """Check that scores derived from actions are available when they say they are.

    For each moment and cutoff: a score from ``scoreboard`` must be derived
    again from the actions bounded at its own time, and that time must not
    be after the cutoff. The decision must be a score the feed showed at the
    decision's time, and must not change when the actions that arrived after
    the cutoff are taken away. A feed that breaks the rules at a cutoff has
    no score to check there. Returns the decisions found at the last cutoff.
    """
    actions = list(actions)
    found = {}
    for cutoff in cutoffs:
        early = [a for a in actions if cutoff is None or a.available_at <= instant(cutoff)]
        for checkpoint in checkpoints:
            label = f"{checkpoint} at {stamp(cutoff) if cutoff else 'the end'}"
            try:
                seen = scoreboard(rules, actions, checkpoint, cutoff=cutoff)
            except Illegal:
                seen = None
            if seen is not None and seen.at is not None:
                if cutoff is not None and seen.at > instant(cutoff):
                    raise AssertionError(f"the {label} score is dated after its cutoff")
                again = scoreboard(rules, actions, checkpoint, cutoff=seen.at)
                if again != seen:
                    raise AssertionError(
                        f"the {label} score is dated {stamp(seen.at)}, but the actions "
                        f"bounded then give {again}"
                    )
            first = decision(rules, actions, checkpoint, until=cutoff)
            if first != decision(rules, early, checkpoint):
                raise AssertionError(f"later actions moved the {label} decision")
            if first is not None and scoreboard(rules, actions, checkpoint, cutoff=first.at) != (
                first
            ):
                raise AssertionError(f"the feed did not show the {label} decision at its time")
            found[str(checkpoint)] = first
    return found


def _games(future) -> list[str]:
    return [block.fingerprint() for branch in future.branches for block in branch.blocks]


def seeded_reproducibility(
    engine: Engine,
    key: str,
    events: Iterable,
    *,
    draws: int,
    seed: int,
    moment: str = "pregame",
    questions: Iterable[Event | Quantity] = (),
    prefix: bool = False,
) -> dict:
    """Check that simulated games depend only on the event, the seed and the draw count.

    Each event is simulated twice in one order and once more in reverse,
    with other requests in between. All three must agree. Another seed must
    draw different games, and the forecast must record the seed and draw
    count it used. With ``prefix``, a simulation with twice the draws must
    begin with the same games, so precision can grow without redrawing.
    Returns each event's first simulation.
    """
    events, questions = list(events), list(questions)
    if not events:
        raise ValueError("name at least one event to simulate")

    def run(event, **how):
        return engine.event(key, event).simulate(moment, **{"draws": draws, "seed": seed, **how})

    first = {str(e): run(e) for e in events}
    seen = {name: _described(future, questions) for name, future in first.items()}
    for event in events:
        future = first[str(event)]
        used = future.provenance.simulation or {}
        if used.get("seed") != seed or used.get("draws") != draws:
            raise AssertionError(f"{event} does not record the seed and draw count it used: {used}")
        if not used.get("generator") or not used.get("sampling"):
            raise AssertionError(f"{event} does not name its generator and sampling method")
        other = run(event, seed=seed + 1)
        if _games(other) == _games(future):
            raise AssertionError(f"another seed drew the same games for {event}")
        if other.forecast_id == future.forecast_id:
            raise AssertionError(f"the forecast ID for {event} does not cover the seed")
        longer = run(event, draws=2 * draws) if prefix else None
        if longer is not None and longer.forecast_id == future.forecast_id:
            raise AssertionError(f"the forecast ID for {event} does not cover the draw count")
        if longer is not None:
            for branch, more in zip(future.branches, longer.branches, strict=True):
                for block, wider in zip(branch.blocks, more.blocks, strict=True):
                    for name, values in block.columns.items():
                        if not (wider.columns[name][: len(values)] == values).all():
                            raise AssertionError(
                                f"more draws changed the first {draws} games for {event}"
                            )
    again = {str(e): _described(run(e), questions) for e in events}
    _same(again, seen, "the same seed returned different games the second time")
    turned = {str(e): _described(run(e), questions) for e in reversed(events)}
    _same(turned, seen, "the same seed returned different games in another order")
    return seen


__all__ = [
    "batch_replay",
    "differences",
    "incremental_replay",
    "moments_hold",
    "own_game_hidden",
    "reading",
    "seeded_reproducibility",
    "temporal_invariance",
]
