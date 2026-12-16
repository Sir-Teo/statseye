"""An elimination stage as data: who meets whom, where, and who goes on.

A ``Bracket`` is a list of ties in the order they can be played. Each
side of a tie is a place in the table, the winner or loser of an earlier
tie, a named entrant, or a bye. Nothing here is played. The simulator
plays it, and a draw's later games exist only once their sides do.
"""

from dataclasses import dataclass

from ...core import identifier


@dataclass(frozen=True, slots=True)
class Seed:
    """Whoever finished at a place in a group."""

    group: str
    place: int

    def to_dict(self):
        return ["seed", self.group, self.place]


@dataclass(frozen=True, slots=True)
class Winner:
    """Whoever won an earlier tie, with the place they take for it where the rules give one."""

    tie: str
    place: int | None = None

    def to_dict(self):
        return ["winner", self.tie, self.place]


@dataclass(frozen=True, slots=True)
class Loser:
    """Whoever lost an earlier tie."""

    tie: str
    place: int | None = None

    def to_dict(self):
        return ["loser", self.tie, self.place]


@dataclass(frozen=True, slots=True)
class Entrant:
    """A team put in the draw by name, with its place in the seeding where it has one."""

    team: str
    place: int | None = None

    def to_dict(self):
        return ["entrant", self.team, self.place]


@dataclass(frozen=True, slots=True)
class Bye:
    """Nobody: the other side goes through without playing. Not the same as not yet known."""

    place: None = None

    def to_dict(self):
        return ["bye"]


FIRSTS = ("a", "place", "record")


@dataclass(frozen=True, slots=True)
class Tie:
    """Two sides meeting until one has won most of the games.

    ``hosts`` has one letter per possible game: ``A`` where the side with
    the first choice of venue hosts, ``B`` where the other does, ``N``
    for neither. That side is ``a`` as listed, the better ``place`` of
    the two, or the better ``record``, by the two-team criteria where
    the records are level.
    """

    key: str
    round: str
    a: Seed | Winner | Loser | Entrant | Bye
    b: Seed | Winner | Loser | Entrant | Bye
    hosts: str = "N"
    stage: str = "knockout"
    """The stage its fixtures are listed under, so games already played are found."""
    first: str = "a"

    def __post_init__(self):
        identifier(self.key)
        identifier(self.round)
        if not self.hosts or set(self.hosts) - set("ABN") or len(self.hosts) % 2 == 0:
            raise ValueError("hosts is an odd number of games, each A, B or N")
        if self.first not in FIRSTS:
            raise ValueError(f"first is one of {FIRSTS}")

    @property
    def needed(self) -> int:
        return len(self.hosts) // 2 + 1

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "round": self.round,
            "a": self.a.to_dict(),
            "b": self.b.to_dict(),
            "hosts": self.hosts,
            "stage": self.stage,
            "first": self.first,
        }


@dataclass(frozen=True)
class Bracket:
    """The ties of one elimination stage, in an order they can be played in.

    ``rounds`` names the rounds from the first to the last. The last has
    one tie, and who wins it is the champion. ``field`` is the round
    whose sides make up the field proper: whoever plays in it made the
    postseason, and an earlier round only decides who does.
    """

    ties: tuple[Tie, ...]
    rounds: tuple[str, ...]
    field: str
    assumptions: tuple[str, ...] = ()

    def __post_init__(self):
        seen: set[str] = set()
        uses: dict[tuple, str] = {}
        for tie in self.ties:
            if tie.key in seen:
                raise ValueError(f"two ties are called {tie.key}")
            if tie.round not in self.rounds:
                raise ValueError(f"{tie.key} is in no declared round")
            for side in (tie.a, tie.b):
                if isinstance(side, (Winner, Loser)) and side.tie not in seen:
                    raise ValueError(f"{tie.key} waits on {side.tie}, which is not before it")
                if isinstance(side, Bye):
                    continue
                name = tuple(side.to_dict()[:-1]) if not isinstance(side, Seed) else side.to_dict()
                name = tuple(name)
                if name in uses:
                    raise ValueError(f"{' '.join(map(str, name))} is in {uses[name]} and {tie.key}")
                uses[name] = tie.key
            if isinstance(tie.a, Bye) and isinstance(tie.b, Bye):
                raise ValueError(f"{tie.key} has nobody in it")
            seen.add(tie.key)
        if self.field not in self.rounds:
            raise ValueError("the field is one of the rounds")
        if [t.round for t in self.ties].count(self.rounds[-1]) != 1:
            raise ValueError("the last round is one tie")

    def tie(self, key: str) -> Tie:
        found = [t for t in self.ties if t.key == key]
        if not found:
            raise KeyError(f"no tie {key!r}. Known: {[t.key for t in self.ties]}")
        return found[0]

    def to_dict(self) -> dict:
        return {
            "ties": [t.to_dict() for t in self.ties],
            "rounds": list(self.rounds),
            "field": self.field,
            "assumptions": list(self.assumptions),
        }


def knockout(
    entrants,
    *,
    hosts: str = "N",
    stage: str = "knockout",
    rounds=None,
    first: str = "a",
) -> Bracket:
    """A plain draw: neighbours in the list meet, and winners meet winners.

    ``entrants`` has one name per line of the draw, None for a bye, and
    as many lines as a power of two.
    """
    line = [Bye() if name is None else Entrant(name, i) for i, name in enumerate(entrants, 1)]
    size = len(line)
    if size < 2 or size & (size - 1):
        raise ValueError("a draw has as many lines as a power of two. Use None for a bye")
    depth = size.bit_length() - 1
    names = rounds or [f"round_of_{size >> r}" if size >> r > 2 else "final" for r in range(depth)]
    if len(names) != depth:
        raise ValueError(f"a draw of {size} has {depth} rounds")
    ties = []
    for name in names:
        held = []
        for i in range(0, len(line), 2):
            key = f"{name} {i // 2 + 1}" if len(line) > 2 else name
            ties.append(Tie(key, name, line[i], line[i + 1], hosts=hosts, stage=stage, first=first))
            held.append(Winner(key))
        line = held
    return Bracket(tuple(ties), tuple(names), field=names[0])


__all__ = ["Bracket", "Bye", "Entrant", "Loser", "Seed", "Tie", "Winner", "knockout"]
