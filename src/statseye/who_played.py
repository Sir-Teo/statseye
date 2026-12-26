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

Names are the same person whatever their capitals, blanks and way of writing an accent. A game is told from the sides
alone too where more than half of a line-up was never named before: another way of writing names looks just like that,
and the count would go far beyond anything in the past games.

A number beside a name, as in "Ann Lee:36" or "Ann Lee:36:12", is read past. It did not help beside the names. Nor did a strength for each
player, or a line-up guessed from the last games. So nothing here says who is good.
"""

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from math import isfinite
from statistics import median
from typing import NamedTuple

from .adapt import SEEN, Fitted, Played, replay, surprise
from .skill import Contest

COLUMNS = "home_players", "away_players"
NEED, WARM = 1.0, 0.3
"""By how much names must have told past games better, in summed log loss, and the share of the first games that
only teach. Held in research/who."""
NOBODY = ((), ())
_SHARE = re.compile(r" ?: ?(?:([-+]?(?:[0-9]+(?:[.,][0-9]*)?|[.,][0-9]+)(?::[0-9]{1,2}){0,2}) ?(?:minutes|mins?|m|%|')?\.?)?$", re.IGNORECASE)
"""What stands beside a name: a number, or minutes and seconds. Blanks are single by then, so it takes no time to tell."""
_LONE = re.compile(r"[-+]?[0-9]*[.,]?[0-9]+")
_LAST = re.compile(r"(.*[^ ]) ?[ (]([0-9]+(?:[.,:][0-9]+)?) ?(?:minutes|mins?|m|%|')?\)?", re.IGNORECASE)
_OTHER = re.compile(r"[,/|&\t\r\n]")
_UNSEEN = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"))
BLANKS = frozenset("- -- \u2013 \u2014 ? . NA N/A n/a None none NULL null NaN nan Unknown unknown TBA TBD".split())
"""What is written where there is nothing to tell. Nan with one capital is a name."""
SHOWN = 12


@lru_cache(1 << 16)
def _same(name: str) -> str:
    """What two ways of writing one name share."""
    folded = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", name).casefold())
    return " ".join(folded.replace("\u2019", "'").split())


@lru_cache(1 << 16)
def _one(text: str) -> tuple[str, bool]:
    """The name in this, or nothing where it is of nobody who played, and whether a number stood beside it."""
    name, numbered = " ".join(text.translate(_UNSEEN).split()), False
    if beside := _SHARE.search(name):
        name, numbered = name[: beside.start()], bool(beside[1])
        if numbered and not re.search("[1-9]", beside[1]):
            return "", True
    return "" if name in BLANKS else name, numbered


def players(cell: str | None) -> tuple[tuple[str, ...], bool]:
    """The names of a cell, each once and in the order they stand, and whether a number stood beside one. Who has
    a 0 beside the name did not play."""
    out, numbered = {}, False
    for text in (cell or "").replace("\uff1b", ";").split(";"):
        name, beside = _one(text)
        numbered |= beside
        if name:
            out.setdefault(_same(name), name)
    return tuple(out.values()), numbered


def counted(cells: Iterable[str | None]) -> bool:
    """Whether these cells hold nothing but one plain number each, or nothing at all."""
    return all(_LONE.fullmatch(c) for cell in cells if (c := str(cell).strip()) and c not in BLANKS)


def _completed(row: Mapping) -> bool:
    try:
        return isfinite(float(row.get("home_score"))) and isfinite(float(row.get("away_score")))
    except (TypeError, ValueError):
        return False


def told(rows: Sequence[Mapping]) -> bool:
    """Whether the file says who played. Columns of these names that hold nothing but one plain number each are a
    count of players, and are read like any other number."""
    if not rows or not all(any(c in r for r in rows) for c in COLUMNS):
        return False
    # A list of names on a scheduled game cannot turn past player counts into names.
    # Only fall back to the full file if completed games have no entries to go on.
    past = [cell for r in rows if _completed(r) for key in COLUMNS
            if (cell := str(r.get(key)).strip()) and cell not in BLANKS]
    return not counted(past or (r.get(c) for r in rows for c in COLUMNS))


def without(rows: Sequence[Mapping]) -> Sequence[Mapping]:
    """The rows as they are without these columns."""
    return [{k: v for k, v in r.items() if k not in COLUMNS} for r in rows] if told(rows) else rows


class Hands(NamedTuple):
    people: list[tuple[tuple[str, ...], tuple[str, ...]]]
    """Of each row the two line-ups, or nobody for either side where they cannot be used."""
    wrong: list[tuple[str, list[int]]]
    """What is wrong or read past, in the words that follow a number of games, and which rows it is about."""
    usual: float = 0
    """How many names a side usually has."""


ONE, BOTH, FEW, BESIDE, UNPARTED, INSIDE = (
    "with a line-up for one side only. Who played is not used there. Name both sides or neither",
    "with the same name on both sides. Who played is not used there. Give two people of one name two names",
    "with fewer than half as many names on a side as is usual in the file. Who played is not used there",
    "with a number beside a name. It is read past, as it did not help beside the names",
    "with names and no ; between them. Who played is not used at all. Write ; between names. A single one such as Lee, Ann takes one after it",
    "with a number in a name that is another one in other games, so it is read as another person each time. Take it out, or write "
    "it as Ann Lee:36",
)


UNPARTED_AHEAD = "to come with names and no ; between them. Who played is not used there. Write ; between names"


def _unparted(rows: Sequence[Mapping], past: Sequence[bool]) -> tuple[list[int], set[int]]:
    """Judge the separator over completed games together, then each future fixture on its own."""
    some, parted, ahead = {}, 0, set()
    for i, r in enumerate(rows):
        good = bad = 0
        for c in COLUMNS:
            cell = (r.get(c) or "").strip()
            if ";" in cell or "\uff1b" in cell:
                good += 1
            elif cell not in BLANKS and _OTHER.search(cell):
                bad += 1
        if past[i]:
            parted += good
            if bad:
                some[i] = bad
        elif bad > good:
            ahead.add(i)
    return ([*some] if sum(some.values()) > parted else []), ahead


def _inside(people: Sequence) -> list[int]:
    """The rows with a name such as "Ann 36" that is "Ann 12" elsewhere. Where two of them stand in one line-up, the
    number tells people apart."""
    numbers, on, apart = defaultdict(set), defaultdict(set), set()
    for i, two in enumerate(people):
        for side in two:
            here = set()
            for name in side:
                if last := _LAST.fullmatch(name):
                    who = _same(last[1])
                    if who in here:
                        apart.add(who)
                    here.add(who)
                    numbers[who].add(last[2])
                    on[who].add(i)
    return sorted({i for who, some in on.items() if len(numbers[who]) > 1 and who not in apart for i in some})


def read(rows: Sequence[Mapping]) -> Hands | None:
    """Who played in each row, or None where the file does not say."""
    if not told(rows):
        return None
    # Some callers supply names alone. For files with scores, only completed games
    # determine how names are read and how many usually play.
    scores = any("home_score" in r or "away_score" in r for r in rows)
    past = [not scores or _completed(r) for r in rows]
    unparted, ahead = _unparted(rows, past)
    people, wrong, first = [], {what: [] for what in (ONE, BOTH, FEW, BESIDE, INSIDE)}, {}
    wrong[UNPARTED], wrong[UNPARTED_AHEAD] = unparted, sorted(ahead)
    for i, r in enumerate(rows):
        if (unparted and past[i]) or i in ahead:
            people.append(NOBODY)
            continue
        (home, a), (away, b) = (players(r.get(c)) for c in COLUMNS)
        # Everybody is called as they were written first.
        home, away = (tuple(first.setdefault(_same(p), p) for p in side) for side in (home, away))
        if a or b:
            wrong[BESIDE].append(i)
        if bool(home) != bool(away):
            wrong[ONE].append(i)
        elif set(home) & set(away):
            wrong[BOTH].append(i)
        people.append((home, away) if home and away and not set(home) & set(away) else NOBODY)
    wrong[INSIDE] = _inside(people)
    sizes = [len(side) for i, two in enumerate(people) if past[i] for side in two if side]
    usual = median(sizes or [0])
    for i, two in enumerate(people):
        if any(two) and few(two, usual):
            wrong[FEW].append(i)
            people[i] = NOBODY
    return Hands(people, [(what, some) for what, some in wrong.items() if some], usual)


def few(two, usual: float) -> bool:
    """Whether a side has fewer than half as many names as is usual."""
    return 2 * min(map(len, two)) < usual


def strange(two, seen) -> bool:
    """Whether more than half of a line-up was never named before."""
    return any(2 * sum(p not in seen for p in side) > len(side) for side in two)


def _familiar(order: Sequence[tuple[Played, tuple]]) -> list[bool]:
    """Of each game in order of time, whether it has two line-ups that are not strange by what was out before it."""
    done, seen, first, out = sorted(order, key=lambda x: x[0].ready), set(), 0, []
    for g, two in order:
        while first < len(done) and done[first][0].ready <= g.contest.at:
            seen.update(*done[first][1])
            first += 1
        out.append(all(two) and not strange(two, seen))
    return out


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
    usual: float = 0
    """How many names a side usually has."""
    _as: dict | None = None

    def forecast(self, contest: Contest, two, sides):
        """The contest with these line-ups, or by the model of the ``sides`` alone where they are not told or not used."""
        return self.model.forecast(replace(contest, people=two)) if self.takes(two) else sides.forecast(contest)

    def takes(self, two) -> bool:
        """Whether a game with these line-ups is told by them."""
        return self.used and all(two) and not strange(two, self.seen)

    def called(self, side: Sequence[str]) -> tuple[str, ...]:
        """These names as past games have them."""
        if self._as is None:
            self._as = {_same(p): p for p in self.seen}
        return tuple(self._as.get(_same(p), p) for p in side)

    def doubts(self, hands: Iterable) -> list[str]:
        """What there is to say of the names in these games to come."""
        if not self.used:
            return []
        hands = [two for two in hands if all(two)]
        new = [*dict.fromkeys(p for two in hands for side in two for p in side if p not in self.seen)]
        if not new:
            return []
        more = f" and {len(new) - SHOWN:,} more" if len(new) > SHOWN else ""
        out = [f"Not named in any past game, so taken as new: {', '.join(new[:SHOWN])}{more}. Look at how they are written if they have played before"]
        if odd := sum(strange(two, self.seen) for two in hands):
            out.append(f"More than half of a line-up is new in {odd:,} game{'s'[odd == 1:]}. That is told from the sides alone")
        return out

    def note(self) -> str:
        if self.used:
            return (f"Who played is used where both line-ups are told: that told who won {self.judged:,} past games better, by "
                    f"{self.gain:.1f} in log loss added up")
        if not self.judged:
            if not self.most:
                return "Who played is left out, as no past game has two line-ups that can be used"
            return f"Who played is left out: {self.most:,} past games have both line-ups, and it takes {SEEN} after the first ones to tell whether that helps"
        return "Who played did not clearly help to tell past games, and is left out"


def judge(past: Sequence[Played], people: Sequence, both, found: Fitted, usual: float = 0) -> Names:
    """Whether past games would have been told better with who played in them. ``both`` and ``found`` are what
    ``any_sport.learned`` found of the same games without names, and ``people`` the two line-ups of each. A game with
    a strange line-up counts for neither, as it would have been told from the sides alone."""
    seen, most = frozenset(p for two in people for side in two for p in side), sum(all(two) for two in people)
    who, s = {g.contest.event: two for g, two in zip(past, people, strict=True)}, found.settings
    if not s.sides or s.each or s.about:
        return Names(False, 0.0, 0, most, seen)
    s = replace(s, people=s.sides)  # As unsure as what it is worth that a side itself was seen, see adapt.PEOPLE.
    # The games as the settings were found from them, in order of time.
    order = [(g, who[g.contest.event]) for g in found._played]
    late = [i for i, known in enumerate(_familiar(order)) if known and i >= int(WARM * len(order))]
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
    return Names(True, gain, len(late), most, seen, model, usual)


__all__ = ["COLUMNS", "NEED", "Hands", "Names", "counted", "few", "judge", "players", "read", "strange", "told", "without"]
