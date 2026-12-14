import numpy as np
import pytest

from research.flow.archive import OFFSETS
from research.sharing.outcomes import METHODS, forecast, panel, shifts
from research.sharing.settlement import execute, score
from research.sharing.walk import Fit, predict


def fixture():
    bars = np.full((2, 2, len(OFFSETS), 5), np.nan)
    bars[..., 4] = 0
    for i in (-45, -15, -5, 0):
        bars[:, :, OFFSETS == i, :] = [0.51, 0.50, 0, 1, 1]
    return dict(
        bars=bars,
        level=np.array([[1, 2], [3, 4]]),
        cut=np.array([100000, 150000]),
        paid=np.array([[1.0, 0.0], [1.0, 0.0]]),
    )


def test_quote_features_ignore_later_revisions_and_outcome():
    d = fixture()
    old = panel(d, 30)
    d["bars"][:, :, OFFSETS > 0] = [0.82, 0.2, 0.8, 1, 1]
    d["paid"][:] = 0
    new = panel(d, 30)
    for k in ("x", "q", "ask", "time", "level", "shape", "game"):
        np.testing.assert_array_equal(old[k], new[k])
    assert not np.array_equal(old["y"], new["y"])
    p = forecast(new, dict(local=np.array([1.0, -1.0])), np.ones(2, bool))["local"]
    np.testing.assert_allclose(p, [0.505 + 0.08 * 0.9999] * 2 + [0.505 - 0.08 * 0.9999] * 2)


def test_delayed_totals_and_tied_issue_clocks():
    a = dict(
        x=np.array([[1, 0.2, 0, 0], [1, 0.4, 0, 0], [1, 0.4, 0, 0], [1, 0.3, 0, 0]]),
        y=np.array([0.3, 0.2, -0.1, 0.5]),
        time=np.array([100, 88300, 88300, 180000]),
        start=np.array([1900, 90100, 90100, 181800]),
    )
    d = dict(a=a, b=a)
    p = shifts(d, d, 24)["a"]
    a["y"][1:3] = -0.6
    q = shifts(d, d, 24)["a"]
    for k, v in p.items():
        assert np.isnan(v[0]) and v[1] == v[2]
        np.testing.assert_array_equal(v[:3], q[k][:3])
        assert v[3] != q[k][3]


def test_book_entry_has_one_limit_per_game_and_no_substitution():
    d = fixture()
    a = panel(d, 30)
    # Only second threshold has liquidity in game one, but first has best edge.
    d["bars"][0, 1, OFFSETS == 1] = [0.5, 0.51, 0.5, 1, 1]
    d["bars"][1, 0, OFFSETS == 1] = [0.51, 0.5, 0.5, 1, 1]
    d["bars"][1, 0, OFFSETS == 3] = [0.5, 0.51, 0.5, 1, 1]
    d["bars"][1, 0, OFFSETS == 5] = [0.51, 0.5, 0.5, 0, 1]
    p = {k: np.array([0.63, 0.61, 0.36, 0.38]) for k in METHODS}
    rows = execute(d, a, dict(p, midpoint=a["q"]), True)
    assert rows["local/1"]["signals"] == 2
    assert rows["local/1"]["matched"] == 1
    assert rows["local/1"]["net"] == pytest.approx(-0.52)
    assert rows["local/3"]["matched"] == 0
    assert rows["local/5"]["exact"] == 1
    assert rows["local/5"]["matched"] == 0


def test_equal_game_weight_for_different_ladder_depths():
    a = panel(fixture(), 30)
    p = {k: np.array([0.5, 0.5, 0.2, 0.2]) for k in ("midpoint", *METHODS)}
    r = score(a, p, np.array([True, True, True, False]), True)
    assert r["games"] == 2 and r["lines"] == 3
    assert r["brier"]["midpoint"] == pytest.approx((0.25 + 0.64) / 2)


def test_sharing_mask_clocks_and_local_training_selection():
    d = dict(
        linked=np.ones((4, 46)),
        own=np.ones((4, 10)),
        base=np.full(4, 0.4),
        bucket=np.array([1, 0, 0, 0]),
        time=np.array([0, 0, 0, 7]),
        release=np.array([1, 2, 3, 9]),
        game=np.arange(4),
        future=np.array([[0.5], [0.6], [np.nan], [0.9]]),
    )
    table = {"nba": d, "nhl": d}
    fit = Fit(table, "nba", 0)
    fit.advance(table, 3)
    model = fit.export()
    assert model["counts"] == {"nba": 1, "nhl": 2}
    assert model["games"] == 1
    np.testing.assert_allclose(predict(d, model, [3])["local"], [0.45])
    with pytest.raises(ValueError):
        fit.advance(table, 3)
    with pytest.raises(ValueError):
        predict(d, model, [0])
