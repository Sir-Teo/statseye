"""Adapters that present existing StatsEye models as queryable futures.

An adapter changes no model. It calls the frozen forecasting code, then lays
the published probabilities out as possible outcomes. Each adapter states the
moments it supports and the what-if changes its model can represent.
"""

from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from heapq import merge
from itertools import product
from typing import NamedTuple

import numpy as np

from ..core import canonical, digest, identifier, instant, stamp
from ..finish import tilted
from .future import Ambiguous, Block, Branch, EventKey, Future, Provenance, Unsupported
from .grammar import remainder, scoreboard, timed_final, timed_result, timeline
from .protocols import INTERFACE
from .query import RESULT, Key, Quantity
from .rules import default_rules
from .sports import PREGAME, Checkpoint, GameState, Known, Sport

HOME: Key = ("side", "home", "score")
AWAY: Key = ("side", "away", "score")


@dataclass(frozen=True, slots=True)
class Scenario:
    """A hypothetical change to what is known. Observations stay untouched."""

    unavailable: tuple[str, ...] = ()
    available: tuple[str, ...] = ()
    play_probability: Mapping[str, float] = field(default_factory=dict)
    minutes_limit: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "unavailable", tuple(identifier(p) for p in self.unavailable))
        object.__setattr__(self, "available", tuple(identifier(p) for p in self.available))
        named = [*self.unavailable, *self.available, *self.play_probability]
        if len(set(named)) != len(named):
            raise ValueError("a player appears in more than one availability change")
        if any(not 0 <= v <= 1 for v in self.play_probability.values()):
            raise ValueError("invalid play probability")
        if any(not v >= 0 for v in self.minutes_limit.values()):
            raise ValueError("invalid minutes limit")

    @property
    def used(self) -> frozenset[str]:
        return frozenset(k for k, v in self.to_dict().items() if v)

    def to_dict(self) -> dict:
        return {
            "unavailable": sorted(self.unavailable),
            "available": sorted(self.available),
            "play_probability": dict(sorted(self.play_probability.items())),
            "minutes_limit": dict(sorted(self.minutes_limit.items())),
        }


def _allow(adapter, scenario: Scenario | None):
    extra = (scenario.used if scenario else frozenset()) - adapter.interventions
    if extra:
        offered = ", ".join(sorted(adapter.interventions)) or "no scenarios"
        raise Unsupported(
            f"{adapter.name} cannot represent {', '.join(sorted(extra))}. It supports {offered}"
        )


def _pick(event, known, ids, missing: str) -> EventKey:
    """Resolve an event to its full key. An ID alone must name one event only."""
    if isinstance(event, EventKey):
        if event not in known:
            raise Unsupported(missing.format(event))
        return event
    found = ids.get(event, ())
    if not found:
        raise Unsupported(missing.format(event))
    if len(found) > 1:
        raise Ambiguous(
            f"{event} names {len(found)} events: {', '.join(map(str, found))}. "
            "Pass season= or an EventKey"
        )
    return found[0]


def _index(keys: Iterable[EventKey]) -> dict[str, list[EventKey]]:
    ids: dict[str, list[EventKey]] = {}
    for key in keys:
        ids.setdefault(key.event_id, []).append(key)
    return ids


def result_block(probabilities: Mapping[int, float], source: str) -> Block:
    """Result outcomes keyed -1 away, 0 draw, 1 home."""
    signs = sorted(probabilities)
    return Block({RESULT: signs}, [probabilities[s] for s in signs], source)


class NBAPregame:
    """The frozen ``nba-linear-v1`` pregame model at its trained lead time.

    One block holds the game result. Each player statistic is its own block,
    joined to an appearance indicator. The model has no joint forecast across
    players, statistics or the result, so questions spanning blocks need an
    explicit assumption.
    """

    interface = INTERFACE
    interventions = frozenset({"unavailable", "available", "play_probability"})

    def __init__(
        self,
        bundle: dict,
        lookup: Callable[[str], dict],
        *,
        game_model: str = "prior_prices",
        events: Iterable[str] = (),
        track: Mapping[str, Mapping] | None = None,
    ):
        from ..predict import MODEL, validate

        validate(bundle)
        if game_model not in bundle["games"]:
            raise ValueError(f"expected one of {sorted(bundle['games'])}")
        self.bundle = bundle
        self.name = MODEL
        self.game_model = game_model
        self.lead = timedelta(seconds=bundle["lead_seconds"])
        self._lookup = lookup
        self._events = tuple(events)
        self.track = dict(track or {})

    @classmethod
    def from_frames(cls, bundle: dict, rows: Iterable[dict], **kwargs):
        """Use stored feature frames, the fast path for repeated questions."""
        frames = {}
        for row in rows:
            key = EventKey("basketball", "nba", str(row["season"]), row["event_id"])
            if frames.setdefault(key, row) is not row:
                raise ValueError("more than one frame per event")
        ids = _index(frames)

        def lookup(event):
            return frames[_pick(event, frames, ids, "no stored pregame frame for {}")]

        return cls(bundle, lookup, events=frames, **kwargs)

    @classmethod
    def from_ledger(cls, db, bundle: dict, *, until: datetime, watermark=None, **kwargs):
        """Rebuild each frame from a pinned ledger, as ``nba-predict`` does."""
        from ..nba_features import frames

        pin = db.watermark if watermark is None else watermark
        lead = timedelta(seconds=bundle["lead_seconds"])

        def lookup(event):
            scoped = isinstance(event, EventKey)
            event_id = event.event_id if scoped else event
            rows = frames(
                db,
                first=bundle["first"],
                year=bundle["target"],
                leads=[lead],
                emit_from=bundle["target"],
                event_id=event_id,
                until=until,
                source=bundle["source"],
                mode=bundle["mode"],
                watermark=pin,
            )
            row = next(rows, None)
            if row is None or (scoped and event[:3] != ("basketball", "nba", str(row["season"]))):
                raise Unsupported(f"no eligible pregame decision for {event} by {until}")
            return row

        return cls(bundle, lookup, **kwargs)

    def supports(self, checkpoint: Checkpoint) -> bool:
        return checkpoint.pregame

    def events(self):
        return self._events

    def decision(self, event: EventKey | str, at: datetime | None = None) -> datetime:
        return instant(self._lookup(event)["cutoff"])

    def forecast(
        self, event, *, checkpoint=PREGAME, known=None, state=None, scenario=None, at=None
    ):
        from ..nba_features import inputs

        _allow(self, scenario)
        row = self._lookup(event)
        if at is not None and instant(row["cutoff"]) > at:
            raise Unsupported(f"{self.name} issues {event} at {row['cutoff']}, after that time")
        forced = {}
        chances = {}
        if scenario:
            forced = dict.fromkeys(scenario.unavailable, "Out")
            forced |= dict.fromkeys(scenario.available, "Available")
            chances = dict(scenario.play_probability)
        if len(chances) > 4:
            raise Unsupported("at most four uncertain appearances per scenario")
        parts = []
        for states in product((True, False), repeat=len(chances)):
            weight = 1.0
            overrides = dict(forced)
            for (p, chance), plays in zip(chances.items(), states, strict=True):
                weight *= chance if plays else 1 - chance
                overrides[p] = "Available" if plays else "Out"
            if weight > 0:
                parts.append((weight, overrides))
        first = None
        branches = []
        for weight, overrides in parts:
            raw, branch = self._branch(row, overrides, weight)
            first = first or raw
            branches.append(branch)
        game = first["games"][self.game_model]
        provenance = Provenance(
            sport="basketball",
            competition="nba",
            season=str(row["season"]),
            event_id=row["event_id"],
            home=row["home"],
            away=row["away"],
            as_of=instant(row["cutoff"]),
            checkpoint=f"pregame T-{row['lead_seconds'] // 60}m",
            horizon="final",
            adapter=self.name,
            models=((self.name, self.bundle["model_id"]),),
            references={
                "feature_id": row["feature_id"],
                "snapshot_id": row["snapshot_id"],
                "state_id": row["state_id"],
                "watermark": row["watermark"],
                "trained_through": self.bundle["trained_through"],
                "upstream_forecast_id": first["forecast_id"] if len(parts) == 1 else None,
            },
            scenario=scenario.to_dict() if scenario and scenario.used else None,
            assumptions=(
                f"game result from the '{self.game_model}' logistic model",
                "a player who does not appear is counted with zero for every statistic",
                "player statistics, different players and the result are separate forecasts "
                "with no modelled dependence",
            ),
            warnings=tuple(first["warnings"]),
            inputs=inputs(row, parts[0][1])[0] if len(parts) == 1 else {},
        )
        explanation = {
            "home win log odds": {
                "intercept": game["logit_intercept"],
                **game["logit_contributions"],
            },
            "alternative home win models": {
                k: v["home_win"] for k, v in first["games"].items() if k != self.game_model
            },
        }
        absent = {
            HOME: "The pregame model forecasts the winner, not the score.",
            AWAY: "The pregame model forecasts the winner, not the score.",
        }
        return Future(
            branches,
            provenance,
            absent=absent,
            explanation=explanation if len(parts) == 1 else {},
            track=self.track,
            raw=first if len(parts) == 1 else None,
        )

    def _branch(self, row, overrides, weight):
        from ..nba_features import STATS
        from ..predict import distribution, forecast

        raw = forecast(self.bundle, row, overrides=overrides)
        win = raw["games"][self.game_model]["home_win"]
        blocks = [result_block({-1: 1 - win, 1: win}, f"{self.name} result")]
        estimates = {}
        for player, pick in raw["players"].items():
            play = pick["play"]
            for stat, value in pick["expected"].items():
                estimates[("player", player, stat)] = value
            for stat in STATS[1:]:
                plays, counts, mass = [0], [0], [1 - play]
                if play:
                    pmf = distribution(self.bundle, stat, pick["if_playing"][stat])
                    plays += [1] * len(pmf)
                    counts += range(len(pmf))
                    mass += [play * p for p in pmf]
                blocks.append(
                    Block(
                        {("player", player, "plays"): plays, ("player", player, stat): counts},
                        mass,
                        f"{self.name} {player} {stat}",
                    )
                )
        label = canonical(overrides) if overrides else ""
        return raw, Branch(weight, tuple(blocks), estimates, label)


class OnlineOutcome:
    """Result probabilities from any predict-then-learn model on the shared clock.

    The replay releases each outcome to the model only when it became
    available, so every stored forecast is the one issued at its own cutoff.
    """

    interface = INTERFACE
    interventions = frozenset()

    def __init__(
        self,
        sport: Sport,
        run,
        *,
        model: str,
        name: str,
        version: str,
        track: Mapping[str, Mapping] | None = None,
        resolutions: Iterable = (),
    ):
        """``resolutions`` is every outcome release the run consumed, corrections included.

        It lets a bounded scorecard grade against the outcome as it stood at
        its cutoff. Without it, an outcome released or corrected after the
        cutoff counts as pending.
        """
        if model not in run.models:
            raise ValueError(f"expected one of {run.models}")
        self.sport = sport
        self.run = run
        self.model = model
        self.name = name
        self.version = version
        self.track = dict(track or {})
        # Two seasons may reuse an event ID, so forecasts are filed by their full scope.
        self._issued: dict[EventKey, list] = {}
        for forecast in run.forecasts.values():
            key = forecast.question.key
            self._issued.setdefault(EventKey.of(key.scope, key.event), []).append(forecast)
        for rows in self._issued.values():
            rows.sort(key=lambda f: f.question.at)
        self._ids = _index(self._issued)
        self._released: dict = {}
        for row in resolutions:
            self._released.setdefault(row.key, []).append(row)

    @classmethod
    def replayed(cls, sport, stream, factory, *, models, version, model, name, until=None, **kw):
        from ..online import Resolution, evaluate

        end = None if until is None else instant(until)
        released = []

        def recorded():
            for row in stream:
                if isinstance(row, Resolution) and (end is None or row.at <= end):
                    released.append(row)
                yield row

        run = evaluate(recorded(), factory, models=models, version=version, until=until)
        return cls(sport, run, model=model, name=name, version=version, resolutions=released, **kw)

    @classmethod
    def from_ledger(cls, sport, views, *, source, lead, rules, until, model="scores", **kw):
        """Replay ledger seasons in order with the shared rating baseline."""
        from dataclasses import asdict

        from ..duel import stream
        from ..strength import MODELS, Strength

        version = "strength-v1-" + digest(canonical([asdict(rules), source, lead.total_seconds()]))
        rows = merge(*(stream(v, source, until, lead, rules) for v in views), key=lambda r: r.at)
        return cls.replayed(
            sport,
            rows,
            lambda: Strength(rules),
            models=MODELS,
            version=version,
            model=model,
            name="strength-v1",
            **kw,
        )

    def supports(self, checkpoint: Checkpoint) -> bool:
        return checkpoint.pregame

    def events(self):
        return tuple(self._issued)

    def _latest(self, event, at=None):
        missing = f"{self.name} issued no forecast for {{}} by that time"
        key = _pick(event, self._issued, self._ids, missing)
        rows = [f for f in self._issued[key] if at is None or f.question.at <= at]
        if not rows:
            raise Unsupported(missing.format(key))
        return rows[-1]

    def decision(self, event: EventKey | str, at: datetime | None = None) -> datetime:
        return self._latest(event, at).question.at

    def outcome(self, event: EventKey | str, at: datetime | None = None) -> dict | None:
        """The released result, for scoring. None while pending or withdrawn.

        With ``at``, the result of the decision in force then, as it stood
        then: a later release is pending and a later correction is not applied.
        """
        key = self._latest(event, at).question.key
        resolved = self.run.results.get(key)
        if at is not None and resolved is not None and resolved.at > at:
            # Replicates the run: among releases by the cutoff, the highest revision stands.
            seen = [r for r in self._released.get(key, ()) if r.at <= at]
            resolved = max(seen, key=lambda r: r.revision, default=None)
        if resolved is None or resolved.outcome is None:
            return None
        return {RESULT: {"away": -1, "draw": 0, "home": 1}[resolved.outcome]}

    def forecast(
        self, event, *, checkpoint=PREGAME, known=None, state=None, scenario=None, at=None
    ):
        _allow(self, scenario)
        issued = self._latest(event, at)
        q = issued.question
        event_id = q.key.event
        p = issued.probabilities[self.model]
        if p is None:
            raise Unsupported(f"{self.name} abstained on {event}")
        if not set(q.classes) <= {"away", "draw", "home"}:
            raise Unsupported("expected away, draw and home outcome classes")
        signs = {"away": -1, "draw": 0, "home": 1}
        inputs = q.data
        sides = inputs.get("participants", ["home", "away"])
        scope = q.key.scope
        provenance = Provenance(
            sport=scope.sport,
            competition=scope.competition,
            season=scope.season,
            event_id=event_id,
            home=sides[0],
            away=sides[1],
            as_of=q.at,
            checkpoint="pregame",
            horizon="final",
            adapter=self.name,
            models=((f"{self.name}:{self.model}", self.version),),
            references={
                "upstream_forecast_id": issued.forecast_id,
                "history_id": issued.history_id,
                "released_results": issued.trained,
                "target": q.key.target,
            },
            assumptions=("result only. The model has no score or player forecast",),
            inputs={k: v for k, v in inputs.items() if not isinstance(v, (dict, list))},
        )
        block = result_block(
            {signs[c]: v for c, v in zip(q.classes, p, strict=True)}, f"{self.name} result"
        )
        reason = "The rating model forecasts the result only."
        return Future(
            [Branch(1.0, (block,))],
            provenance,
            absent={HOME: reason, AWAY: reason},
            track=self.track,
            raw=issued,
        )


def _is(held: EventKey | None, event: EventKey | str) -> bool:
    """Whether a learned game is the named event. A bare ID matches in any season."""
    if held is None:
        return False
    return held == event if isinstance(event, EventKey) else held.event_id == event


def _rows(figures: tuple | None) -> tuple | None:
    """One game's figures as the vectors a table takes."""
    return None if figures is None else tuple(np.array([v]) for v in figures)


class _Entry(NamedTuple):
    released: datetime
    order: int
    event: EventKey | None
    revision: int
    rows: tuple | None
    """None withdraws the event's game."""

    @property
    def size(self) -> int:
        return 0 if self.rows is None else int(np.size(self.rows[0]))


class _Released:
    """One moment's finished games in release order, and its table as of any time.

    A game learned with its event can be corrected. Among the versions
    released by a cutoff the highest revision counts, and a withdrawal
    removes the game. Games learned without an event are never replaced.
    """

    def __init__(self, table):
        self.base = deepcopy(table)
        try:
            table.joint([0])
            self.seeded = True
        except ValueError:
            self.seeded = False
        self.times: list[datetime] = []
        self.entries: list[_Entry] = []
        self._count = 0
        self._built = ((), deepcopy(table))
        # Rows are tried on a spare copy that nothing reads.
        self._spare = deepcopy(table)

    def check(self, rows: tuple | None, event=None, revision: int = 1) -> None:
        """Refuse rows the table cannot hold, before anything is recorded."""
        if type(revision) is not int or revision < 1:
            raise ValueError("revision must be a positive integer")
        if rows is not None:
            self._spare.update(*rows)
            if event is not None and np.size(rows[0]) != 1:
                raise ValueError("a game learned with its event is one game")

    def learn(
        self,
        released: datetime,
        rows: tuple | None,
        event=None,
        revision: int = 1,
        *,
        checked: bool = False,
    ):
        if not checked:
            # Validate before recording, so a rejected release leaves no trace.
            self.check(rows, event, revision)
        for held in self.entries:
            if event is None or held.event != event or held.revision != revision:
                continue
            same = (held.rows is None) == (rows is None) and (
                rows is None
                or all(np.array_equal(a, b) for a, b in zip(held.rows, rows, strict=True))
            )
            if same and held.released == released:
                return
            raise ValueError(f"{event} already has a different revision {revision}")
        i = bisect_right(self.times, released)
        self.times.insert(i, released)
        self.entries.insert(i, _Entry(released, self._count, event, revision, rows))
        self._count += 1

    def kept(self, cutoff: datetime | None) -> list[_Entry]:
        """The games in force at the cutoff, in release order."""
        n = len(self.times) if cutoff is None else bisect_right(self.times, cutoff)
        latest: dict[EventKey, _Entry] = {}
        for entry in self.entries[:n]:
            held = latest.get(entry.event)
            if entry.event is not None and (held is None or entry.revision > held.revision):
                latest[entry.event] = entry
        return [
            e
            for e in self.entries[:n]
            if e.event is None or (latest[e.event] is e and e.rows is not None)
        ]

    def at(self, cutoff: datetime | None, event: EventKey | str | None = None):
        """The table holding exactly the games in force at the cutoff, and those games.

        Name the event being forecast and its own game is left out, whenever
        it was released.
        """
        kept = self.kept(cutoff)
        if event is not None and any(_is(e.event, event) for e in kept):
            kept = [e for e in kept if not _is(e.event, event)]
            table = deepcopy(self.base)
            for entry in kept:
                table.update(*entry.rows)
            return table, kept
        ids = tuple(e.order for e in kept)
        done, table = self._built
        if ids[: len(done)] != done:
            done, table = (), deepcopy(self.base)
        for entry in kept[len(done) :]:
            table.update(*entry.rows)
        self._built = (ids, table)
        return table, kept


class FinishLive:
    """Remaining regulation scoring from the empirical ``Finish`` transition tables.

    Keep one table per supported moment. Call ``learn`` for completed games
    with the time their result was released. A forecast uses only the games
    released at or before its own cutoff, so learning later games never
    changes a forecast for an earlier time. Anything a table already holds
    when the adapter is built counts as known from the start. A forecast for
    an event never uses that event's own learned game, whenever it was
    released.

    Name the event when learning a game and it can be corrected later: a
    higher revision replaces it from its own release time on, and
    ``retract`` removes it. ``learn_game`` takes a game's actions and
    derives what each table needs and when each figure became known.

    A table says what followed in earlier games, not what can follow in
    this one. So every forecast keeps only the final scores the sport's
    rules allow from its own score, rescaled. Pass the event ``rules``
    for a format other than the sport's registered one.

    By itself a table knows the score and not who plays. ``before`` is an
    adapter that forecasts scores before the game, such as ``Contests``.
    What it expected of the two sides is set against what it expected of
    those the table is from, and each side is taken to score that many
    times as much in what is left. Nothing is fitted for it. Where a table
    goes by the lead, the games that count are those it weighs, so a lead
    does not tell twice who is better. Past games have to be learned with
    their events for this.
    """

    interface = INTERFACE
    interventions = frozenset()

    def __init__(
        self,
        sport: Sport,
        tables: Mapping[str, object],
        *,
        conditional: bool | None = None,
        tie_break: float | None = None,
        name: str = "finish-v1",
        track: Mapping[str, Mapping] | None = None,
        rules=None,
        before=None,
    ):
        self.before = before
        self._expected: dict[EventKey, tuple[float, float] | None] = {}
        if rules is not None and rules.sport.structure != sport.structure:
            raise ValueError(f"expected event rules for {sport.key} as this adapter plays it")
        self._legal = final_rule(sport, rules)
        self.sport = sport
        self.name = name
        self._tables = {sport.checkpoint(k): _Released(v) for k, v in tables.items()}
        if any(c.pregame for c in self._tables):
            raise ValueError("an in-play table needs a moment after the start")
        self.conditional = sport.lead_matters if conditional is None else conditional
        if tie_break is not None and (sport.draws or not sport.level or not 0 <= tie_break <= 1):
            raise ValueError("tie_break is the home side's chance after a level regulation score")
        self.tie_break = tie_break
        self.track = dict(track or {})

    def supports(self, checkpoint: Checkpoint) -> bool:
        return checkpoint in self._tables

    def checkpoints(self):
        return sorted(self._tables, key=lambda c: c.elapsed)

    def ready(self, checkpoint: Checkpoint, cutoff: datetime) -> bool:
        """Whether any game had been released to this moment's table by the cutoff."""
        history = self._tables[checkpoint]
        return history.seeded or bool(history.kept(cutoff))

    def learn(self, checkpoint, lead, home, away, *, released, event=None, revision=1):
        """Release finished games: the lead at the moment and both sides' later scoring.

        ``released`` is when those results became known. Games may be added in
        any order. Each forecast still sees only what its cutoff allows. With
        ``event``, one game is learned under that identity, and a higher
        ``revision`` released later replaces it from then on.
        """
        rows = tuple(np.atleast_1d(np.array(v)) for v in (lead, home, away))
        self._tables[self.sport.checkpoint(checkpoint)].learn(
            instant(released), rows, event, revision
        )

    def retract(self, checkpoint, event: EventKey, *, released, revision: int):
        """Withdraw a learned game from ``released`` on, as a revision of it."""
        self._tables[self.sport.checkpoint(checkpoint)].learn(
            instant(released), None, event, revision
        )

    def learn_game(self, rules, actions, *, released=None, revision=None) -> list[str]:
        """Learn one game from its actions, for every moment it reached.

        Pass every version of the game's actions, corrections and
        withdrawals included. The lead at each moment and the scoring that
        followed are derived by the sport's rules. The game is released when
        the feed first showed regulation had ended, and released again as a
        new revision each time a later correction changed a figure. So a
        forecast for an earlier time never uses a later correction. Learning
        the same actions twice, or again after more have arrived, adds only
        what is new. Returns the moments learned.

        Each release is taken whole. When any table cannot hold its figures,
        the game is withdrawn from every table from that time and
        ``ValueError`` is raised, while what earlier releases taught stays in
        force up to then. A later correction back into range is learned again.

        For actions without times of arrival, pass ``released`` and the game
        is learned once as the actions describe it, as ``revision``. A time
        before the last action it rests on arrived is refused.
        """
        actions = list(actions)
        if not actions:
            raise ValueError("no actions to learn from")
        event = actions[0].event
        if rules.sport.key != self.sport.key:
            raise ValueError(f"{self.name} learns {self.sport.key}, not {rules.sport.key}")
        marks = self.checkpoints()
        if released is None:
            if revision is not None:
                raise ValueError("revisions are numbered from the actions unless released is given")
            if any(a.available_at is None for a in actions):
                raise ValueError("pass released: these actions do not say when they arrived")
            entries = timeline(rules, actions, marks)
        else:
            released = instant(released)
            ended = scoreboard(rules, actions, Checkpoint("regulation", self.sport.regulation))
            if ended is not None and ended.at is not None and released < ended.at:
                raise ValueError(
                    f"released {stamp(released)} is before the actions it rests on had "
                    f"all arrived, at {stamp(ended.at)}"
                )
            taught = {c.label: remainder(rules, actions, c) for c in marks}
            entries = [(released, taught)] if any(taught.values()) else []
        if revision is not None:
            self._tables[marks[0]].check(None, event, revision)
        # Check each release whole, before anything is recorded. Figures one table cannot
        # hold withdraw the game from every table from then on. Earlier releases stay.
        refused, releases = None, []
        for at, taught in entries:
            refused = None
            try:
                for mark in marks:
                    self._tables[mark].check(_rows(taught[mark.label]), event)
            except ValueError as error:
                refused = (at, str(error))
                taught = dict.fromkeys(taught)
            releases.append((at, taught))
        learned, steps = [], []
        for mark in marks:
            number = 0 if revision is None else revision - 1
            held = None
            for at, taught in releases:
                figures = taught[mark.label]
                if figures == held:
                    continue
                number += 1
                held = figures
                steps.append((self._tables[mark], at, _rows(figures), number))
            if held is not None:
                learned.append(mark.label)
        for history, at, rows, number in steps:
            history.learn(at, rows, event, number, checked=True)
        if refused is not None:
            at, reason = refused
            if any(rows is not None for _, _, rows, _ in steps):
                reason += f", from the correction received {stamp(at)}. Earlier figures stay"
            raise ValueError(reason)
        return learned

    def _times(self, event, lead, table, kept, cutoff) -> tuple[float, float]:
        """How many times as much as in the games the table weighs each side is expected to score."""
        try:
            own = _expects(self.before, event, self.sport, cutoff)
        except Unsupported as error:
            raise Unsupported(f"{self.name} goes by strength before play: {error}") from None
        rows = []
        for entry in kept:
            if entry.event is None:
                continue
            if entry.event not in self._expected:
                try:
                    told = _expects(self.before, entry.event, self.sport, None)
                except Unsupported:
                    told = None  # Too early for it, or not one of its games.
                self._expected[entry.event] = told
            if (told := self._expected[entry.event]) is not None:
                rows.append((int(entry.rows[0][0]), *told))
        if not rows:
            raise Unsupported(
                f"{self.name} goes by strength, and {self.before.name} told none of the games learned"
            )
        leads, home, away = np.array(rows, dtype=float).T
        if table.reflect:  # Each game is in the table both ways round.
            leads = np.concatenate([leads, -leads])
            home, away = np.concatenate([home, away]), np.concatenate([away, home])
        weights = np.ones(len(leads))
        if self.conditional:
            alike = np.clip(leads, -table.cap, table.cap) == np.clip(lead, -table.cap, table.cap)
            weights = alike * (0.5 if table.reflect else 1.0) + table.prior / len(leads)
        usual = [float(weights @ x / weights.sum()) for x in (home, away)]
        if min(*own, *usual) <= 0:
            raise Unsupported(f"{self.before.name} expects a side to score nothing")
        return own[0] / usual[0], own[1] / usual[1]

    def forecast(self, event, *, checkpoint, known=None, state=None, scenario=None, at=None):
        _allow(self, scenario)
        if state is None:
            raise Unsupported(f"{self.name} needs the score at {checkpoint}")
        if state.elapsed != checkpoint.elapsed:
            raise ValueError("state does not describe the requested moment")
        key = event if isinstance(event, EventKey) else None
        event_id = key.event_id if key else event
        scope = known.snapshot.scope if known else None
        if key and scope and key != EventKey.of(scope, event_id):
            raise ValueError(f"the ledger view does not cover {key}")
        cutoff = known.cutoff if known else at
        history = self._tables[checkpoint]
        # A forecast never learns from its own game, whenever that was released.
        learned, kept = history.at(cutoff, event)
        if not (kept or history.seeded):
            raise Unsupported(f"{self.name} had no released games at {checkpoint} by that time")
        table = learned.joint([state.lead], conditional=self.conditional)[0]
        times = None
        if self.before is not None:
            times = self._times(event, state.lead, learned, kept, cutoff)
            table = tilted(table, *times)
        added_home, added_away = np.nonzero(table)
        mass = table[added_home, added_away]
        home, away = state.home + added_home, state.away + added_away
        columns = {HOME: home, AWAY: away}
        assumptions = [
            f"remaining scoring from earlier games at {checkpoint}, "
            + ("grouped by the current lead" if self.conditional else "pooled across leads"),
            "team strength and current lineups do not enter after the score is known"
            if times is None
            else f"the sides score {times[0]:.3f} and {times[1]:.3f} times as much in what is left "
            f"as those in the earlier games, as {self.before.name} expected before play. How this "
            "game went tells nothing new of them, and lineups do not enter",
        ]
        absent = {}
        level = home == away
        if self.sport.draws or not self.sport.level:
            # The final score names the result: a draw is one, or the score cannot end level.
            columns[RESULT] = np.sign(home - away)
        elif self.tie_break is None:
            absent[RESULT] = (
                "This forecast ends with regulation and has no overtime model. "
                "Ask about scores, or build the adapter with tie_break."
            )
        else:
            # Split each level regulation score into a home and an away overtime win.
            columns = {k: np.concatenate([v, v[level]]) for k, v in columns.items()}
            sign = np.sign(home - away)
            columns[RESULT] = np.concatenate([np.where(level, 1, sign), -np.ones(level.sum())])
            mass = np.concatenate(
                [np.where(level, mass * self.tie_break, mass), mass[level] * (1 - self.tie_break)]
            )
            assumptions.append(
                f"home side wins {self.tie_break:.3f} of games level after regulation. "
                "Scores stay regulation scores"
            )
        sides = known.participants if known and known.participants else ("home", "away")
        if known is None:
            assumptions.append(
                "score supplied by the caller"
                if cutoff
                else "score supplied by the caller with no timestamp, so every game released "
                "to the model so far informs the forecast"
            )
        references = {
            "released_games": sum(entry.size for entry in kept),
            "released_through": stamp(kept[-1].released) if kept else None,
        }
        if times is not None:
            references["strength"] = self.before.name
        if known:
            references["snapshot_id"] = known.snapshot_id
        if "basis" in state.extras:
            # How the time of a score derived from actions is known.
            references["state_basis"] = state.extras["basis"]
        provenance = Provenance(
            sport=scope.sport if scope else key.sport if key else self.sport.key,
            competition=scope.competition if scope else key.competition if key else "",
            season=scope.season if scope else key.season if key else "",
            event_id=event_id,
            home=sides[0],
            away=sides[1],
            as_of=cutoff,
            checkpoint=checkpoint.label,
            horizon=self.sport.horizon,
            adapter=self.name,
            models=((self.name, digest(canonical(table.tolist()))),),
            references=references,
            assumptions=tuple(assumptions),
            inputs={"elapsed": state.elapsed, "home": state.home, "away": state.away},
        )
        block = Block(columns, mass, f"{self.name} score")
        future = Future([Branch(1.0, (block,))], provenance, absent=absent, track=self.track)
        return lawful(future, self._legal, state)


def _expects(adapter, event, sport: Sport, at) -> tuple[float, float]:
    """What a pregame adapter expected both sides to score, home first."""
    if (quick := getattr(adapter, "expects", None)) is not None:
        return quick(event, at)
    pregame = sport.checkpoint("pregame")
    future = adapter.forecast(
        event, checkpoint=pregame, known=None, state=None, scenario=None, at=at
    )
    return tuple(future.expected(Quantity.column(k)) for k in (HOME, AWAY))


LEGAL = "the sport's rules allow as a final score and result"


class _Timed:
    """What a sport alone says of final scores and results, with no event rules."""

    def __init__(self, sport: Sport):
        self.sport = sport
        if sport.clock:
            self.valid_final = self._final

    def _final(self, state, home, away, *, regulation=False):
        return timed_final(self.sport, state, home, away, regulation=regulation)

    def valid_result(self, state, result, home=None, away=None, *, regulation=False):
        return timed_result(self.sport, state, result, home, away, regulation=regulation)


def final_rule(sport: Sport, rules=None):
    """What says whether a final score and a result can happen: event rules, or the sport alone.

    Without rules of its own a competition gets the sport's default
    ones where they are known, as tennis of either length is. Otherwise
    a sport of timed periods still says that a score never falls and
    when it may be level, and any sport says whether it has draws. Only
    the final scores of a sport without a clock and without known rules
    go unchecked.
    """
    return rules or default_rules(sport) or _Timed(sport)


def lawful(future: Future, legal, state=None) -> Future:
    """A forecast with the outcomes the sport's rules forbid removed and the rest rescaled.

    ``legal`` is the sport's event rules, or what ``final_rule`` gives,
    and ``state`` the score the forecast starts from, or None before
    play. A final score must be one the rules allow, in whole numbers. A
    result must be one the sport has, and where a block holds it beside
    the final score the two must go together. This is independent of the
    model: it says nothing of how likely a legal outcome is. A forecast
    that holds nothing forbidden is returned as it is, and one with
    nothing legal left raises ``Unsupported``.
    """
    if legal is None:
        return future
    regulation = future.provenance.horizon == "regulation"
    final = getattr(legal, "valid_final", None)

    def allowed(columns):
        scored = HOME in columns and AWAY in columns
        keys = ([HOME, AWAY] if scored else []) + ([RESULT] if RESULT in columns else [])
        if not keys:
            return None
        rows, where = np.unique(np.stack([columns[k] for k in keys]), axis=1, return_inverse=True)
        fine = []
        for row in rows.T:
            values = [v.item() for v in row]
            home, away = values[:2] if scored else (None, None)
            good = not scored or final is None or final(state, home, away, regulation=regulation)
            if good and RESULT in columns:
                good = legal.valid_result(state, values[-1], home, away, regulation=regulation)
            fine.append(bool(good))
        return np.array(fine, dtype=bool)[where.reshape(-1)]

    return future.restrict(allowed, rule=LEGAL)


def simulated(
    columns: Mapping[Key, Iterable], provenance: Provenance, *, source: str, **kwargs
) -> Future:
    """Wrap simulator draws. Every query then shares one set of sampled games."""
    return Future([Branch(1.0, (Block.draws(columns, source),))], provenance, **kwargs)


__all__ = [
    "AWAY",
    "HOME",
    "FinishLive",
    "GameState",
    "Known",
    "NBAPregame",
    "OnlineOutcome",
    "Scenario",
    "final_rule",
    "lawful",
    "result_block",
    "simulated",
]
