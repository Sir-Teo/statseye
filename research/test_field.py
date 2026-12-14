import json

import numpy as np
import pytest

from research.arena.data import checksum
from research.field import (
    budget,
    campus,
    data,
    grade,
    market,
    model,
    prices,
    scenario,
    states,
    transport,
)


def test_nfl_strict_minute_and_terminal_veto():
    tip = 0
    minute = 100 * 60
    # At minute 100 the second play is exactly on the cutoff, so it
    # cannot trigger the five-second-delay question until minute 101.
    stamps = [minute - 55, minute - 5, minute + 20, minute + 100, minute + 190]
    times = [320, 299, 290, 250, 200]
    wall, same, n = states.views(stamps, times, tip)
    assert n == 5
    w = next(v for v in wall if v[0] == 300)
    assert w == (300, 2, 101, 1, 0, 0)
    assert next(v for v in same if v[0] == 300) == (300, 100, 1, 0, 0, 0)
    replay = states.views(stamps[:3], times[:3], tip)[0]
    assert next(v for v in replay if v[0] == 300)[:3] == w[:3]
    assert states.views([minute - 55, None, minute + 10], times[:3], tip)[2] == 1
    assert states.first([124, 120, 121, 114], 120) == 1


def test_football_reflection_and_feature_isolation():
    n = 240
    rng = np.random.default_rng(323)
    d = dict(
        index=np.arange(n),
        neutral=np.zeros(n, bool),
        venue=np.ones(n, int),
        clock=rng.integers(1, 901, n),
        lead=rng.integers(-12, 13, n),
        side=rng.choice([-1, 1], n),
        distance=rng.integers(1, 26, n),
        yard=rng.integers(1, 100, n),
        down=rng.integers(1, 5, n),
        timeouts=rng.integers(-3, 4, n),
        defense=rng.integers(0, 4, n),
    )
    flipped = {k: -v if k in ("venue", "timeouts", "side", "lead") else v for k, v in d.items()}
    power = rng.normal(size=n)
    for name in ("original", "score", "flex", "budget", "spread"):
        x = budget.features(d, power, name)
        np.testing.assert_array_equal(x, -budget.features(flipped, -power, name))
        polluted = dict(d, h=power, a=-power, public=power, vegas=power, play=power, stamp=power)
        np.testing.assert_array_equal(x, budget.features(polluted, power, name))
    with pytest.raises(ValueError):
        budget.features(d, power, "bad")


def test_learn_only_from_released_games():
    d = dict(
        tip=np.array([1, 11, 21, 120]),
        year=np.array([2020, 2020, 2020, 2021]),
        event=np.arange(4),
        home=np.array(["A"] * 4),
        away=np.array(["B"] * 4),
        neutral=np.zeros(4, bool),
        h=np.array([12, 7, 10, 5]),
        a=np.array([0, 0, 2, 4]),
    )
    scores = model.ratings(d, 20)
    np.testing.assert_allclose(scores[:3], [2, 2, 3.2])
    alt = model.ratings(dict(d, h=np.array([12, 40, 1, 0])), 20)
    np.testing.assert_array_equal(scores[:3], alt[:3])
    assert scores[3] != alt[3]


def test_tie_cross_entropy_and_no_duplicate_games():
    d = dict(h=np.array([10]), a=np.array([10]), tip=np.array([0]), event=np.array(["one"]))
    r = grade.evaluate(d, np.array([0]), dict(p=np.array([0.25])))
    assert r["ties"] == 1
    assert r["brier"]["means"]["p"] == 0.0625
    assert r["log"]["means"]["p"] == pytest.approx(-0.5 * np.log(0.25 * 0.75))
    with pytest.raises(ValueError):
        grade.evaluate(d, np.array([0, 0]), dict(p=np.array([0.25, 0.25])))


def test_binary_and_split_settlement_execution():
    book = np.full((2, 6, 5), np.nan)
    book[:] = [0.51, 0.50, 0.52, 0.51, 1]
    q = dict(
        index=np.arange(2),
        minute=np.zeros(2, int),
        paid=np.array([1, 0.5]),
        book=book[:, :, [0, 1, 4]][:, :, None, :],
        open1=np.ones(2),
        open3=np.zeros(2),
        open5=np.ones(2),
    )
    r = market.simulate(q, book, np.arange(2), np.array([0.6, 0.6]))
    assert r["1"]["matches"] == 1
    assert r["1"]["net"] == pytest.approx(0.47)
    assert r["1"]["including_ties"]["close"]["net"] == pytest.approx(0.44)
    assert r["1"]["stress"]["worst"]["matches"] == 0
    assert r["3"]["matches"] == 0
    assert not market.net_gate(r)


def test_manifests_and_historical_team_aliases():
    assert states.team("OAK") == "LV" and states.team("STL") == "LA"
    assert (
        prices.ticker(dict(year=2025, tip=1757264400, home="LA", away="JAX"))
        == "KXNFLGAME-25SEP07JACLA-LA"
    )
    for name, pin in [
        ("plan", data.PLAN),
        ("method", states.METHOD),
        ("college", campus.DESIGN),
        ("budget", budget.DESIGN),
    ]:
        assert checksum(data.HERE / (name + ".md")) == pin
    frozen = json.loads((data.HERE / "frozen.json").read_text())
    assert all(
        r["last"] <= frozen["cut"] == transport.august(2024) for r in frozen["models"].values()
    )
    assert set(scenario.weights()) == {"score", "original", "context", "flex", "budget"}
    assert (
        checksum(data.HERE / "scenario.html")
        == json.loads((data.HERE / "scenario.json").read_text())["file"]
    )
