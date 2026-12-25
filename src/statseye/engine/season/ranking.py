"""Order a table by a competition's own rules, and say which rule decided each place.

A ``Ranking`` is one season's rules as data: what the table is ordered
by first, and the criteria for a tie between two teams and for a tie
among more. ``rank`` applies it to one table and keeps every step.
``rank_many`` gives the same places for many tables at once.

A tie the criteria leave standing is left standing. No name, order of
storage or toss of ours ever separates two teams. Rules that end in a
``lot`` have one drawn in each season that is played out. In a table of
real results it is not known how one fell, so there the tie stands.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np

from .competition import Competition
from .snapshot import Fixture, Given

CRITERIA = {
    "each_other": "record in the games among the tied teams",
    "leader": "leading a division against not leading one",
    "division": "record within the division, where all the tied teams are in one",
    "conference": "record within the conference",
    "eligible_own": "record against the teams eligible for the postseason in the conference",
    "eligible_other": "record against the teams eligible for the postseason in the others",
    "each_other_away": "points scored away in the games among the tied teams",
    "margin": "points scored less points conceded, in all games",
    "scored": "points scored, in all games",
    "wins": "games won",
    "lot": "a lot, drawn anew in each season that is played out",
}


@dataclass(frozen=True, slots=True)
class Ranking:
    """How one season's table is ordered.

    ``order`` is ``pct``, the share of games won with a draw as half a
    win, or ``points``, by the competition's own worth of a win, a draw
    and a loss. ``level`` is the group ranked apart from the others, or
    None for one table. ``two`` and ``many`` are the criteria in order.
    ``many`` starts again for whoever is still level each time a
    criterion separates some of the tied teams, and ``two`` takes over
    when two are left. ``leaders`` is the level whose first-placed teams
    ``leader`` means. ``eligible`` is how many teams of a group are
    eligible for the postseason, with any level with the last of them.
    """

    order: str = "pct"
    level: str | None = None
    two: tuple[str, ...] = ()
    many: tuple[str, ...] = ()
    last: tuple[str, ...] = ()
    """Criteria after those, used only once every team has played all its games."""
    leaders: str | None = None
    eligible: int | None = None
    lots: str = ""
    """What the competition does with a tie no criterion breaks. Never done here."""

    def __post_init__(self):
        if self.order not in ("pct", "points"):
            raise ValueError("a table is ordered by pct or points")
        for code in self.codes:
            if code not in CRITERIA:
                raise ValueError(f"unknown criterion {code!r}. Known: {sorted(CRITERIA)}")
        used = set(self.codes)
        if "leader" in used and self.leaders is None:
            raise ValueError("the leader criterion needs the level whose leaders count")
        if used & {"eligible_own", "eligible_other"} and self.eligible is None:
            raise ValueError("say how many are eligible for the postseason")

    @property
    def codes(self) -> tuple[str, ...]:
        """Every criterion these rules can come to."""
        return tuple(dict.fromkeys((*self.two, *self.many, *self.last)))

    def to_dict(self) -> dict:
        return {
            **({"last": list(self.last)} if self.last else {}),
            "order": self.order,
            "level": self.level,
            "two": list(self.two),
            "many": list(self.many),
            "leaders": self.leaders,
            "eligible": self.eligible,
            "lots": self.lots,
        }


@dataclass(frozen=True)
class Table:
    """Results between every pair of teams, in the order of the competition's IDs.

    ``wins[a, b]`` counts a's wins over b and ``draws[a, b]`` their
    draws. ``margin`` and ``scored`` are each team's totals, or None when
    some result has no score.
    """

    wins: np.ndarray
    draws: np.ndarray
    margin: np.ndarray | None = None
    scored: np.ndarray | None = None
    away: np.ndarray | None = None
    """``away[a, b]`` is what a scored in its games away to b."""
    given: np.ndarray | None = None
    """Each team's points that no game gave, below nothing where they were taken away. They count
    in a table ordered by points and in no criterion."""

    @classmethod
    def of(cls, competition: Competition, settled: Iterable[Fixture],
           given: Iterable[Given] = ()) -> "Table":  # fmt: skip
        index = {team: i for i, team in enumerate(competition.ids)}
        n = len(index)
        wins, draws = np.zeros((n, n), np.int64), np.zeros((n, n), np.int64)
        away = np.zeros((n, n), np.int64)
        margin, scored, whole = np.zeros(n, np.int64), np.zeros(n, np.int64), True
        for fixture in settled:
            a, b, result = index[fixture.home], index[fixture.away], fixture.result
            if result.winner:
                won, lost = (a, b) if result.winner > 0 else (b, a)
                wins[won, lost] += 1
            else:
                draws[a, b] += 1
                draws[b, a] += 1
            if result.home is None:
                whole = False
            else:
                margin[a] += result.margin
                margin[b] -= result.margin
                scored[a] += result.home
                scored[b] += result.away
                away[b, a] += result.away
        extra = np.zeros(n, np.int64) if given else None
        for team, points, *_ in given:
            extra[index[team]] += points
        return cls(wins, draws, *((margin, scored, away) if whole else (None, None, None)), extra)

    @property
    def games(self) -> np.ndarray:
        return self.wins + self.wins.T + self.draws


@dataclass(frozen=True, slots=True)
class Step:
    """One criterion applied to one tie, with the evidence it went by."""

    group: str
    tied: tuple[str, ...]
    criterion: str
    values: Mapping[str, object]
    """Each tied team's figure: won and played, a total, or whether it leads its division."""
    result: str
    """``split``, ``level``, ``not applicable`` or ``unknown``."""
    purpose: str = "place"
    """``leader`` for a tie broken only to find who leads a division."""

    def to_dict(self) -> dict:
        return {
            "group": self.group,
            "tied": list(self.tied),
            "criterion": self.criterion,
            "text": CRITERIA[self.criterion],
            "values": {k: list(v) if isinstance(v, tuple) else v for k, v in self.values.items()},
            "result": self.result,
            "purpose": self.purpose,
        }

    def __str__(self):
        def told(value):
            if isinstance(value, tuple):
                return f"{value[0]:g} of {value[1]}"
            return {True: "yes", False: "no", None: "unknown"}.get(value, str(value))

        shown = ", ".join(f"{t} {told(v)}" for t, v in self.values.items())
        why = f"{CRITERIA[self.criterion]}: {self.result}"
        return f"{' = '.join(self.tied)} · {why}" + (f" ({shown})" if shown else "")


@dataclass(frozen=True)
class Standings:
    """Every group's order. A place held by several teams is a tie nothing broke."""

    orders: Mapping[str, tuple[tuple[str, ...], ...]]
    records: Mapping[str, tuple[int, int, int]]
    """Each team's wins, draws and losses."""
    leaders: Mapping[str, str | None] = field(default_factory=dict)
    """Who leads each division, or None while a tie for it stands."""
    steps: tuple[Step, ...] = ()
    margins: Mapping[str, int] | None = None
    names: Mapping[str, str] = field(default_factory=dict)
    """What each team is called, where that is not its ID."""
    points: Mapping[str, int] | None = None
    """Each team's points, where the table goes by them."""

    @property
    def resolved(self) -> bool:
        return all(len(place) == 1 for order in self.orders.values() for place in order)

    @property
    def unresolved(self) -> tuple[tuple[str, ...], ...]:
        return tuple(p for order in self.orders.values() for p in order if len(p) > 1)

    def seed(self, team: str) -> int | None:
        """A team's place in its group, or None where a tie for it stands."""
        for order in self.orders.values():
            at = 1
            for place in order:
                if team in place:
                    return at if len(place) == 1 else None
                at += len(place)
        raise KeyError(team)

    def holder(self, group: str, seed: int) -> str | None:
        """Who has a place in a group, or None where a tie for it stands."""
        at = 1
        for place in self.orders[group]:
            if at <= seed < at + len(place):
                return place[0] if len(place) == 1 else None
            at += len(place)
        raise KeyError(seed)

    def explain(self, team: str) -> tuple[Step, ...]:
        """The steps that decided a team's place, in the order they were taken."""
        return tuple(s for s in self.steps if team in s.tied)

    def to_dict(self) -> dict:
        return {
            "orders": {g: [list(p) for p in order] for g, order in self.orders.items()},
            "records": {t: list(r) for t, r in self.records.items()},
            **({} if self.points is None else {"points": dict(self.points)}),
            "leaders": dict(self.leaders),
            "margins": None if self.margins is None else dict(self.margins),
            "resolved": self.resolved,
            "steps": [s.to_dict() for s in self.steps],
        }

    def __str__(self):
        lines = []
        for group, order in self.orders.items():
            lines.append(group)
            at = 1
            for place in order:
                for team in place:
                    won, drew, lost = self.records[team]
                    record = (
                        f"{won}-{lost}"
                        if not drew and self.points is None
                        else f"{won}-{drew}-{lost}"
                    )
                    if self.points is not None:
                        record += f"  {self.points[team]}"
                    lead = " *" if team in self.leaders.values() else ""
                    lines.append(
                        f"  {at if len(place) == 1 else '=':>2}  {self.names.get(team, team)}  {record}{lead}"
                    )
                at += len(place)
        return "\n".join(lines)


class _Sheet:
    """One table's figures, worked out as a criterion asks for them, in exact fractions."""

    def __init__(self, competition: Competition, table: Table):
        self.rules: Ranking = competition.ranking
        self.ids = competition.ids
        self.at = {team: i for i, team in enumerate(self.ids)}
        self.table = table
        self.games = table.games
        self.worth = competition.points
        full = competition.games is not None and (self.games.sum(1) == competition.games).all()
        self.last = self.rules.last if full else ()
        if self.rules.order == "points" and self.worth is None:
            raise ValueError("a table ordered by points needs what a win and a draw are worth")
        self.groups = competition.groups(self.rules.level)
        self.home = {team: g for g, held in self.groups.items() for team in held}
        self.divisions = (
            {} if self.rules.leaders is None else competition.groups(self.rules.leaders)
        )
        self.division = {team: d for d, held in self.divisions.items() for team in held}
        self.leader: dict[str, str | None] = {}
        self.eligible: dict[str, set[str]] = {}
        if self.rules.eligible is not None:
            for group, held in self.groups.items():
                marks = sorted((self.primary(t) for t in held), reverse=True)
                bar = marks[min(self.rules.eligible, len(marks)) - 1]
                self.eligible[group] = {t for t in held if self.primary(t) >= bar}

    def against(self, team: str, others: Iterable[str]) -> tuple[Fraction, int]:
        """Wins, a draw as half of one, and games against some teams."""
        i = self.at[team]
        rest = [self.at[o] for o in others if o != team]
        won = Fraction(int(2 * self.table.wins[i, rest].sum() + self.table.draws[i, rest].sum()), 2)
        return won, int(self.games[i, rest].sum())

    def primary(self, team: str) -> Fraction:
        won, played = self.against(team, self.ids)
        if self.rules.order == "pct":
            return won / played if played else Fraction(0)
        return Fraction(self.total(team))

    def total(self, team: str) -> int:
        """All its points in the table, also those that no game gave."""
        given = self.table.given
        return self.points(team, self.ids) + (0 if given is None else int(given[self.at[team]]))

    def points(self, team: str, others) -> int:
        i = self.at[team]
        rest = [self.at[o] for o in others if o != team]
        won, drew = int(self.table.wins[i, rest].sum()), int(self.table.draws[i, rest].sum())
        lost = int(self.games[i, rest].sum()) - won - drew
        return won * self.worth[0] + drew * self.worth[1] + lost * self.worth[2]

    def record(self, team: str) -> tuple[int, int, int]:
        i = self.at[team]
        won, drew = int(self.table.wins[i].sum()), int(self.table.draws[i].sum())
        return won, drew, int(self.games[i].sum()) - won - drew

    def values(self, code: str, tied: Sequence[str]):
        """What each tied team has by a criterion: its figure to show and to compare.

        None when the criterion does not apply to them. A figure to
        compare is None where it is not known.
        """
        if code == "leader":
            found = {}
            for team in tied:
                lead = self.leader.get(self.division[team])
                known = lead is not None or team not in self.contested
                found[team] = (lead == team if known else None, lead == team if known else None)
            return found
        if code == "lot":
            return {team: (None, None) for team in tied}
        if code in ("margin", "scored"):
            held = getattr(self.table, code)
            if held is None:
                return {team: (None, None) for team in tied}
            return {team: (int(held[self.at[team]]),) * 2 for team in tied}
        if code == "wins":
            return {team: (self.record(team)[0],) * 2 for team in tied}
        if code == "each_other_away":
            if self.table.away is None:
                return {team: (None, None) for team in tied}
            at = [self.at[t] for t in tied]
            return {team: (int(self.table.away[self.at[team], at].sum()),) * 2 for team in tied}
        if code == "each_other":
            field = {team: tied for team in tied}
        elif code == "division":
            if len({self.division[team] for team in tied}) > 1:
                return None
            field = {team: self.divisions[self.division[team]] for team in tied}
        elif code == "conference":
            field = {team: self.groups[self.home[team]] for team in tied}
        elif code == "eligible_own":
            field = {team: self.eligible[self.home[team]] for team in tied}
        else:
            others = {
                g: set().union(*(e for h, e in self.eligible.items() if h != g))
                for g in self.groups
            }
            field = {team: others[self.home[team]] for team in tied}
        shown = {team: self.against(team, field[team]) for team in tied}
        if any(not played for _, played in shown.values()):
            # Somebody has no such game, so there is no record to compare.
            return None
        if code == "each_other" and self.rules.order == "points":
            worth = {t: Fraction(self.points(t, tied), n) for t, (_, n) in shown.items()}
            return {t: ((float(w), n), worth[t]) for t, (w, n) in shown.items()}
        return {t: ((float(w), n), w / n) for t, (w, n) in shown.items()}

    contested: frozenset = frozenset()

    def separate(self, tied: tuple[str, ...], group: str, purpose: str, steps: list):
        """The places of some tied teams, best first, by the criteria in order."""
        if len(tied) == 1:
            return [tied]
        for code in (*(self.rules.two if len(tied) == 2 else self.rules.many), *self.last):
            if purpose == "leader" and code == "leader":
                # Nobody leads a division until this tie is broken.
                continue
            held = self.values(code, tied)
            if held is None:
                steps.append(Step(group, tied, code, {}, "not applicable", purpose))
                continue
            shown = {team: v[0] for team, v in held.items()}
            if any(v[1] is None for v in held.values()):
                steps.append(Step(group, tied, code, shown, "unknown", purpose))
                return [tied]
            marks = sorted({v[1] for v in held.values()}, reverse=True)
            result = "level" if len(marks) == 1 else "split"
            steps.append(Step(group, tied, code, shown, result, purpose))
            if len(marks) > 1:
                places = []
                for mark in marks:
                    level = tuple(t for t in tied if held[t][1] == mark)
                    places += self.separate(level, group, purpose, steps)
                return places
        return [tied]


def rank(competition: Competition, table: Table) -> Standings:
    """One table in order, with every step taken to break its ties."""
    sheet = _Sheet(competition, table)
    steps: list[Step] = []
    uses = "leader" in (*sheet.rules.two, *sheet.rules.many)
    contested: set[str] = set()
    for division, held in sheet.divisions.items() if uses else ():
        best = max(sheet.primary(t) for t in held)
        top = tuple(t for t in held if sheet.primary(t) == best)
        first = sheet.separate(top, division, "leader", steps)[0]
        sheet.leader[division] = first[0] if len(first) == 1 else None
        if len(first) > 1:
            contested.update(first)
    sheet.contested = frozenset(contested)
    orders = {}
    for group, held in sheet.groups.items():
        places = []
        for mark in sorted({sheet.primary(t) for t in held}, reverse=True):
            tied = tuple(t for t in held if sheet.primary(t) == mark)
            places += sheet.separate(tied, group, "place", steps)
        orders[group] = tuple(places)
    return Standings(
        orders=orders,
        records={t: sheet.record(t) for t in sheet.ids},
        leaders=dict(sheet.leader),
        steps=tuple(steps),
        margins=None
        if table.margin is None
        else {t: int(table.margin[i]) for t, i in sheet.at.items()},
        names={t.id: t.name for t in competition.teams if t.name != t.id},
        points={t: sheet.total(t) for t in sheet.ids}
        if sheet.rules.order == "points"
        else None,
    )


@dataclass(frozen=True)
class Places:
    """Each team's place in its group in each of many tables."""

    seed: np.ndarray
    """Counted from 1. Teams in a tie nothing broke share the first place of it."""
    tied: np.ndarray
    """Whether a tie for the team's place stands."""
    _ask: object = field(repr=False, default=None)
    _primary: np.ndarray | None = field(repr=False, default=None)

    @property
    def fine(self) -> np.ndarray:
        """The tables in which margins or scores were asked about, to part teams or say which is
        ahead. In every other one the places would be the same whatever they were."""
        return self._ask.fine

    def ahead(self, rows: np.ndarray, first: np.ndarray, second: np.ndarray) -> np.ndarray:
        """Which of two teams, from any groups, has the better record in each table.

        1 the first, -1 the second, by the criteria for two teams where
        the records are level, and 0 where those leave them level too.
        """
        one, two = self._primary[rows, first], self._primary[rows, second]
        found = np.sign(one - two).astype(np.int8)
        level = np.flatnonzero(found == 0)
        if len(level):
            found[level] = self._ask.between(rows[level], first[level], second[level])
        return found


def rank_many(
    competition: Competition,
    wins: np.ndarray,
    draws: np.ndarray | None = None,
    margin: np.ndarray | None = None,
    scored: np.ndarray | None = None,
    away: np.ndarray | None = None,
    lot: np.ndarray | None = None,
    given: np.ndarray | None = None,
) -> Places:
    """The places ``rank`` would give in each of many tables, worked out together.

    ``wins`` and ``draws`` have one table per row, as ``Table`` holds
    them. No steps are kept. Ask ``rank`` about one table for those.
    ``lot`` has a number for each team in each table, the highest first,
    for rules that end in one. Without it such a tie stands. ``given`` is that of ``Table``, the
    same in every table.
    """
    rules: Ranking = competition.ranking
    ids = competition.ids
    at = {team: i for i, team in enumerate(ids)}
    rows, n = wins.shape[0], len(ids)
    wins = wins.astype(np.int32)
    level = 0 if draws is None else draws.astype(np.int32)
    games = wins + wins.transpose(0, 2, 1) + level
    half = 2 * wins + level
    """Twice the wins, with each draw once, so that a draw is half a win in whole numbers."""
    if rules.order == "pct":
        played = games.sum(2)
        primary = np.divide(half.sum(2), 2 * played, out=np.zeros((rows, n)), where=played > 0)
    else:
        primary = _points(competition.points, wins, level, games).sum(2).astype(float)
        if given is not None:
            primary += given
    groups = [np.array([at[t] for t in held]) for held in competition.groups(rules.level).values()]
    group, divisions = np.zeros(n, int), np.zeros(n, int)
    for g, held in enumerate(groups):
        group[held] = g
    leader = np.zeros((rows, n), np.int8)
    eligible = np.zeros((rows, n), bool)
    if rules.eligible is not None:
        for held in groups:
            marks = -np.sort(-primary[:, held], axis=1)
            bar = marks[:, min(rules.eligible, len(held)) - 1]
            eligible[:, held] = primary[:, held] >= bar[:, None]
    ask = _Asking(
        competition, wins, level, games, half, margin, scored, group, divisions, leader, eligible
    )
    ask.away, ask.lot = away, lot
    owed = competition.games
    ask.last = rules.last if owed is not None and (games.sum(2) == owed).all() else ()
    if rules.leaders is not None:
        split = [np.array([at[t] for t in h]) for h in competition.groups(rules.leaders).values()]
        for d, held in enumerate(split):
            divisions[held] = d
        if "leader" in (*rules.two, *rules.many):
            for held in split:
                best = primary[:, held] == primary[:, held].max(1)[:, None]
                seed, tied = ask.separate(held, np.where(best, 0, len(held)), best, None)
                first = best & (seed == 0)
                # 1 leads its division, 0 does not, and -1 may: a tie for it stands.
                leader[:, held] = np.where(first, np.where(tied, -1, 1), 0)
    seeds, ties = np.zeros((rows, n), np.int16), np.zeros((rows, n), bool)
    for held in groups:
        mine = primary[:, held]
        above = _many(mine[:, None, :] > mine[:, :, None])
        seed, tied = ask.separate(held, above, np.ones_like(above, bool), "leader")
        seeds[:, held], ties[:, held] = seed + 1, tied
    return Places(seeds, ties, ask, primary)


FINE = frozenset({"margin", "scored", "each_other_away"})
"""The criteria that ask for more than who won."""


def _points(worth, wins, draws, games):
    lost = games - wins - draws
    return worth[0] * wins + worth[1] * draws + worth[2] * lost


def _many(x: np.ndarray) -> np.ndarray:
    """``x.sum(2)`` of truths, several times sooner where the last side is short."""
    return np.einsum("ijk->ij", x.astype(np.int16))


def _some(x: np.ndarray) -> np.ndarray:
    """``x.any(2)`` of truths, likewise."""
    return np.einsum("ijk->ij", x)


class _Asking:
    """The criteria over many tables at once."""

    away: np.ndarray | None = None
    lot: np.ndarray | None = None
    last: tuple[str, ...] = ()

    def __init__(
        self,
        competition,
        wins,
        draws,
        games,
        half,
        margin,
        scored,
        group,
        divisions,
        leader,
        eligible,
    ):
        self.competition, self.rules = competition, competition.ranking
        self.wins, self.draws, self.games, self.half = wins, draws, games, half
        self.margin, self.scored = margin, scored
        self.group, self.divisions = group, divisions
        self.leader, self.eligible = leader, eligible
        self.fine = np.zeros(len(wins), bool)

    def separate(self, held, above, among, lead):
        """Places from 0 within ``held``, and which ties stand.

        ``above`` is how many teams are above each before any criterion,
        so level teams share a number. Only teams in ``among`` are placed.
        """
        rows, g = above.shape
        seed = above.astype(np.int64).copy()
        step = np.zeros((rows, g), np.int64)
        stuck = np.zeros((rows, g), bool)
        lists = [
            tuple(c for c in (*codes, *self.last) if lead or c != "leader")
            for codes in (self.rules.two, self.rules.many)
        ]
        both = among[:, :, None] & among[:, None, :]
        same = (seed[:, :, None] == seed[:, None, :]) & both
        size = _many(same)
        while True:
            open_ = (size > 1) & ~stuck
            live = np.flatnonzero(open_.any(1))
            if not len(live):
                break
            mates, count, busy, where = same[live], size[live], open_[live], step[live]
            value = np.zeros((len(live), g))
            unknown = np.zeros((len(live), g), bool)
            for pair, codes in ((True, lists[0]), (False, lists[1])):
                kind = busy & ((count == 2) == pair)
                unknown |= kind & (where >= len(codes))
                for k, code in enumerate(codes):
                    mine = kind & (where == k)
                    lines = np.flatnonzero(mine.any(1))
                    if not len(lines):
                        continue
                    if code in FINE:
                        self.fine[live[lines]] = True
                    figure, doubt = self.figure(code, live[lines], held, mates[lines])
                    value[lines] = np.where(mine[lines], figure, value[lines])
                    unknown[lines] |= mine[lines] & doubt
            more = _many((value[:, None, :] > value[:, :, None]) & mates)
            more[~busy | unknown] = 0
            split = _some((more > 0)[:, None, :] & mates)
            seed[live] += more
            stuck[live] |= unknown
            step[live] = np.where(split, 0, where + busy)
            now = seed[live]
            same[live] = (now[:, :, None] == now[:, None, :]) & both[live]
            size[live] = _many(same[live])
        return seed, (size > 1) & among

    def between(self, rows, first, second):
        """1, -1 or 0 for pairs of teams level on record, a pair for each row."""
        n = self.wins.shape[1]
        everyone, line = np.arange(n), np.arange(len(rows))
        pair = np.zeros((len(rows), n), bool)
        pair[line, first] = pair[line, second] = True
        mates = pair[:, :, None] & pair[:, None, :]
        found = np.zeros(len(rows), np.int8)
        going = np.ones(len(rows), bool)
        for code in (*self.rules.two, *self.last):
            if code in FINE:
                self.fine[rows[going]] = True
            value, doubt = self.figure(code, rows, everyone, mates)
            going &= ~doubt[line, first]
            gap = np.sign(value[line, first] - value[line, second]).astype(np.int8)
            found = np.where(going & (found == 0), gap, found)
            going &= found == 0
        return found

    def figure(self, code, rows, held, mates):
        """Each team's figure by a criterion, level across a tie it does not apply to."""
        shape = mates.shape[:2]
        sure = np.zeros(shape, bool)
        if code == "leader":
            lead = self.leader[rows][:, held]
            return lead.astype(float), _some((lead < 0)[:, None, :] & mates)
        if code in ("margin", "scored", "lot"):
            total = getattr(self, code)
            if total is None:
                return np.zeros(shape), ~sure
            return total[rows][:, held].astype(float), sure
        if code == "each_other_away":
            if self.away is None:
                return np.zeros(shape), ~sure
            return (self.away[np.ix_(rows, held, held)] * mates).sum(2).astype(float), sure
        if code == "wins":
            return self.wins[rows][:, held].sum(2).astype(float), sure
        whole = (slice(None), held)
        if code == "each_other":
            pick = np.ix_(rows, held, held)
            played = (self.games[pick] * mates).sum(2)
            if self.rules.order == "points":
                worth = _points(
                    self.competition.points,
                    self.wins[pick],
                    self.draws[pick] if isinstance(self.draws, np.ndarray) else 0,
                    self.games[pick],
                )
                won = (worth * mates).sum(2)
            else:
                won = (self.half[pick] * mates).sum(2)
        else:
            if code == "division":
                field = self.divisions[None, held, None] == self.divisions[None, None, :]
            else:
                # By the group each team is ranked in, also while a division's lead is settled.
                own = self.group[None, held, None] == self.group[None, None, :]
                if code == "conference":
                    field = own
                else:
                    field = self.eligible[rows][:, None, :] & (
                        own if code == "eligible_own" else ~own
                    )
            won = (self.half[rows][whole] * field).sum(2)
            played = (self.games[rows][whole] * field).sum(2)
        figure = np.divide(won, played, out=np.zeros(shape), where=played > 0)
        none = _some((played == 0)[:, None, :] & mates)
        if code == "division":
            mine = self.divisions[held]
            none |= _some((mine[:, None] != mine[None, :])[None] & mates)
        return np.where(none, 0.0, figure), sure


__all__ = ["CRITERIA", "Places", "Ranking", "Standings", "Step", "Table", "rank", "rank_many"]
