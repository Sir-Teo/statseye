"""Streaming team history, updated only from earlier released fixtures."""

from dataclasses import dataclass
from math import exp, fsum, isfinite

DAY = 86400
HALVES = (60, 240)
CLASSES = ("away", "draw", "home")
PROVIDERS = ("B365", "BW", "PS", "Max")


def probabilities(odds):
    if len(odds) != 3 or not all(isfinite(v) and v > 1 for v in odds):
        return None
    inv = [1 / v for v in odds]
    total = fsum(inv)
    return tuple(v / total for v in inv)


def poisson(rate):
    if not isfinite(rate) or not 0 < rate <= 8:
        raise ValueError("invalid scoring intensity")
    p = [exp(-rate)]
    for k in range(1, 40):
        p.append(p[-1] * rate / k)
    return p


def result(away, home):
    """Sum P(A=i) P(H< i) without expanding the entire score grid."""
    a, b = poisson(away), poisson(home)
    win = draw = cumulative = 0.0
    for x, y in zip(a, b, strict=True):
        win += x * cumulative
        draw += x * y
        cumulative += y
    return (win, draw, max(0.0, 1 - win - draw))


def add(previous, t, values, half):
    if previous is None:
        return (t, tuple(values))
    old, totals = previous
    if old > t:
        raise ValueError("out of order history")
    decay = 2 ** ((old - t) / (half * DAY))
    return (t, tuple(x * decay + y for x, y in zip(totals, values, strict=True)))


@dataclass(frozen=True)
class Game:
    league: str
    home: str
    away: str
    tip: int
    hg: int
    ag: int
    early: tuple | None
    close: tuple | None

    @property
    def key(self):
        return (self.league, self.home, self.away, self.tip)


class Form:
    """Constant storage per club and league across the stream."""

    def __init__(self):
        self.leagues = {}
        self.teams = {}
        self.market = {}

    def base(self, league, t):
        n, h, a, priced, adv = add(self.leagues.get(league), t, (0,) * 5, 240)[1]
        return (h + 145) / (100 + n), (a + 115) / (100 + n), (adv + 12) / (100 + priced)

    def learn(self, g):
        league, h, a, t = g.key
        if h == a or min(g.hg, g.ag) < 0:
            raise ValueError("invalid game")
        home, away, bonus = self.base(league, t)
        diff = 0.0 if g.early is None else g.early[2] - g.early[0]
        self.leagues[league] = add(
            self.leagues.get(league), t, (1, g.hg, g.ag, int(g.early is not None), diff), 240
        )
        for club, sign, goals, allowed, base, opp in (
            (h, 1, g.hg, g.ag, home, away),
            (a, -1, g.ag, g.hg, away, home),
        ):
            for half in HALVES:
                key = league, club, half
                self.teams[key] = add(self.teams.get(key), t, (1, goals, allowed, base, opp), half)
            if g.early is not None:
                miss = ((g.hg > g.ag) - (g.hg < g.ag)) - diff
                move = 0.0 if g.close is None else g.close[2] - g.close[0] - diff
                key = league, club
                v = (1, sign * (diff - bonus), sign * miss, sign * move, int(g.close is not None))
                self.market[key] = add(self.market.get(key), t, v, 120)

    def features(self, league, h, a, t):
        home, away, bonus = self.base(league, t)
        goals = []
        for half in HALVES:
            rates = []
            for club in (h, a):
                v = self.teams.get((league, club, half))
                _, gf, ga, ef, ea = add(v, t, (0,) * 5, half)[1]
                rates.append(((gf + 10) / (ef + 10), (ga + 10) / (ea + 10)))
            (att, df), (op, od) = rates
            goals.append(result(min(8, away * op * df), min(8, home * att * od)))
        records = []
        for club in (h, a):
            key = league, club
            n, strength, error, move, nmove = add(self.market.get(key), t, (0,) * 5, 120)[1]
            records.append((strength / (n + 4), error / (n + 4), move / (nmove + 4)))
        x, y = records
        return dict(goals=goals, history=(bonus + x[0] - y[0], x[1] - y[1], x[2] - y[2]))


def regressors(q, quotes, features):
    def side(delta):
        return (-delta / 2, 0.0, delta / 2)

    def difference(x):
        return tuple(a - b for a, b in zip(x, q, strict=True))

    strength, error, move = features["history"]
    return (
        [difference(quotes.get(k) or q) for k in PROVIDERS]
        + [difference(p) for p in features["goals"]]
        + [side(strength - (q[2] - q[0])), side(error), side(move)]
    )


def correct(q, x, coef):
    values = []
    for p, column in zip(q, zip(*x, strict=True), strict=True):
        delta = fsum(a * b for a, b in zip(coef, column, strict=True))
        values.append(max(1e-6, p + max(-0.05, min(0.05, delta))))
    return [v / fsum(values) for v in values]
