"""Who played, from a file of any sport of sides, and whether it helps to say so.

A file may have a pair of columns home_players and away_players: the names of who started for each side, parted by
";", such as "Ann Lee;Bo Diaz". How often these were seen before is counted, and what that is worth is learned
from the results. It goes for a game only where both line-ups are told.

    hands = read(rows)                       # who played, row by row, and what is wrong there
    names = judge(past, hands, both, found)  # past games were told better with them, or not
    names.used, names.gain

Everything is told from the sides alone unless past games, each forecast from those before it, were told better with
names, by more than ``NEED`` in summed log loss. A model that has learned with names is much worse where it is asked
without them. So there are two, and a game with no line-up is told by the one that never saw a name: the same, to the
last bit, as without the columns. Held on Australian football, baseball and college basketball in research/who. In
soccer names did not help, and the gate stayed shut.

A number beside a name, as in "Ann Lee:36", is read past. It did not help beside the names. Nor did a strength for each
player, or a line-up guessed from the last games. So nothing here says who is good.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from statistics import median
from typing import NamedTuple

from .adapt import SEEN, Fitted, Played, replay, surprise
from .skill import Contest

COLUMNS = "home_players", "away_players"
NEED, WARM = 1.0, 0.3
"""By how much names must have told past games better, in summed log loss, and the share of the first games that
only teach. Held in research/who."""
NOBODY = ((), ())
_NUMBER = re.compile(r"\s*:\s*([-+]?\d*[.,]?\d+)?\s*(?:min|%|')?\s*$")
_LONE = re.compile(r"\s*[-+]?\d*[.,]?\d+\s*$")


def players(cell: str | None) -> tuple[tuple[str, ...], bool]:
    """The names of a cell, each once and in the order they stand, and whether a number stood beside one. Who has
    a 0 beside the name did not play."""
    out, numbered = {}, False
    for one in (cell or "").split(";"):
        if beside := _NUMBER.search(one):
            one, numbered = one[: beside.start()], numbered or bool(beside[1])
            if beside[1] and not float(beside[1].replace(",", ".")):
                continue
        if name := " ".join(one.split()):
            out[name] = None
    return tuple(out), numbered


def told(rows: Sequence[Mapping]) -> bool:
    """Whether the file says who played. Columns of these names that hold nothing but one plain number each are a
    count of players, and are read like any other number."""
    if not rows or not all(any(c in r for r in rows) for c in COLUMNS):
        return False
    cells = [r[c] for r in rows for c in COLUMNS if (r.get(c) or "").strip()]
    return bool(cells) and not all(map(_LONE.match, cells))


def without(rows: Sequence[Mapping]) -> Sequence[Mapping]:
    """The rows as they are without these columns."""
    return [{k: v for k, v in r.items() if k not in COLUMNS} for r in rows] if told(rows) else rows


class Hands(NamedTuple):
    people: list[tuple[tuple[str, ...], tuple[str, ...]]]
    """Of each row the two line-ups, or nobody for either side where they cannot be used."""
    wrong: list[tuple[str, list[int]]]
    """What is wrong or read past, in the words that follow a number of games, and which rows it is about."""


ONE, BOTH, FEW, BESIDE = (
    "with a line-up for one side only. Who played is not used there. Name both sides or neither",
    "with the same name on both sides. Who played is not used there. Give two people of one name two names",
    "with fewer than half as many names on a side as is usual in the file. Who played is not used there",
    "with a number beside a name. It is read past, as it did not help beside the names",
)


def read(rows: Sequence[Mapping]) -> Hands | None:
    """Who played in each row, or None where the file does not say."""
    if not told(rows):
        return None
    people, wrong = [], {what: [] for what in (ONE, BOTH, FEW, BESIDE)}
    for i, r in enumerate(rows):
        (home, a), (away, b) = (players(r.get(c)) for c in COLUMNS)
        if a or b:
            wrong[BESIDE].append(i)
        if bool(home) != bool(away):
            wrong[ONE].append(i)
        elif set(home) & set(away):
            wrong[BOTH].append(i)
        people.append((home, away) if home and away and not set(home) & set(away) else NOBODY)
    usual = median([len(side) for two in people for side in two if side] or [0])
    for i, two in enumerate(people):
        if any(two) and 2 * min(map(len, two)) < usual:
            wrong[FEW].append(i)
            people[i] = NOBODY
    return Hands(people, [(what, some) for what, some in wrong.items() if some])


def _with(game: Played, two) -> Played:
    return game._replace(contest=replace(game.contest, people=two))


@dataclass
class Names:
    """Whether names are used, and the model that has learned with them if so."""

    used: bool
    gain: float
    """By how much past games were told better with names, in summed log loss. Below zero they were told worse."""
    judged: int
    """How many games that rests on."""
    most: int
    """How many games have both line-ups."""
    seen: frozenset[str]
    """Everybody who is named in a past game."""
    model: object = None

    def forecast(self, contest: Contest, two, sides):
        """The contest with these line-ups, or by the model of the ``sides`` alone where they are not told or not used."""
        return self.model.forecast(replace(contest, people=two)) if self.used and all(two) else sides.forecast(contest)

    def note(self) -> str:
        if self.used:
            return (f"Who played is used where both line-ups are told: that told who won {self.judged:,} past games better, by "
                    f"{self.gain:.1f} in log loss added up")
        if not self.judged:
            return f"Who played is left out: {self.most:,} past games have both line-ups, and it takes {SEEN} after the first ones to tell whether that helps"
        return "Who played did not clearly help to tell past games, and is left out"


def judge(past: Sequence[Played], people: Sequence, both, found: Fitted) -> Names:
    """Whether past games would have been told better with who played in them. ``both`` and ``found`` are what
    ``any_sport.learned`` found of the same games without names, and ``people`` the two line-ups of each."""
    seen, most = frozenset(p for two in people for side in two for p in side), sum(all(two) for two in people)
    who, s = {g.contest.event: two for g, two in zip(past, people, strict=True)}, found.settings
    if not s.sides or s.each or s.about:
        return Names(False, 0.0, 0, most, seen)
    s = replace(s, people=s.sides)  # As unsure as what it is worth that a side itself was seen, see adapt.PEOPLE.
    # The games as the settings were found from them, in order of time.
    order = [(g, who[g.contest.event]) for g in found._played]
    late = [i for i, (_, two) in enumerate(order) if i >= int(WARM * len(order)) and all(two)]
    if len(late) < SEEN:
        return Names(False, 0.0, 0, most, seen)
    lost = []
    for some, how in (([g for g, _ in order], found.settings), ([_with(g, two) for g, two in order], s)):
        told, model = replay(some, how)
        lost.append(sum(surprise(*told[i]) for i in late))
    gain = lost[0] - lost[1]
    if not gain > NEED:
        return Names(False, gain, len(late), most, seen)
    if both:
        games = tuple(x._replace(game=_with(x.game, who[x.game.contest.event])) for x in both.games)
        model = replace(both, winner=replace(both.winner, settings=s), games=games).model()
    return Names(True, gain, len(late), most, seen, model)


__all__ = ["COLUMNS", "NEED", "Hands", "Names", "judge", "players", "read", "told", "without"]
