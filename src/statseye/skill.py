"""One exact strength filter for any contest between two sides.

A side is a set of named, weighted parts: a team, the players expected to play, a
quarterback, a player on clay. A contest can add numeric factors, such as rest. The
strength of every part, the home edge and the worth of every factor are held as one
joint Gaussian and learned in time order from results as they are released.

    from statseye.skill import Contest, Settings, Skill

    model = Skill(Settings(scale=13))
    game = Contest("g1", at=0.0, season="2026", home={"team:BOS": 1}, away={"team:NYK": 1})
    model.forecast(game).home            # 0.56
    model.learn(game, margin=12, line=4.5)
    model.forecast(later).why()          # what each part and factor adds, in points

A result may carry several measurements of the same gap: the margin, the closing line of
that past contest, shots, points won. The current contest's price is never read.

The caller owns the clock: learn from a result only once it is out, and ask for forecasts
in time order. Nothing here is specific to a sport.
"""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import asdict, dataclass, field, fields, replace
from math import erf, exp, isfinite, log, log1p, sqrt, tanh

import numpy as np

DAY = 86400.0
HOME = "home:edge"
EDGE = "home in "
"""The factor of a competition's own home edge. Settings that hold ``home in *`` learn one for each."""
FACTOR = "factor:"
ON = "on"
"""The kind of a side's strength under one condition, beside what it is anywhere. See ``Contest.on``."""
PEOPLE, SIDES = FACTOR + "people seen before", FACTOR + "side seen before"
ELSEWHERE = FACTOR + "people seen elsewhere"
DONE = FACTOR + "people before: "
BEND = 2.5
"""Numbers of a :class:`Box` are bent towards this many times their usual size, as margins are to ``cap``."""
BATCH = 48
"""Updates held back and applied to the covariance together, which gives the same numbers."""


def _phi(x: float) -> float:
    return 0.5 * (1 + erf(x / sqrt(2)))


@dataclass(frozen=True, slots=True)
class Kind:
    """How one kind of part behaves, in units of the sport's margin scale."""

    sd: float
    """How far apart such parts are before anything is known of them."""
    drift: float = 0.0
    """How far one moves in a day. After ``n`` days it is √n times this."""
    carry: float = 1.0
    """How much of its strength is kept from one season to the next."""
    new: float = 0.0
    """The strength of one that turns up after the field is known."""
    meet: float = 0.0
    """How much of the level of those it first meets a new one shares, from 0 to 1."""

    def __post_init__(self):
        if not (
            all(isfinite(v) for v in (self.sd, self.drift, self.carry, self.new, self.meet))
            and 0 <= self.meet <= 1
            and self.sd >= 0
            and self.drift >= 0
            and 0 <= self.carry <= 1
        ):
            raise ValueError("invalid settings for a kind of part")


@dataclass(frozen=True, slots=True)
class Box:
    """What a game's other numbers, such as shots, show of its sides beside the margin.

    They are weighed into one number that stands in for the margin when strength is learned.
    ``statseye.adapt.fit`` finds the weights. Who won is still told by the margin.
    """

    margin: float
    """What the margin itself is worth."""
    worth: Mapping[str, tuple[float, float]]
    """For each number, home less away: what it is worth, and its usual size."""
    alone: float
    """The noise of a margin that comes without all of these numbers, and is then learned alone."""

    def __post_init__(self):
        if not self.worth or not all(isfinite(x) for x in (self.margin, self.alone, *(v for w in self.worth.values() for v in w))):
            raise ValueError("a box has weights, and they are finite")
        if self.alone <= 0 or any(usual <= 0 for _, usual in self.worth.values()):
            raise ValueError("a noise and a usual size are above zero")


@dataclass(frozen=True, slots=True)
class Settings:
    """What a sport is like. Only ``scale`` has to be known: the usual spread of a margin.

    The other defaults are what a sport nobody has tuned for starts with: the middle of the
    ones tuned for basketball, American football, soccer and tennis (``statseye.presets``).
    """

    scale: float
    draws: bool = False
    band: float = 0.0
    """Half the width, in scales, of the margins that end level."""
    noise: float = 0.43
    """How far a margin strays from the gap in strength."""
    line: float = 0.155
    """How far a past closing line strays from it. 0 never reads one."""
    cap: float = 1.9
    """Margins are bent towards this many scales, so a rout counts for less."""
    out: float = 0.91
    """The spread that tells who wins."""
    stray: float = 0.98
    """The spread of the margin itself. Large margins come more often than close games alone
    would say, so this is a little more than ``out``."""
    home: float = 0.17
    home_sd: float = 0.1
    home_drift: float = 0.003
    long: float = 1.0
    """What a longer contest multiplies the gap by."""
    kinds: Mapping[str, Kind] = field(
        default_factory=lambda: {"team": Kind(0.43, 0.0144, 0.55)}
    )
    factors: Mapping[str, float] = field(default_factory=dict)
    """The prior spread of each factor's worth. A name ending in ``*`` is a prefix."""
    measures: Mapping[str, tuple[float, float]] = field(default_factory=dict)
    """For each other measurement of a gap: what one unit is worth, and how far it strays."""
    ends: tuple[float, ...] = ()
    """How unsure ``band`` and the two spreads are at first, in logs, and how much of that doubt
    comes back with each result. With none they stay as given. With these the width of a draw, and
    how bold a forecast is, are learned as results come, and follow a sport that changes. Where
    nothing ends level only the spreads are learned."""
    about: str = ""
    """The competition these are for. Results of any other tell how strong a side is, but not how
    wide a draw is or how bold to be. With none given all contests are alike."""
    apart: float = 1.0
    """How many times as noisy a result of another competition is. With 0 none is learned from."""
    people: tuple[float, ...] = ()
    """What it is worth, in scales, that a side's people have been seen more often than the other's,
    see ``Contest.people``: the worth to begin with, and how unsure that is. It is learned from there.
    With none, who takes part is not looked at."""
    elsewhere: tuple[float, ...] = ()
    """What it is worth beside that if they were seen in other competitions than the one asked ``about``."""
    sides: tuple[float, ...] = ()
    """The same of how often each side itself, its ``team:`` part, was seen."""
    did: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)
    """For each number that people are counted by, such as points: what is usual in a game, how far games
    stray from it, after how many games half of someone's own average is believed, and how unsure its worth
    is, in scales. What those who start did before, on average, is then a fact whose worth is learned."""
    box: Box | None = None
    """What other numbers of a game are worth, where they were found to help."""
    together: bool = False
    """What those who start did before is added up over both sides and not taken off each other, as for a total."""
    each: bool = False
    """Whether a side is its people and nothing besides, as a pair is. Each then has a strength of their own, the
    parts of the side are not looked at, and who plays with somebody new is known all the same. See :func:`apiece`."""

    def __post_init__(self):
        numbers = [getattr(self, f.name) for f in fields(self)
                   if f.name not in ("draws", "kinds", "factors", "measures", "ends", "about", "people", "elsewhere", "sides", "did", "box", "together", "each")]
        if not all(isfinite(v) for v in numbers):
            raise ValueError("settings are finite numbers")
        if min(self.scale, self.noise, self.cap, self.out, self.stray, self.long) <= 0:
            raise ValueError("scale, noise, cap, out, stray and long are above zero")
        if not 0.75 <= self.stray / self.out <= 1.35:
            raise ValueError("stray and out are two spreads of one margin, and are near each other")
        if min(self.band, self.line, self.home_sd, self.home_drift) < 0:
            raise ValueError("a spread is not below zero")
        if bool(self.band) != self.draws:
            raise ValueError("give a band above zero where a contest may end level, and only there")
        if self.apart and self.apart < 1:
            raise ValueError("another competition's result is as noisy at least, or 0 for never learned from")
        if any(v < 0 for v in self.factors.values()):
            raise ValueError("a factor's spread is not below zero")
        if any(noise <= 0 for _, noise in self.measures.values()):
            raise ValueError("a measurement strays by more than zero")
        if self.ends and not (len(self.ends) == 4 and all(isfinite(v) and v >= 0 for v in self.ends)
                              and min(self.ends[:2]) > 0):
            raise ValueError("ends are two doubts above zero, and what comes back of each with a game")
        for seen in (self.people, self.elsewhere, self.sides):
            if seen and not (len(seen) == 2 and all(map(isfinite, seen)) and seen[1] > 0):
                raise ValueError("people and sides are a worth and how unsure it is, above zero")
        if not all(len(v) == 4 and all(map(isfinite, v)) and min(v[1:]) > 0 for v in self.did.values()):
            raise ValueError("did holds what is usual, and a spread, a number of games and a doubt above zero")

    def kind(self, part: str) -> Kind:
        name = part.split(":", 1)[0]
        if name not in self.kinds or ":" not in part:
            raise ValueError(f"{part!r} is of no kind these settings know. Name it 'kind:name'")
        return self.kinds[name]

    def shown(self, margin: float, measures: Mapping[str, float] | None) -> tuple[float, float]:
        """The gap in strength that a game showed, in scales, and how noisy that is."""
        total = self.cap * tanh(margin / self.scale / self.cap)
        if not self.box:
            return total, self.noise
        total *= self.box.margin
        for name, (worth, usual) in self.box.worth.items():
            value = (measures or {}).get(name)
            if value is None or not isfinite(value):
                return self.cap * tanh(margin / self.scale / self.cap), self.box.alone
            total += worth * BEND * tanh(value / usual / BEND)
        return total, self.noise

    def factor(self, name: str) -> float:
        if name in self.factors:
            return self.factors[name]
        for key, sd in self.factors.items():
            if key.endswith("*") and name.startswith(key[:-1]):
                return sd
        return 0.0

    def to_dict(self) -> dict:
        body = asdict(self)
        body["measures"] = {k: list(v) for k, v in self.measures.items()}
        body["ends"] = list(self.ends)
        if not self.ends:  # Settings from before there were any keep their digest.
            del body["ends"]
        for name in ("people", "elsewhere", "sides"):
            body[name] = list(body[name])
            if not body[name]:
                del body[name]
        body["did"] = {k: list(v) for k, v in self.did.items()}
        if not self.did:
            del body["did"]
        if not self.together:
            del body["together"]
        if not self.each:
            del body["each"]
        if not self.about:
            del body["about"], body["apart"]
        if self.box:
            body["box"]["worth"] = {k: list(v) for k, v in self.box.worth.items()}
        else:
            del body["box"]
        for kind in body["kinds"].values():
            if not kind["meet"]:
                del kind["meet"]
        return body

    @classmethod
    def from_dict(cls, body: Mapping) -> "Settings":
        return cls(**{
            **body,
            "kinds": {k: Kind(**v) for k, v in body["kinds"].items()},
            "measures": {k: tuple(v) for k, v in body.get("measures", {}).items()},
            "ends": tuple(body.get("ends", ())),
            "people": tuple(body.get("people", ())),
            "elsewhere": tuple(body.get("elsewhere", ())),
            "sides": tuple(body.get("sides", ())),
            "did": {k: tuple(v) for k, v in body.get("did", {}).items()},
            "box": Box(**{**box, "worth": {k: tuple(v) for k, v in box["worth"].items()}}) if (box := body.get("box")) else None,
        })


@dataclass(frozen=True, slots=True)
class Contest:
    """Who meets whom, and what is known of it beforehand."""

    event: str
    at: float
    """When the forecast is made, in seconds."""
    season: str
    home: Mapping[str, float]
    away: Mapping[str, float]
    neutral: bool = False
    factors: Mapping[str, float] = field(default_factory=dict)
    """Home less away, or a fact of the contest that favours the home side."""
    long: bool = False
    """Longer than most, such as best of five among best of three. The better side then wins more often."""
    where: str = ""
    """The competition, where sides play in more than one."""
    people: tuple[Collection[str], Collection[str]] = ((), ())
    """Who starts for the home and for the away side, by name, if that is known by now. Give it of every
    game, and one name to one person. How often each was seen before is read of it, and what each did
    then, if ``Skill.learn`` was told."""
    on: Collection[str] = ()
    """What it is played on or under, such as ``("clay",)`` or ``("indoors", "night")``. Where the settings
    have a kind ``on``, each side is a little stronger or weaker under each than it is anywhere."""

    def __post_init__(self):
        if not self.home or not self.away:
            raise ValueError("each side has a part at least")
        if not isfinite(self.at):
            raise ValueError("a contest has a time")
        if not all(isfinite(v) for m in (self.home, self.away, self.factors) for v in m.values()):
            raise ValueError("weights and factors are finite")
        if len(self.people) != 2 or any(isinstance(side, str) for side in self.people):
            raise ValueError("people are two lists of names, of the home and of the away side")
        if isinstance(self.on, str):
            raise ValueError("on is a list of conditions")

    def without(self, *parts: str, instead: Mapping[str, float] | None = None) -> "Contest":
        """The same contest with some parts gone. What they weighed goes to ``instead``.

        ``instead`` shares the weight out in proportion. With none given, it goes to the
        side's other parts of the same kind, as when teammates take the minutes.
        """
        sides, found = [], set()
        for side in (self.home, self.away):
            gone = {p: w for p, w in side.items() if p in parts}
            left = {p: w for p, w in side.items() if p not in parts}
            found |= gone.keys()
            for part, weight in gone.items():
                kind = part.split(":", 1)[0] + ":"
                to = dict(instead) if instead else {
                    p: w for p, w in left.items() if p.startswith(kind)
                }
                total = sum(to.values())
                if total <= 0:
                    raise ValueError(f"nobody is left to take the place of {part}")
                for p, w in to.items():
                    left[p] = left.get(p, 0.0) + weight * w / total
            sides.append(left)
        if missing := set(parts) - found:
            raise ValueError(f"not in this contest: {', '.join(sorted(missing))}")
        return replace(self, home=sides[0], away=sides[1])


def apiece(game: Contest) -> Contest:
    """The same contest with the people of each side as its parts, where both are named. A side of more is not
    stronger for that: each weighs one over the root of how many they are."""
    if not all(game.people):
        return game
    home, away = ({"team:" + p: 1 / sqrt(len(set(side))) for p in side} for side in game.people)
    return replace(game, home=home, away=away)


@dataclass(frozen=True, slots=True)
class Forecast:
    """One margin, home less away. Every chance is read off it, so they agree.

    It is a normal margin whose spread goes from ``close``, at a level score, to
    ``spread``, far from it. With the two alike it is an ordinary normal.
    """

    event: str
    mean: float
    """The margin to expect. Where past margins are bent it is told too small, see :meth:`why`."""
    spread: float
    """The standard deviation of the margin, luck and doubt together."""
    close: float
    """The same where the game is decided, which gives the chances of who wins."""
    doubt: float
    """The part of both that comes from not knowing how good the sides are."""
    level: float
    """Half the width of the margins that end level."""
    parts: Mapping[str, float]
    """Points each part and factor adds. They sum to ``mean``."""

    def above(self, margin: float) -> float:
        """The chance the home side is better by more than this many points."""
        far = 1 - exp(-max(0.0, abs(margin) - self.level) / self.spread)
        # In a hopeless mismatch the two spreads are drawn together, or a larger margin could
        # come out likelier than a smaller one. In any ordinary contest this changes nothing.
        most = min(self.close, self.spread) / (1 + (abs(self.mean) + self.level) / self.spread)
        apart = max(-most, min(most, self.spread - self.close))
        return _phi((self.mean - margin) / (self.close + apart * far))

    @property
    def home(self) -> float:
        return self.above(self.level)

    @property
    def away(self) -> float:
        return 1 - self.above(-self.level)

    @property
    def draw(self) -> float:
        return max(0.0, 1 - self.home - self.away)

    @property
    def chances(self) -> tuple[float, ...]:
        """Away to home, as :mod:`statseye.online` orders them."""
        raw = (self.away, self.draw, self.home) if self.level else (self.away, self.home)
        raw = [max(1e-9, v) for v in raw]
        return tuple(v / sum(raw) for v in raw)

    def quantile(self, share: float) -> float:
        """The margin that this share of outcomes falls below."""
        if not 0 < share < 1:
            raise ValueError("a share is between 0 and 1")
        lo, hi = self.mean - 40 * self.spread, self.mean + 40 * self.spread
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if 1 - self.above(mid) < share else (lo, mid)
        return (lo + hi) / 2

    def range(self, share: float = 0.8) -> tuple[float, float]:
        """The middle range that holds the margin with this chance."""
        return self.quantile((1 - share) / 2), self.quantile((1 + share) / 2)

    def crps(self, margin: float, steps: int = 400) -> float:
        """How far the whole forecast was from the margin that came, in points."""
        lo = min(margin, self.mean) - 8 * self.spread
        hi = max(margin, self.mean) + 8 * self.spread
        # Each side of what came is summed by itself, as the integrand jumps there.
        total = 0.0
        for a, b, came in ((lo, margin, 0.0), (margin, hi, 1.0)):
            width = (b - a) / steps
            total += width * sum(
                (1 - self.above(a + (i + 0.5) * width) - came) ** 2 for i in range(steps)
            )
        return total

    def why(self, most: int | None = None) -> list[tuple[str, float]]:
        """What moves the forecast, largest first. The rest is told together as ``other``.

        These points, and ``mean`` with them, are told too small. Past margins are bent to ``Settings.cap`` before
        strengths are learned from them, and that is not put back. On invented leagues the true gap was 1.06 to 1.19
        times the one told with settings found by :func:`statseye.adapt.fit`, 1.18 to 1.25 times with untuned ones,
        and 1.01 to 1.03 times with no bend. Who wins hardly suffers, as ``out`` makes up for it, nor does the
        order of the parts. ``Skill.strengths`` and ``Skill.home`` are read from the same numbers.
        """
        held = sorted(self.parts.items(), key=lambda kv: (-abs(kv[1]), kv[0]))
        if most is None or len(held) <= most:
            return held
        return [*held[:most], ("other", sum(v for _, v in held[most:]))]


class Skill:
    """Strengths of everything seen so far, with what is not known about them.

    A question learns nothing, but it moves the clock on: strengths drift up to its time, and with a season label
    not met before they fall back as a new season has them do. That stays. So ask in order of time, and ask of a
    later time or season on a ``copy.deepcopy`` of the model.

    With ``forget``, a part nobody has met for that many days is set aside. It keeps its own
    strength and doubt and may return, but no longer what it shares with others. This keeps
    a history of many years as fast as its active players. Without it nothing is let go.
    """

    def __init__(self, settings: Settings, forget: float | None = None):
        if forget is not None and not forget > 0:
            raise ValueError("forget after more than zero days")
        self.settings = settings
        self.forget = forget
        self._aside: dict[str, tuple[float, float, float, int]] = {}  # mean, variance, at, turn
        self._turn = 0
        self._swept = None
        self.names: list[str] = []
        self.index: dict[str, int] = {}
        self._live: dict[str, bool] = {}
        self.at = self.season = self.first = self.began = None
        self.seasons: set[str] = set()  # Every label met. Strengths fall back when a new one comes, not when an old one returns.
        self.games = 0
        size = 64
        self._mean = np.zeros(size)
        self._cov = np.zeros((size, size))
        self._kind = np.zeros((size, 3))  # sd, drift, carry
        self._gain = np.zeros((BATCH, size))
        self._col = np.zeros((BATCH, size))
        self._seen = np.zeros(size)
        self._held = 0
        self._add(HOME, Kind(settings.home_sd, settings.home_drift), settings.home)
        self._ends = (0.0, 0.0)  # Logs by which the band and the spreads have moved.
        self.met: dict[str, dict[str, int]] = {PEOPLE: {}, ELSEWHERE: {}, SIDES: {}}  # In how many games each was seen.
        self.did: dict[str, int] = {}  # Each person's row in the table below.
        self._usual = np.array([*settings.did.values()], float).reshape(-1, 4).T
        self._done = np.zeros((3, 64, len(settings.did)))  # Of each number the sum, the games, and what is believed.
        self._unsure = (settings.ends[0] ** 2, 0.0, settings.ends[1] ** 2) if settings.ends else None

    # The state -----------------------------------------------------------------

    def _flush(self):
        """Apply the updates held back."""
        if self._held:
            k, n = self._held, len(self.names)
            self._cov[:n, :n] -= self._gain[:k, :n].T @ self._col[:k, :n]
            self._held = 0

    def _sweep(self) -> None:
        """Set aside the parts that nobody has met for long."""
        n = len(self.names)
        old = self._seen[:n] < self.at - self.forget * DAY
        for i, name in enumerate(self.names):
            if name == HOME or name.startswith(FACTOR):
                old[i] = False
            elif old[i]:
                self._aside[name] = float(self._mean[i]), float(self._cov[i, i]), self.at, self._turn
        self._swept = self.at
        if not old.any():
            return
        keep = np.flatnonzero(~old)
        k = len(keep)
        self.names = [self.names[i] for i in keep]
        self.index = {name: i for i, name in enumerate(self.names)}
        for held in (self._mean, self._kind, self._seen):
            held[:k] = held[keep]
            held[k:] = 0
        self._cov[:k, :k] = self._cov[np.ix_(keep, keep)]
        self._cov[k:n, :n] = self._cov[:n, k:n] = 0

    def _start(self, name: str) -> tuple[Kind, float, float]:
        """What is known of a part that is not at hand: its kind, mean and variance."""
        kind, new = self._prior(name)
        if name not in self._aside:
            return kind, new, kind.sd**2
        mean, var, at, turn = self._aside[name]
        for _ in range(self._turn - turn):
            mean *= kind.carry
            var = kind.carry**2 * var + (1 - kind.carry**2) * kind.sd**2
        return kind, mean, var + kind.drift**2 * max(0.0, self.at - at) / DAY

    def _add(self, name: str, kind: Kind, mean: float, var: float | None = None) -> int:
        i = len(self.names)
        if i == len(self._mean):
            self._flush()
            size = 2 * i
            wide = lambda a, shape: np.pad(a, [(0, s - o) for s, o in zip(shape, a.shape)])  # noqa: E731, B905
            self._mean = wide(self._mean, (size,))
            self._cov = wide(self._cov, (size, size))
            self._kind = wide(self._kind, (size, 3))
            self._seen = wide(self._seen, (size,))
            self._gain = wide(self._gain, (BATCH, size))
            self._col = wide(self._col, (BATCH, size))
        # Updates held back were made before this one was there, and say nothing of it.
        self._mean[i] = mean
        self._cov[i, i] = kind.sd**2 if var is None else var
        self._kind[i] = kind.sd, kind.drift, kind.carry
        self.names.append(name)
        self.index[name] = i
        return i

    def _prior(self, name: str) -> tuple[Kind, float]:
        if name in self.met:
            worth, unsure = {PEOPLE: self.settings.people, ELSEWHERE: self.settings.elsewhere, SIDES: self.settings.sides}[name] or (0.0, 0.0)
            return Kind(unsure), worth
        if name.startswith(DONE):
            return Kind(self.settings.did[name[len(DONE):]][3]), 0.0
        if name.startswith(FACTOR):
            return Kind(self.settings.factor(name[len(FACTOR):])), 0.0
        kind = self.settings.kind(name)
        known = self.first is not None and (
            len(self.seasons) > 1 or self.at - self.began > 90 * DAY
        )
        return kind, kind.new if known else 0.0

    def move(self, at: float, season: str) -> None:
        """Let time pass. Strengths drift by the day and fall back between seasons.

        A season begins with a label not met before. Competitions that write theirs in other ways, such as
        ``2025`` and ``2025-26``, may take turns, and nothing is forgotten for that.
        """
        n = len(self.names)
        i = np.arange(n)
        if self.season is None:
            self.first, self.began = season, at
        elif season not in self.seasons:
            self._flush()
            sd, _, carry = self._kind[:n].T
            self._mean[:n] *= carry
            self._cov[:n, :n] *= np.outer(carry, carry)
            self._cov[i, i] += (1 - carry**2) * sd**2
            self.at = at
            self._turn += 1
        self.season = season
        self.seasons.add(season)
        if self.at is not None and at > self.at:
            self._cov[i, i] += self._kind[:n, 1] ** 2 * (at - self.at) / DAY
        self.at = at if self.at is None else max(self.at, at)

    def _matters(self, name: str) -> bool:
        """Whether the settings let this part or factor be anything but nothing."""
        found = self._live.get(name)
        if found is None:
            kind = self._prior(name)[0]
            found = self._live[name] = bool(kind.sd or kind.drift)
        return found

    def _design(self, game: Contest) -> tuple[list[str], np.ndarray]:
        scale = self.settings.long if game.long else 1.0
        held: dict[str, float] = {}
        for side, sign in ((game.home, scale), (game.away, -scale)):
            for name, weight in side.items():
                if self._matters(name):
                    held[name] = held.get(name, 0.0) + sign * weight
                if game.on and ON in self.settings.kinds and name.startswith("team:"):
                    for what in game.on:
                        if self._matters(part := f"{ON}:{name[5:]}|{what}"):
                            held[part] = held.get(part, 0.0) + sign * weight
        if not game.neutral:
            held[HOME] = scale
            if game.where and self._matters(FACTOR + EDGE + game.where):
                held[FACTOR + EDGE + game.where] = scale
        for name, value in game.factors.items():
            name = FACTOR + name
            if self._matters(name):
                held[name] = scale * value
        for what, (one, two) in self._who(game).items():
            met = self.met[what]
            if gap := sum(log1p(met.get(p, 0)) for p in one) / len(one) - sum(log1p(met.get(p, 0)) for p in two) / len(two):
                held[what] = scale * gap
        if self.settings.did and all(game.people):
            one, two = (self.before(side) for side in game.people)
            for name, gap in zip(self.settings.did, one + two if self.settings.together else one - two, strict=True):
                if gap:
                    held[DONE + name] = scale * float(gap)
        return list(held), np.fromiter(held.values(), float, len(held))

    def _faced(self, game: Contest) -> dict[str, float]:
        """What new parts are given for the level of the other side's parts of their kind."""
        out = {}
        for side, other in ((game.home, game.away), (game.away, game.home)):
            for name in side:
                if name in self.index or name in self._aside or not (meet := self._prior(name)[0].meet):
                    continue
                kind = name.split(":", 1)[0] + ":"
                known = [(w, self._mean[self.index[p]] if p in self.index else self._start(p)[1])
                         for p, w in other.items()
                         if p.startswith(kind) and (p in self.index or p in self._aside)]
                if (total := sum(w for w, _ in known)) > 0:
                    out[name] = meet * float(sum(w * x for w, x in known)) / total
        return out

    def _gap(self, names, weights, add: bool, faced: Mapping[str, float] = {}):  # noqa: B006
        """Mean and variance of a weighted sum of strengths, and what it shares with each."""
        there, w, mean, var = [], [], 0.0, 0.0
        for name, x in zip(names, weights, strict=True):
            i = self.index.get(name)
            if i is None:
                kind, new, wide = self._start(name)
                new += faced.get(name, 0.0)
                if not add:
                    # A question leaves no trace. What it asks of is as unknown as before.
                    mean += x * new
                    var += x * x * wide
                    continue
                self._aside.pop(name, None)
                i = self._add(name, kind, new, wide)
            there.append(i)
            w.append(x)
        n, k = len(self.names), self._held
        ix, w = np.array(there, int), np.array(w)
        mean += float(self._mean[ix] @ w)
        if not add:  # Only the spread of the sum is asked for, and it needs no other part.
            var += float(w @ self._cov[ix[:, None], ix] @ w)
            if k:
                var -= float((self._gain[:k, ix] @ w) @ (self._col[:k, ix] @ w))
            return mean, var, None
        col = w @ self._cov[ix, :n]
        if k:
            col -= (self._gain[:k, ix] @ w) @ self._col[:k, :n]
        return mean, var + float(col[ix] @ w), col

    # Questions -----------------------------------------------------------------

    def forecast(self, game: Contest) -> Forecast:
        """The margin of a contest, from what has been learned so far. It learns nothing, but moves the clock on to
        the time and season of the contest, see :class:`Skill`."""
        if self.settings.each:
            game = apiece(game)
        if self.at is None or game.at > self.at or game.season != self.season:
            self.move(game.at, game.season)
        names, weights = self._design(game)
        faced = self._faced(game)
        mean, var, _ = self._gap(names, weights, add=False, faced=faced)
        s = self.settings
        parts = {}
        for name, x in zip(names, weights, strict=True):
            i = self.index.get(name)
            parts[name] = float(x * (self._start(name)[1] + faced.get(name, 0.0) if i is None
                                     else self._mean[i])) * s.scale
        return self._told(game.event, mean, max(var, 0.0), parts, self._ends)

    def _told(self, event: str, mean: float, var: float, parts: Mapping, ends) -> Forecast:
        s = self.settings
        band, out = exp(ends[0]), exp(ends[1])
        return Forecast(
            event, mean * s.scale, sqrt((s.stray * out) ** 2 + var) * s.scale,
            sqrt((s.out * out) ** 2 + var) * s.scale, sqrt(var) * s.scale, s.band * band * s.scale, parts,
        )

    @property
    def luck(self) -> float:
        """How far one game strays from what the two strengths say, in points, as learned so far. It is the
        spread that tells who wins, and holds no doubt about the sides."""
        return self.settings.out * exp(self._ends[1]) * self.settings.scale

    @property
    def level(self) -> float:
        """Half the width of the margins that end level, in points, as learned so far."""
        return self.settings.band * exp(self._ends[0]) * self.settings.scale

    def _three(self, mean: float, var: float, ends) -> tuple[float, float, float]:
        """The chances of a contest that may end level, as :meth:`_told` gives them, and quicker."""
        s = self.settings
        level, mean = s.band * exp(ends[0]) * s.scale, mean * s.scale
        close = sqrt((s.out * exp(ends[1])) ** 2 + var) * s.scale
        home, away = _phi((mean - level) / close), 1 - _phi((mean + level) / close)
        raw = max(1e-9, away), max(1e-9, max(0.0, 1 - home - away)), max(1e-9, home)
        total = sum(raw)
        return raw[0] / total, raw[1] / total, raw[2] / total

    def _two(self, mean: float, var: float, ends) -> tuple[float, float]:
        """The same of a contest that nobody can end level."""
        s = self.settings
        home = _phi(mean * s.scale / (sqrt((s.out * exp(ends[1])) ** 2 + var) * s.scale))
        raw = max(1e-9, 1 - home), max(1e-9, home)
        return raw[0] / sum(raw), raw[1] / sum(raw)

    def _learn_ends(self, mean: float, var: float, margin: float) -> None:
        """Move the band and the spreads by how the contest ended, as a strength is moved."""
        x, (a, b, c), step = self._ends, self._unsure, 1e-3
        if not self.settings.band:  # One number to learn, and no draw.
            now, up = self._two(mean, var, x), self._two(mean, var, (x[0], x[1] + step))
            slope = [(log(p) - log(q)) / step for p, q in zip(up, now, strict=True)]
            c = 1 / (1 / c + sum(q * v * v for q, v in zip(now, slope, strict=True)))
            self._ends = x[0], min(1.0, max(-1.0, x[1] + c * slope[int(margin > 0)]))
            self._unsure = a, b, c + self.settings.ends[3] ** 2
            return
        now = self._three(mean, var, x)
        slopes = [[(log(p) - log(q)) / step for p, q in zip(self._three(mean, var, y), now, strict=True)]
                  for y in ((x[0] + step, x[1]), (x[0], x[1] + step))]
        came = 1 + (margin > 0) - (margin < 0)
        told = [sum(q * u * v for q, u, v in zip(now, slopes[i], slopes[j], strict=True))
                for i, j in ((0, 0), (0, 1), (1, 1))]
        det = a * c - b * b
        a, b, c = c / det + told[0], -b / det + told[1], a / det + told[2]
        det = a * c - b * b
        a, b, c = c / det, -b / det, a / det
        up = slopes[0][came], slopes[1][came]
        self._ends = tuple(min(1.0, max(-1.0, v + d)) for v, d in zip(
            x, (a * up[0] + b * up[1], b * up[0] + c * up[1]), strict=True))
        self._unsure = a + self.settings.ends[2] ** 2, b, c + self.settings.ends[3] ** 2

    def strengths(self, kind: str = "team") -> dict[str, tuple[float, float]]:
        """Each part of a kind with its strength and what is not known of it, in points."""
        self._flush()
        found = {
            name: (float(self._mean[i]) * self.settings.scale,
                   sqrt(max(0.0, self._cov[i, i])) * self.settings.scale)
            for name, i in self.index.items() if name.startswith(kind + ":")
        }
        for name in self._aside:
            if name.startswith(kind + ":"):
                _, mean, var = self._start(name)
                found[name] = mean * self.settings.scale, sqrt(var) * self.settings.scale
        return dict(sorted(found.items(), key=lambda kv: (-kv[1][0], kv[0])))

    @property
    def home(self) -> tuple[float, float]:
        """What the home side is given, in points, and what is not known of it."""
        self._flush()
        scale = self.settings.scale
        return float(self._mean[0]) * scale, sqrt(max(0.0, self._cov[0, 0])) * scale

    def joint(self, sides: Iterable[Mapping[str, float]]) -> tuple[np.ndarray, np.ndarray]:
        """Strengths of whole sides in points: their means, and how the doubts hang together."""
        self._flush()
        sides = list(sides)
        names = sorted({p for side in sides for p in side})
        known = [n for n in names if n in self.index]
        ix = [self.index[n] for n in known]
        a = np.array([[side.get(n, 0.0) for n in known] for side in sides])
        mean = a @ self._mean[ix]
        cov = a @ self._cov[np.ix_(ix, ix)] @ a.T
        for name in set(names) - set(known):
            _, new, wide = self._start(name)
            b = np.array([side.get(name, 0.0) for side in sides])
            mean += b * new
            cov += np.outer(b, b) * wide
        return mean * self.settings.scale, (cov + cov.T) / 2 * self.settings.scale**2

    # Learning ------------------------------------------------------------------

    def _who(self, game: Contest) -> dict[str, tuple[Collection[str], Collection[str]]]:
        """Whom to count, of the home and of the away side, where the settings count them and both have some."""
        found = {}
        if self.settings.people:
            found[PEOPLE] = game.people
        if self.settings.elsewhere:
            found[ELSEWHERE] = game.people
        if self.settings.sides:
            found[SIDES] = tuple([p for p in side if p.startswith("team:")] for side in (game.home, game.away))
        return {k: v for k, v in found.items() if all(v)}

    def _meet(self, game: Contest) -> None:
        """All who took part were seen once more. A side counts only where it is asked about."""
        other = bool(self.settings.about) and game.where != self.settings.about
        for what, (one, two) in self._who(game).items():
            for name in {*one, *two} if what != (SIDES if other else ELSEWHERE) else ():
                self.met[what][name] = self.met[what].get(name, 0) + 1

    def before(self, people: Collection[str]) -> np.ndarray:
        """The mean of what these did before, of each of ``Settings.did`` over those who have it, in spreads
        from the usual. The fewer games someone has, the nearer the usual they are taken to be."""
        rows = [self.did[p] for p in people if p in self.did]
        _, games, believed = self._done
        return believed[rows].sum(0) / np.maximum((games[rows] > 0).sum(0), 1)

    def _do(self, did: Mapping[str, Mapping[str, float]] | None) -> None:
        """What each person did in a game that is over."""
        if not did or not self.settings.did:
            return
        came = np.array([[numbers.get(name, np.nan) for name in self.settings.did] for numbers in did.values()], float)
        has = np.isfinite(came)
        rows = [self.did.setdefault(person, len(self.did)) for person in did]
        while len(self.did) > self._done.shape[1]:
            self._done = np.concatenate([self._done, np.zeros_like(self._done)], 1)
        usual, spread, steady, _ = self._usual
        total, games, believed = self._done
        total[rows] += np.where(has, (came - usual) / spread, 0.0)
        games[rows] += has
        believed[rows] = total[rows] / (games[rows] + steady)

    def learn(self, game: Contest, margin: float, line: float | None = None,
              measures: Mapping[str, float] | None = None, did: Mapping[str, Mapping[str, float]] | None = None) -> None:
        """Take in a result that is out. ``line`` is that contest's own closing line, and ``did`` what
        each person did in it, by name.

        Give the contest as it turned out: the parts that did take part. A result from
        before the model's time is taken in now, as it was not known earlier.
        """
        s = self.settings
        if not isfinite(margin) or (line is not None and not isfinite(line)):
            raise ValueError("a margin and a line are finite")
        margin = float(margin)
        if s.each:
            game = apiece(game)
        other = bool(s.about) and game.where != s.about
        if other and not s.apart:
            self._meet(game)  # Its people were seen all the same.
            return
        if self.season is None or game.season == self.season or game.at > self.at:
            self.move(game.at, game.season)
        shown, noise = s.shown(margin, measures)
        info = 1 / (noise * s.apart if other else noise) ** 2
        total = shown * info
        if line is not None and s.line:
            info += 1 / s.line**2
            total += line / s.scale / s.line**2
        for name, value in (measures or {}).items():
            if name in s.measures:
                worth, stray = s.measures[name]
                info += 1 / stray**2
                total += worth * value / stray**2
        names, weights = self._design(game)
        mean, var, col = self._gap(names, weights, add=True, faced=self._faced(game))
        if s.ends and not other and (s.band or margin):
            self._learn_ends(mean, max(var, 0.0), margin)
        n, k = len(self.names), self._held
        gain = col / (var + 1 / info)
        self._mean[:n] += gain * (total / info - mean)
        self._gain[k, :n], self._gain[k, n:] = gain, 0
        self._col[k, :n], self._col[k, n:] = col, 0
        self._held += 1
        self.games += 1
        self._meet(game)
        if not other:  # Numbers of another competition may be easier to come by.
            self._do(did)
        if self.forget:
            self._seen[[self.index[name] for name in names]] = self.at
        if self._held == BATCH:
            self._flush()
            if self.forget:
                self._swept = self.at if self._swept is None else self._swept
                if self.at - self._swept > self.forget * DAY / 8:
                    self._sweep()
