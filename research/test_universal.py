"""Point-in-time regression checks for the cross-sport adapters."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from math import isclose

import numpy as np
import pytest

from research.universal.adaptive import one
from research.universal.bench import run_once
from research.universal.data import NFL, Game
from research.universal.tennis import play
from research.universal.tour import prepare
from statseye import Scope
from statseye.core import stamp
from statseye.online import Key

T = datetime(2026, 1, 1, tzinfo=UTC)


def game(i, h):
    return Game(
        Key(Scope("american-football", NFL, "2025"), str(i), "winner"),
        T + timedelta(hours=h),
        "a",
        "b",
        True,
        7,
        3.0,
        (0.3, 0.01, 0.69),
        True,
    )


def test_release_times_and_counterfactual_price_independence():
    games = [game(i, h) for i, h in enumerate([0, 12, 12.5, 60])]
    alt = [replace(games[0], margin=-7, expected=-4.0), *games[1:]]
    for fn in (one, run_once):
        a, b = fn(games), fn(alt)
        for g in games[:2]:
            assert a.forecasts[g.key] == b.forecasts[g.key]
        key = games[2].key
        assert (
            a.forecasts[key].probabilities["history"] != b.forecasts[key].probabilities["history"]
        )
        assert a.forecasts[key].trained == 1
        assert fn(games, delay=48).forecasts[key].trained == 0
    assert (
        run_once(games, hide=True).forecasts[games[-1].key].probabilities["scores"]
        == one(games, hide=True).forecasts[games[-1].key].probabilities["history"]
    )


def tennis(i, **kwargs):
    return (
        dict(
            match_id=str(i),
            start_time_utc=stamp(T + timedelta(days=i)),
            winner_id="A",
            loser_id="B",
            score="6-4 6-1",
            minutes="95",
            winner_open_prob=".67",
            winner_close_prob=".72",
        )
        | kwargs
    )


def test_winner_first_source_and_forecast_orientation():
    a = prepare(tennis(0), "atp", 2026)
    b = prepare(
        tennis(0, winner_id="B", loser_id="A", minutes="850", score="RET", winner_open_prob=".2"),
        "atp",
        2026,
    )
    assert a[0] == b[0] and a[1].outcome != b[1].outcome
    assert a[1].at == T + timedelta(hours=12)
    assert b[1].at == T + timedelta(minutes=850)
    assert b[-1]
    x = [prepare(tennis(i), "wta", 2026) for i in range(4)]
    y = [prepare(tennis(i), "wta", 2026, reverse=True) for i in range(4)]
    left, right = play(x), play(y)
    for key, v in left.forecasts.items():
        for method, p in v.probabilities.items():
            assert isclose(p[0], right.forecasts[key].probabilities[method][1], abs_tol=1e-12)


def test_unplayed_missing_and_invalid_tennis_rows():
    first = prepare(tennis(0, score="W/O"), "atp", 2026)
    second = prepare(tennis(1, winner_close_prob=""), "atp", 2026)
    assert first[1].outcome is None and second[1].data["expected_margin"] is None
    run = play([first, second])
    assert run.report()["withdrawn"] == 1
    assert run.forecasts[second[0].key].trained == 0
    np.testing.assert_allclose(run.forecasts[second[0].key].probabilities["price"], [0.5, 0.5])
    for change in [dict(loser_id="A"), dict(winner_close_prob="1"), dict(winner_open_prob="-1")]:
        with pytest.raises(ValueError):
            prepare(tennis(0, **change), "atp", 2026)


def test_frozen_player_scores_keep_nonappearances_and_reject_duplicates():
    from research.universal.props import grade

    data = dict(
        event=["a", "b", "c"],
        pid=["p"] * 3,
        cut=[1, 2, 3],
        ready=[4, 5, 6],
        y=np.array([[0, 0], [20, 1], [15, 0]]),
    )
    mass = np.array([[0.1, 0.9], [0.2, 0.8], [0.6, 0.4]])
    result = grade(data, [0, 1, 2], 2026, "pts", (mass, mass), size=1)
    assert result["paired"] == 2 and result["withdrawn"] == 1
    assert result["rps"]["W17"] == pytest.approx(0.1)
    with pytest.raises(ValueError, match="duplicate"):
        grade(data, [1, 1], 2026, "pts", (mass, mass), size=1)
    data["y"][1, 1] = 2
    with pytest.raises(ValueError, match="count"):
        grade(data, [1], 2026, "pts", (mass, mass))


def test_tail_components_preserve_probability_and_feedback_clock():
    from research.universal.tails import GRID, adapt, components

    p = np.array([[1.0, 0, 0], [0, 0.2, 0.8], [0, 1.0, 0]])
    parts = components(p)
    for row in parts:
        assert np.isfinite(row).all() and (row >= 0).all()
        np.testing.assert_allclose(row.sum(1), 1, rtol=0, atol=1e-12)
    np.testing.assert_allclose(parts[-1][0], [0.5, 0.5, 0])
    np.testing.assert_allclose(parts[2][-1], [0.4, 0.4, 0.2])
    with pytest.raises(ValueError, match="distribution"):
        components(-p)
    cut = np.array([0, 1, 2, 10, 20])
    ready = np.array([2, np.inf, 11, 25, 26])
    loss = np.zeros((len(cut), len(GRID)))
    ref = adapt(cut, ready, loss)
    loss[1] = 100 * np.arange(len(GRID))
    np.testing.assert_array_equal(adapt(cut, ready, loss), ref)
    loss[0, 0] = 100
    alt = adapt(cut, ready, loss)
    np.testing.assert_array_equal(alt[:2], ref[:2])
    assert alt[2, 0] < ref[2, 0]
    np.testing.assert_allclose(alt.sum(1), 1, atol=1e-12)
