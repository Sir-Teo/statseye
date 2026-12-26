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
from functools import cached_property, lru_cache
from math import asin, erfc, exp, expm1, log, pi, sqrt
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
TRIES, ENOUGH = 20, 0.1
"""How often settings are tried after the first look around, and by how much log chance another try must promise to be worth it."""
LUCK = pi / sqrt(6)
"""How wide the luck of one race is, as a normal. The order is learned from as if great days were more common
than bad ones, as that is quick, but told so, long shots would win too often."""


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


class Doubt(NamedTuple):
    """Something named with people, or known of them, that some lack, where having it goes with the result."""

    what: str
    races: int
    ahead: float
    """How often who has it was ahead of who has not."""


def doubts(races: Iterable[Ran]) -> list[Doubt]:
    """What may have been written down only after the race, and would give the result away.

    A file may name the skis of those who finished alone, or leave out the team of who fell. Look at each, and
    if in doubt pass the races through :func:`whole`."""
    apart: dict[str, list[float]] = {}
    for r in races:
        who = r.race.entries
        place = np.array([r.places.get(n, np.inf) for n in who])
        told = {k: np.array([k in {x.split(":", 1)[0] for x in with_} for with_ in who.values()]) for k in {x.split(":", 1)[0] for with_ in who.values() for x in with_}}
        told |= {k: np.array([n in v for n in who]) for k, v in r.race.facts.items()}
        for k, has in told.items():
            if has.any() and not has.all():
                one, other = place[has][:, None], place[~has]
                apart.setdefault(k, []).append(float(((one < other) + 0.5 * (one == other)).mean()))
    out = []
    for k, x in sorted(apart.items()):
        ahead, luck = float(np.mean(x)), max(float(np.std(x)), 0.05) / sqrt(len(x))
        if len(x) >= 5 and abs(ahead - 0.5) > max(0.1, 4 * luck):
            out.append(Doubt(k, len(x), ahead))
    return out


def whole(done: Ran) -> Ran:
    """The race with only what is told of everybody in it. What is told of some alone may give the result away."""
    r, who = done.race, done.race.entries
    keep = set.intersection(*({k.split(":", 1)[0] for k in with_} for with_ in who.values()))
    return done._replace(race=Race(r.event, r.at, r.season, {n: [k for k in with_ if k.split(":", 1)[0] in keep] for n, with_ in who.items()},
                                   {k: v for k, v in r.facts.items() if all(n in v for n in who)}, r.on))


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

    def __init__(self, settings: Settings, kept: dict | None = None):
        """``kept`` holds who is weighed how in each race, for looking at the same races again with other settings of the same kinds."""
        self.kept, self.learned, self.room = kept, 0, np.zeros((0, 0))
        self.settings, self.at, self.names, self.away = settings, {}, [], {}
        self.mean, self.cov, self.usual, self.fixed, self.met = np.zeros(0), np.zeros((0, 0)), np.zeros(0), np.zeros(0, bool), np.zeros(0)
        self.when, self.seasons, self.seen, self.count = None, set(), {}, 0  # A season begins with a label not met before.
        self._turns: list[float] = []  # Last clock reading before each seasonal adjustment.

    def _sd(self, kind: str, name: str) -> float:
        s = self.settings
        if kind == FACT:
            return s.facts[name][0]
        return {SEEN: s.known, LEVEL: s.level}.get(kind, s.kinds.get(kind, 0.0))

    def tick(self, at: float, season: str) -> None:
        if self.when is not None and (at > self.when or season not in self.seasons):
            years, keep = max(0.0, at - self.when) / YEAR, 1.0
            if season not in self.seasons:
                self._turns.append(self.when)
                keep = np.where(self.fixed, 1.0, self.settings.keep)
                self.mean = self.mean * keep
                self.cov *= np.multiply.outer(keep, keep)
            self.cov.flat[::len(self.mean) + 1] += np.where(self.fixed, 0.0, (1 - keep**2) * self.usual + self.settings.drift**2 * years * self.usual)
        self.when = at if self.when is None else max(at, self.when)
        self.seasons.add(season)

    def _prior(self, key: tuple[str, str]) -> tuple[float, float]:
        """Mean and variance for a new or returning strength at the current clock."""
        usual = self._sd(*key) ** 2
        if key not in self.away:
            return 0.0, usual
        mean, var, when, turn = self.away[key]
        keep, drift = self.settings.keep, self.settings.drift**2 * usual
        # Reproduce tick without visiting every absent starter on each date.
        # At a season change the previous variance decays before new drift.
        for end in self._turns[turn:]:
            var += drift * ((end - when) / YEAR)
            mean *= keep
            var = var * keep**2 + (1 - keep**2) * usual
            when = end
        return mean, var + drift * ((self.when - when) / YEAR)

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
                self.away[self.names[i]] = self.mean[i], self.cov[i, i], self.when, len(self._turns)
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
                mean[i], var[i] = self._prior(k)
                del self.away[k]
        if old + many > len(self.room):
            room = np.zeros((2 * (old + many),) * 2)
            room[:old, :old] = self.cov
            self.room = room
        elif self.cov.base is not self.room:  # Some were let go.
            self.room[:old, :old] = self.cov
        cov = self.room[:old + many, :old + many]
        cov[old:], cov[:, old:] = 0.0, 0.0
        cov.flat[old * (old + many + 1)::old + many + 1] = var
        self.at |= {k: old + i for i, k in enumerate(new)}
        self.names += new
        self.mean, self.cov = np.append(self.mean, mean), cov
        self.usual, self.fixed, self.met = np.append(self.usual, usual), np.append(self.fixed, fixed), np.append(self.met, np.zeros(many))

    def _weighed(self, race: Race) -> tuple[list[tuple[str, str]], np.ndarray]:
        """All that counts in this race, and how much of each is in each who takes part."""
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
        place = {k: i for i, k in enumerate(keys)}
        weigh = np.zeros((len(who), len(keys)))
        for i, row in enumerate(rows):
            for k, w in row.items():
                weigh[i, place[k]] = w
        return keys, weigh

    def look(
        self, race: Race, *, learning: bool = False
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
        """Mean and covariance in this field, plus covariance with all strengths for an update."""
        if self.kept is None:
            keys, weigh = self._weighed(race)
        else:
            if (which := (id(race), self.learned)) not in self.kept:
                self.kept[which] = self._weighed(race)
            keys, weigh = self.kept[which]
        if not learning:
            # Build just this field. A question must neither evict a rival from
            # the joint distribution nor make a previous start more recent.
            mean = np.empty(len(keys))
            cov = np.zeros((len(keys), len(keys)))
            here, held = [], []
            for i, key in enumerate(keys):
                if key in self.at:
                    here.append(i)
                    held.append(self.at[key])
                else:
                    mean[i], cov[i, i] = self._prior(key)
            mean[here] = self.mean[held]
            cov[np.ix_(here, here)] = self.cov[np.ix_(held, held)]
            return weigh @ mean, weigh @ (cov @ weigh.T), None
        self._hold(keys)
        cols = [self.at[k] for k in keys]
        self.count += 1
        self.met[cols] = self.count
        reach = self.cov[:, cols] @ weigh.T
        return weigh @ self.mean[cols], weigh @ reach[cols], reach

    def learn(
        self, race: Race, slope: Callable,
        looked: tuple[np.ndarray, np.ndarray, np.ndarray | None] | None = None,
    ) -> None:
        """Take in a result by a Laplace update, reusing a prepared projection if available."""
        if looked is None or looked[2] is None:
            self.tick(race.at, race.season)
            looked = self.look(race, learning=True)
        mean, cov, reach = looked
        assert reach is not None
        modes = {} if self.kept is None else self.kept.setdefault("likeliest", {})
        now, one = modes.get((id(race), self.learned), mean), np.eye(len(mean))  # Other settings found it near by.
        for _ in range(12):
            up, bend = slope(now)
            step = mean + cov @ np.linalg.solve(one + bend @ cov, up + bend @ (now - mean)) - now
            far = np.abs(step).max()
            now = now + step * min(1.0, 3 / max(far, 1e-12))
            if far < 1e-6:
                break
        modes[id(race), self.learned] = now
        up, bend = slope(now)
        less = np.linalg.solve(one + bend @ cov, bend)
        self.mean = self.mean + reach @ up
        self.cov -= reach @ ((less + less.T) / 2) @ reach.T
        for n in race.entries:
            self.seen[n] = self.seen.get(n, 0) + 1
        self.learned += 1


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


_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(16)


def _normal_correction(a: float, b: float, rho: float) -> float:
    """Bivariate normal CDF minus the product of the two marginal CDFs.

    Integrate Plackett's derivative from independence to rho. Substituting
    correlation = sin(angle) removes the singularity in its denominator.
    Reversing both comparisons gives the same correction.
    """
    limit = asin(min(1.0, abs(rho)))
    if rho < 0:
        b = -b
    # Near perfect correlation the integrand can change sharply. Halve
    # the remaining distance to pi/2 until we cover the required angle.
    start = total = 0.0
    while start < limit:
        end = min(limit, (start + pi / 2) / 2)
        half = (end - start) / 2
        angle = (start + end) / 2 + half * _NODES
        z = (b - a * np.sin(angle)) / np.cos(angle)
        total += half * float(_WEIGHTS @ np.exp(-0.5 * (a * a + z * z)))
        if limit - end < 1e-15:
            break
        start = end
    return (-total if rho < 0 else total) / (2 * pi)


_erfc = np.vectorize(erfc, otypes=[float])


def _cdf(z: np.ndarray) -> np.ndarray:
    return 0.5 * _erfc(-z / sqrt(2))


def _quadrature(edges: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Gauss-Legendre nodes and weights for each interval, concatenated."""
    half = np.diff(edges)[:, None] / 2
    return (edges[:-1, None] + half * (1 + _NODES)).ravel(), (half * _WEIGHTS).ravel()


def _four_starters(
    mean: np.ndarray, variance: np.ndarray, stay: np.ndarray, finish: np.ndarray
) -> tuple[np.ndarray, ...]:
    """Rank each finisher by counting how many of their three rivals beat them."""
    # Each row is one starter. Columns cycle through the three pairs of rivals.
    i = np.arange(4)[:, None]
    j = (i + np.arange(1, 4)) % 4
    k = np.roll(j, -1, axis=1)
    sd = np.sqrt(variance[i, j])
    z = (mean[j] - mean[i]) / sd
    cov = (variance[i, j] + variance[i, k] - variance[j, k]) / 2
    rho = np.clip(cov / (sd * np.roll(sd, -1, axis=1)), -1.0, 1.0)

    # Integrate Plackett's derivative of the three-way normal CDF along the
    # path from independent comparisons to their actual correlation matrix.
    # t = 1 - u² gives more resolution near strongly dependent comparisons.
    steps = int(np.ceil(np.log2(sd.max() / LUCK)))
    u, weights = _quadrature(np.r_[0.0, np.exp2(np.arange(-steps, 1))])
    weights *= 2 * u
    a = rho[:, :, None] * (1 - u**2)
    b, c = np.roll(a, -1, axis=1), np.roll(a, 1, axis=1)
    x = z[:, :, None]
    y, third = np.roll(x, -1, axis=1), np.roll(x, 1, axis=1)

    # For each pair, its joint density times the conditional CDF of the
    # remaining comparison. Use triangular solves to avoid a small determinant.
    # Factor 1 - a² so even a correlation rounded to one retains the u² term.
    absolute = np.abs(rho[:, :, None])
    width = np.sqrt((1 - absolute + absolute * u**2) * (1 + np.abs(a)))
    second = (y - a * x) / width
    density = np.exp(-0.5 * (x * x + second * second)) / (2 * pi * width)
    slope = (b - a * c) / width
    residual = np.sqrt(np.maximum(1 - c * c - slope * slope, np.finfo(float).eps))
    conditional = _cdf((third - c * x - slope * second) / residual)
    derivative = rho[:, :, None] * density
    single = _cdf(z)
    pair = single * np.roll(single, -1, axis=1) + derivative @ weights
    triple = single.prod(axis=1) + ((derivative * conditional) @ weights).sum(axis=1)

    # Inclusion-exclusion, with each faster rival also required to finish.
    one = (stay[j] * single).sum(axis=1)
    two = (stay[j] * stay[k] * pair).sum(axis=1)
    three = stay[j].prod(axis=1) * triple
    cutoffs = np.array([1 - one + two - three, 1 - two + 2 * three, 1 - three])
    return tuple(finish * np.maximum.accumulate(np.clip(cutoffs, 0, 1), axis=0))


def _levels(mean: np.ndarray, sd: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Integrate on a common scale without losing resolution around a close group."""
    lo, hi = mean - 9 * sd, mean + 9 * sd
    edges = np.array([lo.min(), hi.max()])
    # Bisect where a density can be appreciable. Gaps between distant groups
    # and the tails of very uncertain entrants need few points.
    while True:
        left, right = edges[:-1, None], edges[1:, None]
        near = (left < hi) & (right > lo)
        split = (near & (right - left > 1.5 * sd)).any(axis=1)
        middle = left + (right - left) / 2
        split &= ((left < middle) & (middle < right)).ravel()
        if not split.any():
            break
        edges = np.sort(np.concatenate((edges, middle[split, 0])))
    return _quadrature(edges)


class Rival(NamedTuple):
    """One pair in a field with a finisher. The first three chances sum to one."""

    ahead: float
    behind: float
    both_out: float
    if_both: float | None
    independent_if_both: float | None


@dataclass(frozen=True)
class Field:
    """Win, top places, dropping out and expected place assume at least one finisher.

    ``drops`` holds the independent probabilities before that condition, for drawing races.
    """

    event: str
    names: tuple[str, ...]
    mean: np.ndarray = field(repr=False)
    cov: np.ndarray = field(repr=False)
    drops: np.ndarray = field(repr=False)
    appearances: Mapping[str, int] = field(default_factory=dict, repr=False, compare=False, kw_only=True)
    """Earlier starts in the file for forecasts from ``any_race.forecasts``."""

    @cached_property
    def _some_finish(self) -> float:
        # Work in logs when almost everyone drops out. A certain finisher suffices.
        some = 1.0 if 0 in self.drops else -expm1(float(np.log(self.drops).sum()))
        if some <= 0:
            raise ValueError("a race needs at least one possible finisher")
        return some

    @cached_property
    def _finish(self) -> np.ndarray:
        """Each starter's chance of finishing, given that somebody does."""
        return np.minimum((1 - self.drops) / self._some_finish, 1.0)

    @property
    def out(self) -> dict[str, float]:
        """The chance that each drops out in a race with a finisher."""
        return dict(zip(self.names, (1 - self._finish).tolist(), strict=True))

    def _gap_variance(self, row: int | slice = slice(None)) -> np.ndarray:
        """Variance of each speed difference before independent race luck."""
        v = np.diag(self.cov)
        return np.maximum(v[row, None] + v - self.cov[row] - self.cov.T[row], 0.0)

    @cached_property
    def _possible(self) -> "Field | None":
        """Remove certain non-finishers before choosing a method or centring speeds."""
        keep = np.flatnonzero(self.drops < 1)
        if len(keep) == len(self.names):
            return None
        return Field(
            self.event, tuple(self.names[i] for i in keep), self.mean[keep],
            self.cov[np.ix_(keep, keep)], self.drops[keep],
        )

    @cached_property
    def _small_field(self) -> tuple[np.ndarray, ...]:
        """Top-place probabilities from the joint normal speeds of up to four entrants."""
        finish, drop = self._finish, self.drops
        stay = 1 - drop
        variance = self._gap_variance() + 2 * LUCK**2
        if len(self.names) == 4:
            return _four_starters(self.mean, variance, stay, finish)
        sd = np.sqrt(variance)
        z = (self.mean[:, None] - self.mean) / sd

        def faster(i: int, j: int) -> float:
            return 0.5 * erfc(-z[i, j] / sqrt(2))

        if len(self.names) == 2:
            beat = np.array([faster(0, 1), faster(1, 0)])
            return (finish * (drop[::-1] + stay[::-1] * beat),)

        # To win, i must beat both j and k. Their two speed differences
        # share i, and team or other shared strengths can affect all three.
        first, second = np.empty(3), np.empty(3)
        for i, j, k in ((0, 1, 2), (1, 2, 0), (2, 0, 1)):
            cov = (variance[i, j] + variance[i, k] - variance[j, k]) / 2
            rho = cov / (sd[i, j] * sd[i, k])
            both = stay[j] * stay[k]
            correction = both * _normal_correction(z[i, j], z[i, k], rho)
            beats_j = drop[j] + stay[j] * faster(i, j)
            beats_k = drop[k] + stay[k] * faster(i, k)
            first[i] = beats_j * beats_k + correction
            second[i] = 1 - both * faster(j, i) * faster(k, i) - correction
        first = np.clip(first, 0, 1)
        return finish * first, finish * np.clip(second, first, 1)

    @cached_property
    def _independent_variance(self) -> np.ndarray:
        """Independent deviations from the field mean used to approximate larger fields."""
        shared = self.cov.mean(axis=1)
        return np.maximum(np.diag(self.cov) - 2 * shared + shared.mean(), 0.0)

    @cached_property
    def _run(self) -> tuple[np.ndarray, np.ndarray]:
        """At each level, the chance a rival is behind or out, and of finishing right there."""
        # Independent normal strength and race luck add in variance. Evaluate
        # the CDF directly so an outsider cannot move a whole group into one bin.
        sd = np.sqrt(self._independent_variance + LUCK**2)
        x, weights = _levels(self.mean, sd)
        z = (x - self.mean[:, None]) / sd[:, None]
        there = weights * np.exp(-0.5 * z * z) / sd[:, None]
        there /= there.sum(axis=1, keepdims=True)
        below = _cdf(z)
        stay = 1 - self.drops[:, None]
        # Once this starter finishes, a finisher is guaranteed. The rivals still
        # drop out independently at the original rates.
        return np.clip(1 - stay + stay * below, 0, 1), self._finish[:, None] * there

    @cached_property
    def win(self) -> dict[str, float]:
        """The chance of each to win, which sum to one."""
        return self.top(1)

    def top(self, places: int) -> dict[str, float]:
        """The chance of each to come in this place or a better one."""
        many = len(self.names)
        if places < 1:
            raise ValueError("ask for one place or more")
        if places >= many:
            return dict(zip(self.names, self._finish.tolist(), strict=True))
        if self._possible is not None:
            ranked = self._possible.top(places)
            return {name: ranked.get(name, 0.0) for name in self.names}
        if many <= 4:
            return dict(zip(self.names, self._small_field[places - 1].tolist(), strict=True))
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
            # The finite grid leaves a small integration error. Keep the relative
            # chances, but never let a favourite win more often than they finish.
            out /= out.sum()
            while np.any(out > self._finish):
                out = np.minimum(out, self._finish)
                free = out < self._finish
                if not out[free].any():
                    break
                out[free] *= max(0.0, 1 - out[~free].sum()) / out[free].sum()
        else:
            out = np.clip(out, list(self.win.values()), self._finish)
        return dict(zip(self.names, out.tolist(), strict=True))

    @cached_property
    def pairs(self) -> np.ndarray:
        """The chance of each to be ahead of each other, where not both are out."""
        ahead = _logistic(self.mean[:, None] - self.mean, self._gap_variance())
        out = self.drops
        win = (1 - out[:, None]) * (out + (1 - out) * ahead)
        some = (1 - out[:, None]) + out[:, None] * (1 - out)
        return np.divide(win, some, out=np.zeros_like(win), where=some > 0)

    def ahead(self, one: str, other: str) -> float:
        """The chance that one is ahead of the other, where not both are out.

        This uses the logistic comparison used for learning. In a field of two,
        ``win`` uses the normal distribution of the speed difference directly.
        The two estimates can differ slightly."""
        return float(self.pairs[self.names.index(one), self.names.index(other)])

    def rivals(self, one: str) -> dict[str, Rival]:
        """Compare one entrant against each other in this event, given a finisher anywhere.

        A finisher beats a non-finisher. If both finish, compare their normal
        speeds with the full covariance. Where the place table uses independent
        deviations, also give its estimate under the same both-finish condition.
        Neither conditional estimate exists if either entrant cannot finish.
        """
        if one not in self.names:
            raise ValueError(f"No entrant called {one} in this field.")
        i = self.names.index(one)
        drop, finish = self.drops, self._finish
        stay = 1 - drop
        z = (self.mean[i] - self.mean) / np.sqrt(self._gap_variance(i) + 2 * LUCK**2)
        faster = _cdf(z)
        ahead = finish[i] * (drop + stay * faster)
        behind = finish * (drop[i] + stay[i] * _cdf(-z))

        # Both can drop out only if somebody else finishes. Sum logs on
        # either side of each rival to retain small chances and handle zeros.
        with np.errstate(divide="ignore"):
            logs = np.log(drop)
        logs[i] = 0
        before = np.r_[0.0, np.cumsum(logs[:-1])]
        after = np.r_[np.cumsum(logs[:0:-1])[::-1], 0.0]
        both_out = drop[i] * drop * -np.expm1(before + after) / self._some_finish

        independent = {}
        field = self._possible or self
        if stay[i] and len(field.names) > 4:
            a = field.names.index(one)
            v = field._independent_variance
            p = _cdf((field.mean[a] - field.mean) / np.sqrt(v[a] + v + 2 * LUCK**2))
            independent = dict(zip(field.names, p.tolist(), strict=True))
        return {
            name: Rival(float(ahead[j]), float(behind[j]), min(float(both_out[j]), 1.0),
                        float(faster[j]) if stay[i] and stay[j] else None, independent.get(name))
            for j, name in enumerate(self.names) if i != j
        }

    def _ahead_counts(self) -> np.ndarray:
        """Expected faster finishers, counting zero if this starter drops out."""
        if self._possible is not None:
            ahead = np.zeros(len(self.names))
            ahead[self.drops < 1] = self._possible._ahead_counts()
            return ahead
        if len(self.names) == 1:
            return np.zeros(1)
        if len(self.names) <= 4:
            # A finisher in place m misses the first m - 1 cutoffs.
            return sum(self._finish - top for top in self._small_field)
        below, there = self._run
        return there @ (1 - below).sum(0) - self._finish * (1 - self.drops) / 2

    @property
    def places(self) -> dict[str, float]:
        """Expected place, splitting the trailing places equally among non-finishers."""
        finish = self._finish
        ahead = self._ahead_counts()
        # With f finishers among n starters, those out share rank (n + 1 + f) / 2.
        # A rival finishing leaves this starter's original drop probability intact.
        trailing = (len(self.names) + 1) * (1 - finish) + self.drops * (finish.sum() - finish)
        return dict(zip(self.names, (finish + ahead + trailing / 2).tolist(), strict=True))


class Races:
    """Who wins a race and who comes where, from all that is out so far."""

    def __init__(self, pace: Settings, drop: Settings | None = None):
        self.pace, self.drop = _Strengths(pace), _Strengths(drop) if drop else None

    def forecast(self, race: Race) -> Field:
        """A race to come. It learns nothing, but moves the clock on: strengths drift up to its time, and fall back
        with a season label not met before. That stays, so ask of a later season on a ``copy.deepcopy``."""
        self.pace.tick(race.at, race.season)
        mean, cov, _ = self.pace.look(race)
        middle = np.eye(len(mean)) - 1 / len(mean)
        drops = np.zeros(len(mean))
        if self.drop:
            self.drop.tick(race.at, race.season)
            odds, doubt, _ = self.drop.look(race)
            drops = _logistic(odds, np.diag(doubt))
        return Field(race.event, tuple(race.entries), mean - mean.mean(), middle @ cov @ middle, drops)

    def strengths(self) -> dict[str, tuple[float, float]]:
        """How fast each who was met lately is, and how unsure that is, from the best down. Teams and the like go as ``team:Reds``."""
        held = {(n if kind == OWN else f"{kind}:{n}"): (float(self.pace.mean[i]), float(sqrt(self.pace.cov[i, i])))
                for (kind, n), i in self.pace.at.items() if kind not in (ON, SEEN, LEVEL, FACT)}
        return dict(sorted(held.items(), key=lambda x: -x[1][0]))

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


def _bowl(at: np.ndarray, lost: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The slope at nought and the bend of the quadratic that goes through all that was tried and bends least."""
    n, k = at.shape
    line = np.hstack([np.ones((n, 1)), at])
    all_ = np.block([[(at @ at.T) ** 2 / 2, line], [line.T, np.zeros((k + 1, k + 1))]])
    found = np.linalg.lstsq(all_, np.append(lost, np.zeros(k + 1)), rcond=1e-12)[0]
    return found[n + 1:], (at.T * found[:n]) @ at


def _least(lost: Callable, start: Mapping[str, tuple[float, float]]) -> dict[str, float]:
    """Each number is tried twice by itself. Then a bowl is laid through all that was tried, and its lowest point near the best one
    is tried next, until it promises less than ``ENOUGH``. ``front`` is moved as it is and the others in logs."""
    def made(z):
        return {k: max(0.0, at + v * wide) if k == "front" else at * exp(v * wide) for (k, (at, wide)), v in zip(start.items(), z, strict=True)}

    tried, losses, many = [], [], len(start)

    def count(z):
        tried.append(z)
        losses.append(lost(made(z)) + float(z @ z) / 2)
        return losses[-1]

    count(np.zeros(many))
    for one in np.eye(many):
        best = int(np.argmin(losses))
        at, least = tried[best], losses[best]
        count(at + 2 * one if count(at + one) < least else at - one)
    reach = 1.5
    for _ in range(TRIES):
        best = int(np.argmin(losses))
        at, least = tried[best], losses[best]
        apart = np.array(tried) - at
        near = np.argsort((apart**2).sum(1), kind="stable")[:max(2 * many + 1, (many + 1) * (many + 2) // 2)]
        slope, bend = _bowl(apart[near], np.array(losses)[near] - least)
        bends, ways = np.linalg.eigh(bend)
        slope, more = ways.T @ slope, max(0.0, 0.3 - bends[0])
        while np.linalg.norm(step := -slope / (bends + more)) > reach:
            more = 1.5 * more + 0.1
        promised = -float(slope @ step + (bends * step**2).sum() / 2)
        if promised < ENOUGH:
            break
        won, far = least - count(at + ways @ step), float(np.linalg.norm(step))
        reach = min(3.0, max(reach, 2 * far)) if won > 0.7 * promised else reach if won > 0.2 * promised else far / 2
    return made(tried[int(np.argmin(losses))])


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


def _due(races: Sequence[Ran]) -> list[list[int]]:
    """For each race, those that come out after it is asked of and before the next one is, in that order."""
    order, first, out = sorted(range(len(races)), key=lambda i: (races[i].ready, races[i].race.event)), 0, []
    for after in races[1:]:
        begun = first
        while first < len(order) and races[order[first]].ready <= after.race.at:
            first += 1
        out.append(order[begun:first])
    return [*out, []]


def fit(races: Iterable[Ran]) -> Fitted:
    """How a sport's races go, found from past ones in any order. The same races always give the same.

    Each race is told from those that were out before it. What is shared, and every number known before, must have been known before the race. See :func:`doubts`."""
    races = tuple(sorted(races, key=lambda r: (r.race.at, r.race.event)))
    if len(races) < LEAST:
        raise ValueError(f"give at least {LEAST} races")
    for r in races:
        _checked(r)
    kinds = sorted({k.split(":", 1)[0] for r in races for with_ in r.race.entries.values() for k in with_})
    facts = {}
    for k in sorted({k for r in races for k in r.race.facts}):
        apart = [np.var(list(r.race.facts[k].values())) for r in races if len(r.race.facts.get(k, ())) > 1]
        if apart and (size := sqrt(float(np.mean(apart)))) > 0:
            facts[k] = FACTS, size
    orders, due = [_order(r) for r in races], _due(races)
    # Only reserve strengths if this result alone is learned before the next
    # forecast. Otherwise pending races still need the pre-result state.
    immediate = [waiting == [i] for i, waiting in enumerate(due)]

    def take(held, i, first, looked, slope):
        """Learn from what comes out next. ``looked`` still holds where that is this race and no other."""
        for j in due[i]:
            if j >= first and (way := slope(j)) is not None:
                held.learn(races[j].race, way, looked if immediate[i] else None)

    def pace(x):
        return _settings(x, kinds, known=KNOWN, facts=facts)

    kept: tuple[dict, dict] = {}, {}
    slopes = lru_cache(2 * len(races))(lambda i, front: _chosen(orders[i], len(races[i].race.entries), front))

    def slower(x, first=0):
        s = pace(x)
        held, lost = _Strengths(s, kept[0]), 0.0
        skip = first + int(WARM * (len(races) - first))

        def slope(j):
            way, many = slopes(j, s.front)
            return way if many else None

        for i, r in enumerate(races[first:], first):
            looked = None
            if slope(i) is not None:
                held.tick(r.race.at, r.race.season)
                looked = held.look(r.race, learning=immediate[i])
                if i >= skip:
                    lost += _told(orders[i], *looked[:2])
            take(held, i, first, looked, slope)
        return lost

    dropped = [n not in r.places for r in races for n in r.race.entries]
    several = len({r.race.on for r in races if r.race.on}) > 1

    def asked(at):
        return {n: v for k, v in at.items() if k != "on" or several for n in ([f"with {x}" for x in kinds] if k == "with" else [k])}

    found, drop = pace(_least(slower, asked(PACE))), None
    if any(dropped):

        def out(x):
            return _settings(x, kinds, level=2.0)

        def lost(x, first=0):
            held, all_ = _Strengths(out(x), kept[1]), 0.0
            skip = first + int(WARM * (len(races) - first))
            for i, r in enumerate(races[first:], first):
                held.tick(r.race.at, r.race.season)
                looked = held.look(r.race, learning=immediate[i])
                if i >= skip:
                    chance = np.clip(_logistic(looked[0], np.diag(looked[1])), 1e-6, 1 - 1e-6)
                    is_out = np.array([n not in r.places for n in r.race.entries])
                    all_ -= float(np.log(np.where(is_out, chance, 1 - chance)).sum())
                take(held, i, first, looked, lambda j: _dropped(races[j]))
            return all_

        drop = out(_least(lost, asked(DROP)))
    return Fitted(found, drop, races)

