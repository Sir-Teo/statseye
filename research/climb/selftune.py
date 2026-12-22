"""The self-tuner as W616 tried it, over the one that ships in :mod:`statseye.adapt`."""

from typing import NamedTuple

from statseye import adapt
from statseye.adapt import FAR, FEWEST, MANY, NEAR, Played, begin, replay, surprise
from statseye.skill import Settings


class Found(NamedTuple):
    settings: Settings
    tries: int
    kept: bool
    """Whether the start was left. If not, ``settings`` is the start."""


def fit(games, start, *, give=1.0, steps=(), check=0.0, forget=None) -> Found:
    """Free to stray however few the games. ``check`` holds back the latest share of them, and
    keeps the start unless what the others found does better there."""
    games = sorted(games, key=lambda g: (g.contest.at, g.contest.event))
    tries, more = 0, dict(give=give, steps=steps, forget=forget)
    if check:
        cut = len(games) - int(check * len(games))
        first = adapt.fit(games[:cut], start, **more)
        was, now = (sum(surprise(g, f) for g, f in replay(games, s, forget=forget)[0][cut:])
                    for s in (start, first.settings))
        tries = first.tries + 2
        if not now < was:
            return Found(start, first.tries, False)
    whole = adapt.fit(games, start, **more)
    return Found(whole.settings, whole.tries + tries, True)


def settle(games, start, *, forget=None) -> Settings:
    """What ships (W617)."""
    return adapt.fit(games, start, forget=forget).settings


__all__ = ["FAR", "FEWEST", "MANY", "NEAR", "Found", "Played", "begin", "fit", "replay", "settle",
           "surprise"]
