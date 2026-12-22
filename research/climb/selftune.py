"""Fit the filter's settings to a sport's own past games. Research only: see W616.

    from research.climb.selftune import Played, fit
    from statseye.presets import untuned

    past = [Played(contest, margin=3, ready=when_it_was_out), ...]     # any order
    found = fit(past, untuned(scale=12, odds=False))
    model = found.model()          # has learned from every game given

Each game is forecast from what was out before it, as it would have been, and the settings
that would have done best are looked for. Leaving the start costs something, the same however
many games there are, so a short history changes little. With ``check=1/3`` the latest third is
held back at first as well, and unless what the others found does better on it, the start is
kept. The search is the same every time for the same games.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from math import exp, isfinite, log, sqrt
from typing import NamedTuple

from statseye.presets import untuned
from statseye.skill import Contest, Forecast, Settings, Skill

FEWEST, MANY = 1000, 5000
NEAR, FAR = 0.12, 0.25


class Played(NamedTuple):
    contest: Contest
    margin: float
    ready: float
    """When the result was out, in seconds. No game asked before then learns from it."""
    line: float | None = None
    """The closing line, if there was one. It is learned from afterwards, never read before."""
    measures: Mapping[str, float] | None = None


def replay(games: Iterable[Played], settings: Settings, *, forget: float | None = None,
           ) -> tuple[list[tuple[Played, Forecast]], Skill]:
    """Every game forecast in time order from the results out before it, and the filter after all."""
    asked = sorted(games, key=lambda g: (g.contest.at, g.contest.event))
    done = sorted(asked, key=lambda g: (g.ready, g.contest.event))
    if any(not g.ready > g.contest.at for g in asked):
        raise ValueError("a result is out after its contest was asked of")
    model, told, first = Skill(settings, forget), [], 0

    def learn(until):
        nonlocal first
        while first < len(done) and done[first].ready <= until:
            g = done[first]
            model.learn(g.contest, g.margin, g.line, g.measures or {})
            first += 1

    for g in asked:
        learn(g.contest.at)
        told.append((g, model.forecast(g.contest)))
    learn(float("inf"))
    return told, model


def surprise(game: Played, told: Forecast, steps: Sequence[float] = ()) -> float:
    """The log loss of who won, averaged with that of beating each margin in ``steps``."""
    chances = told.chances
    came = 0 if game.margin < -told.level else len(chances) - 1 if game.margin > told.level else 1
    if len(chances) == 2 and game.margin == 0:
        total = -(log(chances[0]) + log(chances[1])) / 2
    else:
        total = -log(chances[came])
    for step in steps:
        p = min(1 - 1e-9, max(1e-9, told.above(step)))
        total -= log(p if game.margin > step else 1 - p)
    return total / (1 + len(steps))


@dataclass(frozen=True, slots=True)
class Fitted:
    settings: Settings
    start: Settings
    before: float
    """Mean loss of the start over the games that counted."""
    after: float
    """The same for what was found. These games chose it, so new ones will gain less."""
    games: int
    tries: int
    kept: bool
    """Whether the start was left. If not, ``settings`` is the start."""
    check: tuple[float, float] | None
    """Mean loss of who won on the games held back, for the start and for what the others found."""
    _played: tuple[Played, ...] = field(repr=False)

    def model(self, forget: float | None = None) -> Skill:
        """A filter with these settings that has learned from every game given."""
        return replay(self._played, self.settings, forget=forget)[1]


def _free(s: Settings) -> dict[str, tuple[Callable, Callable]]:
    """What may move: how to read each number and how to set it. None is ever nothing."""
    out = {}

    def plain(name):
        out[name] = (lambda s: getattr(s, name), lambda s, v: replace(s, **{name: v}))

    for name in ("noise", "cap", "home_drift", "long", "line"):
        if getattr(s, name) > 0 and (name != "long" or s.long != 1):
            plain(name)

    # The two spreads of one margin move together, and the width of a draw with them.
    out["out"] = (lambda s: s.out, lambda s, v: replace(
        s, out=v, stray=s.stray * v / s.out, band=s.band * v / s.out))

    def kind(name, what):
        def put(s, v):
            return replace(s, kinds={**s.kinds, name: replace(s.kinds[name], **{what: v})})
        out[f"{name} {what}"] = lambda s: getattr(s.kinds[name], what), put

    for name, k in s.kinds.items():
        for what in ("sd", "drift"):
            if getattr(k, what) > 0:
                kind(name, what)
        if 0 < k.carry < 1:  # Moved as odds, so that it stays a share.
            out[f"{name} carry"] = (
                lambda s, n=name: s.kinds[n].carry / (1 - s.kinds[n].carry),
                lambda s, v, n=name: replace(s, kinds={**s.kinds, n: replace(
                    s.kinds[n], carry=min(1 - 1e-6, v / (1 + v)))}))
    for name, sd in s.factors.items():
        if sd > 0:
            out[f"factor {name}"] = (lambda s, n=name: s.factors[n], lambda s, v, n=name: replace(
                s, factors={**s.factors, n: v}))
    for name, (worth, _) in s.measures.items():
        out[f"measure {name}"] = (lambda s, n=name: s.measures[n][1], lambda s, v, n=name: replace(
            s, measures={**s.measures, n: (s.measures[n][0], v)}))
        if worth > 0:
            out[f"worth {name}"] = (lambda s, n=name: s.measures[n][0], lambda s, v, n=name: replace(
                s, measures={**s.measures, n: (v, s.measures[n][1])}))
    return out


def fit(games: Iterable[Played], start: Settings, *, give: float = 1.0, warm: float = 0.2,
        steps: Sequence[float] = (), rounds: int = 12, check: float = 0.0,
        forget: float | None = None) -> Fitted:
    """Settings for these games, looked for from ``start``.

    ``give`` is how far a number may stray before it needs good reason, as the usual size of its
    change in logs: 1 is by about threefold. ``warm`` is the share of the first games that only
    teach. ``steps`` are margins to judge by beside who won. ``check`` is the share of the latest
    games held back for the check. It refuses some real gains, so there is none unless asked for.
    """
    games = tuple(sorted(games, key=lambda g: (g.contest.at, g.contest.event)))
    if not 0 <= check < 1:
        raise ValueError("check is a share below one")
    if check:
        cut = len(games) - int(check * len(games))
        first = fit(games[:cut], start, give=give, warm=warm, steps=steps, rounds=rounds, check=0,
                    forget=forget)
        was, now = (sum(surprise(g, f) for g, f in replay(games, s, forget=forget)[0][cut:])
                    / max(1, len(games) - cut) for s in (start, first.settings))
        if not now < was:
            return replace(first, settings=start, after=first.before, kept=False, check=(was, now),
                           _played=games)
        whole = fit(games, start, give=give, warm=warm, steps=steps, rounds=rounds, check=0,
                    forget=forget)
        return replace(whole, check=(was, now), tries=first.tries + whole.tries + 2)
    if not give > 0 or not 0 <= warm < 1 or rounds < 0:
        raise ValueError("give is above zero, warm a share below one, and rounds not below zero")
    if len(games) < 2 or not all(isfinite(g.margin) for g in games):
        raise ValueError("give two finished games at least")
    free = _free(start)
    skip, tries = int(warm * len(games)), 0

    def count(moved):
        nonlocal tries
        tries += 1
        s = start
        for name, by in moved.items():
            read, put = free[name]
            s = put(s, read(start) * exp(by))
        told = replay(games, s, forget=forget)[0][skip:]
        loss = sum(surprise(g, f, steps) for g, f in told)
        return loss + sum(by * by for by in moved.values()) / (2 * give * give), loss / len(told), s

    at = dict.fromkeys(free, 0.0)
    best = first = count(at)
    size = dict.fromkeys(free, give)
    for _ in range(rounds):
        for name in free:
            for way in (1, -1):
                tried = at | {name: at[name] + way * size[name]}
                got = count(tried)
                if got[0] < best[0] - 1e-9:
                    at, best = tried, got
                    size[name] *= 1.5 * way  # Look the same way first next time.
                    break
            else:
                size[name] /= 2.5
        if max(map(abs, size.values())) < 0.05 * give:
            break
    return Fitted(best[2], start, first[1], best[1], len(games) - skip, tries, True, None, games)


def begin(games: Sequence[Played], *, home: bool = True) -> Settings:
    """A start for a sport from its own scores: how wide its margins are and how often one is level."""
    wide = sqrt(sum(g.margin**2 for g in games) / len(games))
    return untuned(wide, draws=sum(g.margin == 0 for g in games) / len(games), home=home, odds=False)


def settle(games: Iterable[Played], start: Settings, *, forget: float | None = None) -> Settings:
    """Settings for these games, as free to leave the start as their number earns (W617)."""
    games = tuple(games)
    if len(games) < FEWEST:
        return start
    return fit(games, start, give=NEAR if len(games) < MANY else FAR, forget=forget).settings


__all__ = ["Fitted", "Played", "begin", "fit", "replay", "settle", "surprise"]
