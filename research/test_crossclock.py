import numpy as np
import pytest

from research.crossclock.adaptive import designs, predict
from research.crossclock.attribute import account
from research.crossclock.clocks import snapshot
from research.crossclock.market import fixed
from research.crossclock.totals import features
from research.flow.archive import OFFSETS


def test_game_book_carries_only_missing_minutes_and_clears_one_sided():
    bars = np.full((1, 4, 3, 5), np.nan)
    bars[..., 4] = 0
    bars[:, :, 0] = [0.51, 0.50, 0, 0, 1]
    bars[0, 1, 1] = [np.nan, np.nan, 0, 0, 1]
    bars[0, 2, 2] = [0.52, 0.50, 0, 0, 1]
    bars[0, 3, 2] = [0.56, 0.51, 0, 0, 1]
    rows = snapshot(
        ["total", "winner", "margin", "total"], np.array([[221.5, 0, -3.5, 224.5]]), bars
    )
    assert len(rows[0]) == 2
    assert rows[0][0][0] == "total" and rows[0][1][0] == "margin"
    np.testing.assert_allclose(rows[0][0][1:], [221.5, 1, 0.505, 0.03])
    np.testing.assert_allclose(rows[0][1][1:], [3.5, -1, 0.51, 0.04])


def test_account_preserves_skips_failed_matches_and_best_at_issue():
    d = dict(
        event=np.array([1, 1, 2, 3, 4, 5]),
        ask=np.full((6, 2), 0.505),
        midpoint=np.full(6, 0.5),
        paid=np.array([1, 0, 1, 1, 0, 1]),
    )
    path = dict(
        close=np.array(
            [[0.5, 0.51], [0.51, 0.5], [np.nan, np.nan], [0.52, 0.49], [0.49, 0.52], [0.5, 0.51]]
        )[:, None, :],
        volume=np.array([1, 1, 1, 1, 0, 2])[:, None],
    )
    p = np.array([0.55, 0.43, 0.55, 0.55, 0.55, 0.5])
    r = account(d, path, p, 1)
    assert [
        r[k]["n"]
        for k in ("all", "abstain", "missing", "worse", "inactive", "volume", "exact", "one")
    ] == [6, 1, 1, 1, 1, 2, 3, 1]
    assert r["one"]["net"] == pytest.approx(0.48)
    assert r["volume"]["net"] == pytest.approx(0.96)


def test_adaptive_clock_and_weights():
    q = np.full(4, 0.5)
    d = dict(
        event=np.array(["x", "x", "y", "z"]),
        pid=np.array([7, 7, 7, 8]),
        midpoint=q,
        age=np.zeros(4),
        cut=np.array([0, 0, 1, 2]),
    )
    raw = {
        name + k: q + v
        for name in ("D1", "W24")
        for k, v in dict(raw=0.2, base=0, all30=0.2, all15=0.1, simple30=0.2, simple15=0.2).items()
    }
    x, w = designs(d, raw)["balanced"]
    np.testing.assert_array_equal(w, [0.5, 0.5, 1, 1])
    p = predict(d, x, w, np.array([2, 2, 3, 4]), np.ones(4))
    np.testing.assert_array_equal(p[:3], q[:3])
    assert 0.5 < p[3] <= 0.581
    np.testing.assert_allclose(fixed(q, raw)["D1_level30"], 0.58)


@pytest.mark.parametrize("delay", [0, 1])
def test_total_features_ignore_future_and_unlisted_strikes(delay):
    bars = np.full((1, 4, len(OFFSETS), 5), np.nan)
    bars[..., 4] = 0
    i = 30 - 75 - int(OFFSETS[0])
    bars[0, :3, i - delay] = [[0.62, 0.4, 0, 0, 1], [0.53, 0.49, 0, 0, 1], [0.41, 0.6, 0, 0, 1]]
    d = dict(
        bars=bars,
        cut=np.array([180000]),
        paid=np.array([[1, 0, 0, np.nan]]),
        level=np.array([[1.5, 2.5, 3.5, np.nan]]),
    )
    a = features(d, delay)
    assert a["interp"][1] == pytest.approx((0.61 + 0.405) / 2 - 0.52)
    bars[0, :3, i + 5] = [0.33, 0.68, 0, 0, 1]
    b = features(dict(d, level=np.array([[1.5, 2.5, 3.5, 3.6]])), delay)
    np.testing.assert_array_equal(a["linked"][:3], b["linked"][:3])
    assert np.isnan(a["future"][:3]).all() and np.isfinite(b["future"][:3]).all()


def test_change_features_ignore_other_games_and_absent_quotes():
    from research.crossclock.changes import changes

    own = np.zeros((5, 10))
    own[:, 4] = [0.01, -0.04, 0, 0.01, 0.02]
    own[2, 7] = 1
    d = dict(
        own=own,
        base=np.array([0.5, 0.4, 0.6, 0.5, 0.5]),
        game=np.array([1, 1, 1, 1, 2]),
        time=np.array([5, 5, 5, 10, 10]),
        tight=np.ones(5, bool),
    )
    x = changes(d)
    assert x["relative"][0, 9] == pytest.approx(-0.02)
    assert x["relative"][1, 9] == pytest.approx(0.01)
    assert x["relative"][3, 9] == 0 and x["relative"][4, 9] == 0
    own[:, 4] *= -1
    y = changes(dict(d, base=1 - d["base"]))
    np.testing.assert_allclose(x["relative"], -y["relative"], atol=1e-15)
