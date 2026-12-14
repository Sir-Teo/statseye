"""Causality, grouped release and full batch parity checks for W1."""

import numpy as np
import pytest

from research.walkforward.clock import Ridge, blocks, monday
from research.walkforward.longrun import lagged, predict
from research.walkforward.props import player_lags, replay, shuffle_histories


def test_ties_and_release_boundary():
    results = list(blocks([40, 10, 10, 20, 30], [99, 30, 20, float("inf"), 41]))
    assert [(t, ix.tolist(), train.tolist()) for t, ix, train in results] == [
        (10, [1, 2], []),
        (20, [3], [2]),
        (30, [4], [1]),
        (40, [0], []),
    ]
    assert list(blocks([], [])) == []
    for bad in (10, 5, np.nan):
        with pytest.raises(ValueError):
            list(blocks([10], [bad]))


def test_monday_keeps_model_fixed():
    start = monday(1797003000)
    t = np.array([start - 60, start + 1, start + 600, start + 604800])
    r = t + 10
    assert [v.tolist() for _, _, v in blocks(t, r, True)] == [[], [0], [], [1, 2]]
    assert [v.tolist() for _, _, v in blocks(t, r)] == [[], [0], [1], [2]]


def test_online_moments_equal_centered_batch_fit():
    rng = np.random.default_rng(11)
    x = rng.normal(size=(400, 6))
    x[:, 3] = 5
    y = rng.normal(size=(400, 3))
    model = Ridge(6, 3)
    with pytest.raises(ValueError):
        model.predict(x)
    for i in range(0, 400, 20):
        model.add(x[i : i + 20], y[i : i + 20])
        z = x[: i + 20]
        mean = z.mean(0)
        scale = np.maximum(z.std(0), 1e-3)
        design = (z - mean) / scale
        mu = y[: i + 20].mean(0)
        beta = np.linalg.solve(design.T @ design + 50 * np.eye(6), design.T @ (y[: i + 20] - mu))
        np.testing.assert_allclose(
            model.predict(x[:2]), mu + (x[:2] - mean) / scale @ beta, atol=1e-10
        )


def test_lagged_signed_and_expired():
    t = np.array([1.0, 5.0, 22.0, 92 * 86400.0])
    ready = t + 10
    teams = np.array([["a", "b"], ["c", "d"], ["b", "a"], ["a", "b"]])
    innovation = np.array([[10.0, 2.0], [4.0, 1.0], [3.0, 7.0], [5.0, 8.0]])
    m = lagged(teams, t, ready, innovation)
    np.testing.assert_equal(m[2], [-10, 2, -2.5, 0.5, 10, 2, 2.5, 0.5])
    assert not m[[0, 1, 3]].any()


def test_longrun_future_and_permutation():
    rng = np.random.default_rng(235)
    x, y = rng.random((2, 400, 3))
    t = np.repeat(np.arange(100) * 100, 4)
    ready = t + 200
    before, _ = predict(x, y, t, ready)
    order = rng.permutation(len(t))
    shuffled, _ = predict(x[order], y[order], t[order], ready[order])
    np.testing.assert_allclose(before[order], shuffled, atol=1e-9, equal_nan=True)
    y[ready > 6000] = 1e4
    after, _ = predict(x, y, t, ready)
    np.testing.assert_equal(before[t <= 6000], after[t <= 6000])


def market_panel():
    rng = np.random.default_rng(172)
    n = 128
    t = np.repeat(np.arange(n // 2) * 86400 + 1792708200, 2)
    return dict(
        cut=t,
        y=rng.integers(0, 2, n).astype(float),
        midpoint=rng.uniform(0.35, 0.65, n),
        own=rng.uniform(0.25, 0.75, n),
        pid=np.tile(["a", "b"], n // 2),
        stat=np.repeat("pts", n),
        news=np.zeros((n, 3)),
    )


def test_market_lag_keys_and_unavailable():
    d = market_panel()
    release = d["cut"].astype(float) + 45000
    release[0] = np.inf
    d["stat"][5] = "ast"
    lag = player_lags(d, release)
    assert not lag[:3].any()
    assert lag[3, 0] == d["y"][1] - d["midpoint"][1]
    assert not lag[5].any()


@pytest.mark.parametrize("weekly", [False, True])
def test_market_poison_and_batch_fit(weekly):
    d = market_panel()
    t = d["cut"]
    d["received"] = t + 45000
    d["received"][74:76] = t[-1] + 1
    d["y"][5] = np.nan
    sig = np.full(len(t), np.nan)
    ref, log = replay(d, sig, weekly)
    for row in log:
        deadline = monday(row["time"]) if weekly else row["time"]
        known = (d["received"] <= deadline) & np.isfinite(d["y"])
        gap = (d["own"] - d["midpoint"])[known]
        w = gap @ (d["y"] - d["midpoint"])[known] / (1 + gap @ gap)
        assert row["weight"] == pytest.approx(np.clip(w, 0, 1))
        assert row["train"] == known.sum() and row["last"] <= deadline
    d["y"][d["received"] > t[90]] = 1e3
    other, _ = replay(d, sig, weekly)
    for k, v in ref.items():
        np.testing.assert_equal(v[:92], other[k][:92])


def test_market_permutation():
    d = market_panel()
    sig = d["own"]
    ref, _ = replay(d, sig)
    order = np.random.default_rng(88).permutation(len(sig))
    result, _ = replay({k: v[order] for k, v in d.items()}, sig[order])
    for k, v in ref.items():
        np.testing.assert_allclose(v[order], result[k], atol=1e-10, equal_nan=True)


def test_placebo_preserves_cutoff_stat_and_pairs():
    t = np.tile([10, 20, 30], 32)
    stat = np.repeat(["ast", "pts"], 48)
    lag = np.column_stack((np.arange(len(t)), -np.arange(len(t))))
    shuffled = shuffle_histories(lag, t, stat, np.random.default_rng(123))
    index = shuffled[:, 0]
    assert not np.array_equal(shuffled, lag)
    np.testing.assert_equal(np.sort(index), np.arange(len(t)))
    np.testing.assert_equal(shuffled, lag[index])
    np.testing.assert_equal(t[index], t)
    np.testing.assert_equal(stat[index], stat)
