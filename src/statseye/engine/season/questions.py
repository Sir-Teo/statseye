"""The questions people ask of a season, each answered by the one kind of reasoning that fits it.

    future = season.simulate(100_000, seed=42)
    future.leverage(future.team("CLE").champion, top=5)     # which games say most
    future.rooting("CLE")                                   # who to want to win, of the others
    future.routes("CLE", "finals", by="through")            # the easiest way there
    future.exits("CLE")                                     # who is likeliest to knock it out
    season.guarantees("CLE", 6, fixtures)                   # results that would settle it
    brief(future, "CLE", earlier=yesterday)                 # all of it, for a person to read

There are five kinds, and an answer says which it is:

| Kind | Says |
| --- | --- |
| probability | how often it happens among the simulated seasons |
| conditional | how often, among those in which something else happened |
| intervention | how often, once something is put in and the rest is played again |
| attribution | how much of a change each piece of news accounts for |
| proof | what holds in every way the season can go. No probability is in it |

The second and third differ. A rival's win makes a rival look strong, which
is bad news in itself, and is also a result in the table, which may be good.
Whom to want to win is a question about the result alone.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from math import prod, sqrt
from typing import ClassVar, NamedTuple
from zoneinfo import ZoneInfo

import numpy as np

from ...core import stamp
from ..future import Unsupported
from ..query import Event
from .change import SeasonComparison, explain_change, replay
from .competition import REGULAR
from .refresh import refresh

KINDS = ("probability", "conditional", "intervention", "attribution", "proof")
DRAW = "draw"


def next_games(future) -> tuple[str, ...]:
    """The games still to come on the first day that has any, by the competition's own clock.

    In the table or in the bracket, where both sides are known. A game
    under way is one of them.
    """
    season, zone = future.season, ZoneInfo(future.competition.zone)
    dated = [f for f in season.fixtures if _open(future, f) and f.starts is not None]
    if not dated:
        return ()
    day = min(f.starts for f in dated).astimezone(zone).date()
    dated = [f for f in dated if f.starts.astimezone(zone).date() == day]
    return tuple(f.id for f in sorted(dated, key=lambda f: (f.starts, f.id)))


def _open(future, f) -> bool:
    """Whether a fixture's result is still to be drawn, and may be put in."""
    if not f.remaining or None in f.sides or f.id in future.plan.forced:
        return False
    return f.id in future._place or f.stage in future.season._stages


@dataclass(frozen=True, slots=True)
class Rooting:
    """One game others play, and how to want it to go."""

    fixture: str
    home: str
    away: str
    starts: datetime | None
    options: Mapping[str, float]
    """The chance asked about after each result that can happen: a side's win, or ``draw``."""
    swing: float
    """The best of them less the worst."""
    standard_error: float
    want: tuple[str, ...]
    """The results to hope for: the best, and any the simulation cannot tell from it. Empty where
    it cannot tell any of them apart, at three standard errors."""
    kind: str

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "fixture": self.fixture,
            "home": self.home,
            "away": self.away,
            "starts": None if self.starts is None else stamp(self.starts),
            "options": dict(self.options),
            "swing": self.swing,
            "standard_error": self.standard_error,
            "want": list(self.want),
        }


def rooting(
    future, team: str, target: Event | None = None, *, fixtures: Iterable[str] | None = None,
    intervene: bool = True,
) -> tuple[Rooting, ...]:  # fmt: skip
    """How a team should want other teams' games to go, the one that matters most first.

    Of the next day's games unless some are named, and never of the
    team's own. Each result is put in and the season played again from
    the same random numbers. With ``intervene=False`` the seasons in
    which it happened are looked at instead, which is quick, and mixes in
    what the result tells of how strong the two sides are.
    """
    team = future.competition.team(team).id
    target = future.team(team).champion if target is None else target
    fixtures = next_games(future) if fixtures is None else list(fixtures)
    others = [id for id in fixtures if team not in future.season.fixture(id).sides]
    return wanted(future, target, ways(future, others, intervene=intervene))


def ways(future, fixtures: Iterable[str] | None = None, *, intervene: bool = True) -> dict:
    """The season after each result that each game may have: for a game, a future by result.

    Of the next day's games unless some are named. ``rooting`` asks one
    question of these, and any number can be asked of them.
    """
    if intervene and future.conditions:
        raise Unsupported("put results into the whole sample, before any condition")
    found = {}
    for id in next_games(future) if fixtures is None else fixtures:
        f, key = future.season.fixture(id), ("fixture", id)
        if not _open(future, f):
            raise Unsupported(f"{id} is not a game still to come between two known sides")
        if not intervene and id not in future._place:
            raise Unsupported(f"{id} is a game of the bracket, and can only be put in")
        made = {}
        for way, name in ((1, f.home), (0, DRAW), (-1, f.away)):
            if way == 0 and not (future.competition.draws and f.stage == REGULAR):
                continue
            try:
                if intervene:
                    put = {id: None if way == 0 else name}
                    made[name] = _put(future, future.season.scenario(force=put))
                else:
                    event = Event(f"{id} goes to {name}", {key}, lambda c, w=way, k=key: c[k] == w)
                    made[name] = future.given(event)
            except Unsupported:
                continue  # It cannot go that way.
        found[id] = made
    return found


def _put(future, season):
    """A scenario of a season, played again only where it goes another way if that can be told."""
    if future.exact:
        return replay(future, season)
    plan = future.plan
    how = {"provider": plan.provider, "live": plan.live, "play": plan.play, "partial": plan.partial}
    return refresh(future, season, **how)[0]


def wanted(future, target: Event, held: Mapping) -> tuple[Rooting, ...]:
    """How to want each game to go, from what ``ways`` made of it."""
    found = []
    for id, after in held.items():
        f, made = future.season.fixture(id), {}
        for name, season in after.items():
            try:
                season.estimate(target)
            except Unsupported:
                continue  # It leaves the question open.
            made[name] = season
        if len(made) < 2:
            continue
        options = {name: after.probability(target) for name, after in made.items()}
        high = max(options, key=options.get)
        gaps = {n: SeasonComparison(made[n], made[high]).probability(target) for n in options}
        want = tuple(n for n, g in gaps.items() if g.delta <= 3 * g.standard_error + 1e-12)
        gap = gaps[min(options, key=options.get)]
        found.append(
            Rooting(
                id, f.home, f.away, f.starts, options, gap.delta, gap.standard_error,
                want if len(want) < len(options) else (),
                "conditional" if made[high].conditions else "intervention",
            )
        )  # fmt: skip
    return tuple(sorted(found, key=lambda r: (-r.swing, r.fixture)))


@dataclass(frozen=True, slots=True)
class Step:
    """One tie on the way."""

    round: str
    opponent: str
    won: bool
    """False only where the loser of a tie still goes on, as in a play-in."""


@dataclass(frozen=True, slots=True)
class Route:
    """One way for a team to reach a round: whom it met on the way and how each tie went."""

    kind: ClassVar[str] = "probability"
    steps: tuple[Step, ...]
    chance: float
    """Of all seasons, the share in which it gets there this way."""
    through: float
    """Given that it meets these opponents, the chance it comes through them all."""
    standard_error: float
    """Of ``through``."""
    draws: int | None
    """The fewest seasons any step of ``through`` rests on."""

    @property
    def offered(self) -> float:
        """How often the way is open to it: ``chance`` is this times ``through``."""
        return self.chance / self.through if self.through else 0.0

    @property
    def opponents(self) -> tuple[str, ...]:
        return tuple(s.opponent for s in self.steps)

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "steps": [{"round": s.round, "opponent": s.opponent, "won": s.won} for s in self.steps],
            "chance": self.chance,
            "offered": self.offered,
            "through": self.through,
            "standard_error": self.standard_error,
            "draws": self.draws,
        }


def _runs(future, team: str) -> list[tuple[tuple, float, int]]:
    """Every course a team's postseason took: its ties in order, with their share and count."""
    held, bracket = future._held, future.bracket
    i = future.plan.at[team]
    keep = (future._share > 0) & ~held["open"]
    if not keep.any():
        raise Unsupported("a tie leaves the bracket open in every season")
    share = future._share[keep] / future._share[keep].sum()
    a, b, won = (held[k][keep].astype(int) for k in ("a", "b", "winner"))
    # 0 where it has no part in a tie, or a bye, and otherwise who it met and whether it won.
    other = np.where(a == i, b, np.where(b == i, a, -1))
    code = np.where(other >= 0, 2 * other + 1 + (won == i), 0)
    kinds, at = np.unique(code, axis=0, return_inverse=True)
    weight, count = np.bincount(at.ravel(), share), np.bincount(at.ravel())
    found = []
    for k, row in enumerate(kinds):
        steps = tuple(
            Step(bracket.ties[n].round, future.plan.teams[(c - 1) // 2], bool((c - 1) % 2))
            for n, c in enumerate(row) if c
        )  # fmt: skip
        found.append((steps, float(weight[k]), int(count[k])))
    return found


def routes(
    future, team: str, round: str | None = None, *, by: str = "chance", plausible: float = 0.0,
    least: int = 100,
) -> tuple[Route, ...]:  # fmt: skip
    """The ways a team reaches a round, or the title where none is named.

    ``by="chance"`` puts the likeliest first. ``by="through"`` puts the
    easiest first: the one it would most often come through if those were
    its opponents. ``plausible`` leaves out ways open to it less often
    than that, and ``least`` those that rest on fewer seasons.

    Of many ways the one that comes first is partly the luckiest. Look at
    ``standard_error`` before calling one easier than the next.
    """
    if by not in ("chance", "through"):
        raise ValueError('by is "chance" or "through"')
    team, order = future.competition.team(team).id, list(future.bracket.rounds)
    if round is not None and round not in order:
        raise Unsupported(f"no round {round!r}. Known: {order}")
    last = len(order) if round is None else order.index(round)
    runs = _runs(future, team)
    # For each beginning of a run, how often it came about, and then each result.
    begun: dict[tuple, list] = {}
    for steps, weight, count in runs:
        for n, step in enumerate(steps):
            met = steps[:n], step.round, step.opponent
            tally = begun.setdefault(met, [0.0, 0, {True: 0.0, False: 0.0}])
            tally[0] += weight
            tally[1] += count
            tally[2][step.won] += weight
    reached: dict[tuple, float] = {}
    for steps, weight, _ in runs:
        before = tuple(s for s in steps if order.index(s.round) < last)
        there = (
            bool(steps) and steps[-1].won if round is None else any(s.round == round for s in steps)
        )
        if there:
            reached[before] = reached.get(before, 0.0) + weight
    found = []
    for steps, chance in reached.items():
        shares, counts = [], []
        for n, step in enumerate(steps):
            whole, count, results = begun[steps[:n], step.round, step.opponent]
            shares.append(results[step.won] / whole)
            counts.append(count)
        through = prod(shares)
        spread = sum(max(0.0, 1 - p) / (p * n) for p, n in zip(shares, counts, strict=True))
        error = 0.0 if future.exact else through * sqrt(spread)
        fewest = None if future.exact else min(counts, default=future.draws)
        route = Route(steps, chance, through, error, fewest)
        if route.offered >= plausible and (fewest is None or fewest >= least):
            found.append(route)
    return tuple(sorted(found, key=lambda r: (-getattr(r, by), [s.opponent for s in r.steps])))


class Met(NamedTuple):
    """How often a team plays in a round, how often it comes through, and against whom."""

    reaches: float
    through: float
    by: tuple[tuple[str, float, float], ...]
    """Each opponent, how often they meet in this round, and how often it then comes through."""


def opponents(future, team: str) -> dict[str, Met]:
    """Whom a team meets in each round of the postseason, the likeliest first.

    The chances are of the season and not of one another: an opponent
    met in three seasons of ten has 0.3, however often the round is
    reached. A round with two ties for one team, as a play-in has, counts
    each opponent for itself.
    """
    team = future.competition.team(team).id
    found: dict[str, dict] = {r: {} for r in future.bracket.rounds}
    reached, through = dict.fromkeys(found, 0.0), dict.fromkeys(found, 0.0)
    for steps, weight, _ in _runs(future, team):
        for r in {s.round for s in steps}:
            held = [s for s in steps if s.round == r]
            reached[r] += weight
            through[r] += weight * held[-1].won
            for s in held:
                tally = found[r].setdefault(s.opponent, [0.0, 0.0])
                tally[0] += weight
                tally[1] += weight * s.won
    return {
        r: Met(
            reached[r], through[r],
            tuple((t, p, won / p) for t, (p, won) in
                  sorted(held.items(), key=lambda kv: (-kv[1][0], kv[0]))),
        )
        for r, held in found.items()
    }  # fmt: skip


@dataclass(frozen=True, slots=True)
class Exit:
    """One opponent a team may go out to."""

    opponent: str
    chance: float
    """That this is who knocks it out."""
    meets: float
    """That they meet at all in the postseason."""
    standard_error: float

    @property
    def then(self) -> float:
        """How often this opponent ends its season, where they meet."""
        return self.chance / self.meets


@dataclass(frozen=True, slots=True)
class Exits:
    """How a team's season ends, every way of it. The chances add up to one."""

    kind: ClassVar[str] = "probability"
    team: str
    champion: float
    misses: float
    """It plays no tie of the postseason."""
    by: tuple[Exit, ...]
    """Who knocks it out, the likeliest first."""

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "team": self.team,
            "champion": self.champion,
            "misses": self.misses,
            "by": [
                {"opponent": e.opponent, "chance": e.chance, "meets": e.meets, "then": e.then,
                 "standard_error": e.standard_error}
                for e in self.by
            ],
        }  # fmt: skip


def exits(future, team: str) -> Exits:
    """Who is likeliest to knock a team out, and how else its season may end."""
    team = future.competition.team(team).id
    champion = misses = 0.0
    out: dict[str, float] = {}
    meets: dict[str, float] = {}
    runs = _runs(future, team)
    for steps, weight, _ in runs:
        for other in {s.opponent for s in steps}:
            meets[other] = meets.get(other, 0.0) + weight
        if not steps:
            misses += weight
        elif steps[-1].won:
            champion += weight
        else:
            # The last tie it played. One lost before it, as in a play-in, did not end it.
            out[steps[-1].opponent] = out.get(steps[-1].opponent, 0.0) + weight
    n = sum(count for *_, count in runs)
    error = lambda p: 0.0 if future.exact else sqrt(max(0.0, p * (1 - p)) / n)  # noqa: E731
    by = [Exit(t, p, meets[t], error(p)) for t, p in out.items()]
    return Exits(team, champion, misses, tuple(sorted(by, key=lambda e: (-e.chance, e.opponent))))


@dataclass(frozen=True)
class Brief:
    """What a season holds for one team, every answer marked with its kind."""

    future: object
    team: str
    answers: Mapping[str, tuple[str, object]]
    """For each question its kind and answer."""
    refused: Mapping[str, str]
    """The questions that cannot be answered here, and why."""

    def to_dict(self) -> dict:
        def plain(value):
            if hasattr(value, "to_dict"):
                return value.to_dict()
            if hasattr(value, "_asdict"):
                return value._asdict()
            return [plain(v) for v in value] if isinstance(value, (tuple, list)) else value

        return {
            "simulation_id": self.future.id,
            "team": self.team,
            "answers": {
                q: {"kind": kind, "answer": plain(a)} for q, (kind, a) in self.answers.items()
            },
            "refused": dict(self.refused),
        }

    def __str__(self):
        name = lambda t: DRAW if t == DRAW else self.future.competition.team(t).name  # noqa: E731
        game = lambda id: " v ".join(map(name, self.future.season.fixture(id).sides))  # noqa: E731
        lines = [name(self.team)]
        for question, (kind, answer) in self.answers.items():
            lines.append(f"\n{question} [{kind}]")
            lines += [f"  {line}" for line in _said(answer, name, game)] or ["  nothing"]
        for question, why in self.refused.items():
            lines.append(f"\n{question}\n  not answered: {why}")
        return "\n".join(lines)


def _said(answer, name, game) -> list[str]:
    """An answer in words, a line for each part."""
    if isinstance(answer, Exits):
        return [
            f"wins it all {answer.champion:.1%}, misses the postseason {answer.misses:.1%}",
            *(f"out to {name(e.opponent)} {e.chance:.1%}, and {e.then:.0%} of the times they meet"
              for e in answer.by[:5]),
        ]  # fmt: skip
    if not isinstance(answer, tuple) or hasattr(answer, "_fields"):
        return str(answer).splitlines()
    lines = []
    for x in answer:
        if isinstance(x, Rooting):
            told = ", ".join(f"{name(o)} {p:.2%}" for o, p in x.options.items())
            want = f"want {' or '.join(map(name, x.want))}" if x.want else "too close to tell"
            want = want if x.swing else "makes no difference"
            lines.append(f"{game(x.fixture)}: {want} ({told}, error {x.standard_error:.2%})")
        elif isinstance(x, Route):
            way = ", ".join(("" if s.won else "losing to ") + name(s.opponent) for s in x.steps)
            lines.append(
                f"{way or 'straight there'}: comes through {x.through:.1%} of the time "
                f"(error {x.standard_error:.1%}), open to it in {x.offered:.1%} of seasons"
            )
        elif isinstance(x, Mapping):
            lines.append(
                " and ".join(
                    f"{name(t)} win {game(id)}" if t else f"{game(id)} is drawn"
                    for id, t in x.items()
                )
                or "already so"
            )
        else:
            branches = ", ".join(
                f"{name(b.winner or DRAW)} {b.then:.2%}" for b in x.branches if b.then is not None
            )
            lines.append(f"{game(x.fixture)}: moves it {x.moves:.2%} on average ({branches})")
    return lines


def _levers(future, target, top):
    if not future.plan.games:
        raise Unsupported("no game of a table is left. Put results of the bracket in instead")
    return future.leverage(target, top=top)


def _easiest(future, team, plausible):
    found = routes(future, team, list(future.bracket.rounds)[-1], by="through")
    kept = tuple(x for x in found if x.offered >= plausible)
    if not kept and found:
        most = max(x.offered for x in found)
        raise Unsupported(f"no one way is open so often. The most open is in {most:.2%} of seasons")
    if not kept:
        raise Unsupported("no one way there was seen often enough to judge. Draw more seasons")
    return kept


def _berth(future, team: str) -> tuple[int, str] | None:
    """The last place in a team's group that still leads somewhere, and where."""
    if future.competition.ranking is None:
        return None
    groups = future.competition.groups(future.competition.ranking.level)
    group, members = next((g, m) for g, m in groups.items() if team in m)
    used = future.plan.used.get(group)
    down = future.competition.places.get("relegated")
    last, what = (max(used), "the postseason") if used else (min(down or [1]) - 1, "safety")
    return (last, what) if 1 <= last < len(members) else None


def brief(
    future, team: str, target: Event | None = None, *, earlier=None, place: int | None = None,
    top: int = 5, plausible: float = 0.005,
) -> Brief:  # fmt: skip
    """Everything worth asking of a season for one team. What cannot be answered says why.

    ``earlier`` is the season as it was simulated before, with the same
    seed and draws, to explain what changed. ``place`` is the last place
    in the table that counts, or the one the rules use.
    """
    team = future.competition.team(team).id
    look = future.team(team)
    target = look.champion if target is None else target
    answers, refused = {}, {}

    def ask(question, kind, how):
        try:
            answers[question] = kind, how()
        except Unsupported as why:
            refused[question] = str(why)

    ask(f"How likely is it that {target.label}?", "probability", lambda: future.estimate(target))
    if earlier is not None:
        ask("What changed it?", "attribution", lambda: explain_change(earlier, future, target))
    ask("Which games say most about it?", "conditional", lambda: _levers(future, target, top))
    ask(
        "Whom to want to win in the next games of others?", "intervention",
        lambda: rooting(future, team, target)[:top],
    )  # fmt: skip
    ask("Who ends its season?", "probability", lambda: exits(future, team))
    ask(
        f"What is the easiest way to the last round, of those open to it in {plausible:.1%} "
        "of seasons or more?",
        "probability",
        lambda: _easiest(future, team, plausible)[:top],
    )
    berth = (place, f"place {place}") if place is not None else _berth(future, team)
    if berth is not None:
        last, what = berth
        ask(f"Is {what} certain?", "proof", lambda: future.season.certain(team, last))
        ask(
            f"Which of the next results together would make {what} certain?", "proof",
            lambda: future.season.guarantees(team, last, next_games(future)[:8]),
        )  # fmt: skip
    return Brief(future, team, answers, refused)


__all__ = [
    "DRAW", "KINDS", "Brief", "Exit", "Exits", "Met", "Rooting", "Route", "Step", "brief", "exits",
    "next_games", "opponents", "rooting", "routes", "wanted", "ways",
]  # fmt: skip
