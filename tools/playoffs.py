"""Who makes the play-offs of the NFL, and who wins them.

The regular season is played out as ever, and each time the seeds are given out by the rules of the league for who is level:
games between them, games in the division, common games, games in the conference, the strength of whom they beat and of whom
they met. What the rules ask after that, such as touchdowns, is left to lot. ``tests/test_playoffs.py`` and
``research/playoffs/README.md`` hold this against the seeds of past seasons."""

import random
from collections import defaultdict
from collections.abc import Sequence

import numpy as np

from statseye.skill import Contest, Forecast
from statseye.starter import settler
from statseye.table import End, play_out

DIVISIONS = {
    "AFC East": ("Buffalo Bills", "Miami Dolphins", "New England Patriots", "New York Jets"),
    "AFC North": ("Baltimore Ravens", "Cincinnati Bengals", "Cleveland Browns", "Pittsburgh Steelers"),
    "AFC South": ("Houston Texans", "Indianapolis Colts", "Jacksonville Jaguars", "Tennessee Titans"),
    "AFC West": ("Denver Broncos", "Kansas City Chiefs", "Las Vegas Raiders", "Los Angeles Chargers"),
    "NFC East": ("Dallas Cowboys", "New York Giants", "Philadelphia Eagles", "Washington Commanders"),
    "NFC North": ("Chicago Bears", "Detroit Lions", "Green Bay Packers", "Minnesota Vikings"),
    "NFC South": ("Atlanta Falcons", "Carolina Panthers", "New Orleans Saints", "Tampa Bay Buccaneers"),
    "NFC West": ("Arizona Cardinals", "Los Angeles Rams", "San Francisco 49ers", "Seattle Seahawks"),
}
"""As they are since 2002."""
DIVISION = {s: d for d, sides in DIVISIONS.items() for s in sides}


class _Season:
    """The games of one regular season: who met whom, and how it ended, 1 for the first."""

    def __init__(self, games: Sequence[tuple[str, str, int]], lot: random.Random):
        self.met, self.lot = defaultdict(list), lot
        for a, b, won in games:
            self.met[a].append((b, won))
            self.met[b].append((a, -won))
        self.record = {s: self.share(s) for s in DIVISION}

    def share(self, side: str, of=None) -> float | None:
        """The share of its games that a side won, a tie as half of one. ``of`` says which opponents count."""
        some = [w for o, w in self.met[side] if of is None or o in of]
        return (sum(some) / len(some) + 1) / 2 if some else None

    def common(self, sides, least: int) -> dict[str, float | None]:
        of = set.intersection(*({o for o, _ in self.met[s]} for s in sides))
        enough = of and all(sum(o in of for o, _ in self.met[s]) >= least for s in sides)
        return {s: self.share(s, of) if enough else None for s in sides}

    def strength(self, side: str, beaten: bool) -> float:
        some = [self.record[o] for o, w in self.met[side] if w > 0 or not beaten]
        return sum(some) / len(some) if some else 0.0

    def sweep(self, sides) -> dict[str, float | None]:
        """Where one of three or more beat all the others, or lost to all of them, that counts and nothing else does."""
        out = {}
        for s in sides:
            by = [self.share(s, {o}) for o in sides if o != s]
            out[s] = None if None in by else 1.0 if min(by) == 1 else 0.0 if max(by) == 0 else 0.5
        if 1.0 in out.values():
            return {s: float(x == 1.0) for s, x in out.items()}
        return {s: 0.0 if x == 0.0 else 0.5 for s, x in out.items()}

    def rules(self, left: list[str], wild: bool):
        """What the rules look at for sides that are level, one after another."""
        conference = {s for s in DIVISION if DIVISION[s][:3] == DIVISION[left[0]][:3]}
        own = {s for s in DIVISION if DIVISION[s] == DIVISION[left[0]]}
        yield self.sweep(left) if wild and len(left) > 2 else {s: self.share(s, set(left) - {s}) for s in left}
        if wild:
            yield {s: self.share(s, conference) for s in left}
            yield self.common(left, 4)
        else:
            yield {s: self.share(s, own) for s in left}
            yield self.common(left, 1)
            yield {s: self.share(s, conference) for s in left}
        yield {s: self.strength(s, True) for s in left}
        yield {s: self.strength(s, False) for s in left}

    def best(self, sides: Sequence[str], wild: bool) -> str:
        """The first of sides with one record, in one division or, ``wild``, of several."""
        left = list(sides)
        while len(left) > 1:
            for by in self.rules(left, wild):
                if None in by.values():
                    continue
                top = max(by.values())
                if len(ahead := [s for s in left if by[s] > top - 1e-9]) < len(left):
                    left = ahead  # And from the first rule again.
                    break
            else:
                return self.lot.choice(left)
        return left[0]

    def ranked(self, sides: Sequence[str], wild: bool) -> list[str]:
        """From the first to the last. Among several divisions only the best left of each is looked at."""
        out, left = [], list(sides)
        inner = {d: self.ranked([s for s in sides if DIVISION[s] == d], False) for d in {DIVISION[s] for s in sides}} if wild else {}
        while left:
            here = [next(s for s in some if s in left) for some in inner.values() if any(s in left for s in some)] if wild else left
            top = max(self.record[s] for s in here)
            out.append(self.best([s for s in here if self.record[s] > top - 1e-9], wild))
            left.remove(out[-1])
        return out


def seeds(games: Sequence[tuple[str, str, int]], lot: random.Random | None = None, places: int = 7) -> dict[str, list[str]]:
    """The seeds of each conference, the winners of the four divisions first. ``games`` are all of a regular season, as
    the two sides and 1, 0 or -1 as the first won, tied or lost."""
    season, out = _Season(games, lot or random.Random(1)), {}
    for conference in ("AFC", "NFC"):
        sides = [s for s in DIVISION if DIVISION[s].startswith(conference)]
        firsts = [season.ranked(DIVISIONS[d], False)[0] for d in DIVISIONS if d.startswith(conference)]
        out[conference] = season.ranked(firsts, True) + season.ranked([s for s in sides if s not in firsts], True)[: places - 4]
    return out


def play_offs(rest, times: int = 10_000, seed: int = 1, places: int = 7) -> dict[str, list[float]]:
    """Each side's chance to make the play-offs, to win its division, to be the first seed and to win the Super Bowl."""
    end, came = played_out(rest, times, seed, places)
    return {t: came[:, i].mean(0).tolist() for i, t in enumerate(end.teams)}


def played_out(rest, times: int = 10_000, seed: int = 1, places: int = 7) -> tuple[End, np.ndarray]:
    """The regular season as often as it was played out, and which of the four each side reached then: seasons by sides by these.

    ``rest`` is a regular season as :func:`statseye.gui.answer.rest` has it. Of each conference seven sides are in, the first of which
    waits a round. Before 2020 it was six ``places``, and the first two waited. The best left is at home to the worst left. The final is on neutral ground."""
    settle = settler(rest.past, rest.found, rest.decided)
    end: End = play_out(rest.past, rest.coming, rest.found, points=(2, 1, 0), wider=rest.wider, settle=settle, times=times, seed=seed)
    if set(end.teams) != set(DIVISION):
        raise ValueError("these are not the sides of the NFL")
    name = lambda side: next(iter(side)).removeprefix("team:")  # noqa: E731
    now = rest.coming[0].season
    done = [(name(g.contest.home), name(g.contest.away), (g.margin > 0) - (g.margin < 0)) for g in rest.past if g.contest.season == now]
    open_ = [(name(c.home), name(c.away)) for c in sorted(rest.coming, key=lambda c: (c.at, c.event))]
    at = {t: i for i, t in enumerate(end.teams)}
    model, last = rest.found.model(), max(c.at for c in rest.coming) + 7 * 86400
    parts = {name(side): side for c in rest.coming for side in (c.home, c.away)} | {
        name(side): side for g in rest.past if g.contest.season == now for side in (g.contest.home, g.contest.away)}  # fmt: skip
    model.move(last, now)
    means = {}

    def mean(a: str, b: str, neutral: bool) -> float:
        if (a, b, neutral) not in means:
            told: Forecast = model.forecast(c := Contest("play-off", last, now, parts[a], parts[b], neutral, where=rest.coming[0].where))
            means[a, b, neutral] = (settle(c, told) if settle else told).mean
        return means[a, b, neutral]

    rng, luck, lot, known = np.random.default_rng(seed + 1), rest.wider.luck(model.luck), random.Random(seed), {}
    came = np.zeros((times, len(end.teams), 4), bool)
    strays = luck * rng.standard_normal((times, 13))
    for n in range(times):
        ends, games = end.ends[n].tobytes(), iter(strays[n])
        if ends not in known:
            known[ends] = seeds([*done, *((a, b, int(w)) for (a, b), w in zip(open_, end.ends[n], strict=True))], lot, places)

        def winner(a, b, neutral=False, off=end.off[n], games=games):
            return a if mean(a, b, neutral) + off[at[a]] - off[at[b]] + next(games) > 0 else b

        finalists = []
        for some in known[ends].values():
            for k, t in enumerate(some):
                came[n, at[t], :3] = True, k < 4, k == 0
            left = [*some[: 8 - places], *(winner(some[k], some[7 - k]) for k in range(8 - places, 4))]
            left.sort(key=some.index)
            left = sorted((winner(left[0], left[3]), winner(left[1], left[2])), key=some.index)
            finalists.append(winner(*left))
        came[n, at[winner(*finalists, neutral=True)], 3] = True
    return end, came


ROUNDS = "divisional round", "conference final", "Super Bowl", "title"


def bracket(held, regular: Sequence[dict], after: Sequence[dict], times: int = 10_000, seed: int = 1) -> dict[str, list]:
    """Each side in the play-offs with its conference and seed, and its chance to reach each of ``ROUNDS``, once the regular season is over.

    ``held`` is what :func:`statseye.gui.answer.cup` learned of all games so far. ``regular`` are the games of this regular season and ``after`` those of the play-offs,
    as rows with a date. What is played counts as it went, and a game to come that the seeds do not lead to is an error."""
    def won(r):
        by = int(r["home_score"]) - int(r["away_score"])
        return (by > 0) - (by < 0)

    some = seeds([(r["home"], r["away"], won(r)) for r in regular], random.Random(seed))
    sides, done = [s for x in some.values() for s in x], {}
    for r in after:
        if not {r["home"], r["away"]} <= set(sides):
            raise ValueError(f"{r['home']} and {r['away']} do not meet by the seeds")
        if r["home_score"] != "":
            done[frozenset((r["home"], r["away"]))] = r["home"] if won(r) > 0 else r["away"]
    model, past = held.found.model(), held.past
    last = max(g.contest.at for g in past) + 7 * 86400
    now, where = past[-1].contest.season, past[-1].contest.where
    parts = {next(iter(side)).removeprefix("team:"): side for g in past if g.contest.season == now for side in (g.contest.home, g.contest.away)}
    settle = settler(past, held.found, held.decided)
    model.move(last, now)
    _, cov = model.joint([parts[s] for s in sides])
    rng, luck, at = np.random.default_rng(seed), held.wider.luck(model.luck), {s: i for i, s in enumerate(sides)}
    off = held.wider.times * rng.standard_normal((times, 14)) @ np.linalg.cholesky(cov + 1e-9 * np.eye(14) * max(1e-9, np.trace(cov))).T
    strays, means, met = luck * rng.standard_normal((times, 13)), {}, set()

    def winner(a, b, n, k, neutral=False):
        met.add(pair := frozenset((a, b)))
        if pair in done:
            return done[pair]
        if (a, b, neutral) not in means:
            told = model.forecast(c := Contest("play-off", last, now, parts[a], parts[b], neutral, where=where))
            means[a, b, neutral] = (settle(c, told) if settle else told).mean
        return a if means[a, b, neutral] + off[n, at[a]] - off[n, at[b]] + strays[n, k] > 0 else b

    reached = np.zeros((14, 4))
    for n in range(times):
        finalists = []
        for h, x in enumerate(some.values()):
            left = sorted([x[0], *(winner(x[k], x[7 - k], n, 6 * h + k - 1) for k in (1, 2, 3))], key=x.index)
            reached[[at[s] for s in left], 0] += 1
            left = sorted((winner(left[0], left[3], n, 6 * h + 3), winner(left[1], left[2], n, 6 * h + 4)), key=x.index)
            reached[[at[s] for s in left], 1] += 1
            finalists.append(winner(*left, n, 6 * h + 5))
        reached[[at[s] for s in finalists], 2] += 1
        reached[at[winner(*finalists, n, 12, True)], 3] += 1
    if strange := [r for r in after if frozenset((r["home"], r["away"])) not in met]:
        raise ValueError(f"{strange[0]['home']} and {strange[0]['away']} do not meet by the seeds")
    return {s: [c, x.index(s) + 1, *(reached[at[s]] / times).tolist()] for c, x in some.items() for s in x}


def records(rest) -> dict[str, str]:
    """What each side has won and lost this season, and tied if it has: 12-3 or 9-5-1."""
    now, out = rest.coming[0].season, {s: [0, 0, 0] for s in DIVISION}
    for g in rest.past:
        if g.contest.season == now:
            for side, by in ((g.contest.home, g.margin), (g.contest.away, -g.margin)):
                out[next(iter(side)).removeprefix("team:")][0 if by > 0 else 1 if by < 0 else 2] += 1
    return {s: "-".join(map(str, x if x[2] else x[:2])) for s, x in out.items()}


__all__ = ["DIVISION", "DIVISIONS", "bracket", "play_offs", "played_out", "records", "seeds"]
