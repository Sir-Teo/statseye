"""Contests of many at once: a race, a golf tournament, anything that ends in an order.

    from statseye.race import Race, Ran, fit

    race = Race("r1", at, "2026", {"Ann Lee": ["team:Reds"], "Bo Diaz": ["team:Blues"], "Cy Roy": ["team:Reds"]})
    past = [Ran(race, {"Bo Diaz": 1, "Ann Lee": 2}, ready), ...]      # Cy Roy did not finish
    model = fit(past).model()                    # has learned from every race given
    told = model.forecast(coming)
    told.win["Ann Lee"], told.top(3)["Ann Lee"], told.ahead("Ann Lee", "Bo Diaz"), told.out["Ann Lee"]

:mod:`statseye.skill` tells of two sides. This does the same for any number: each who takes part has a strength of
their own, and shares that of whatever else is named with them, such as a team, a horse's jockey or a nation. All are
held as one joint Gaussian and learned in time order.

Two things are learned apart. One is how fast each is, from the order of those who finished and from nothing else.
The other is how likely each is to drop out. A favourite whose engine fails is no slower for it.

The order is read as a run of choices (Plackett and Luce): the first is chosen among all, the second among the rest,
and so on, each by strength. The first places may count for more than the last ones, by how much past races say.
What is told of a race to come has luck that is as often good as bad.

The caller owns the clock: learn from a race only once it is out, and ask for forecasts in time order.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from math import exp, log, pi, sqrt
from typing import NamedTuple

import numpy as np

YEAR = 365.25 * 86400.0
OWN, ON, SEEN, LEVEL, FACT = "own", "on", "seen", "level", "fact"
MOST = 200
"""How many strengths are held together. Those not met for longest are held by themselves from then on."""
LEAST = 10
"""The races it takes to look for settings."""
WARM = 0.25
"""The share of the first races that only teach."""
PACE = {"own": (1.0, 0.5), "with": (0.6, 0.6), "on": (0.5, 0.7), "drift": (0.5, 0.6), "lost": (0.1, 0.8), "front": (0.3, 0.15)}
"""What is looked for, as thought at first and how unsure that is, in logs: how far apart those who take part are, how
far apart teams and the like are, how far each is from their usual self in one kind of race, how much of that is drifted in a year, and what share is forgotten with a season.
Then how fast later places count for less, which is not in logs. In units of the luck of a race."""
DROP = {"own": (0.4, 0.6), "with": (0.4, 0.6), "drift": (0.6, 0.6), "lost": (0.2, 0.8)}
"""The same for who drops out."""
KNOWN, FACTS = 0.7, 0.5
"""How unsure the worth is of having been seen before, and of each number known before a race at its usual size."""
ROUNDS = 2
LUCK = pi / sqrt(6)
"""How wide the luck of one race is, as a normal. The order is learned from as if great days were more common
than bad ones, as that is quick, but told so, long shots would win too often."""
NODES, WEIGHTS = np.polynomial.hermite_e.hermegauss(9)
WEIGHTS = WEIGHTS / WEIGHTS.sum()


@dataclass(frozen=True)
class Race:
    """A contest of many. ``entries`` names all who take part, each with what they share with others, as
    ``kind:name``. ``facts`` are numbers known before it, by name and then by who, such as the place on the grid. ``on`` is what kind of race it is, such as slalom or an oval, where some are better in one than in another."""

    event: str
    at: float
    season: str
    entries: Mapping[str, Sequence[str]]
    facts: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    on: str = ""

    def __post_init__(self):
        if len(self.entries) < 2:
            raise ValueError("a race has two or more")
        for with_ in self.entries.values():
            if isinstance(with_, str) or any(":" not in k for k in with_):
                raise ValueError("what is shared is a list of names such as 'team:Reds'")


class Ran(NamedTuple):
    """A race that is over. ``places`` has a number for each who finished, the lowest first, and the same for a tie.
    Who is not in it dropped out."""

    race: Race
    places: Mapping[str, float]
    ready: float


@dataclass(frozen=True)
class Settings:
    """How far apart strengths of each kind are, what share of that drifts in a year, and what is kept into a new season."""

    kinds: Mapping[str, float]
    drift: float
    keep: float
    front: float = 0.0
    known: float = 0.0
    facts: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    """How unsure the worth of each number is, and its usual size."""
    level: float = 0.0


class _Strengths:
    """One joint Gaussian of all that was met."""

    def __init__(self, settings: Settings):
        self.settings, self.at, self.names, self.away = settings, {}, [], {}
        self.mean, self.cov, self.usual, self.fixed, self.met = np.zeros(0), np.zeros((0, 0)), np.zeros(0), np.zeros(0, bool), np.zeros(0)
        self.when, self.season, self.seen, self.count = None, None, {}, 0

    def _sd(self, kind: str, name: str) -> float:
        s = self.settings
        if kind == FACT:
            return s.facts[name][0]
        return {SEEN: s.known, LEVEL: s.level}.get(kind, s.kinds.get(kind, 0.0))

    def _pass(self, mean, var, usual, fixed, years: float, seasons: bool):
        """What time does to a strength: the mean, its share left, and the variance added."""
        keep = np.where(fixed, 1.0, self.settings.keep if seasons else 1.0)
        return mean * keep, keep, np.where(fixed, 0.0, (1 - keep**2) * usual + self.settings.drift**2 * years * usual)

    def tick(self, at: float, season: str) -> None:
        if self.when is not None and (at > self.when or season != self.season):
            self.mean, keep, more = self._pass(self.mean, None, self.usual, self.fixed, max(0.0, at - self.when) / YEAR, season != self.season)
            if season != self.season:
                self.cov *= np.multiply.outer(keep, keep)
            self.cov[np.diag_indices(len(keep))] += more
        self.when, self.season = at if self.when is None else max(at, self.when), season

    def _hold(self, keys: list[tuple[str, str]]) -> None:
        """Make room for those not held. One who was let go comes back as last known, with the time since."""
        new = [k for k in keys if k not in self.at]
        if not new:
            return
        if len(self.at) + len(new) > MOST:
            stay = {self.at[k] for k in keys if k in self.at}
            order = [i for i in np.argsort(self.met, kind="stable") if i not in stay and not self.fixed[i]]
            go = set(order[:max(0, len(self.at) + len(new) - MOST + MOST // 5)])
            for i in go:
                self.away[self.names[i]] = self.mean[i], self.cov[i, i], self.when, self.season
            left = [i for i in range(len(self.names)) if i not in go]
            self.names = [self.names[i] for i in left]
            self.mean, self.cov, self.usual, self.fixed, self.met = self.mean[left], self.cov[np.ix_(left, left)], self.usual[left], self.fixed[left], self.met[left]
            self.at = {k: i for i, k in enumerate(self.names)}
        old, many = len(self.at), len(new)
        usual = np.array([self._sd(*k) ** 2 for k in new])
        fixed = np.array([k[0] in (SEEN, LEVEL, FACT) for k in new])
        mean, var = np.zeros(many), usual.copy()
        for i, k in enumerate(new):
            if k in self.away:
                m, v, when, season = self.away.pop(k)
                m, keep, more = self._pass(m, v, usual[i], fixed[i], (self.when - when) / YEAR, season != self.season)
                mean[i], var[i] = float(m), float(v * keep**2 + more)
        cov = np.zeros((old + many, old + many))
        cov[:old, :old] = self.cov
        cov[range(old, old + many), range(old, old + many)] = var
        self.at |= {k: old + i for i, k in enumerate(new)}
        self.names += new
        self.mean, self.cov = np.append(self.mean, mean), cov
        self.usual, self.fixed, self.met = np.append(self.usual, usual), np.append(self.fixed, fixed), np.append(self.met, np.zeros(many))

    def look(self, race: Race) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """What is thought of each in this race: the mean, the covariance, and that with all that is held."""
        s, who = self.settings, list(race.entries)
        rows: list[dict[tuple[str, str], float]] = [{(OWN, n): 1.0} for n in who]
        for row, n in zip(rows, who, strict=True):
            for k in race.entries[n]:
                kind, name = k.split(":", 1)
                if kind in s.kinds and kind not in (OWN, ON):
                    row[kind, name] = 1.0
            if race.on and ON in s.kinds:
                row[ON, f"{race.on}:{n}"] = 1.0
            if s.known:
                row[SEEN, ""] = 1 / sqrt(1 + self.seen.get(n, 0))
            if s.level:
                row[LEVEL, ""] = 1.0
        for k, (_, size) in s.facts.items():
            told = race.facts.get(k, {})
            values = [told[n] for n in who if n in told]
            for row, n in zip(rows, who, strict=True):
                if n in told:
                    row[FACT, k] = (told[n] - sum(values) / len(values)) / size
        keys = list(dict.fromkeys(k for row in rows for k in row))
        self._hold(keys)
        place = {k: i for i, k in enumerate(keys)}
        weigh = np.zeros((len(who), len(keys)))
        for i, row in enumerate(rows):
            for k, w in row.items():
                weigh[i, place[k]] = w
        cols = [self.at[k] for k in keys]
        self.count += 1
        self.met[cols] = self.count
        reach = self.cov[:, cols] @ weigh.T
        return weigh @ self.mean[cols], weigh @ reach[cols], reach

    def learn(self, race: Race, slope: Callable) -> None:
        """Take in a result by the slope and the bend of its log chance, at what is then likeliest (Laplace)."""
        self.tick(race.at, race.season)
        mean, cov, reach = self.look(race)
        now, one = mean.copy(), np.eye(len(mean))
        for _ in range(12):
            up, bend = slope(now)
            step = mean + cov @ np.linalg.solve(one + bend @ cov, up + bend @ (now - mean)) - now
            far = np.abs(step).max()
            now = now + step * min(1.0, 3 / max(far, 1e-12))
            if far < 1e-6:
                break
        up, bend = slope(now)
        less = np.linalg.solve(one + bend @ cov, bend)
        self.mean = self.mean + reach @ up
        self.cov -= reach @ ((less + less.T) / 2) @ reach.T
        for n in race.entries:
            self.seen[n] = self.seen.get(n, 0) + 1


def _checked(done: Ran) -> None:
    if strange := [n for n in done.places if n not in done.race.entries]:
        raise ValueError(f"{strange[0]!r} has a place in {done.race.event!r} and did not take part")
    if any(p != p for p in done.places.values()):
        raise ValueError("a place is a number")
    if not done.ready > done.race.at:
        raise ValueError("a result is out after its race was asked of")


def _order(done: Ran) -> list[list[int]]:
    """Who finished, from first to last, with ties together."""
    by: dict[float, list[int]] = {}
    for i, n in enumerate(done.race.entries):
        if n in done.places:
            by.setdefault(float(done.places[n]), []).append(i)
    return [by[p] for p in sorted(by)]


def _chosen(order: list[list[int]], many: int, front: float) -> tuple[Callable | None, int]:
    """The slope and bend of the log chance of an order, each place chosen among those left. Ties as Efron has it."""
    left, won, rows, worth = np.zeros(many), np.zeros(many), [], []
    for group in order:
        left[group] = 1.0
    for g, group in enumerate(order):
        if g == len(order) - 1:  # Nothing is left to choose from.
            break
        for j in range(len(group)):
            row = left.copy()
            row[group] = 1 - j / len(group)
            rows.append(row)
            worth.append((len(rows)) ** -front)
            won[group] += worth[-1] / len(group)
        left[group] = 0.0
    if not rows:
        return None, 0
    among, worth = np.array(rows), np.array(worth)

    def slope(at: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        chance = among * np.exp(at - at.max())
        chance /= chance.sum(1, keepdims=True)
        part = chance * worth[:, None]
        total = part.sum(0)
        return won - total, np.diag(total) - chance.T @ part

    return slope, len(rows)


def _dropped(done: Ran) -> Callable:
    out = np.array([n not in done.places for n in done.race.entries], float)

    def slope(at: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        chance = 1 / (1 + np.exp(-at))
        return out - chance, np.diag(chance * (1 - chance))

    return slope


def _logistic(mean, var):
    return 1 / (1 + np.exp(-mean / np.sqrt(1 + pi / 8 * var)))


@dataclass(frozen=True)
class Field:
    """What is thought of a race to come."""

    event: str
    names: tuple[str, ...]
    mean: np.ndarray = field(repr=False)
    cov: np.ndarray = field(repr=False)
    drops: np.ndarray = field(repr=False)

    @property
    def out(self) -> dict[str, float]:
        """The chance that each drops out."""
        return dict(zip(self.names, self.drops.tolist(), strict=True))

    @cached_property
    def _run(self) -> tuple[np.ndarray, np.ndarray]:
        """For each and at many levels: the chance to be behind that level or out, and to be right there."""
        doubt = np.sqrt(np.maximum(np.diag(self.cov), 0.0))
        at = self.mean[:, None] + doubt[:, None] * NODES
        x = np.linspace(at.min() - 5 * LUCK, at.max() + 5 * LUCK, 240)
        z = (x[None, :, None] - at[:, None, :]) / LUCK
        there = np.exp(-z * z / 2) @ WEIGHTS * (x[1] - x[0]) / LUCK / sqrt(2 * pi)
        below = np.cumsum(there, 1) - there / 2
        stay = 1 - self.drops[:, None]
        return np.maximum(1 - stay + stay * below, 1e-300), stay * there

    @cached_property
    def win(self) -> dict[str, float]:
        """The chance of each to win, which sum to one."""
        return self.top(1)

    def top(self, places: int) -> dict[str, float]:
        """The chance of each to come in this place or a better one."""
        many = len(self.names)
        if places < 1:
            raise ValueError("ask for one place or more")
        below, there = self._run
        out = np.empty(many)

        def among(some: np.ndarray, ahead: np.ndarray) -> np.ndarray:
            """The same once these too may be ahead."""
            for i in some:
                more = ahead * below[i]
                more[1:] += ahead[:-1] * (1 - below[i])
                ahead = more
            return ahead

        def halve(some: np.ndarray, ahead: np.ndarray) -> None:
            """``ahead`` holds how many of all the others are ahead of each level."""
            if len(some) == 1:
                out[some[0]] = float((ahead.sum(0) * there[some[0]]).sum())
                return
            half = len(some) // 2
            halve(some[:half], among(some[half:], ahead))
            halve(some[half:], among(some[:half], ahead))

        ahead = np.zeros((places, below.shape[1]))
        ahead[0] = 1.0
        halve(np.arange(many), ahead)
        if places == 1:
            out /= out.sum()
        return dict(zip(self.names, np.clip(out, 0.0, 1.0).tolist(), strict=True))

    @cached_property
    def pairs(self) -> np.ndarray:
        """The chance of each to be ahead of each other, where not both are out."""
        var = np.diag(self.cov)
        ahead = _logistic(self.mean[:, None] - self.mean, np.maximum(var[:, None] + var - 2 * self.cov, 0.0))
        out = self.drops
        return (1 - out[:, None]) * (out + (1 - out) * ahead) / np.maximum(1 - out[:, None] * out, 1e-12)

    def ahead(self, one: str, other: str) -> float:
        """The chance that one is ahead of the other, where not both are out."""
        return float(self.pairs[self.names.index(one), self.names.index(other)])

    @property
    def places(self) -> dict[str, float]:
        """The place each is expected in, where those who are out come last."""
        ahead = self.pairs.copy()
        np.fill_diagonal(ahead, 0.0)
        both = np.multiply.outer(self.drops, self.drops)
        np.fill_diagonal(both, 0.0)
        behind = (ahead.T * (1 - both) + both / 2).sum(1)
        return dict(zip(self.names, (1 + behind).tolist(), strict=True))


class Races:
    """Who wins a race and who comes where, from all that is out so far."""

    def __init__(self, pace: Settings, drop: Settings | None = None):
        self.pace, self.drop = _Strengths(pace), _Strengths(drop) if drop else None

    def forecast(self, race: Race) -> Field:
        """A race to come. It learns nothing."""
        self.pace.tick(race.at, race.season)
        mean, cov, _ = self.pace.look(race)
        middle = np.eye(len(mean)) - 1 / len(mean)
        drops = np.zeros(len(mean))
        if self.drop:
            self.drop.tick(race.at, race.season)
            odds, doubt, _ = self.drop.look(race)
            drops = _logistic(odds, np.diag(doubt))
        return Field(race.event, tuple(race.entries), mean - mean.mean(), middle @ cov @ middle, drops)

    def learn(self, done: Ran) -> None:
        """Take in a race that is over."""
        _checked(done)
        slope, many = _chosen(_order(done), len(done.race.entries), self.pace.settings.front)
        if many:
            self.pace.learn(done.race, slope)
        if self.drop:
            self.drop.learn(done.race, _dropped(done))


def _settings(x: Mapping[str, float], kinds: Sequence[str], **more) -> Settings:
    return Settings({k: x["with " + k] for k in kinds} | {OWN: x["own"]} | ({ON: x["on"]} if "on" in x else {}), x["drift"], 1 / (1 + x["lost"]), x.get("front", 0.0), **more)


def _least(lost: Callable, start: Mapping[str, tuple[float, float]]) -> dict[str, float]:
    """Each number is moved by itself, both ways, by less each time. ``front`` is moved as it is and the others in logs."""
    def made(z):
        return {k: max(0.0, at + z[k] * wide) if k == "front" else at * exp(z[k] * wide) for k, (at, wide) in start.items()}

    def count(z):
        return lost(made(z)) + sum(v * v for v in z.values()) / 2

    z, step = dict.fromkeys(start, 0.0), 1.0
    best = count(z)
    for _ in range(ROUNDS):
        for k in start:
            for way in (1, -1):
                other = z | {k: z[k] + way * step}
                if (now := count(other)) < best - 1e-9:
                    z, best = other, now
                    break
        step *= 0.6
    return made(z)


def _told(order: list[list[int]], mean: np.ndarray, cov: np.ndarray) -> float:
    """How badly the order of those who finished was told: who came first, and who was ahead of whom."""
    who = np.concatenate(order)
    place = np.concatenate([np.full(len(g), i) for i, g in enumerate(order)])
    mean, cov = mean[who], cov[np.ix_(who, who)]
    var = np.diag(cov)
    chance = _logistic(mean[:, None] - mean, np.maximum(var[:, None] + var - 2 * cov, 0.0))
    ahead = place[:, None] < place
    if not ahead.any():
        return 0.0
    pull = np.exp((mean - mean.max()) / sqrt(1 + pi / 8 * float(var.mean() - cov.mean())))
    return -log(pull[:len(order[0])].sum() / len(order[0]) / pull.sum()) - 5 * float(np.log(chance[ahead]).mean())


@dataclass(frozen=True)
class Fitted:
    """What :func:`fit` found."""

    pace: Settings
    drop: Settings | None
    races: tuple[Ran, ...] = field(repr=False)

    def model(self) -> Races:
        """What has learned from every race given, in the order they were out."""
        model = Races(self.pace, self.drop)
        for r in sorted(self.races, key=lambda r: (r.ready, r.race.event)):
            model.learn(r)
        return model


def fit(races: Iterable[Ran]) -> Fitted:
    """How a sport's races go, found from past ones in any order. The same races always give the same."""
    races = tuple(sorted(races, key=lambda r: (r.race.at, r.race.event)))
    if len(races) < LEAST:
        raise ValueError(f"give at least {LEAST} races")
    for r in races:
        _checked(r)
    skip = int(WARM * len(races))
    kinds = sorted({k.split(":", 1)[0] for r in races for with_ in r.race.entries.values() for k in with_})
    facts = {}
    for k in sorted({k for r in races for k in r.race.facts}):
        apart = [np.var(list(r.race.facts[k].values())) for r in races if len(r.race.facts.get(k, ())) > 1]
        if apart and (size := sqrt(float(np.mean(apart)))) > 0:
            facts[k] = FACTS, size
    orders = [_order(r) for r in races]

    def pace(x):
        return _settings(x, kinds, known=KNOWN, facts=facts)

    def slower(x):
        held, lost, s = _Strengths(pace(x)), 0.0, pace(x)
        for i, (r, order) in enumerate(zip(races, orders, strict=True)):
            slope, many = _chosen(order, len(r.race.entries), s.front)
            if many:
                if i >= skip:
                    held.tick(r.race.at, r.race.season)
                    lost += _told(order, *held.look(r.race)[:2])
                held.learn(r.race, slope)
        return lost

    dropped = [n not in r.places for r in races for n in r.race.entries]
    several = len({r.race.on for r in races if r.race.on}) > 1

    def asked(at):
        return {n: v for k, v in at.items() if k != "on" or several for n in ([f"with {x}" for x in kinds] if k == "with" else [k])}

    found, drop = pace(_least(slower, asked(PACE))), None
    if any(dropped):

        def out(x):
            return _settings(x, kinds, level=2.0)

        def lost(x):
            held, all_ = _Strengths(out(x)), 0.0
            for i, r in enumerate(races):
                if i >= skip:
                    held.tick(r.race.at, r.race.season)
                    odds, doubt, _ = held.look(r.race)
                    chance = np.clip(_logistic(odds, np.diag(doubt)), 1e-6, 1 - 1e-6)
                    is_out = np.array([n not in r.places for n in r.race.entries])
                    all_ -= float(np.log(np.where(is_out, chance, 1 - chance)).sum())
                held.learn(r.race, _dropped(r))
            return all_

        drop = out(_least(lost, asked(DROP)))
    return Fitted(found, drop, races)

