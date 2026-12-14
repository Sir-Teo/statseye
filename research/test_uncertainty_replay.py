from dataclasses import replace

import numpy as np
import pytest

from research.flow.archive import SEEN, VOL
from research.margins.market import BASE
from research.uncertainty.archive import SERIES, decode, one
from research.uncertainty.execution import bounds, paths
from research.uncertainty.market import infer, invert, over
from research.uncertainty.replay import density, replay
from research.universal.data import NBA


def test_density_and_inversion_with_changing_scales():
    w = np.array([0.06, 0.5, 0.88])
    s = np.array([9, 13, 16])
    law = replace(BASE, weights=(0, 1.5, 0.7, 1))
    p = invert(law, w, s)
    np.testing.assert_allclose(p[:, 101:].sum(1), w, atol=1e-11)
    assert not p[:, 100].any()
    for i, scale in enumerate(s):
        single = replace(law, scale=scale)
        np.testing.assert_allclose(p[i], single.pmf(single.locate(w[i])), atol=1e-11)
    with pytest.raises(ValueError):
        density(law, 1, 0)


def test_market_scale_with_sparse_fallback():
    w = np.array([0.42, 0.7])
    level = np.tile([-9.5, -1.5, 2.5, 8.5], (2, 1))
    p = over(invert(BASE, w, 15.25), level)
    assert (np.diff(p, axis=1) < 0).all()
    price = np.stack((p + 0.005, 1 - p + 0.005), -1)
    price[1, :2] = np.nan
    np.testing.assert_equal(infer(BASE, w, price, level, np.zeros_like(level)), [15.25, 13])


def test_replay_uses_only_released_residuals():
    d = dict(
        league=NBA,
        cut=np.array([2, 1, 2, 4]),
        ready=np.array([4, 5, 3, 6]),
        ids=list("bacd"),
        year=[2026] * 4,
        sides=[("a", "b")] * 4,
        x=np.zeros(4),
        margin=np.array([1.0, 1000, 2.0, 3.0]),
    )
    a, _ = replay(d)
    np.testing.assert_equal(a[:3], 13)
    assert a[-1, 0] == pytest.approx(np.sqrt((16900 + 5) / 102))
    b, _ = replay(d, delay=2)
    np.testing.assert_equal(b, 13)


def test_fresh_offer_and_original_limit():
    price = np.array([[[0.2, 0.81], [0.8, 0.21]], [[np.nan, np.nan], [0.77, 0.24]]])
    pred = np.array([[0.21, 0.60], [0.3, 0.77]])
    bars = np.zeros((2, 2, 10, 5))
    bars[0, 1, 5, 1] = 0.15
    bars[0, 1, 7, 1] = 0.21
    bars[0, 1, 9, 1] = 0.22
    bars[0, 1, [5, 9], SEEN] = 1
    bars[0, 1, 9, VOL] = 100
    d = dict(spread=bars, paid=np.array([[1, 0], [1, 1]]))
    active, route, side, _, net, match, vol = paths(d, price, pred)
    np.testing.assert_equal(active, [True, False])
    assert route[0] == side[0] == 1
    np.testing.assert_equal(net, [77, 0])
    assert match[1][0] and not match[3][0] and not match[5][0]
    assert not any(v.any() for v in vol.values())


def test_clustered_bounds():
    result = bounds(["a", "a", "b", "b"], np.ones(4), np.array([5, -1, 20, -22]))
    assert result["interval"] == [-1, 2] and result["mean"] == 0.5
    assert result["excluding_best_day"] == -2


def test_negative_line_orientation_and_validation():
    tag = "26JAN01BOSNYK"
    key = f"{SERIES}-{tag}-BOS1"
    row = dict(
        floor_strike=1.5,
        ticker=key,
        event_ticker=f"{SERIES}-{tag}",
        market_type="binary",
        strike_type="greater",
        rules_primary="by more than 1.5 points",
        status="finalized",
    )
    assert decode(row, tag) == -1.5
    with pytest.raises(ValueError):
        decode(dict(row, rules_primary="by exactly 1.5 points"), tag)
    old = np.array([[0.6, 0.42, 0.59, 2, 1]])
    result = one((0, 0, -1.5, key, 0, 1), {key: old}, None)
    np.testing.assert_allclose(result, [[0.42, 0.6, 0.41, 2, 1]])
    assert old[0, 0] == 0.6


def test_mark_keeps_side_and_excludes_missing_prices():
    from research.uncertainty.attribution import mark

    price = np.tile([[[0.8, 0.21]]], (2, 1, 1))
    d = dict(spread=np.zeros((2, 1, 10, 5)), paid=np.array([[0], [1]]))
    later = np.array([[[0.7, 0.31]], [[np.nan, np.nan]]])
    path = paths(d, price, np.full((2, 1), 0.5))
    result = mark(path, path[0], price, later)
    assert result == dict(matched=2, marked=1, movement_cents=10, mark_cents=7.5, settled_cents=77)


def test_verified_reconstruction_rejects_altered_bars(tmp_path, monkeypatch):
    from research.arena.data import checksum
    from research.prior.archive import Cache
    from research.uncertainty.verify import validate
    from statseye.core import canonical, digest

    monkeypatch.setenv("STATSEYE_OFFLINE", "1")
    rows = [(0, 0, 1.5, "example", 0, 1)]
    old = {"example": np.full((10, 5), np.nan)}
    path = tmp_path / "test.npz"
    np.savez(path, bars=[old["example"]])
    manifest = dict(panel=checksum(path), selection=digest(canonical(rows)), reuse=1)
    validate(rows, old, Cache(tmp_path), path, manifest)
    old["example"][0, 0] = 0.5
    with pytest.raises(ValueError, match="bar drift"):
        validate(rows, old, Cache(tmp_path), path, manifest)
