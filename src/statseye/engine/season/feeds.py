"""Read a season's fixtures out of ledgers, bounded at a cutoff.

A ``Feed`` is one source's schedule and results in one pinned ledger
view. Several are read in order of preference. Nothing is written, and
a fact that arrived after the cutoff, or was stored after the view's
watermark, is never seen.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from ...core import identifier, instant
from ..future import Unsupported
from ..grammar import FACT, Action, SportRules, State, current, refused
from ..intake import BOARD
from .competition import REGULAR, Competition
from .proof import FEW
from .snapshot import Listing, Result, Season, freeze


def read_result(value: Mapping, home: str, away: str) -> Result:
    """A ``result`` fact's value, in any of the forms the repository's sources store.

    ``teams`` gives each side's box with its ``pts``, ``score`` each
    side's score, and ``winner`` a side's ID, or None for a draw.
    """
    if "teams" in value:
        return Result.score(int(value["teams"][home]["pts"]), int(value["teams"][away]["pts"]))
    if "score" in value:
        result = Result.score(int(value["score"][home]), int(value["score"][away]))
        if "winner" in value and result.winner == 0 and value["winner"] is not None:
            # Level at the end, and decided by something the score does not hold.
            return Result(_won(value["winner"], home, away), result.home, result.away)
        return result
    if "winner" in value:
        return Result(_won(value["winner"], home, away))
    raise ValueError("a result needs teams, score or winner")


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

    def said(self, cutoff, id: str, kind: str = FACT) -> list:
        """Every fact of one kind that a game's actions come with, received by a cutoff."""
        source, view = self.actions or self.source, self.plays or self.view
        return [f for f in view.changes(cutoff, kind=kind, event_id=id) if f.source == source]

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
                state, _, doubt, stands = states[id]
                if state is None:
                    status = "started"
                elif self.rules.terminal(state):
                    status = "final"
                    if stands:
                        won = self.rules.winner(state)
                        way = 0 if won is None else 1 if won == "home" else -1
                        result = Result(way, state.home, state.away)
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
        return [Action.of(fact) for fact in self.said(cutoff, id)]

    def _states(self, cutoff, ids) -> dict:
        if self.rules is None:
            return {}
        found = {}
        for id in ids:
            facts = self.said(cutoff, id)
            if not facts:
                continue
            arrived, doubt, stands = max(f.available_at for f in facts), "", True
            try:
                state, skipped = refused(self.rules, current([Action.of(f) for f in facts]))
            except (ValueError, TypeError):
                # A game with an action nobody can read is under way for all that is known.
                state = None
            if state is not None and self.rules.terminal(state):
                board = self.board(cutoff, id)
                if board is not None:
                    arrived = max(arrived, board.available_at)
                shown = None if board is None or board.withdrawn else board.data
                doubt, stands = doubts(self.rules, state, skipped, shown)
            found[id] = state, arrived, doubt, stands
        return found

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


__all__ = ["Feed", "Seasons", "read_result"]
