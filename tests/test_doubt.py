"""How unsure a strength really is, on invented leagues whose truth is known."""

import random
from dataclasses import replace
from math import sqrt

import pytest

pytest.importorskip("numpy")

import numpy as np

from statseye.adapt import Played
from statseye.doubt import Wider, learn
from statseye.engine.season.providers import Strengths
from statseye.presets import untuned
from statseye.skill import Contest, Kind, Settings, Skill

DAY = 86400.0
TRUE = Settings(scale=11.0, noise=1.0, cap=1e6, out=1.0, stray=1.0, home=0.2, home_sd=1e-6,
                home_drift=0.0, kinds={"team": Kind(5 / 11, 0.0, 0.7)})  # fmt: skip


def league(seed=1, many=1500, seasons=3, teams=16):
    rng, games = random.Random(seed), []
    good = [rng.gauss(0, 5) for _ in range(teams)]
    for y in range(seasons):
        good = [0.7 * g + sqrt(1 - 0.49) * rng.gauss(0, 5) for g in good] if y else good
        for i in range(many // seasons):
            a, b = rng.sample(range(teams), 2)
            at = (y * 365 + i * 200 * seasons / many) * DAY
            contest = Contest(f"{y}-{i:04}", at, str(y), {f"team:{a}": 1.0}, {f"team:{b}": 1.0})
            margin = good[a] - good[b] + 2.2 + rng.gauss(0, 11)
            games.append(Played(contest, margin, at + DAY / 10))
    return games, good


def narrow(s, by):
    """The same settings but for how large all doubts are, which no winner tells."""
    team = s.kinds["team"]
    return replace(s, noise=s.noise * by, home_sd=s.home_sd * by, line=s.line * by,
                   kinds={"team": replace(team, sd=team.sd * by, drift=team.drift * by)})  # fmt: skip


def test_doubt_told_too_small_is_found_and_doubt_told_well_is_left():
    found = [learn(league(seed)[0], TRUE).times for seed in range(4)]
    assert 1 <= np.mean(found) < 1.25
    half, third = (
        np.mean([learn(league(seed)[0], narrow(TRUE, by)).times for seed in range(4)])
        for by in (1 / 2, 1 / 3)
    )
    # Far from what was thought before any game is read, some is held back.
    assert half == pytest.approx(2, rel=0.2) and half < third < 3


def test_the_order_of_the_games_does_not_matter_and_few_say_nothing():
    games, _ = league()
    one = learn(games, TRUE)
    random.Random(2).shuffle(games)
    assert learn(games, TRUE) == one and one.stops > 3 and one.unsure < 0.3
    few = learn(sorted(games, key=lambda g: g.contest.at)[:12], TRUE)
    assert (few.times, few.stops) == (1, 0)
    with pytest.raises(ValueError, match="past games"):
        learn([], TRUE)


def test_what_is_added_to_the_doubt_is_taken_from_the_luck():
    wider = Wider(2.0, 0.1, 3.0, 5)
    assert wider.luck(11.0) ** 2 == pytest.approx(121 - 27)
    assert wider.luck(4.0) == 2.0 and Wider(1.0, 0.1, 3.0, 5).luck(11.0) == 11.0


def test_a_season_ranges_more_widely_by_it():
    games, _ = league()
    model = Skill(untuned(12, odds=False))
    for g in games[:1100]:
        model.learn(g.contest, g.margin)
    sides = {f"t{i}": {f"team:{i}": 1.0} for i in range(16)}
    wider = Wider(1.8, 0.1, 2.0, 5)
    told, put_right = (Strengths.skilled(model, sides, wider=w) for w in (None, wider))
    assert put_right.rating == told.rating and put_right.sd < told.sd == model.luck
    assert put_right.error["t3"] == pytest.approx(1.8 * told.error["t3"])
    assert Strengths.skilled(model, sides, doubt=False, wider=wider).sd == model.luck
