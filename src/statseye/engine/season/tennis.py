"""Knockout draws of men's tour tennis, and a match's chances from each player's points on serve.

``tour_draw`` checks a draw that has been made against the tour's rules
for seeds and byes. It never makes one: who is drawn against whom is
decided by lot, and a season that has not been drawn has no bracket.

The seeds and byes are sections 7.15, 7.16 and 7.18 of the ATP's 2026
rulebook, chapter VII, read on 2026-12-16.

``played`` puts the draw of one past event together from its matches in
the public point-by-point archive. ``counted`` has each player's points on
serve and return over the year before a moment, from the same archive.
"""

import csv
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from ..future import Unsupported
from ..grammar import State
from ..rules import described
from ..tennis import TENNIS_RULES, TennisRules
from .bracket import knockout
from .competition import Competition, Team
from .providers import Law, Matchup, Provider

RULEBOOK = (
    "https://www.atptour.com/-/media/files/rulebook/2026/"
    "2026-rulebook-chapter-7_the-competition_25jan26.pdf"
)
SIZES = {16: (16, 4, 0), 28: (32, 8, 4), 32: (32, 8, 0), 48: (64, 16, 16), 56: (64, 16, 8),
         96: (128, 32, 32)}  # fmt: skip
"""For each number of players: the lines of the draw, the seeds, and how many of them have a bye."""
LINES = {
    16: {1: (1,), 2: (16,), 4: (5, 12)},
    32: {1: (1,), 2: (32,), 4: (9, 24), 8: (8, 16, 17, 25)},
    64: {
        1: (1,), 2: (64,), 4: (17, 48), 8: (16, 32, 33, 49), 12: (9, 25, 40, 56),
        16: (8, 24, 41, 57),
    },
    128: {
        1: (1,), 2: (128,), 4: (33, 96), 8: (32, 64, 65, 97), 12: (17, 49, 80, 112),
        16: (16, 48, 81, 113), 24: (9, 24, 41, 56, 73, 88, 105, 120),
        32: (8, 25, 40, 57, 72, 89, 104, 121),
    },
}  # fmt: skip
"""For each draw, the lines its seeds may be on: those up to each number, after the group before."""
LATE = ("quarterfinals", "semifinals", "final")


def check_draw(lines: Sequence[str | None], seeds: Sequence[str]) -> list[str]:
    """What of a draw goes against the tour's rules. Empty when nothing does.

    ``lines`` is the draw from the top, None for a bye, and ``seeds`` the
    seeded players, the first seed first.
    """
    players = [p for p in lines if p is not None]
    found = []
    if len(set(players)) != len(players):
        found.append("a player is on two lines")
    if len(players) not in SIZES:
        return [*found, f"{len(players)} players is no size of draw. Known: {list(SIZES)}"]
    size, many, byes = SIZES[len(players)]
    if len(lines) != size:
        return [*found, f"{len(players)} players are drawn on {size} lines, not {len(lines)}"]
    if len(seeds) != many or len(set(seeds)) != len(seeds):
        found.append(f"{many} players are seeded, not {len(set(seeds))}")
    at = {player: i for i, player in enumerate(lines, 1) if player is not None}
    start = 0
    for last, places in LINES[size].items():
        for number in range(start + 1, last + 1):
            if number > len(seeds):
                break
            line = at.get(seeds[number - 1])
            if line not in places:
                told = " or ".join(map(str, places))
                where = "not in the draw" if line is None else f"on line {line}"
                found.append(f"seed {number} is {where}, and belongs on line {told}")
        start = last
    for number, player in enumerate(seeds, 1):
        line = at.get(player)
        if line is None:
            continue
        free = lines[line - 2 if line % 2 == 0 else line] is None
        if free != (number <= byes):
            found.append(f"seed {number} {'has' if free else 'lacks'} a bye")
    if sum(p is None for p in lines) != byes:
        found.append(f"{sum(p is None for p in lines)} lines are byes, not {byes}")
    return found


def tour_draw(
    key: str,
    season: int | str,
    lines: Sequence[str | None],
    seeds: Sequence[str],
    *,
    names: Mapping[str, str] | None = None,
    zone: str = "UTC",
) -> Competition:
    """One tour event's singles, from the draw as it was made. Raises where a rule is broken.

    A player who takes the place of one who withdrew before the first
    round is simply on that line. The tour does the same.
    """
    wrong = check_draw(lines, seeds)
    if wrong:
        raise ValueError("this draw breaks the tour's rules: " + "; ".join(wrong))
    depth = len(lines).bit_length() - 1
    rounds = [f"round_of_{len(lines) >> r}" for r in range(depth - 3)] + [*LATE]
    names = names or {}
    return Competition(
        sport="tennis",
        key=key,
        season=str(season),
        version="atp-2026.1",
        teams=tuple(Team(p, names.get(p, p)) for p in lines if p is not None),
        bracket=knockout(lines, rounds=rounds),
        zone=zone,
        sources=(f"{RULEBOOK} (7.15, 7.16, 7.18 and 7.20, read 2026-12-16)",),
        notes=("a bye is not a match won", "a walkover or a retirement sends the other on"),
    )


def game(p: float, a: int = 0, b: int = 0, *, no_ad: bool = False) -> float:
    """The server's chance of winning a game from a score, with chance ``p`` at each point."""
    if not 0 < p < 1:
        return float(p)
    if a >= 3 and b >= 3 and not no_ad:
        deuce = p * p / (p * p + (1 - p) * (1 - p))
        return deuce if a == b else p + (1 - p) * deuce if a > b else p * deuce
    if a >= 4 or b >= 4:
        return float(a > b)
    return p * game(p, a + 1, b, no_ad=no_ad) + (1 - p) * game(p, a, b + 1, no_ad=no_ad)


class Match:
    """The exact chance of winning a match from any score, by the rules it is played under.

    ``home`` and ``away`` are each side's chance of a point on its own
    serve. Every point is independent of every other.
    """

    def __init__(self, home: float, away: float, rules: TennisRules = TENNIS_RULES):
        if not (0 < home < 1 and 0 < away < 1):
            raise ValueError("a chance of winning a point is between 0 and 1")
        self.on, self.rules = {"home": float(home), "away": float(away)}, rules
        self.held = {
            s: game(p, no_ad=rules.no_ad) if s == "home" else 1 - game(p, no_ad=rules.no_ad)
            for s, p in self.on.items()
        }
        """The home side's chance of a game, by who serves it."""
        self.breaker = lru_cache(None)(self._breaker)
        self.set = lru_cache(None)(self._set)
        self.match = lru_cache(None)(self._match)

    def _point(self, server: str) -> float:
        return self.on["home"] if server == "home" else 1 - self.on["away"]

    def _breaker(self, target: int, opened: str, h: int = 0, a: int = 0) -> float:
        """The home side's chance in a tiebreak that ``opened`` served first."""
        if max(h, a) >= target and abs(h - a) >= 2:
            return float(h > a)
        if h == a >= target - 1:
            # Each side serves one of the next two points, and winning both ends it.
            both, neither = self._point("home") * self._point("away"), 1.0
            for side in ("home", "away"):
                neither *= 1 - self._point(side)
            return both / (both + neither)
        server = opened if ((h + a + 1) // 2) % 2 == 0 else _other(opened)
        p = self._point(server)
        return p * self.breaker(target, opened, h + 1, a) + (1 - p) * self.breaker(
            target, opened, h, a + 1
        )

    def _set(self, number: int, server: str, h: int = 0, a: int = 0) -> float:
        """The home side's chance of a set from a score in games, with ``server`` to serve."""
        rules = self.rules
        if max(h, a) >= rules.games and abs(h - a) >= 2:
            return float(h > a)
        level, target = rules._breaker(number)
        if h == a == level and target is not None:
            return self.breaker(target, server)
        if h == a >= rules.games and target is None:
            # Two games, one on each serve, end it when one side wins both.
            both = self.held["home"] * self.held["away"]
            neither = (1 - self.held["home"]) * (1 - self.held["away"])
            return both / (both + neither)
        p, after = self.held[server], _other(server)
        return p * self.set(number, after, h + 1, a) + (1 - p) * self.set(number, after, h, a + 1)

    def _match(self, h: int, a: int) -> float:
        """The home side's chance from a score in sets.

        Who serves first in a set makes no difference to who wins it,
        when every point on one serve is alike, so it is not asked.
        """
        rules = self.rules
        if max(h, a) >= rules.sets:
            return float(h > a)
        number = h + a + 1
        if number == len(rules.sport.periods) and rules.decider:
            return self.breaker(rules.decider, "home")
        return self._after(h, a, self.set(number, "home"))

    def _after(self, h: int, a: int, p: float) -> float:
        """The match's chance when the set being played is won with chance ``p``."""
        return p * self.match(h + 1, a) + (1 - p) * self.match(h, a + 1)

    def chance(self, state: State | None = None) -> float:
        """The home side's chance of the match, from its start or from a state of the rules.

        Where nobody is known to have served yet, the toss is even.
        """
        state = self.rules.initial() if state is None else state
        if self.rules.terminal(state):
            won = self.rules.winner(state)
            if won is None:
                raise Unsupported("a walkover has no winner of its own")
            return float(won == "home")
        server = state.possession
        if server is None:
            if state.phase == "live" and any(state.extras["points"]):
                raise Unsupported("it is not known who is serving")
            return sum(self._from(state, s) for s in SIDES) / 2
        return self._from(state, server)

    def _from(self, state: State, server: str) -> float:
        h, a = state.home, state.away
        if state.phase != "live":
            return self.match(h, a)
        x, y = state.extras["points"]
        target, number = state.extras["tiebreak"], state.period
        if target:
            p = self.breaker(target, state.extras["opened"] or server, x, y)
            return self._after(h, a, p)
        mine = (x, y) if server == "home" else (y, x)
        p = game(self.on[server], *mine, no_ad=self.rules.no_ad)
        p = p if server == "home" else 1 - p
        (gh, ga), after = state.periods[-1], _other(server)
        won, lost = self.set(number, after, gh + 1, ga), self.set(number, after, gh, ga + 1)
        return self._after(h, a, p * won + (1 - p) * lost)


SIDES = ("home", "away")


def _other(side: str) -> str:
    return "away" if side == "home" else "home"


class Serves(Provider):
    """Matches from points: how much more than ``base`` each player wins serving and returning.

    A player's chance of a point on serve is ``base`` plus what it adds
    serving less what the other adds returning. The match follows from
    its format's own rules, exactly. ``base`` is for one surface. Give
    another provider for another.
    """

    name = "serves"
    alone = True

    def __init__(
        self,
        serving: Mapping[str, float],
        returning: Mapping[str, float],
        *,
        base: float,
        rules: TennisRules = TENNIS_RULES,
        surface: str = "",
        note: str = "supplied",
    ):
        self.serving = {p: float(v) for p, v in serving.items()}
        self.returning = {p: float(v) for p, v in returning.items()}
        if set(self.serving) != set(self.returning):
            raise ValueError("give each player a figure for serving and one for returning")
        self.base, self.rules, self.surface, self.note = float(base), rules, surface, note
        self.assumptions = (
            "each point is independent of every other, with one chance on each player's serve",
            "players stay as they are through the draw, with no tiredness or injury",
            "who serves first is even",
        )

    def match(self, home: str, away: str) -> Match:
        for player in (home, away):
            if player not in self.serving:
                raise Unsupported(f"nothing is given for {player}")
        return Match(
            self.base + self.serving[home] - self.returning[away],
            self.base + self.serving[away] - self.returning[home],
            self.rules,
        )

    def policy(self, matchup: Matchup):
        """The same match a point at a time. See ``statseye.engine.trajectory``."""
        from ..trajectory import Points

        return Points(self.match(matchup.home, matchup.away), note=self.note)

    def law(self, matchup: Matchup) -> Law:
        self.refuse(matchup)
        return Law.of(self.match(matchup.home, matchup.away).chance())

    def to_dict(self) -> dict:
        return {
            "provider": self.name,
            "serving": dict(sorted(self.serving.items())),
            "returning": dict(sorted(self.returning.items())),
            "base": self.base,
            "rules": described(self.rules),
            "surface": self.surface,
            "note": self.note,
        }


# Draws gone by, from the public point-by-point archive.


YEAR = timedelta(days=364)
"""How far back ``counted`` goes: 52 weeks."""
POINTS = 500
"""How many points of an average player ``counted`` adds to what somebody served, and to what they
returned. It is a round number, about seven matches' worth. It was written down before any
forecast made with it was set beside a result, and no other one was tried."""


@dataclass(frozen=True, slots=True)
class Met:
    """One match of the archive: who met, who won in how many sets, and the points on serve."""

    day: date
    sides: tuple[str, str]
    """The player who served first, and the other."""
    winner: str
    sets: tuple[int, int] | None
    """The winner's sets and the loser's. None where the score on file is none that can be."""
    served: tuple[tuple[int, int], tuple[int, int]]
    """For each of ``sides``, the points won on serve and the points served."""

    @property
    def loser(self) -> str:
        return self.sides[self.sides[0] == self.winner]


def on_serve(points: str) -> tuple[tuple[int, int], tuple[int, int]]:
    """The points each player won on serve, and served, from a match as the archive writes it.

    Sets end in a full stop and games in a semicolon. The players serve in turn, game by game
    and through the sets, and a stroke says where the serve changes hands within a tiebreak. A
    few matches of the file lack a point or have one too many, and are taken as they are.
    """
    won, served, turn = [0, 0], [0, 0], 0
    for game_ in points.replace(".", ";").split(";"):
        if not game_:
            continue
        for k, stretch in enumerate(game_.split("/")):
            if strange := set(stretch) - set("SARD"):
                raise ValueError(f"{sorted(strange)} is no way a point ends")
            who = (turn + k) % 2
            served[who] += len(stretch)
            won[who] += stretch.count("S") + stretch.count("A")
        turn += 1
    return (won[0], served[0]), (won[1], served[1])


def matches(path, *, event: str | None = None, year: int | None = None) -> list[Met]:
    """The matches of one file of the archive, or of one event in it."""
    from ..translate import tennis_score

    found = []
    with Path(path).open(encoding="utf-8", errors="replace", newline="") as held:
        for row in csv.DictReader(held):
            day = datetime.strptime(row["date"], "%d %b %y").date()
            if (event is not None and row["tny_name"] != event) or (year and day.year != year):
                continue
            sides = row["server1"], row["server2"]
            try:  # A score is written with the winner's games first.
                won = [a > b for a, b, _ in tennis_score(row["score"])]
                sets = sum(won), len(won) - sum(won)
            except ValueError:
                sets = None
            winner = sides[row["winner"] == "2"]
            found.append(Met(day, sides, winner, sets, on_serve(row["pbp"])))
    return found


def played(held: Sequence[Met]) -> tuple[list[str | None], dict[int, list[Met]]]:
    """The draw that an event's matches were played in, and the matches of each round.

    The archive has who met whom on which day, and neither rounds nor
    lines. Who lost to whom gives both: the winner's last match was the
    final, the one before it a semifinal, and so on down. It leaves out
    matches that ended early. One missing from the first round leaves a
    line empty, and any other gap is refused.

    Which of two halves was above the other is not on file. They stand by
    the names in them, so a line says nothing of who went through.
    """
    if odd := next((m for m in held if m.sets is None or m.sets[0] <= m.sets[1]), None):
        raise ValueError(f"the score of {' and '.join(odd.sides)} cannot be")
    out = {m.loser for m in held}
    unbeaten = sorted({m.winner for m in held} - out)
    if len(unbeaten) != 1:
        raise ValueError(
            "a draw has one winner, and nobody on file beat " + (" or ".join(unbeaten) or "anybody")
        )
    last = unbeaten[0]
    won: dict[str, list[Met]] = {}
    for m in sorted(held, key=lambda m: m.day):
        won.setdefault(m.winner, []).append(m)
    depth, rounds = len(won[last]), {}

    def half(player: str, r: int) -> list[str | None]:
        if r == 0:
            return [player]
        if not won.get(player):
            if r > 1:
                raise ValueError(f"how {player} got as far as round {r + 1} is not on file")
            return [player, None]
        m = won[player].pop()
        rounds.setdefault(r, []).append(m)
        halves = half(player, r - 1), half(m.loser, r - 1)
        return [x for h in sorted(halves, key=lambda h: min(filter(None, h))) for x in h]

    lines = half(last, depth)
    if any(won.values()):
        raise ValueError("some matches have no place in one draw")
    for r in range(1, depth):
        if max(m.day for m in rounds[r]) >= min(m.day for m in rounds[r + 1]):
            raise ValueError(f"round {r + 1} began before round {r} was over")
    return lines, dict(sorted(rounds.items()))


def counted(
    history: Iterable[Met], players: Iterable[str], until: date, *, rules: TennisRules
) -> Serves:  # fmt: skip
    """What each player adds on serve and on return, from the points of the year before a day.

    It is the share of points won on serve beside that of everybody in
    the file, with ``POINTS`` average ones put to it, and the same for
    returning. Whom somebody played makes no difference, and nor does the
    surface, which is not on file. So it is a plain way to have chances
    where there is no model, and it is no candidate for one. Somebody who
    has no match on file counts as average.
    """
    held = [m for m in history if until - YEAR <= m.day < until]
    total = [sum(m.served[k][n] for m in held for k in (0, 1)) for n in (0, 1)]
    if not total[1]:
        raise Unsupported(f"no match of the year before {until} is on file")
    base = total[0] / total[1]
    mine = {p: [0, 0] for p in players}
    theirs = {p: [0, 0] for p in mine}
    for m in held:
        for k, player in enumerate(m.sides):
            if player in mine:
                for n in (0, 1):
                    mine[player][n] += m.served[k][n]
                    theirs[player][n] += m.served[1 - k][n]
    return Serves(
        {p: (w - base * n) / (n + POINTS) for p, (w, n) in mine.items()},
        {p: (base * n - w) / (n + POINTS) for p, (w, n) in theirs.items()},
        base=base, rules=rules,
        note=f"points counted over {len(held)} matches of the year before, drawn toward an "
             f"average player's by {POINTS}",
    )  # fmt: skip


__all__ = [
    "LINES", "SIZES", "Match", "Met", "Serves", "check_draw", "counted", "game", "matches",
    "on_serve", "played", "tour_draw",
]  # fmt: skip
