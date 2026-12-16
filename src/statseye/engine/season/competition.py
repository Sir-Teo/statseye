"""What a competition is: its teams, what each owes, and the rules that rank and eliminate.

A ``Competition`` is one season of one competition, declared as data. It
holds no result and no probability. The same declaration serves the
snapshot, the simulator, the ranking and the postseason, and two seasons
whose rules differ are two declarations with two versions.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from zoneinfo import ZoneInfo

from ...core import canonical, digest, identifier
from .bracket import Seed

REGULAR = "regular"


@dataclass(frozen=True, slots=True)
class Team:
    """One entrant, by the ID everything else uses, with the groups it plays in."""

    id: str
    name: str = ""
    groups: Mapping[str, str] = field(default_factory=dict)
    """The group at each level, such as ``{"conference": "East", "division": "Central"}``."""

    def __post_init__(self):
        identifier(self.id)
        object.__setattr__(self, "name", self.name or self.id)
        object.__setattr__(self, "groups", MappingProxyType(dict(self.groups)))


@dataclass(frozen=True, slots=True)
class Competition:
    """One season of one competition, and the rules it is decided by.

    ``games`` is what each team owes in the regular stage, None where
    the format does not say. ``points`` are what a win, a draw and a loss
    are worth where a table is ordered by points, and None where it is
    ordered by winning percentage. ``ranking`` and ``bracket`` are the
    versioned rules for the table and for what follows it, or None where
    none are declared, and then neither is offered.
    """

    sport: str
    key: str
    season: str
    version: str
    """Names these rules. Change it whenever anything declared here changes."""
    teams: tuple[Team, ...]
    games: int | None = None
    draws: bool = False
    points: tuple[int, int, int] | None = None
    ranking: object | None = None
    bracket: object | None = None
    places: Mapping[str, tuple[int, ...]] = field(default_factory=dict)
    """What finishing in some places means, such as ``{"relegated": (18, 19, 20)}``.

    Without a bracket, ``champion`` is the place that wins the title.
    """
    zone: str = "UTC"
    """The time zone the competition's calendar days are in."""
    sources: tuple[str, ...] = ()
    """Where the rules were read, for a person to check."""
    notes: tuple[str, ...] = ()

    def __post_init__(self):
        for value in (self.sport, self.key, self.season, self.version):
            identifier(value)
        object.__setattr__(self, "teams", tuple(sorted(self.teams, key=lambda t: t.id)))
        ids = [team.id for team in self.teams]
        if len(ids) < 2 or len(set(ids)) != len(ids):
            raise ValueError("a competition has at least two teams, each once")
        if len({frozenset(team.groups) for team in self.teams}) != 1:
            raise ValueError("every team is in a group at each level, or none is")
        if self.games is not None and (type(self.games) is not int or self.games < 1):
            raise ValueError("games is how many each team plays")
        held = {name: tuple(sorted(at)) for name, at in sorted(self.places.items())}
        object.__setattr__(self, "places", MappingProxyType(held))
        if held and self.ranking is None:
            raise ValueError("places mean something only where a ranking gives them")
        most = min(len(g) for g in self.groups(self.ranking.level).values()) if held else 0
        for name, at in held.items():
            identifier(name)
            if not at or len(set(at)) != len(at) or not 1 <= at[0] <= at[-1] <= most:
                raise ValueError(f"{name} is some of the places 1 to {most}, each once")
        if "champion" in held and self.bracket is not None:
            raise ValueError("the bracket decides the champion, not a place in the table")
        if self.bracket is not None and self.ranking is not None:
            known = self.groups(self.ranking.level)
            for tie in self.bracket.ties:
                for side in (tie.a, tie.b):
                    if isinstance(side, Seed) and side.place > len(known.get(side.group, ())):
                        raise ValueError(
                            f"{tie.key} takes place {side.place} of {side.group}, and there is "
                            f"none. Groups: {sorted(known)}"
                        )
        if self.points is not None and len(self.points) != 3:
            raise ValueError("points are for a win, a draw and a loss")
        ZoneInfo(self.zone)

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(team.id for team in self.teams)

    def team(self, name: str) -> Team:
        """A team by its ID, or by a name only one of them has."""
        found = [t for t in self.teams if t.id == name] or [t for t in self.teams if t.name == name]
        if len(found) != 1:
            raise KeyError(f"{name!r} is not one of the {self.key} {self.season} teams")
        return found[0]

    def groups(self, level: str | None) -> dict[str, tuple[str, ...]]:
        """The teams in each group at a level, or all of them as one."""
        if level is None:
            return {self.key: self.ids}
        found: dict[str, list[str]] = {}
        for team in self.teams:
            if level not in team.groups:
                raise ValueError(f"{self.key} has no groups at level {level!r}")
            found.setdefault(team.groups[level], []).append(team.id)
        return {name: tuple(held) for name, held in sorted(found.items())}

    @property
    def total(self) -> int | None:
        """The regular stage's games, where each team's number says."""
        return None if self.games is None else self.games * len(self.teams) // 2

    def to_dict(self) -> dict:
        # Left out where there are none, so that older declarations keep their IDs.
        places = {"places": {k: list(v) for k, v in self.places.items()}} if self.places else {}
        return {
            **places,
            "sport": self.sport,
            "competition": self.key,
            "season": self.season,
            "version": self.version,
            "teams": [[t.id, t.name, dict(t.groups)] for t in self.teams],
            "games": self.games,
            "draws": self.draws,
            "points": None if self.points is None else list(self.points),
            "ranking": None if self.ranking is None else self.ranking.to_dict(),
            "bracket": None if self.bracket is None else self.bracket.to_dict(),
            "zone": self.zone,
            "sources": list(self.sources),
            "notes": list(self.notes),
        }

    @property
    def id(self) -> str:
        """Names everything declared here. Names and sources for people to read are left out."""
        body = self.to_dict()
        body["teams"] = [[t.id, dict(t.groups)] for t in self.teams]
        del body["sources"], body["notes"]
        return digest(canonical(body))[:16]

    def capabilities(self) -> dict:
        """What this competition can be asked, and why not where it cannot."""

        def said(value, why):
            return {"supported": value is not None, "why": None if value is not None else why}

        return {
            "records": {"supported": True, "why": None},
            "ranking": said(self.ranking, "no ranking rules are declared for this season"),
            "postseason": said(self.bracket, "no bracket is declared for this season"),
            "title": said(
                self.bracket or self.places.get("champion"),
                "no bracket is declared, and no place in the table wins the title",
            ),
            "obligations": said(self.games, "the format does not say how many each team plays"),
        }


__all__ = ["REGULAR", "Competition", "Team"]
