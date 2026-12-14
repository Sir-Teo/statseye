"""Small deterministic checks, including adversarial time and quote cases."""

import numpy as np
import pytest

from research.frontier.archive import quote
from research.frontier.counts import distribution, fit_threshold, predict_threshold
from research.frontier.diagnostics import forward
from research.frontier.gamebook import batches, decode
from research.frontier.grade import central
from research.frontier.robustness import mixture, predict, train_model
from research.frontier.team import history
from statseye.learn import ROLE


def candle(ts, b=0.41, a=0.44):
    return dict(end_period_ts=ts, yes_bid=dict(close_dollars=b), yes_ask=dict(close_dollars=a))


def test_candle_time():
    bars = [candle(1001, 0.96, 0.97), candle(400), candle(900)]
    assert quote(bars, 1000) == (0.41, 0.44, 100)
    assert quote(bars[:2], 1000) is None
    assert quote([candle(1000)], 1000) == (0.41, 0.44, 0)
    with pytest.raises(ValueError):
        quote([candle(1000)] * 2, 1000)


@pytest.mark.parametrize(
    ("bid", "ask"), [(0, 0.4), (0.1, 1), (0.5, 0.4), ("NaN", 0.5), (0.4, None)]
)
def test_bad_latest_cannot_fall_back(bid, ask):
    assert quote([candle(900), candle(990, bid, ask)], 1000) is None


def test_central_is_deterministic():
    rows = [
        ["g", "1", "pts", k, key, 1000, bid, ask, 0]
        for k, key, bid, ask in [
            (8, "x", 0.48, 0.52),
            (9, "a", 0.49, 0.51),
            (7, "b", 0.49, 0.51),
            (6, "q", 0.1, 0.11),
        ]
    ]
    assert central(rows) == central(rows[::-1])
    assert central(rows)[0][3:5] == (7, "b")


def test_spread_orientation():
    tag = "26DEC10MINSAC"
    key = "KXNBASPREAD-" + tag + "-"
    r = dict(ticker=key + "MIN7", floor_strike=6.5, strike_type="greater", market_type="binary")
    assert decode(r, "KXNBASPREAD", tag) == ("margin", 6.5, -1)
    assert decode(dict(r, ticker=key + "SAC7"), "KXNBASPREAD", tag) == ("margin", 6.5, 1)
    for bad in ("SAC6", "NYK7", "7", "MIN"):
        assert decode(dict(r, ticker=key + bad), "KXNBASPREAD", tag) is None


def test_batch_windows_and_limits():
    index = {
        str(i): ("e", 5000 + i * 60, "winner" if i % 3 else "total", 0, 1, 0) for i in range(453)
    }
    found = []
    for batch, left, right in batches(index):
        assert len(batch) <= 90 and len(batch) * ((right - left) // 60 + 1) <= 9500
        found.extend(batch)
        for _, cut, kind, *_ in batch.values():
            assert left <= cut - (4200 if kind == "winner" else 600)
            assert right >= cut
    assert sorted(found) == sorted(index)


def test_rearrangement_and_mixture():
    p = distribution(np.array([[1.3, -0.1, 0.7, 0.4]]))
    np.testing.assert_allclose(p, [[0, 0.4, 0.3, 0.3, 0]])
    np.testing.assert_allclose(mixture(np.array([0.0]), p), [[1.0, 0, 0, 0, 0]])
    np.testing.assert_allclose(mixture(np.array([0.5]), p), [[0.5, 0.2, 0.15, 0.15, 0]])
    with pytest.raises(ValueError):
        distribution(np.array([[np.nan]]))


def test_spline_uses_training_bounds():
    y = np.arange(1000) % 9
    mu = y + np.arange(1000) / 500
    model = fit_threshold(mu, y)
    q = predict_threshold(model, np.array([-80, 0, 50, 60]))
    np.testing.assert_allclose(q[[0, 2]], q[[1, 3]])
    assert q.shape == (4, 9)
    assert np.min(q) >= 0
    np.testing.assert_allclose(q.sum(1), 1)


def test_exported_model_batch_invariance(tmp_path):
    rng = np.random.default_rng(343)
    x = rng.uniform(0, 10, (700, len(ROLE)))
    y = rng.poisson(2, size=(700, 5))
    model = train_model(x, y)
    path = tmp_path / "player.npz"
    np.savez(path, **model)
    with np.load(path, allow_pickle=False) as a:
        loaded = dict(a)
    batch = predict(loaded, x[:10])
    for k, v in predict(model, x[:1]).items():
        np.testing.assert_allclose(v, batch[k][:1], atol=1e-10)
    with pytest.raises(ValueError):
        predict(dict(loaded, columns=np.array(ROLE[::-1])), x)
    with pytest.raises(ValueError):
        predict(loaded, x[:, :-1])


def test_team_release_and_future_poison():
    cut = np.array([0, 10, 20, 30])
    d = dict(
        home=["h"] * 4,
        away=["a"] * 4,
        margin=np.array([4.0, 3, 6, 2]),
        cut=cut,
        year=[2026] * 4,
        bonus=[2] * 4,
        ready=cut + 20,
        released=cut + 20,
    )
    total = np.array([220.0, 230, 240, 250])
    prices = np.array([219.0, 222, 241, 242])
    ref = history(d, total, prices)
    np.testing.assert_allclose(ref[0], ref[1])
    assert not np.array_equal(ref[1], ref[2])
    total[1:] += 100
    prices[1:] -= 20
    d["margin"][1:] *= -1
    changed = history(d, total, prices)
    np.testing.assert_allclose(ref[:3], changed[:3])
    assert not np.array_equal(ref[3], changed[3])
    d["ready"][2] = 19
    with pytest.raises(ValueError):
        history(d, total, prices)


def test_forward_recalibration_embargo():
    cut = np.arange(100) * 43200
    q = np.linspace(0.1, 0.9, len(cut))
    p = 0.5 * q + 0.2
    y = (q > 0.6).astype(float)
    a, folds = forward(cut, q, p, y)
    first = folds[0]["start"]
    assert first >= 21 * 86400
    assert np.isnan(a[cut < first]).all()
    y[cut + 45000 > first] = 1 - y[cut + 45000 > first]
    b, _ = forward(cut, q, p, y)
    np.testing.assert_equal(a[cut < first + 604800], b[cut < first + 604800])
    assert not np.array_equal(a[-1], b[-1])


def test_snapshot_grading_boundaries():
    from research.frontier.forward import grade
    from statseye.core import instant

    row = dict(
        player="A",
        stat="pts",
        line=12.5,
        market=0.5,
        control=0.4,
        opportunity=0.6,
        augmented=0.7,
        expires="2026-12-13T17:13:00Z",
    )
    tip = "2026-12-13T20:00:00Z"
    data = dict(
        cutoff="2026-12-13T17:10:00Z",
        finished="2026-12-13T17:10:02Z",
        games={"g": dict(starts=tip, rows=[row])},
    )
    slot = {"g": dict(status="final", starts_at=tip)}
    assert grade(data, {}, slot)["pending"] == ["g"]
    assert grade(data, {}, {})["excluded"] == ["g"]
    player = dict(min=30, pts=13)
    labels = {"g": (instant("2026-12-13T23:00:00Z"), {"A": player})}
    assert grade(data, labels, slot)["brier"]["opportunity"] == pytest.approx(0.16)
    player["min"] = 0
    assert grade(data, labels, slot)["skipped"] == 1
    with pytest.raises(ValueError, match="premature"):
        grade(data, {"g": (instant(data["finished"]), {})}, slot)
    row["expires"] = data["finished"]
    with pytest.raises(ValueError, match="stale"):
        grade(data, labels, slot)


def test_offline_cannot_refetch(tmp_path, monkeypatch):
    from research.frontier import archive

    monkeypatch.setattr(archive, "ROOT", tmp_path)
    monkeypatch.setenv("STATSEYE_OFFLINE", "1")
    with pytest.raises(ValueError, match="offline"):
        archive.Fetch().get(series_ticker="unknown")
