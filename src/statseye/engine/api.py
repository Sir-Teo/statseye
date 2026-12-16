"""One entry point: an event, a moment and a question."""

from bisect import bisect_right
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime

from ..core import identifier, instant, parse_json, stamp
from .adapters import AWAY, HOME, Scenario, final_rule, lawful
from .analytics import History, history, join
from .audit import CHECKS, Audit, Coverage, examine
from .future import Ambiguous, EventKey, Future, Unsupported
from .grammar import (
    FACT,
    QUALITIES,
    Action,
    Illegal,
    Moment,
    Sighting,
    SportRules,
    State,
    current,
    reduce,
    scoreboard,
    sighting,
)
from .grammar import decision as first_shown
from .grammar import decisions as all_first_shown
from .health import FeedHealth, feed_health
from .lineups import Lineups, lineups
from .protocols import (
    INTERFACE,
    ActionLearner,
    InPlayAdapter,
    OutcomeProvider,
    PregameAdapter,
    SimulationAdapter,
    capabilities,
    check,
)
from .query import RESULT
from .scoring import Scorecard
from .season.competition import Competition
from .season.feeds import Seasons
from .season.snapshot import Season
from .sports import Checkpoint, GameState, Known, Sport, decisions, known, reached
from .timing import TIMING, Timing, policy
from .units import Units, units

FOREVER = datetime(9999, 12, 31, tzinfo=UTC)
SNAPSHOT, BOARD = "intake", "scoreboard"
"""The kinds of fact an intake leaves beside the actions: each snapshot taken, and the
source's own scoreboard. Named here as the intake names them, so reading needs no writer."""


def _seen(moment: Moment) -> tuple[datetime, GameState]:
    """A decision from actions: its time, and the score with how that time is known."""
    state = moment.state
    extras = {**state.extras, "basis": moment.basis}
    return moment.at, GameState(state.elapsed, state.home, state.away, extras)


class _League:
    def __init__(
        self, sport, adapters, view, source, rules=None, feed=None, excluded=(), timing=TIMING
    ):
        self.sport = sport
        self.adapters = tuple(adapters)
        self.view = view
        self.source = source
        self.rules = rules
        self.feed = feed
        self.excluded = frozenset(excluded)
        self.timing = timing
        self.taught: dict | None = None
        self._log: tuple[list[Action], list[datetime]] | None = None
        self._games: dict[str, tuple[list[Action], list[datetime]]] = {}
        self._shown: dict[tuple[Checkpoint, bool], dict[EventKey, Moment]] = {}
        self._sighted: dict[Checkpoint, dict[EventKey, Sighting]] = {}
        self._beside: dict[str, dict[str, list]] | None = None
        self.unread: dict[str, list[tuple[datetime, datetime | None, str]]] = {}
        """For each event, the spans during which a stored action could not be read."""

    def _read(self):
        """Decode the feed's actions once. A view is pinned, so they cannot change.

        A stored action that cannot be read stops the reading of its own
        event from the time it arrived, and of no other. What the event
        showed before stays, so no reading bounded earlier changes. Once
        a later revision of that action can be read, or withdraws it, the
        event is read again: what arrived for it in between counts from
        that time, when it first could be used.
        """
        if self._log is None:
            log, games = [], {}
            bad: dict[str, set[str]] = {}
            waiting: dict[str, list[Action]] = {}
            spans: dict[str, list[list]] = {}

            def keep(action):
                log.append(action)
                games.setdefault(action.event.event_id, []).append(action)

            for fact in self.view.changes(FOREVER, kind=FACT):
                if fact.source != self.feed:
                    continue
                event, at = fact.event_id, fact.available_at
                try:
                    action = Action.of(fact)
                except (ValueError, TypeError) as error:
                    if event not in bad:
                        bad[event] = set()
                        spans.setdefault(event, []).append(
                            [at, None, f"action {fact.subject}: {error}"]
                        )
                        # Whatever else arrived for the event at that instant waits with it.
                        mine, held = games.get(event, []), []
                        while mine and mine[-1].available_at == at:
                            held.append(mine.pop())
                        waiting[event] = held[::-1]
                        tail = len(log)
                        while tail and log[tail - 1].available_at == at:
                            tail -= 1
                        log[tail:] = [a for a in log[tail:] if a.event.event_id != event]
                    bad[event].add(fact.subject)
                    continue
                if event in bad:
                    # A view yields only rising revisions, so this one replaces the unreadable.
                    bad[event].discard(fact.subject)
                    if bad[event]:
                        waiting[event].append(action)
                        continue
                    del bad[event]
                    spans[event][-1][1] = at
                    for held in waiting.pop(event):
                        keep(replace(held, available_at=at))
                keep(action)
            self._log = (log, [a.available_at for a in log])
            self._games = {e: (v, [a.available_at for a in v]) for e, v in games.items()}
            self.unread = {e: [tuple(span) for span in found] for e, found in spans.items()}
        return self._log

    def blocked(self, event_id: str, at: datetime):
        """The time an event stopped being readable, if it was unreadable at a time."""
        self._read()
        for start, end, reason in self.unread.get(event_id, ()):
            if start <= at and (end is None or at < end):
                return start, reason
        return None

    def readable(self, event_id: str, at: datetime) -> None:
        """Refuse to read an event at a time when one of its actions could not be read."""
        stopped = self.blocked(event_id, at)
        if stopped is not None:
            raise ValueError(
                f"{event_id} has a stored action the engine cannot read, received "
                f"{stamp(stopped[0])} ({stopped[1]}). The event is read only before then, "
                "until a correction to that action arrives"
            )

    def stream(self, until, event_id=None, *, everything=False) -> Iterator[Action]:
        """Every version of the feed's actions received by a time, in order of arrival.

        Excluded events are left out unless ``everything`` is asked for.
        """
        log, times = self._read()
        if event_id is not None:
            log, times = self._games.get(event_id, ((), ()))
        for action in log[: bisect_right(times, until)]:
            if everything or action.event.event_id not in self.excluded:
                yield action

    def shown(self, checkpoint: Checkpoint, in_play: bool = True) -> dict[EventKey, Moment]:
        """Every event's decision at a moment of play, found once for the whole view.

        A decision never moves once made, so the decisions by any earlier
        time are those dated at or before it. Without ``in_play`` the
        moments first shown together with the result are kept.
        """
        if (checkpoint, in_play) not in self._shown:
            self._shown[checkpoint, in_play] = all_first_shown(
                self.rules, self.stream(FOREVER), checkpoint, in_play=in_play
            )
        return self._shown[checkpoint, in_play]

    def beside(self, kind: str, event_id: str, until=FOREVER) -> list:
        """What an intake left beside an event's actions by a time, in order: its facts
        of one kind from the action source. Empty in a ledger no intake wrote. One that
        withdraws a scoreboard is among them, since the one before it says nothing after that."""
        if self._beside is None:
            found: dict[str, dict[str, list]] = {SNAPSHOT: {}, BOARD: {}}
            for name, by_event in found.items():
                for fact in self.view.changes(FOREVER, kind=name):
                    if fact.source == self.feed and (name == BOARD or not fact.withdrawn):
                        by_event.setdefault(fact.event_id, []).append(fact)
            self._beside = found
        return [f for f in self._beside[kind].get(event_id, ()) if f.available_at <= until]

    def sighted(self, checkpoint: Checkpoint) -> dict[EventKey, Sighting]:
        """How the feed came to show a moment, for every event it showed there.

        Found once for the whole view, like the decisions, by the timing
        policy the competition was registered with. A showing never moves
        once made, and neither does what it is worth.
        """
        if checkpoint not in self._sighted:
            timely, found = self.shown(checkpoint), {}
            for event, moment in self.shown(checkpoint, in_play=False).items():
                if event not in timely:
                    found[event] = Sighting("hindsight", moment)
                elif moment.basis != "recorded":
                    found[event] = Sighting("unavailable", moment)
                else:
                    taken = self.beside(SNAPSHOT, event.event_id)
                    found[event] = sighting(
                        self.rules,
                        self.stream(FOREVER, event.event_id, everything=True),
                        checkpoint,
                        receipts=[f.available_at for f in taken] or None,
                        late=self.timing.late,
                    ) or Sighting("unavailable", moment)
            self._sighted[checkpoint] = found
        return self._sighted[checkpoint]

    def games(self, until, *, everything=False) -> dict[str, list[Action]]:
        """Each event's versions received by a time."""
        found: dict[str, list[Action]] = {}
        for action in self.stream(until, everything=everything):
            found.setdefault(action.event.event_id, []).append(action)
        return found

    def actual(self, event: EventKey, at: datetime | None) -> dict | None:
        """An event's released result by a time, from an adapter or from the actions."""
        for adapter in self.adapters:
            if isinstance(adapter, OutcomeProvider):
                try:
                    found = adapter.outcome(event, at)
                except Unsupported:
                    continue
                if found is not None:
                    return found
                # The first adapter that knows the event has no result yet.
                break
        return None if self.rules is None else self.outcome(event, at)

    def teach(self) -> dict:
        """Teach the in-play models every game in the view, once.

        Each model dates what it learns from the actions, so teaching games
        that finish later cannot change a forecast for an earlier time.
        """
        if self.taught is None:
            learners = [a for a in self.adapters if isinstance(a, ActionLearner)]
            games: dict[str, list[Action]] = {}
            if learners:
                for action in self.stream(FOREVER):
                    games.setdefault(action.event.event_id, []).append(action)
            learned, skipped = set(), {}
            for event_id, versions in games.items():
                for adapter in learners:
                    try:
                        if adapter.learn_game(self.rules, versions):
                            learned.add(event_id)
                    except ValueError as error:
                        skipped[event_id] = str(error)
            self.taught = {"games": len(learned - skipped.keys()), "skipped": skipped}
        return self.taught

    def outcome(self, event: EventKey, at: datetime | None) -> dict | None:
        """The result the actions showed at a time, or None while regulation was unfinished."""
        if event != EventKey.of(self.view.scope, event.event_id):
            return None
        actions = current(self.stream(datetime.now(UTC) if at is None else at, event.event_id))
        end = Checkpoint("regulation", float(self.sport.regulation))
        try:
            final = scoreboard(self.rules, actions, end)
        except Illegal:
            return None
        if final is None:
            # An event that ended early has a winner and no final score. One that was
            # never played has neither.
            last = reduce(self.rules, actions, strict=False)
            won = self.rules.winner(last) if self.rules.terminal(last) else None
            return None if won is None else {RESULT: 1 if won == "home" else -1}
        actual = {HOME: final.state.home, AWAY: final.state.away}
        if self.sport.draws:
            actual[RESULT] = (final.state.lead > 0) - (final.state.lead < 0)
        else:
            # The winner is known only once the event has ended, overtime included.
            last = reduce(self.rules, actions, strict=False)
            won = self.rules.winner(last) if self.rules.terminal(last) else None
            if won is not None:
                actual[RESULT] = 1 if won == "home" else -1
        return actual

    def moments(self) -> list[str]:
        labels = []
        for adapter in self.adapters:
            if adapter.supports(self.sport.checkpoint("pregame")):
                labels.append("pregame")
            labels += [c.label for c in _live(adapter)]
        return list(dict.fromkeys(labels))


class Engine:
    """Registry of competitions, each with its sport rules and model adapters."""

    def __init__(self):
        self._leagues: dict[str, _League] = {}
        self._seasons = Seasons()

    def register(
        self,
        key: str,
        sport: Sport,
        adapters: Sequence,
        *,
        view=None,
        source: str | None = None,
        rules: SportRules | None = None,
        actions: str | None = None,
        exclude: Iterable[str] = (),
        timing: Timing = TIMING,
    ) -> None:
        """Add a competition. Earlier adapters take precedence at a shared moment.

        A ledger view and schedule source enable ``known`` and in-play state
        lookups. Pin the view with a watermark for reproducible replays.

        With the sport's event ``rules``, the engine reads the view's actions
        itself. It derives each event's state, finds the moment a forecast was
        first possible, teaches in-play models every finished game at the time
        its figures became known, and grades against the derived result.
        ``actions`` names the source of the action facts when it is not the
        schedule source. Do not also teach those games by hand. ``exclude``
        names events whose actions are not to be trusted, as ``audit`` may
        show: they are not learned from, listed, forecast in play or graded.
        ``timing`` says how late a moment may be shown and still count as
        observed. Sightings, coverage, warnings, faithful replays and
        scores, and feed health all go by it.
        """
        if identifier(key) in self._leagues:
            raise ValueError(f"{key} is already registered")
        if not adapters:
            raise ValueError("register at least one adapter")
        if (view is None) != (source is None):
            raise ValueError("supply a ledger view together with its schedule source")
        exclude = [identifier(e) for e in exclude]
        if rules is None and (actions is not None or exclude):
            raise ValueError("an action source needs the sport's event rules")
        if rules is not None:
            if view is None:
                raise ValueError("event rules need a ledger view to read actions from")
            if not isinstance(rules, SportRules) or rules.sport.key != sport.key:
                raise ValueError(f"expected event rules for {sport.key}")
            if rules.sport.structure != sport.structure:
                raise ValueError(
                    f"the event rules are for {sport.key} of another format than the one "
                    f"registered: periods {rules.sport.periods}, not {sport.periods}"
                )
            actions = identifier(source if actions is None else actions)
        for adapter in adapters:
            check(adapter)
        if not isinstance(timing, Timing):
            raise ValueError("timing is a Timing")
        self._leagues[key] = _League(sport, adapters, view, source, rules, actions, exclude, timing)

    def register_season(
        self, competition: Competition, feeds, *, identity=None, provider=None
    ) -> None:
        """Add one season of a competition: its rules, and the ledger feeds it is read from.

        ``feeds`` are in order of preference. An ``identity`` registry
        says which names are which team and which games are one, and gives
        each team's players. It is pinned as it stands now. ``provider``
        is the matchup provider ``simulate`` uses when it is given none.
        """
        self._seasons.add(competition, feeds, identity=identity, provider=provider)

    def season(
        self, key: str, season: str | None = None, *, as_of="now", confidence: float = 1.0
    ) -> Season:
        """A competition as it stood at a time, frozen. ``audit`` says what it lacks.

        Only what had arrived by then is read. With one season
        registered for the competition, its name may be left out.
        """
        if season is None:
            held = [s for k, s in self._seasons.listed() if k == key]
            if len(held) > 1:
                raise Ambiguous(f"{key} has seasons {held}. Name one")
            season = held[0] if held else "any season"
        return self._seasons.read(key, season, _time(as_of), confidence=confidence)

    def capabilities(self, key: str | None = None) -> dict:
        """What can be asked of each registered competition, as plain data.

        For one competition, or all of them: its sport and format, what
        it reads from a ledger, each adapter with the optional parts of
        the contract it implements, and for each moment some model
        forecasts from, which model answers, which draws whole games,
        whether the engine can list the events that reached it, whether
        the score there comes from the ledger or must be supplied, and
        which scenario changes that model represents. ``can`` says
        which other calls the registration
        supports. Nothing is forecast or read from the ledger to say
        so, and a call the record says is supported is not refused for
        lack of a registered part: it may still have no event to answer
        about. ``seasons`` says the same of those ``register_season``
        added.
        """
        keys = sorted(self._leagues) if key is None else [key]
        return {
            "interface": INTERFACE,
            "competitions": {k: self._can(k) for k in keys},
            "seasons": self._seasons.capabilities(key),
        }

    def _can(self, key) -> dict:
        league = self._league(key)
        sport, view = league.sport, league.view
        pregame = sport.checkpoint("pregame")
        adapters, moments = [], {}
        for adapter in league.adapters:
            labels = ["pregame"] if adapter.supports(pregame) else []
            labels += [c.label for c in _live(adapter)]
            parts = capabilities(adapter)
            adapters.append(
                {
                    "name": adapter.name,
                    "capabilities": list(parts),
                    "moments": labels,
                    "interventions": sorted(adapter.interventions),
                }
            )
            for label in labels:
                row = moments.setdefault(
                    label,
                    {
                        "model": adapter.name,
                        "simulator": None,
                        "listed": label == "pregame" or view is not None,
                        "score": None if label == "pregame" else "supplied",
                        "scenarios": sorted(adapter.interventions),
                    },
                )
                if row["simulator"] is None and "simulation" in parts:
                    row["simulator"] = adapter.name
                if label != "pregame" and view is not None:
                    row["score"] = "ledger"
        holds = any(isinstance(a, OutcomeProvider) for a in league.adapters)
        return {
            "sport": sport.key,
            "format": {
                "unit": sport.unit,
                "periods": list(sport.periods),
                "clock": sport.clock,
                "draws": sport.draws,
                "level": sport.level,
            },
            "ledger": None
            if view is None
            else {
                "scope": [view.scope.sport, view.scope.competition, view.scope.season],
                "mode": view.mode,
                "watermark": view.watermark,
                "schedule": league.source,
                "actions": league.feed,
            },
            "adapters": adapters,
            "moments": moments,
            "can": {
                "known": view is not None,
                "actions": league.rules is not None,
                "history": league.rules is not None,
                "audit": league.rules is not None,
                # How the feed came to show a moment: sighting, faithful and feed_health.
                "timing": league.rules is not None,
                "learn_from_actions": league.rules is not None
                and any(isinstance(a, ActionLearner) for a in league.adapters),
                # Where a result to grade against comes from when none is passed, in order.
                "results": ["adapter"] * holds + ["actions"] * (league.rules is not None),
            },
            "excluded": len(league.excluded),
            "timing": league.timing.to_dict(),
        }

    def _league(self, key):
        if key not in self._leagues:
            raise KeyError(f"unknown competition {key!r}. Registered: {sorted(self._leagues)}")
        return self._leagues[key]

    def event(self, key: str, event_id: str | EventKey, *, season: str | None = None) -> "Game":
        """One event by its full key, or by an ID that names a single event.

        An ID reused across seasons needs ``season`` or an ``EventKey``.
        """
        league = self._league(key)
        if isinstance(event_id, EventKey):
            if season is not None and str(season) != event_id.season:
                raise ValueError("season disagrees with the event key")
            return Game(league, key, event_id)
        event_id = identifier(event_id)
        if season is None:
            return Game(league, key, event_id)
        season = str(season)
        found = {
            e
            for adapter in league.adapters
            if isinstance(adapter, PregameAdapter)
            for e in adapter.events()
            if e.event_id == event_id and e.season == season
        }
        if league.view is not None and league.view.scope.season == season:
            found.add(EventKey.of(league.view.scope, event_id))
        if not found:
            raise Unsupported(f"no {key} event {event_id} in season {season}")
        if len(found) > 1:
            raise Ambiguous(f"{event_id} in season {season} names {sorted(map(str, found))}")
        return Game(league, key, found.pop())

    def _supported(self, key, checkpoint):
        league = self._league(key)
        adapters = [a for a in league.adapters if a.supports(checkpoint)]
        if not adapters:
            raise Unsupported(
                f"no {key} model forecasts from {checkpoint}. Supported: {league.moments()}"
            )
        return adapters

    def events(
        self, key: str, as_of="pregame", *, until=None, faithful: bool = False
    ) -> list[EventKey]:
        """Events with a decision at one moment, in decision order.

        Pregame events come from the adapters' stored decisions. In-play
        events are those the ledger feed shows reaching the moment by ``until``,
        once the model for that moment had something to forecast from.

        With ``faithful``, only the in-play decisions a forecast could have
        been made at in time: those the feed showed while it was being
        followed, ``observed`` in ``Game.sighting``. A moment already passed
        when collection began, one shown late, and one whose times are not
        receipts are left out. They stay in the unfiltered list, since their
        scores are right and only their timing is not known.
        """
        league = self._league(key)
        checkpoint = league.sport.checkpoint(as_of)
        adapters = self._supported(key, checkpoint)
        if faithful and checkpoint.pregame:
            raise Unsupported("faithful judges how a moment of play was shown. Pregame has none")
        if not checkpoint.pregame:
            scope = self._feed(key, checkpoint).scope
            found = self._decided(key, checkpoint, until, faithful)
            return [EventKey.of(scope, e) for e in found]
        bound = None if until is None else _time(until)
        seen = {}
        for adapter in adapters:
            if not isinstance(adapter, PregameAdapter):
                continue
            for event in adapter.events():
                if event in seen:
                    continue
                # Ask for the decision in force at the bound. A game rescheduled later
                # still had its earlier decision then.
                try:
                    decided = adapter.decision(event, bound)
                except Unsupported:
                    continue
                if bound is None or decided <= bound:
                    seen[event] = decided
        return sorted(seen, key=lambda e: (seen[e], e))

    def _feed(self, key, checkpoint):
        view = self._league(key).view
        if view is None:
            raise Unsupported(
                f"{key} has no ledger feed to list events that reached {checkpoint}. "
                "Pass events= and supply each score"
            )
        return view

    def learned(self, key: str) -> dict:
        """What a competition's in-play models were taught from the ledger's actions.

        ``games`` counts those learned. ``skipped`` gives the reason for each
        game a model refused. Teaching happens once, here or at the first
        question about a moment of play.
        """
        league = self._league(key)
        if league.rules is None:
            raise Unsupported(f"{key} was registered without event rules")
        return league.teach()

    def audit(
        self,
        key: str,
        *,
        until=None,
        finals: Mapping[str, Sequence[int]] | None = None,
        periods: Mapping[str, Sequence[Sequence[int]]] | None = None,
    ) -> Audit:
        """Check a competition's stored actions before trusting what is built on them.

        Every game with actions received by ``until`` is examined: stored
        actions that cannot be read, which end the reading of their event,
        actions the rules do not allow, games that stop early, scores and action
        times that disagree with themselves, moments of play first shown
        together with the result, and games an in-play model refused.
        ``finals`` maps event IDs to a reference (home, away) final score and
        ``periods`` to one such pair per period. Only games named there have
        their scores compared. Refusals describe the whole view, since the
        models are taught once. Pass the games you decide not to trust to
        ``register`` as ``exclude``.
        """
        league = self._league(key)
        if league.rules is None:
            raise Unsupported(f"{key} was registered without event rules")
        bound = datetime.now(UTC) if until is None else _time(until)
        games = league.games(bound, everything=True)
        bases = Counter(a.basis for versions in games.values() for a in versions)
        marks = list(dict.fromkeys(c for a in league.adapters for c in _live(a)))
        taught = league.teach()
        findings: dict[str, dict[str, str]] = {}
        for event_id in sorted(games):
            found = examine(
                league.rules,
                games[event_id],
                marks,
                final=None if finals is None else finals.get(event_id),
                periods=None if periods is None else periods.get(event_id),
            )
            if event_id in league.excluded:
                found["excluded"] = "left out at registration"
            elif event_id in taught["skipped"]:
                found["refused"] = taught["skipped"][event_id]
            for name, detail in found.items():
                findings.setdefault(name, {})[event_id] = detail
        for event_id, spans in sorted(league.unread.items()):
            told = [
                f"{reason}, received {stamp(start)}"
                + (f", read again from {stamp(end)}" if end is not None and end <= bound else "")
                for start, end, reason in spans
                if start <= bound
            ]
            if told:
                findings.setdefault("unread", {})[event_id] = "; ".join(told)
        references = {"score": finals, "periods": periods}
        return Audit(
            competition=key,
            until=bound,
            games=len(games),
            actions=sum(map(len, games.values())),
            learned=taught["games"],
            bases=dict(bases),
            checks=tuple(c for c in CHECKS if references.get(c, True) is not None),
            findings=findings,
        )

    def coverage(self, key: str, *, until=None) -> Coverage:
        """How much of a competition can be forecast and graded by a time.

        For each moment some model forecasts from: the events the feed had
        shown there, those with a forecast, and how many have a released
        result to grade against. With event rules it also counts the games
        with actions and those finished. Every count is bounded by ``until``.
        Nothing is forecast to produce them.
        """
        league = self._league(key)
        bound = datetime.now(UTC) if until is None else _time(until)
        games = finished = first = last = None
        bases: Counter = Counter()
        if league.rules is not None:
            stored = league.games(bound, everything=True)
            games = len(stored)
            bases = Counter(a.basis for versions in stored.values() for a in versions)
            times = [a.available_at for versions in stored.values() for a in versions]
            first, last = (min(times), max(times)) if times else (None, None)
            finished = sum(
                league.rules.terminal(reduce(league.rules, versions, strict=False))
                for event_id, versions in stored.items()
            )
        moments, timing = {}, {}
        for label in league.moments():
            checkpoint = league.sport.checkpoint(label)
            row = {}
            if checkpoint.pregame:
                listed = self.events(key, checkpoint, until=bound)
            else:
                if league.view is None:
                    continue
                scope = league.view.scope
                if league.rules is not None:
                    every = league.shown(checkpoint, in_play=False)
                    row["reached"] = sum(m.at <= bound for m in every.values())
                    row["hindsight"] = row["reached"] - sum(
                        m.at <= bound for m in league.shown(checkpoint).values()
                    )
                    how = Counter(
                        seen.quality
                        for seen in league.sighted(checkpoint).values()
                        if seen.quality != "hindsight" and seen.moment.at <= bound
                    )
                    timing[label] = {q: how[q] for q in QUALITIES if q != "hindsight"}
                listed = [EventKey.of(scope, e) for e in self._decided(key, checkpoint, bound)]
            row["forecast"] = len(listed)
            row["graded"] = sum(league.actual(event, bound) is not None for event in listed)
            row["pending"] = row["forecast"] - row["graded"]
            moments[label] = row
        return Coverage(
            competition=key,
            until=bound,
            games=games,
            finished=finished,
            excluded=len(league.excluded),
            first=first,
            last=last,
            bases=dict(bases),
            moments=moments,
            timing=timing,
        )

    def feed_health(
        self,
        key: str,
        event_id: str,
        *,
        moments: Sequence | None = None,
        keep=None,
        translate=None,
        until=None,
        late: float | None = None,
    ) -> FeedHealth:
        """How one event was collected, and what its times are worth.

        Read from the ledger: when collection began and ended, how much
        had already happened by then, the gaps between receipts, how long
        after the source's own time each play arrived, corrections and
        withdrawals, where the source's scoreboard and its play list
        disagreed, how each moment came to be shown, and when the end was
        first shown against when the list stopped changing.

        ``keep`` is the folder a follower kept its answers and poll log
        in. With it the report counts the polls, failures included. With
        ``translate`` as well, each kept answer is checked against its
        SHA-256 and reduced on its own, and the score compared with what
        the ledger held at that receipt. ``moments`` defaults to the
        moments of play the competition's models forecast from. Nothing
        is asked of any source and nothing is written.
        """
        league = self._league(key)
        if league.rules is None:
            raise Unsupported(f"{key} was registered without event rules, so it has no actions")
        event_id = identifier(event_id)
        bound = datetime.now(UTC) if until is None else _time(until)
        versions = list(league.stream(bound, event_id, everything=True))
        if not versions:
            raise Unsupported(f"the {key} feed holds no actions for {event_id} by {stamp(bound)}")
        if moments is None:
            moments = [m for m in league.moments() if not league.sport.checkpoint(m).pregame]
        polls = read = None
        if keep is not None:
            from . import follow

            polls = follow.polls(keep, event_id)
            if translate is not None:
                event = EventKey.of(league.view.scope, event_id)

                def read(line):
                    return translate(parse_json(follow.kept(keep, line["sha256"])), event)

        elif translate is not None:
            raise ValueError("translate reads the kept answers. Pass keep= with it")
        return feed_health(
            league.rules,
            versions,
            moments=moments,
            snapshots=[f.available_at for f in league.beside(SNAPSHOT, event_id, bound)] or None,
            boards=[
                (f.available_at, None if f.withdrawn else f.data)
                for f in league.beside(BOARD, event_id, bound)
            ],
            polls=polls,
            read=read,
            until=bound,
            late=policy(league.timing, late).late,
        )

    def history(self, *keys: str, until=None) -> History:
        """What happened in a competition's finished games, read from their actions.

        Scoring by period, lead changes, ties, runs, comebacks, time in the
        lead and how games stood at a moment went on to end. Only actions
        received by ``until`` count, and only games they showed had ended.
        Excluded events are left out. Name several competitions of one sport,
        such as a league's seasons, to read them as one history. Choose,
        group and describe its games with ``where``, ``group_by`` and
        ``describe``. These are descriptions of the past, not forecasts.
        """
        if not keys:
            raise ValueError("name at least one competition")
        bound = datetime.now(UTC) if until is None else _time(until)
        found = []
        for key in keys:
            league = self._league(key)
            if league.rules is None:
                raise Unsupported(f"{key} was registered without event rules")
            games = league.games(bound)
            view = league.view
            origin = {
                "competition": key,
                "scope": [view.scope.sport, view.scope.competition, view.scope.season],
                "source": league.feed,
                "mode": view.mode,
                "watermark": view.watermark,
                "until": stamp(bound),
                "action_versions": sum(map(len, games.values())),
                "bases": dict(Counter(a.basis for v in games.values() for a in v)),
                "excluded": sorted(league.excluded),
                "unread": sorted(e for e in league.unread if league.blocked(e, bound)),
            }
            told = history(league.rules, games, until=bound)
            found.append(replace(told, origin=(origin,)))
        return found[0] if len(found) == 1 else join(*found)

    def merged(self, reading, *keys: str):
        """Several competitions' finished games as one history, with each event once.

        The competitions may be different sources' accounts of the same
        games. ``reading`` is an identity registry read at a cutoff, from
        ``Identity.at``. That one cutoff bounds both: only actions
        received by it count, and only what was known by it says which
        games are one event. Where sources tell the same event, the
        source of the competition named first stands for it. Returns a
        ``Merged``, whose ``history`` is described like any other.
        """
        if not keys:
            raise ValueError("name at least one competition")
        told: dict[str, list[History]] = {}
        for key in keys:
            told.setdefault(self._league(key).feed, []).append(
                self.history(key, until=reading.cutoff)
            )
        return reading.merged({s: h[0] if len(h) == 1 else join(*h) for s, h in told.items()})

    def _decided(self, key, checkpoint, until, faithful=False):
        league = self._league(key)
        bound = datetime.now(UTC) if until is None else _time(until)
        if faithful and league.rules is None:
            raise Unsupported(
                f"{key} was registered without event rules, so how its feed came to show "
                "a moment cannot be judged"
            )
        if league.rules is not None:
            league.teach()
            sighted = league.sighted(checkpoint) if faithful else {}
            # A moment first shown together with the result was never a decision.
            rows = sorted(
                (
                    (e.event_id, _seen(m))
                    for e, m in league.shown(checkpoint).items()
                    if m.at <= bound and (not faithful or sighted[e].quality == "observed")
                ),
                key=lambda row: (row[1][0], row[0]),
            )
            found = dict(rows)
        else:
            found = decisions(
                self._feed(key, checkpoint),
                checkpoint,
                bound,
                source=league.source,
                sport=league.sport,
            )
        # A model with nothing released yet had no decision to make.
        adapter = self._supported(key, checkpoint)[0]
        if not isinstance(adapter, InPlayAdapter):
            return found
        return {e: d for e, d in found.items() if adapter.ready(checkpoint, d[0])}

    def _games(self, key, checkpoint, events, until, faithful=False):
        """Each event to replay, with its in-play decision when one pass found them all."""
        league = self._league(key)
        if faithful and (events is not None or checkpoint.pregame):
            raise Unsupported(
                "faithful chooses among the in-play decisions the feed showed. "
                "It goes with a moment of play and no events of your own"
            )
        if events is not None:
            return [(self.event(key, e), None) for e in events]
        if checkpoint.pregame:
            return [(Game(league, key, e), None) for e in self.events(key, checkpoint, until=until)]
        self._supported(key, checkpoint)
        scope = self._feed(key, checkpoint).scope
        found = self._decided(key, checkpoint, until, faithful)
        return [(Game(league, key, EventKey.of(scope, e)), d) for e, d in found.items()]

    def replay(
        self,
        key: str,
        *,
        as_of="pregame",
        events: Iterable | None = None,
        until=None,
        faithful: bool = False,
    ) -> Iterator[Future]:
        """Walk past events through the same interface used for a live question.

        ``as_of`` is a named moment. Without ``events`` the replay covers every
        event with a decision at that moment: stored pregame decisions, or for
        a moment in play the events the ledger feed shows reaching it.
        ``until`` bounds what the replay may read, so a rerun with the same
        bound returns the same forecasts. ``faithful`` keeps only the
        decisions made in time, as in ``events``.
        """
        checkpoint = self._league(key).sport.checkpoint(as_of)
        at = None if until is None else _time(until)
        games = self._games(key, checkpoint, events, until, faithful)
        return (game._at(checkpoint, at, None, decided) for game, decided in games)

    def score(
        self,
        key: str,
        questions: Sequence,
        *,
        outcomes: Mapping | None = None,
        as_of="pregame",
        events: Iterable | None = None,
        until=None,
        select=None,
        group=None,
        assume: str | None = None,
        card: Scorecard | None = None,
        faithful: bool = False,
    ) -> Scorecard:
        """Grade replayed forecasts against released outcomes.

        Outcomes map each event to its realized quantities, keyed by
        ``EventKey``. A plain event ID works while it names one replayed event.
        Adapters that carry their own released results supply them when
        ``outcomes`` is omitted. Events without an outcome stay pending.
        ``until`` bounds those results as well as the forecasts: a result
        released later is pending, and a later correction is not applied.
        Outcomes you pass yourself are taken as given.

        ``faithful`` grades only the in-play forecasts that could have been
        made in time, as in ``events``. A score over a moment that had
        passed before collection began says how the model does with a
        right score, and nothing about what it knew when.
        """
        league = self._league(key)
        card = Scorecard() if card is None else card
        checkpoint = league.sport.checkpoint(as_of)
        at = None if until is None else _time(until)
        games = self._games(key, checkpoint, events, until, faithful)
        named = Counter(game.event_id for game, _ in games)
        graded = set()
        for game, decided in games:
            future = game._at(checkpoint, at, None, decided)
            event = future.provenance.event
            if event in graded:
                raise Ambiguous(f"{event} is listed more than once")
            graded.add(event)
            if select is not None and not select(future):
                continue
            actual = None
            if outcomes is not None:
                actual = outcomes.get(event)
                if actual is None and event.event_id in outcomes:
                    if named[event.event_id] > 1:
                        raise Ambiguous(
                            f"{event.event_id} names more than one replayed event. "
                            "Key its outcomes by EventKey"
                        )
                    actual = outcomes[event.event_id]
            else:
                actual = league.actual(event, at)
            if actual is None:
                card.pending += 1
                continue
            origin = "released" if outcomes is None else "supplied"
            card.add(future, actual, questions, group=group, assume=assume, origin=origin)
        return card


class Game:
    """One event. Ask what was known, or what may happen, from any supported moment."""

    def __init__(
        self,
        league: _League,
        key: str,
        event: EventKey | str,
        scenario: Scenario | None = None,
    ):
        self._league = league
        self.key = key
        # The full key, when the event was named with its season.
        self.event = event if isinstance(event, EventKey) else None
        self.event_id = self.event.event_id if self.event else event
        self._ref = event
        self._scenario = scenario

    @property
    def sport(self) -> Sport:
        return self._league.sport

    def checkpoints(self) -> list[str]:
        """Moments some registered model can forecast from."""
        return self._league.moments()

    def _covered(self) -> bool:
        view = self._league.view
        return view is not None and (
            self.event is None or self.event == EventKey.of(view.scope, self.event_id)
        )

    def _view(self):
        """The ledger view, once it is known to cover this event's season."""
        view = self._league.view
        if view is None:
            raise Unsupported(f"{self.key} was registered without a ledger view")
        if not self._covered():
            raise Unsupported(
                f"the {self.key} ledger view covers {view.scope.competition} "
                f"{view.scope.season}, not {self.event}"
            )
        return view

    def known(self, as_of="now") -> Known:
        """The ledger's view of this event at one instant."""
        league = self._league
        return known(
            self._view(), self.event_id, _time(as_of), source=league.source, sport=league.sport
        )

    def _rules(self) -> SportRules:
        if self._league.rules is None:
            raise Unsupported(
                f"{self.key} was registered without event rules, so it has no actions to read"
            )
        return self._league.rules

    def actions(self, as_of="now") -> list[Action]:
        """This event's actions as the ledger held them at one instant, in order.

        Corrections received by then are applied and withdrawn actions are
        left out. Raises ``ValueError`` from the time one of the event's
        stored actions cannot be read.
        """
        self._rules()
        self._view()  # Refuses an event the view's season does not cover.
        at = _time(as_of)
        self._league.readable(self.event_id, at)
        return current(self._league.stream(at, self.event_id, everything=True))

    def state(self, as_of="now") -> State:
        """Where this event stood at one instant, derived from its actions.

        An action the sport's rules do not allow is passed over and counted
        in ``skipped``.
        """
        return reduce(self._rules(), self.actions(as_of), strict=False)

    def lineups(self, starters: Mapping, as_of="now") -> Lineups:
        """Who was on the floor through this event, as its actions stood at one instant.

        ``starters`` gives each side's players at the start, in the
        identifiers the actions use. See ``statseye.engine.lineups``.
        """
        return lineups(self._rules(), self.actions(as_of), starters)

    def units(self, as_of="now") -> Units:
        """This event as periods and possessions, drives, sequences or service games.

        Built from its actions as they stood at one instant, so a unit
        still going on then is left open. See ``statseye.engine.units``.
        """
        return units(self._rules(), self.actions(as_of))

    def scenario(self, **changes) -> "Game":
        """A hypothetical version of this event. Its forecasts are marked counterfactual."""
        if self._scenario is not None:
            raise ValueError("start a combined scenario from the original event")
        return Game(self._league, self.key, self._ref, Scenario(**changes))

    def forecast(self, as_of="now", *, state: GameState | None = None, at=None) -> Future:
        """Forecast from the latest supported moment at or before ``as_of``.

        ``as_of`` is 'now', 'pregame', a named moment such as 'halftime' or
        '4Q 02:00', or a timestamp. A timestamp never selects a later decision.
        Pass ``state`` to supply the score yourself when no ledger feed holds it.
        In a competition registered with event rules the score comes from the
        ledger's actions: the one the feed first showed at that moment.
        With a named moment, ``at`` bounds what the forecast may use: the feed
        and the model's released games up to that time, or the time a supplied
        score was known.
        """
        return self._ask(as_of, state, at, None)

    def simulate(
        self,
        as_of="now",
        *,
        draws: int | None = None,
        seed: int | None = None,
        state: GameState | None = None,
        at=None,
    ) -> Future:
        """Draw whole games from the latest supported moment at or before ``as_of``.

        Every quantity in the result comes from the same simulated games, so
        one question may span the result, the scores and any players. The
        same event, seed and draw count return the same forecast. ``draws``
        and ``seed`` default to the simulator's own. The moment and ``at``
        work as in ``forecast``. A scenario draws from the same random
        streams as the original event, so ``compare`` is paired.
        """
        return self._ask(as_of, state, at, {"draws": draws, "seed": seed})

    def _ask(self, as_of, state, at, sample):
        league = self._league
        named = isinstance(as_of, Checkpoint) or (
            isinstance(as_of, str) and as_of != "now" and not _is_time(as_of)
        )
        if named:
            return self._at(
                league.sport.checkpoint(as_of),
                None if at is None else _time(at),
                state,
                sample=sample,
            )
        if at is not None:
            raise ValueError("at accompanies a named moment")
        at = _time(as_of)
        if state is not None:
            raise ValueError("a supplied score needs a named moment, not a timestamp")
        live = sorted(
            {c for a in league.adapters if _able(a, sample) for c in _live(a)},
            key=lambda c: -c.elapsed,
        )
        if self._covered():
            for checkpoint in live:
                decided = self._reached(checkpoint, at)
                if decided is not None:
                    return self._at(checkpoint, at, None, decided, sample=sample)
        return self._at(league.sport.checkpoint("pregame"), at, None, sample=sample)

    def _reached(self, checkpoint, until):
        league = self._league
        if league.rules is not None:
            self._view()  # Refuses an event the view's season does not cover.
            shown = league.shown(checkpoint).get(EventKey.of(league.view.scope, self.event_id))
            return None if shown is None or shown.at > until else _seen(shown)
        return reached(
            self._view(),
            self.event_id,
            checkpoint,
            until,
            source=league.source,
            sport=league.sport,
        )

    def sighting(self, as_of, *, at=None, late: float | None = None) -> Sighting | None:
        """How the feed came to show this event at a named moment, or None while it has not.

        ``observed`` when an earlier receipt showed the event short of the
        moment, ``backlog`` when the first thing received already showed it
        passed, ``delayed`` when it was shown more than ``late`` seconds
        behind (the competition's own allowance when left out), ``hindsight`` when it came with the result, ``unavailable``
        when the times are not receipts. ``at`` bounds the reading. A
        forecast from a backlog has the right score and a time that says
        only when collection began.
        """
        league, rules = self._league, self._rules()
        self._view()
        checkpoint = league.sport.checkpoint(as_of)
        bound = datetime.now(UTC) if at is None else _time(at)
        league.readable(self.event_id, bound)
        taken = league.beside(SNAPSHOT, self.event_id, bound)
        return sighting(
            rules,
            league.stream(bound, self.event_id, everything=True),
            checkpoint,
            receipts=[f.available_at for f in taken] or None,
            late=policy(league.timing, late).late,
        )

    def _hindsight(self, checkpoint, until) -> bool:
        """Whether the feed showed the moment only once regulation had ended."""
        league = self._league
        if league.rules is None:
            return False
        versions = list(league.stream(until, self.event_id))
        return first_shown(league.rules, versions, checkpoint) is not None

    def _at(
        self,
        checkpoint: Checkpoint,
        at: datetime | None,
        state: GameState | None,
        decided: tuple[datetime, GameState] | None = None,
        *,
        sample: dict | None = None,
    ) -> Future:
        league = self._league
        adapter = next(
            (a for a in league.adapters if _able(a, sample) and a.supports(checkpoint)), None
        )
        if adapter is None and sample is not None:
            raise Unsupported(f"no {self.key} model simulates games from {checkpoint}")
        if adapter is None:
            raise Unsupported(
                f"no {self.key} model forecasts from {checkpoint}. Supported: {self.checkpoints()}"
            )
        seen = None
        if not checkpoint.pregame and league.rules is not None:
            league.teach()
        if not checkpoint.pregame and state is None:
            if league.view is None:
                raise Unsupported(
                    f"{self.key} has no ledger feed. Pass state=GameState(...) for {checkpoint}"
                )
            bound = at or datetime.now(UTC)
            if self.event_id in league.excluded:
                raise Unsupported(f"{self.event_id} is excluded from the {self.key} actions")
            decided = decided or self._reached(checkpoint, bound)
            if decided is None and self._hindsight(checkpoint, bound):
                raise Unsupported(
                    f"the feed first showed {self.event_id} reaching {checkpoint} together "
                    "with its result, so there was nothing left to forecast"
                )
            if decided is None:
                raise Unsupported(f"the feed has not shown {self.event_id} reaching {checkpoint}")
            cutoff, state = decided
            seen = known(
                self._view(), self.event_id, cutoff, source=league.source, sport=league.sport
            )
        ask = adapter.forecast if sample is None else adapter.simulate
        future = ask(
            self._ref,
            checkpoint=checkpoint,
            known=seen,
            state=state,
            scenario=self._scenario,
            at=at,
            **(sample or {}),
        )
        # Whatever the model, the answer describes an event the rules allow.
        future = lawful(future, final_rule(league.sport, league.rules), state)
        if seen is not None and league.rules is not None:
            future = _marked(future, league, checkpoint, self._ref)
        issued = future.provenance.as_of
        if at is not None and issued is not None and issued > at:
            raise Unsupported(f"the {checkpoint} decision for {self.event_id} comes after {at}")
        return future

    def __repr__(self):
        return f"Game({self.key} {self.event or self.event_id})"


STALE = {
    "backlog": (
        "backlog: {moment} had already passed when the first answer for this event "
        "arrived, so the forecast is dated when collection began and not when {moment} "
        "was reached"
    ),
    "delayed": (
        "delayed: the feed showed {moment} more than {late:g} seconds after it was "
        "reached, by the source's own time or after a gap in collection"
    ),
}


def _marked(future: Future, league, checkpoint, event) -> Future:
    """Say so on a forecast whose moment the feed did not show in time."""
    if isinstance(event, str):
        event = EventKey.of(league.view.scope, event)
    seen = league.sighted(checkpoint).get(event)
    if seen is None or seen.quality not in STALE:
        return future
    note = STALE[seen.quality].format(moment=checkpoint, late=league.timing.late)
    provenance = replace(future.provenance, warnings=(*future.provenance.warnings, note))
    return Future(
        future.branches,
        provenance,
        absent=future.absent,
        explanation=future.explanation,
        track=future._track,
        raw=future.raw,
    )


def _able(adapter, sample) -> bool:
    """Whether an adapter can answer: any can forecast, some can simulate."""
    return sample is None or isinstance(adapter, SimulationAdapter)


def _live(adapter):
    """The moments of play an adapter forecasts from."""
    return tuple(adapter.checkpoints()) if isinstance(adapter, InPlayAdapter) else ()


def _is_time(text: str) -> bool:
    try:
        instant(text)
    except ValueError:
        return False
    return True


def _time(value) -> datetime:
    if isinstance(value, str) and value == "now":
        return datetime.now(UTC)
    return instant(value)
