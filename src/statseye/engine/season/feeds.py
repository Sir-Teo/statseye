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
from ..grammar import FACT, Action, SportRules, current, reduce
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


@dataclass(frozen=True)
class Feed:
    """One source's schedule and results, in one ledger view.

    ``stage`` reads a fixture's stage and whether it counts in the
    standings from its ID and its schedule. With ``rules``, the action
    facts from ``actions`` say which games are under way and which the
    play list shows over, where no result has been received.
    """

    view: object
    source: str
    stage: Callable[[str, Mapping], tuple[str, bool]] = lambda id, value: (REGULAR, True)
    rules: SportRules | None = None
    actions: str | None = None

    def listings(self, cutoff) -> Iterable[Listing]:
        cutoff = instant(cutoff)
        results = {
            f.event_id: f for f in self.view.at(cutoff, kind="result") if f.source == self.source
        }
        states = self._states(cutoff)
        for fact in self.view.at(cutoff, kind="schedule"):
            if fact.source != self.source:
                continue
            value, id = fact.data, fact.event_id
            sides = [*value.get("participants", ()), None, None][:2]
            facts, status = [fact], value["status"]
            result = None
            if id in results:
                facts.append(results[id])
                result = read_result(results[id].data, *sides)
            elif id in states:
                state = states[id][0]
                if state is None:
                    status = "started"
                elif self.rules.terminal(state):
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
            )

    def _states(self, cutoff) -> dict:
        if self.rules is None:
            return {}
        games: dict[str, list[Action]] = {}
        broken: dict[str, object] = {}
        for fact in self.view.changes(cutoff, kind=FACT):
            if fact.source == (self.actions or self.source):
                try:
                    games.setdefault(fact.event_id, []).append(Action.of(fact))
                except (ValueError, TypeError):
                    broken[fact.event_id] = fact.available_at
        found = {}
        for id, held in games.items():
            state = reduce(self.rules, current(held), strict=False) if held else None
            arrived = [a.available_at for a in held]
            if id in broken:
                # A game with an action nobody can read is under way for all that is known.
                state, arrived = None, [*arrived, broken[id]]
            found[id] = state, max(arrived)
        return found

    def origin(self) -> dict:
        scope = self.view.scope
        return {
            "source": self.source,
            "scope": [scope.sport, scope.competition, scope.season],
            "mode": self.view.mode,
            "watermark": self.view.watermark,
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
        cutoff = instant(as_of)
        reading, rosters = None, {}
        if identity is not None:
            reading = identity.at(cutoff, confidence=confidence, watermark=mark)
            for team in competition.ids:
                members = sorted({m.participant for m in reading.roster(team, cutoff)})
                if members:
                    rosters[team] = members
        found = freeze(
            competition,
            [listing for feed in feeds for listing in feed.listings(cutoff)],
            cutoff,
            reading=reading,
            origin={"feeds": [feed.origin() for feed in feeds]},
            rosters=rosters,
        )
        if provider is not None:
            object.__setattr__(found, "provider", provider)
        return found


__all__ = ["Feed", "Seasons", "read_result"]
