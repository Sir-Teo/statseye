"""Causal checks and stress cases for the W2 and W3 experiments."""

import numpy as np
import pytest

from research.dynamic.games import team_memory
from research.dynamic.market import execution, nested, price_models, stress
from research.dynamic.players import choose
from research.dynamic.state import DAY, PRIOR, histories, latent
from research.dynamic.stress import scenarios
from research.edge.models import week_start
from research.prior.candles import quotes
from research.prior.select import parse
from statseye.learn import ROLE


def test_history_embargo_and_multiple_releases():
    cut = np.array([10, 20, 50, 80, 95 * DAY])
    ready = np.array([40, 45, 70, np.inf, np.inf])
    v = histories(
        np.repeat("p", 5),
        cut,
        ready,
        np.array([[2.0], [4.0], [8.0], [99.0], [100.0]]),
        alpha=(0.5, 1.0),
    )
    np.testing.assert_allclose(v, [[0, 0], [0, 0], [2.5, 4], [5.25, 8], [0, 0]])


def test_signed_game_memory():
    d = dict(
        home=np.array(["A", "B"]),
        away=np.array(["B", "A"]),
        cut=np.array([1, 20]),
        ready=np.array([11, 30]),
    )
    z = team_memory(d, np.array([[3.0, 9.0], [999.0, 99.0]]))
    np.testing.assert_allclose(z[1], [-3, -0.9, -0.21, 9, 2.7, 0.63])


def profiles():
    t = np.array([10, 20, 30, 40, 41, 20 * DAY])
    release = np.array([30, 35, 60, np.inf, 65, np.inf])
    key = np.array(["a", "b", "a", "a", "a", "a"])
    club = np.array(["x", "x", "y", "y", "y", "y"])
    x = np.zeros((len(t), len(ROLE)))
    x[:, ROLE.index("min_10")] = x[:, ROLE.index("min_3")] = 25
    x[2, ROLE.index("other_minutes")] = 30
    x[4, ROLE.index("min_3")] = 12
    y = np.tile([30.0, 15.0, 4.0, 2.0, 3.0, 21.0], (len(t), 1))
    y[2, 0] = 8
    return key, club, x, t, release, y


@pytest.mark.parametrize("adaptive", [False, True])
def test_filter_exposure_and_role(adaptive):
    key, club, x, t, release, y = profiles()
    state, flags = latent(key, club, x, t, release, y, adaptive)
    np.testing.assert_allclose(state[0, 4:9], PRIOR)
    np.testing.assert_allclose(state[2, 4:9], (PRIOR * 75 + y[0, 1:]) / 105)
    assert state[2, 0] == pytest.approx(21 + 84 / (84 + 36) * 9)
    np.testing.assert_equal(flags[2], [True, False, True, False])
    assert flags[4, 3] and flags[-1, 1]
    y[release > 41] = 1e6
    later, _ = latent(key, club, x, t, release, y, adaptive)
    np.testing.assert_equal(state[t <= 41], later[t <= 41])


def test_regime_moves_faster():
    args = profiles()
    slow, _ = latent(*args, False)
    fast, _ = latent(*args, True)
    # After the role drops to 8 minutes and rebounds to 30, the filter follows both changes.
    assert fast[-1, 0] > slow[-1, 0]
    args[4][4] = np.inf
    slow, _ = latent(*args, False)
    fast, _ = latent(*args, True)
    assert fast[-1, 0] < slow[-1, 0]


def test_inner_forecasts_not_future():
    y = np.array([[1.0, 1.0], [3.0, 2.0]])
    p = {"opportunity": np.ones_like(y) * 2, "alt": np.ones_like(y) * 1.2}
    mask = np.array([True, False])
    selected, losses = choose(p, y, mask)
    assert selected == "alt"
    y[1] = 999.0
    assert choose(p, y, mask) == (selected, losses)


def panel():
    n = 70
    rng = np.random.default_rng(42)
    t = np.arange(n) * DAY + 1794000000
    return dict(
        cut=t,
        event=np.arange(n),
        pid=np.tile(["A", "B"], n // 2),
        midpoint=np.full(n, 0.5),
        y=rng.integers(2, size=n).astype(float),
        own=rng.uniform(0.4, 0.6, n),
        stat=np.repeat("pts", n),
        news=np.zeros((n, 3)),
        received=t + 45000,
    )


def test_price_poison_with_delayed_receipt():
    d = panel()
    z = np.full(70, np.nan)
    flags = np.zeros((70, 4), bool)
    d["received"][11] = d["cut"][-1] + 1
    d["y"][4] = np.nan
    a, log = price_models(d, z, d["own"], flags)
    edge = d["cut"][49]
    d["y"][d["received"] > edge] = 100
    b, _ = price_models(d, z, d["own"], flags)
    assert all(row["last"] <= row["cut"] for row in log)
    for k in a:
        np.testing.assert_equal(a[k][:50], b[k][:50])


def test_nested_selection_ignores_current_returns_and_abstains():
    d = panel()
    t = d["cut"]
    start = week_start(t[42])
    y = d["y"]
    y[:] = 0
    asks = np.full((len(t), 2), 0.505)
    future = np.full((len(t), 3, 2), 0.5)
    candidates = dict(midpoint=d["midpoint"], over=np.full(len(t), 0.60))
    inner = np.ones(len(t), bool)
    outer = week_start(t) == start
    _, _, _, logs = nested(d, candidates, asks, future, inner, outer)
    assert logs[0]["cost"] == "midpoint" and logs[0]["latest"] <= start
    y[t + 1800 + 36 * 3600 > start] = 1
    future[t + 1800 + 36 * 3600 > start] = 0.01
    assert nested(d, candidates, asks, future, inner, outer)[-1] == logs
    y[:] = 1
    assert nested(d, candidates, asks, future, inner, outer)[-1][0]["cost"] == "over"


def test_nested_threshold_both_sides_and_missing():
    d = panel()
    idx = np.arange(4)
    p = np.array([0.54, 0.46, 0.54, 0.46])
    asks = np.full((4, 2), 0.505)
    future = np.full((4, 3, 2), 0.50)
    future[1, 0, 1] = np.nan
    future[1, 1, 1] = 0.51
    y = np.array([1.0, 0.0, 1.0, 0.0])
    extra = np.array([0.0, 0.0, 0.02, 0.02])
    result = execution(d, dict(nested_cost=p), extra, idx, asks, future, y)["nested_cost"]
    assert result["100/1"]["signals"] == 2
    assert [result["100/" + m]["matched"] for m in ("1", "3", "5")] == [1, 1, 2]
    assert stress(p, np.ones(4, bool), asks, future, y, 0) == pytest.approx(3 * 0.48)
    stress_test = scenarios(idx, p, extra, asks, future, y)
    for k, v in result.items():
        assert stress_test[k]["net"] == pytest.approx(v["net"])


def test_historical_bar_clock_and_identity():
    def bar(t, bid=".45", ask=".46"):
        return dict(end_period_ts=t, yes_bid=dict(close=bid), yes_ask=dict(close=ask))

    tape = dict(ticker="a", candlesticks=[bar(880), bar(1060), bar(1120), bar(1300)])
    r = quotes(tape, "a", 1000)
    assert r["age"] == 120
    assert r["future"] == [[0.46, 0.55], [None, None], [0.46, 0.55]]
    with pytest.raises(ValueError):
        quotes(tape, "b", 1000)
    tape["candlesticks"].append(bar(1000, ask=None))
    assert quotes(tape, "a", 1000) is None
    tape["candlesticks"].append(bar(1000))
    with pytest.raises(ValueError):
        quotes(tape, "a", 1000)


def test_historical_question_mapping():
    class Clubs:
        teams = {"SAC": "B", "CHA": "A"}

        def player(self, name):
            return "p" if name == "Player" else None

    row = dict(
        ticker="KXNBAAST-26MAR11CHASAC-CHAK1-4",
        event_ticker="KXNBAAST-26MAR11CHASAC",
        yes_sub_title="Player: 4+",
        market_type="binary",
        strike_type="structured",
        floor_strike=3.5,
    )
    assert parse(row, Clubs()) == ("26MAR11CHASAC", "A", "p", "ast", 4)
    assert parse(dict(row, floor_strike=2.5), Clubs()) is None
    assert parse(dict(row, ticker=row["ticker"].replace("CHAK", "LALK")), Clubs()) is None


def test_transfer_synthetic_full_nested_evaluation():
    from research.prior.evaluate import compare

    d = panel()
    d.update(
        flags=np.zeros((70, 4), bool),
        ind=d["own"],
        width=np.full(70, 0.01),
        future=np.full((70, 3, 2), 0.5),
        paid=d["y"].copy(),
    )
    d["paid"][-1] = np.nan
    d["paid"][-2] = 0.5
    d["y"][-2] = np.nan
    result, probs, _ = compare(d)
    assert result["missing_payout"] == 1 and result["dnp"] == 1
    assert all(s["latest"] <= s["start"] for s in result["choices"])
    assert np.isfinite(probs["W1"][-1])


def test_sparse_week_abstains_until_any_prior_tight_quote():
    d = panel()
    t = d["cut"]
    use = week_start(t) == week_start(t[35])
    mid = d["midpoint"]
    models = dict(midpoint=mid, alternative=np.full(len(t), 0.62))
    selected, trade, _, log = nested(
        d, models, np.full((len(t), 2), 0.50), np.full((len(t), 3, 2), 0.5), use, use
    )
    np.testing.assert_equal(selected[use], mid[use])
    np.testing.assert_equal(trade[use], mid[use])
    assert log[0]["latest"] is None and log[0]["n"] == 0
