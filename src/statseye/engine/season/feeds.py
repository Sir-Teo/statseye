"""Read a season's fixtures out of ledgers, bounded at a cutoff.

A ``Feed`` is one source's schedule and results in one pinned ledger
view. Several are read in order of preference. Nothing is written, and
a fact that arrived after the cutoff, or was stored after the view's
watermark, is never seen.
"""

import math
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from numbers import Real

from ...core import identifier, instant, stamp
from ..future import Unsupported
from ..grammar import FACT, Action, SportRules, State, current, refused
from ..intake import BOARD, CURSOR
from .competition import REGULAR, Competition
from .proof import FEW
from .snapshot import Listing, Result, Season, freeze

OTHER_SIDES, NO_SCORE = "the result has other sides", "the result has no score"
UNREADABLE = "the result cannot be read"


def read_result(value: Mapping, home: str, away: str) -> Result:
    """A ``result`` fact's value, in any of the forms the repository's sources store.

    ``teams`` gives each side's box with its ``pts``, ``score`` or
    ``points`` each side's score, and ``winner`` a side's ID, or None for
    a draw. Seasons and studies both read results here and nowhere else.
    Every score given is checked, also where the other side has none,
    and a side's score must be the same in every form. A result that
    names other sides, gives two scores for a side, or has no whole
    score and no winner is refused: a score nobody gave is no draw, and
    half of one gives no margin.
    """
    scores = {k: value[k] for k in ("score", "points") if k in value}
    if "teams" in value:
        boxes = value["teams"]
        if not isinstance(boxes, Mapping) or not all(
            isinstance(b, Mapping) for b in boxes.values()
        ):
            raise ValueError(UNREADABLE)
        scores["teams"] = {t: box.get("pts") for t, box in boxes.items()}
    if not scores and "winner" not in value:
        raise ValueError("a result needs teams, score or winner")
    told: dict[str, set[int]] = {home: set(), away: set()}
    for score in scores.values():
        if not isinstance(score, Mapping):
            raise ValueError(UNREADABLE)
        if set(score) != {home, away}:
            raise ValueError(OTHER_SIDES)
        for side, x in score.items():
            if x is not None:
                told[side].add(_whole(x))
    if any(len(x) > 1 for x in told.values()):
        raise ValueError("the result gives two different scores")
    if not all(told.values()):
        if scores and value.get("winner") is None:
            raise ValueError(NO_SCORE)
        return Result(_won(value["winner"], home, away))
    result = Result.score(*(min(told[side]) for side in (home, away)))
    won = _won(value["winner"], home, away) if "winner" in value else result.winner
    if result.winner == 0:
        # Level at the end, and perhaps decided by something the score does not hold.
        return Result(won, result.home, result.away)
    if won != result.winner:
        raise ValueError("the result names a winner who did not score more")
    return result


def _whole(score) -> int:
    if isinstance(score, bool) or not isinstance(score, Real):
        raise ValueError("the result has a score that is no number")
    if not math.isfinite(score) or int(score) != score:
        raise ValueError("the result has a score that is no whole number")
    if score < 0:
        raise ValueError("the result has a score below nothing")
    return int(score)


def named(value: Mapping) -> tuple:
    """The sides a result names of itself. One that gives only a winner may not name both."""
    told = (value.get(k) for k in ("teams", "score", "points"))
    return next((tuple(x) for x in told if x and isinstance(x, Mapping)), ())


def _arrived(view, source: str, kinds: tuple[str, ...], after, until) -> list:
    """Which games something of these kinds arrived of, and when, without reading what it says."""
    rows = view.ledger._db.execute(
        "SELECT DISTINCT event, available FROM facts WHERE scope=? AND available>? "
        "AND available<=? AND batch<=? AND source=? AND (?='historical' OR basis='recorded') "
        f"AND kind IN ({','.join('?' * len(kinds))})",
        (view.scope.key, stamp(instant(after)), stamp(instant(until)), view.watermark, source,
         view.mode, *kinds),
    )  # fmt: skip
    return [(id, instant(at)) for id, at in rows]


def _action(fact) -> Action | None:
    try:
        return Action.of(fact)
    except (ValueError, TypeError):
        return None


def _won(winner, home, away) -> int:
    if winner is None:
        return 0
    if winner not in (home, away):
        raise ValueError("the winner is neither side")
    return 1 if winner == home else -1


def doubts(rules: SportRules, state: State, skipped: Iterable[Action], board) -> tuple[str, bool]:
    """What else a source says of a game its actions show over, and if the winner still stands.

    Nothing is said where its scoreboard gives the same score and the
    rules refused none of its scores. Scores they refused may each have
    counted or not, so the winner stands only if no count of them, and
    no scoreboard, gives another one.
    """
    won = rules.winner(state)
    way = 0 if won is None else 1 if won == "home" else -1
    told, accounts = [], []
    lost = [a for a in skipped if a.points]
    if lost:
        points = {side: sum(a.points for a in lost if a.side == side) for side in ("home", "away")}
        told.append(
            f"its rules refuse {len(lost)} of its scores, worth {points['away']}-{points['home']}"
        )
        accounts += [
            (state.home + points["home"], state.away), (state.home, state.away + points["away"]),
        ]  # fmt: skip
    shown = (board or {}).get("home"), (board or {}).get("away")
    if None not in shown and shown != (state.home, state.away):
        told.append(f"its own scoreboard shows {shown[1]}-{shown[0]}")
        accounts.append(shown)
    # Where points do not add up to the score, as in tennis, a lost one may have turned anything.
    stands = all((h > a) - (h < a) == way for h, a in accounts)
    stands = stands and (not lost or rules.sport.clock)
    if not told:
        return "", True
    return f"its actions end {state.away}-{state.home}, and " + " and ".join(told), bool(stands)


class Told:
    """What was said of the last games that were read from one source, so as not to read it again.

    Facts are only ever added to a ledger. So a reading that reaches no
    less far than the one before, in time and in what the ledger held,
    and finds as many facts, finds the same ones.
    """

    def __init__(self, most: int = 256):
        self.most = most
        self._facts: OrderedDict[tuple, tuple] = OrderedDict()
        self._read: OrderedDict[str, tuple] = OrderedDict()

    def facts(self, view, cutoff, id: str, kind: str, read: Callable[[], list]) -> list:
        key, until = (id, kind), stamp(instant(cutoff))
        (n,) = view.ledger._db.execute(
            # The pluses keep it to this event's rows. By time it would pass over all before.
            "SELECT count(*) FROM facts WHERE scope=? AND event=? AND kind=? AND +available<=? "
            "AND +batch<=?",
            (view.scope.key, id, kind, until, view.watermark),
        ).fetchone()
        if not n:
            return []  # Most games of a season have not begun, and would push out the rest.
        held = self._facts.get(key)
        if held is None or held[0] > until or held[1] > view.watermark or held[2] != n:
            held = until, view.watermark, n, read()
        return _keep(self._facts, key, (until, view.watermark, n, held[3]), self.most)[3]

    def read(self, id: str, facts: list) -> list[Action]:
        """The facts as actions. Raises for one that nobody can read, each time."""
        held = self._read.get(id)
        if held is None or held[0] is not facts:
            held = facts, [Action.of(f) for f in facts]
        return list(_keep(self._read, id, held, self.most)[1])


def _keep(where: OrderedDict, key, value, most: int):
    where[key] = value
    where.move_to_end(key)
    while len(where) > most:
        where.popitem(last=False)
    return value


@dataclass(frozen=True)
class Feed:
    """One source's schedule and results, in one ledger view.

    ``stage`` reads a fixture's stage and whether it counts in the
    standings from its ID and its schedule. With ``rules``, the action
    facts from ``actions`` say which games are under way and which the
    play list shows over, where no result has been received. They are
    read from ``plays``, a view of another ledger, where that is given:
    a follower takes a game's actions into a ledger of their own.
    """

    view: object
    source: str
    stage: Callable[[str, Mapping], tuple[str, bool]] = lambda id, value: (REGULAR, True)
    rules: SportRules | None = None
    actions: str | None = None
    plays: object | None = None
    told: "Told | None" = field(default=None, compare=False, repr=False)
    """What was read of these ledgers before, if it is kept."""

    def said(self, cutoff, id: str, kind: str = FACT) -> list:
        """Every fact of one kind that a game's actions come with, received by a cutoff."""
        source, view = self.actions or self.source, self.plays or self.view
        read = lambda: [  # noqa: E731
            f for f in view.changes(cutoff, kind=kind, event_id=id) if f.source == source
        ]
        return read() if self.told is None else self.told.facts(view, cutoff, id, kind, read)

    def heard(self, cutoff, id: str) -> datetime | None:
        """When a game's list was last looked at by a cutoff, where that is on record.

        Each look leaves a fact, thousands to a game, so they are not read one by one.
        """
        source, view = self.actions or self.source, self.plays or self.view
        (last,) = view.ledger._db.execute(
            "SELECT max(+available) FROM facts WHERE scope=? AND event=? AND source=? AND kind=? "
            "AND +available<=? AND +batch<=? AND (?='historical' OR basis='recorded')",
            (view.scope.key, id, source, CURSOR, stamp(instant(cutoff)), view.watermark, view.mode),
        ).fetchone()
        return None if last is None else instant(last)

    def board(self, cutoff, id: str):
        """The last fact told of a game's own scoreboard by a cutoff. It may be that it was withdrawn.

        One that was withdrawn says nothing any more, and nor does the one before it.
        """
        return max(self.said(cutoff, id, BOARD), key=lambda f: f.available_at, default=None)

    def listings(self, cutoff) -> Iterable[Listing]:
        cutoff = instant(cutoff)
        results = {
            f.event_id: f for f in self.view.at(cutoff, kind="result") if f.source == self.source
        }
        schedule = [f for f in self.view.at(cutoff, kind="schedule") if f.source == self.source]
        # A result says more than the actions, so only games without one are played through.
        states = self._states(cutoff, [f.event_id for f in schedule if f.event_id not in results])
        for fact in schedule:
            value, id = fact.data, fact.event_id
            sides = [*value.get("participants", ()), None, None][:2]
            facts, status = [fact], value["status"]
            result, doubt = None, ""
            if id in results:
                facts.append(results[id])
                result = read_result(results[id].data, *sides)
            elif id in states:
                state, _, doubt, _ = states[id]
                if state is None:
                    status = "started"
                elif self.rules.terminal(state):
                    status, result = "final", self._ended(states[id])
                elif state.phase != "pregame":
                    status = "started"
            stage, counts = self.stage(id, value)
            known = [f.available_at for f in facts]
            if id in states and id not in results:
                known.append(states[id][1])
            yield Listing(
                source=self.source,
                id=id,
                home=sides[0],
                away=sides[1],
                starts=value.get("starts_at"),
                status=status,
                result=result,
                neutral=bool(value.get("neutral", False)),
                stage=stage,
                counts=counts,
                conditional=bool(value.get("if_necessary", False)),
                basis=fact.basis,
                known_at=max(known),
                revision=fact.revision,
                doubt=doubt,
            )

    def history(self, cutoff, id: str) -> list[Action]:
        """Every version of a game's actions received by a cutoff. Refuses one it cannot read."""
        return self._read(id, self.said(cutoff, id))

    def _read(self, id: str, facts: list) -> list[Action]:
        return [Action.of(f) for f in facts] if self.told is None else self.told.read(id, facts)

    def _states(self, cutoff, ids) -> dict:
        if self.rules is None:
            return {}
        found = {}
        for id in ids:
            if facts := self.said(cutoff, id):
                played = self._played(lambda: self._read(id, facts))  # noqa: B023
                found[id] = self._state(cutoff, id, facts, played)
        return found

    def _played(self, read: Callable[[], list]) -> tuple:
        """What a game's actions come to, and which of them the rules refused."""
        try:
            return refused(self.rules, current(read()))
        except (ValueError, TypeError):
            # A game with an action nobody can read is under way for all that is known.
            return None, ()

    def _state(self, cutoff, id: str, facts: list, played: tuple) -> tuple:
        arrived, doubt, stands = max(f.available_at for f in facts), "", True
        state, skipped = played
        if state is not None and self.rules.terminal(state):
            board = self.board(cutoff, id)
            if board is not None:
                arrived = max(arrived, board.available_at)
            shown = None if board is None or board.withdrawn else board.data
            doubt, stands = doubts(self.rules, state, skipped, shown)
        return state, arrived, doubt, stands

    def _ended(self, state: tuple) -> Result | None:
        """The result that a game's actions come to, where they end it and nothing speaks against."""
        state, _, _, stands = state
        if state is None or not self.rules.terminal(state) or not stands:
            return None
        won = self.rules.winner(state)
        return Result(0 if won is None else 1 if won == "home" else -1, state.home, state.away)

    def acted(self, after, until) -> list[str]:
        """The games of whose actions or scoreboard something arrived in this time."""
        if self.rules is None:
            return []
        view, source = self.plays or self.view, self.actions or self.source
        return sorted({id for id, _ in _arrived(view, source, (FACT, BOARD), after, until)})

    def relisted(self, after, until) -> list[tuple[str, datetime]]:
        """The games this source listed in this time, anew or another way, and when."""
        return _arrived(self.view, self.source, ("schedule",), after, until)

    def claim(self, until, fact) -> Result | None:
        """What a result on record says, by the sides its source lists. None where it says none."""
        listed = [f for f in self.view.changes(until, kind="schedule", event_id=fact.event_id)
                  if f.source == self.source and not f.withdrawn]  # fmt: skip
        if fact.withdrawn or not listed:
            return None
        try:
            return read_result(fact.data, *listed[-1].data.get("participants", ()))
        except (LookupError, ValueError, TypeError):
            return None

    def turns(self, after, until, id: str) -> list[tuple[datetime, Result | None]]:
        """Each time in this span at which a game's actions may have begun to say another result.

        With what they said from then on. A list is played through as it
        stood at its last arrival and back from there for as long as it
        ended the game, and again around each scoreboard and each thing
        that was told late or told anew, since only those can take an end
        back or give it again.
        """
        if self.rules is None:
            return []
        facts = self.said(until, id)
        shown = {f.available_at for f in self.said(until, id, BOARD)}
        told = {f.available_at for f in facts} | shown
        times = sorted(t for t in told if t <= until)
        if not facts or times[-1] <= after:
            return []
        found: dict[datetime, Result | None] = {}
        rows = [(f, _action(f)) for f in facts]
        # What the actions alone come to, by how many had arrived. A scoreboard changes none.
        played: dict[int, tuple] = {}

        def ended(n: int) -> Result | None:
            at = times[n]
            if at not in found:
                held = [(f, a) for f, a in rows if f.available_at <= at]
                if not held:
                    found[at] = None
                    return None
                if len(held) not in played:
                    played[len(held)] = self._played(lambda: [a for _, a in held])
                said = [f for f, _ in held]
                found[at] = self._ended(self._state(at, id, said, played[len(held)]))
            return found[at]

        # Around what was of something earlier, of something told before, or a scoreboard.
        late, last = [len(times) - 1], -1
        by: dict[datetime, list[int]] = {}
        for f, a in rows:
            new = a is None or f.withdrawn or f.revision > 1
            by.setdefault(f.available_at, []).append(-1 if new else a.sequence)
        for n, at in enumerate(times):
            new = by.get(at, [])
            if at in shown or (new and min(new) < last):
                late += (n, n - 1)
            last = max([last, *new])
        for n in late:
            while n >= 0 and times[n] > after and ended(n) is not None:
                n -= 1
        turned = [(t, r) for t, r in sorted(found.items()) if t > after]
        # Nothing after nothing is no turn. A game under way has a scoreboard for every basket.
        return [x for n, x in enumerate(turned) if not n or x[1] or turned[n - 1][1]]

    def origin(self) -> dict:
        scope = self.view.scope
        return {
            "source": self.source,
            "scope": [scope.sport, scope.competition, scope.season],
            "mode": self.view.mode,
            "watermark": self.view.watermark,
            **({} if self.plays is None else {"plays": self.plays.watermark}),
        }


def _provable(rules: Competition):
    """Whether a place can be proved, or when."""
    if rules.ranking is None:
        return False
    if rules.ranking.order == "points":
        return f"once at most {FEW} games are left"
    return not rules.draws


class Seasons:
    """A competition's seasons, each with its rules and the ledgers it is read from."""

    def __init__(self):
        self._held: dict[tuple[str, str], tuple] = {}

    def add(self, competition: Competition, feeds, *, identity=None, provider=None) -> None:
        key = (identifier(competition.key), identifier(competition.season))
        if key in self._held:
            raise ValueError(f"{competition.key} {competition.season} is already registered")
        feeds = tuple(feeds)
        if not feeds:
            raise ValueError("name at least one feed")
        for feed in feeds:
            scope = feed.view.scope
            if (scope.sport, scope.season) != (competition.sport, competition.season):
                raise ValueError(f"{feed.source} covers {scope}, not this season")
        # Pinned now, like the views: a judgment stored later does not change an answer.
        mark = None if identity is None else identity.ledger.watermark
        self._held[key] = (competition, feeds, identity, mark, provider)

    def listed(self) -> list[tuple[str, str]]:
        return sorted(self._held)

    def capabilities(self, key: str | None = None) -> dict[str, list[dict]]:
        """What can be asked of each season registered. Nothing is read to say so."""
        found: dict[str, list[dict]] = {}
        for (name, season), (rules, feeds, identity, _, provider) in sorted(
            self._held.items(), key=lambda item: item[0]
        ):
            if key is None or name == key:
                rounds = [] if rules.bracket is None else list(rules.bracket.rounds)
                found.setdefault(name, []).append(
                    {
                        "season": season,
                        "rules": rules.version,
                        "sources": [feed.source for feed in feeds],
                        "places": rules.ranking is not None,
                        "rounds": rounds,
                        "rosters": identity is not None,
                        "provider": None if provider is None else provider.to_dict()["provider"],
                        "can": {
                            "season": True,
                            "simulate": "a provider must be passed" if provider is None else True,
                            "certain": _provable(rules),
                            "champion": bool(rounds),
                        },
                    }
                )
        return found

    def read(self, key: str, season: str, as_of, *, confidence: float = 1.0) -> Season:
        if (key, str(season)) not in self._held:
            raise Unsupported(
                f"no rules are registered for {key} {season}. Registered: {self.listed()}"
            )
        competition, feeds, identity, mark, provider = self._held[key, str(season)]
        found = read_season(
            competition, feeds, as_of, identity=identity, mark=mark, confidence=confidence
        )
        if provider is not None:
            object.__setattr__(found, "provider", provider)
        return found


def read_season(
    competition: Competition, feeds, as_of, *, identity=None, mark=None, confidence: float = 1.0
) -> Season:
    """A season as its feeds had it at a time, and each team's players where names are known."""
    cutoff = instant(as_of)
    reading, rosters = None, {}
    if identity is not None:
        reading = identity.at(cutoff, confidence=confidence, watermark=mark)
        for team in competition.ids:
            members = sorted({m.participant for m in reading.roster(team, cutoff)})
            if members:
                rosters[team] = members
    return freeze(
        competition,
        [listing for feed in feeds for listing in feed.listings(cutoff)],
        cutoff,
        reading=reading,
        origin={"feeds": [feed.origin() for feed in feeds]},
        rosters=rosters,
    )


__all__ = ["Feed", "Seasons", "named", "read_result"]
