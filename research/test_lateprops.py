import numpy as np
import pytest

from research.flow.features import mid
from research.lateprops import execution, grade, payout, quotes, response


def fixture():
    # Seven decision times, 24 hours apart, one player, two strikes each.
    n = 7
    cut = 1_700_000_000 + 86400 * np.arange(n)
    a = dict(
        cut=cut,
        game=np.arange(n).astype(str),
        levels=np.tile([5.5, 10.5], (n, 1)),
        stat=np.full(n, "pts"),
    )
    i, j = np.indices((n, 2)).reshape(2, -1)
    t = cut[i]
    d = dict(
        i=i,
        j=j,
        t30=t,
        stat=a["stat"][i],
        pid=np.full(len(i), "one"),
        event=a["game"][i],
        ticker=np.arange(len(i)).astype(str),
        actual=(i + j) % 2,
        paid=i % 2,
        ready=t + 45000,
        p15=np.full(len(i), 0.99),
        p30=np.full(len(i), 0.98),
        mate=i > 0,
        own=i == 0,
        W12=np.full(len(i), 0.5),
        W24=np.full(len(i), 0.4),
        early=np.full(len(i), 0.4),
        late=np.full(len(i), 0.5),
        played=np.ones(len(i), bool),
        known=np.ones(len(i), bool),
    )
    bars = np.empty((len(i), 26, 5))
    bars[:] = [0.51, 0.50, 0.5, 1, 1]
    return a, d, bars


def test_expiry_clearing_and_future_prices():
    a, d, b = fixture()
    b[0, 14:17] = [np.nan, np.nan, np.nan, np.nan, 0]
    b[1, 16] = [np.nan, np.nan, np.nan, 0, 1]
    b[2, 15:17] = [np.nan, np.nan, np.nan, np.nan, 0]
    issued, x = quotes.decision(a, d, b, 14)
    assert issued["index"].tolist() == list(range(2, len(d["event"])))
    assert issued["age"][0] == 2
    b[:, 17:] = [0.11, 0.91, 0.1, 100, 1]
    alt, z = quotes.decision(a, d, b, 14)
    np.testing.assert_array_equal(z, x)
    np.testing.assert_array_equal(issued["ask"], alt["ask"])
    assert quotes.execution_data(issued, b, 14)["target"][0] == pytest.approx(0.1)
    with pytest.raises(ValueError):
        quotes.decision(a, d, b[:, :16], 14)


def test_economic_stress_on_delayed_feedback():
    a, d, b = fixture()
    group, _ = quotes.decision(a, d, b, 14)
    p = payout.predict(group)
    np.testing.assert_array_equal(p["W24"][:2], group["midpoint"][:2])
    assert payout.stress(group, p)["earlier"] > 0
    assert p["revision"][0] == pytest.approx(0.585)
    assert p["teammate"][0] == pytest.approx(0.505)
    assert p["teammate"][2] == pytest.approx(0.585)
    assert set(p) == set(payout.ARMS)
    assert set(payout.payout(group, p)["tests"]) == {k + "_vs_" + ref for k, ref in payout.PAIRS}


def test_no_match_from_wrong_price_and_no_replacement():
    a, d, b = fixture()
    group, _ = quotes.decision(a, d, b, 14)
    b[0, 17] = [0.6, 0.41, 0.5, 2, 1]
    b[2, 17, 3] = 0
    b[4, 17] = [np.nan, np.nan, np.nan, np.nan, 0]
    path = quotes.execution_data(group, b, 14)
    p = np.where(group["j"] == 0, 0.9, 0.2)
    s = execution.issue(group, p)
    outcomes = {}
    for h in execution.DELAYS:
        result, outcomes[h] = execution.evaluate(group, path, s, h)
        if h == 1:
            assert result["volume"]["missing"] == 1
            assert result["volume"]["worse"] == 1
            assert result["volume"]["inactive"] == 1
            assert result["exact"]["matched"] == 12
            assert result["one"]["signals"] == 7
            assert result["one"]["matched"] == 4
    execution.verify(group, path, p, s, outcomes)


def test_carry_respects_reset_and_fractional_payments():
    a, d, b = fixture()
    group, _ = quotes.decision(a, d, b, 14)
    b[:, 17:21] = [np.nan, np.nan, np.nan, np.nan, 0]
    b[:, 18, 4] = 1
    m = mid(response.carry(group["ask"], b[:, 17:]))
    assert m[0, 0] == pytest.approx(0.505)
    assert np.isnan(m[:, 1:4]).all()
    assert m[0, 4] == pytest.approx(0.505)
    group["paid"] = np.full(len(group["paid"]), 0.33)
    p = np.full(len(group["paid"]), 0.1)
    s = execution.issue(group, p)
    _, net = execution.evaluate(group, quotes.execution_data(group, b, 14), s, 5)
    np.testing.assert_allclose(net, 0.15)


def test_nested_means_do_not_overweight_more_strikes():
    d = dict(
        cut=np.zeros(5),
        event=np.array(["A", "A", "A", "A", "B"]),
        pid=np.array(["x", "x", "x", "y", "x"]),
        stat=np.array(["p", "p", "r", "p", "r"]),
    )
    values = dict(delta=np.array([0.0, 2.0, 3.0, 10.0, 20.0]))
    result = response.hierarchy(d, values)
    np.testing.assert_array_equal(result["delta"], [6.0, 20.0])
    r = grade.influence(d, values["delta"])
    assert r["without_largest"] == 3.75


def test_per_stat_denominators_and_missing_appearances():
    from research.lateprops.coverage import STATS, listed

    a, d, _ = fixture()
    d["played"][0] = False
    d["W12"][:] = 0.8
    d["late"][:] = 0.7
    index = d["i"].copy()
    index[0] = -1
    out = listed(d, index, np.ones(len(index), bool), len(a["cut"]))
    j = STATS.index("pts")
    assert out[0, j, 0] == pytest.approx(0.04)
    assert out[1, j, 1] == pytest.approx((0.49 + 0.09) / 2)
    assert np.isnan(out[:, STATS.index("ast")]).all()


def test_balancing_uses_only_current_event_counts():
    from research.lateprops.balance import weights

    d = dict(
        event=np.array(["a", "a", "a", "a", "b"]),
        pid=np.array(["p", "p", "p", "q", "p"]),
        stat=np.array(["x", "x", "y", "y", "x"]),
        cut=np.array([1, 1, 1, 1, 2]),
    )
    w, equal, p = weights(d)
    np.testing.assert_allclose(w, [0.5, 0.5, 1, 2, 1])
    np.testing.assert_allclose(equal, [0.125, 0.125, 0.25, 0.5, 1])
    assert p[0] != p[-1]
    d["cut"][1] = 3
    with pytest.raises(ValueError):
        weights(d)
