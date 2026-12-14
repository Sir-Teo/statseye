import numpy as np
import pytest

from research.liquidity.availability import stream
from research.liquidity.books import classify
from research.liquidity.choose import choose, value
from research.liquidity.drift import trades
from research.liquidity.hurdle import margins
from research.liquidity.resting import match, position, strategies
from research.liquidity.source import selection
from research.liquidity.tape import reconcile
from research.liquidity.transfer import timing
from research.passive.tape import SECOND


def sample():
    tape = np.array(
        [
            [60 * SECOND, 4900, 150, 1],
            [62 * SECOND, 5000, 10100, 1],
            [72 * SECOND, 5000, 100, 0],
            [181 * SECOND, 4800, 100, 1],
            [300 * SECOND, 4000, 200, 1],
        ]
    )
    return dict(
        cut=np.array([0, 0]),
        ticker=np.array(["a", "b"]),
        midpoint=np.array([0.505, 0.505]),
        ask=np.tile([0.51, 0.5], (2, 1)),
        future=np.tile([0.51, 0.5], (2, 5, 1)),
        volume=np.zeros((2, 5)),
        paid=np.array([0.35, 1]),
        tape=tape,
        selected=np.array([1, 0], bool),
        offsets=np.array([0, 5, 5]),
        payout_W24=np.array([0.55, 0.45]),
        event=np.array(["g", "g"]),
    )


def test_reconcile_integers_boundary_and_absent():
    d = sample()
    v = np.array([np.nan, 103.5, 0, 1, 0])
    np.testing.assert_array_equal(reconcile(d["tape"], v), 0)
    v[3] = np.nan
    assert reconcile(d["tape"], v)[3] == 100
    v[1] = 1.023
    with pytest.raises(ValueError):
        reconcile(d["tape"], v)


def test_eligibility_does_not_depend_on_outcome_or_later_book():
    d = sample()
    d["volume"][0, 3] = 5
    d["future"][1, [0, 2]] = np.nan
    valid, active, controls = selection(d)
    np.testing.assert_array_equal(valid, [True, False])
    assert active[0] and len(controls) == 0
    d["future"][:, 4] = np.nan
    d["paid"][:] = 0
    assert np.array_equal(valid, selection(d)[0])


def test_strict_window_latency_aggressor_and_queue():
    d = sample()
    valid, price, hits = match(d, 1, 0)
    np.testing.assert_allclose(price[0], [0.5, 0.49])
    assert hits["through"][0, 0] and not hits["first"][0, 1]
    assert not hits["first"][1].any()
    d["tape"][3, 0] = 300 * SECOND
    _, _, hits = match(d, 1, 0)
    assert hits["main"][0, 0] and not hits["through"][0, 0]
    assert not match(d, 1, 5)[2]["first"].any()
    assert not match(d, 3, 0)[2]["first"].any()
    assert valid.all()


def test_missing_exit_settles_fractional_position_once():
    d = sample()
    d["future"][0, 4] = np.nan
    valid, bids, hits = match(d, 1, 0)
    r = position(d, 1, valid, np.array([0, 0]), bids, hits["main"])
    np.testing.assert_allclose(r["net"], [-0.1544, 0])
    np.testing.assert_array_equal(r["net"], r["exit"])
    assert r["mark"].sum() == 0
    d["future"][0, 4] = [0.56, 0.45]
    r = position(d, 1, valid, np.array([0, 0]), bids, hits["main"])
    assert r["exit"][0] == pytest.approx(1 - 0.5044 - 0.4674)
    assert r["mark"][0] == pytest.approx(0.555 - 0.5044)


def test_repricing_does_not_switch_sides():
    d = sample()
    bids = np.array([[0.65, 0.34], [0.3, 0.69]])
    a = {k: (s, u) for k, s, u in strategies(d, np.array([0.505, 0.503]), bids)}
    side, used = a["payout"]
    np.testing.assert_array_equal(side, [0, 1])
    assert not used.any()
    np.testing.assert_array_equal(a["all"][1], [False, True])


def test_hurdle_is_round_trip():
    r = margins(np.array([0.505]), np.array([0.525]))
    assert r["gross"]["signals"] == 1
    assert r["cent"]["best"] == pytest.approx(-0.03)
    assert not r["fractional"]["positive"]


def test_activity_handles_missing_bars_and_weights_by_size():
    bars = np.full((1, 5, 5), np.nan)
    bars[:, :, 4] = 0
    bars[0, :2] = [[0.51, 0.50, 0.51, 2, 1], [0.52, 0.49, 0.51, 6, 1]]
    np.testing.assert_allclose(trades(bars), [[-0.25, np.log(9) / 5, 0.4, 0.1]])


def test_ask_states_are_oriented():
    asks = np.tile([0.51, 0.5], (4, 1))
    actual = np.array([[np.nan, 0.5], [0.5, 0.51], [0.51, 0.5], [0.52, 0.49]])
    np.testing.assert_array_equal(classify(asks, actual), [[0, 0], [1, 3], [2, 2], [3, 1]])
    with pytest.raises(ValueError):
        classify(asks, np.tile([0.4, 0.5], (4, 1)))


def test_no_feedback_until_release_and_shared_clock():
    t = np.array([0, 0, 119, 120])
    paths = [("a", "b", "c")] * 4
    y = np.array([2, 2, 3, 2])
    a = stream(t, paths, y, 1)
    np.testing.assert_allclose(a[:3], 0.25)
    assert a[3, -1, 2] > 0.5
    np.testing.assert_allclose(stream(t, paths, y, 1, 1), 0.25)


def test_policy_never_cherry_picks_realized_match():
    d = sample()
    side, policies = choose(d, np.array([0.8, 0.6]), np.array([0.6, 0.7]))
    assert policies["available"].tolist() == [True, False]
    d["future"][0, 0] = [0.55, 0.46]
    v = value(d, policies["available"], side, 1, "exact")
    assert v["matched"].sum() == 0 and v["net"].sum() == 0
    table = timing(
        ["a", "b"],
        np.array([[0.4, 0.4, 0.3], [0.5, 0.6, 0.6]]),
        np.array([[0, 1, 1], [1, 1, 0]], bool),
        np.array([10, -10]),
    )
    assert table["max"]["counts"] == [1, 1, 0]
    assert table["max"]["matches"] == 1


@pytest.mark.parametrize("side", [0, 1])
def test_two_legs_require_distinct_trades_and_keep_open_inventory(side):
    from research.liquidity.exit import close

    d = sample()
    s = np.array([side, side])
    # Aggressor buys our initial side, selling us the complement.
    price = [5100, 5000][side]
    d["tape"] = np.array([[t * SECOND, price, 10100, side] for t in (300, 600)])
    d["offsets"] = np.array([0, 2, 2])
    bids = np.tile([0.5, 0.49], (2, 1))
    entry = dict(fill=np.array([True, False]), net=np.array([-0.1544, 0]))

    def replay(end, lag=0, queue="main"):
        return close(entry, s, bids, match(d, 5, lag, end=end), queue)

    net, row = replay(10)
    np.testing.assert_array_equal(net, entry["net"])
    assert row["remaining"] == 1
    net, row = replay(15)
    np.testing.assert_allclose(net, [0.0012, 0])
    assert row["closed"] == 1 and row["residual"] == 0
    assert replay(15, queue="through")[1]["closed"] == 0
    d["tape"][1, 0] = 305 * SECOND
    assert replay(15, 5)[1]["remaining"] == 1
    d["future"][0, 4] = np.nan
    assert replay(15)[1]["missing"] == 1
    np.testing.assert_array_equal(replay(15)[0], entry["net"])


def test_tight_model_keeps_wide_and_missing_books_as_failures():
    from research.liquidity.tight import train

    cut = np.array([0, 360, 720, 1080])
    paths = [("stat", "live")] * 4
    book = np.array([[0.65, 0.36], [0.6, 0.49], [np.nan, np.nan], [0.45, 0.56]])
    p, prob, y = train(cut, book, paths, np.ones((4, 1)), np.full(4, 0.5))
    assert p[0] == 0.5 and p[1] > 0.5
    np.testing.assert_array_equal(p[1:], p[1])
    np.testing.assert_array_equal(np.isfinite(y), [True, False, False, True])
    np.testing.assert_allclose(prob[:, 0], [0.5, 2 / 3, 0.5, 0.4])


def test_overlapping_blocks_do_not_reweight_duplicates_or_drop_missing():
    from research.liquidity.overlap import binary, evaluate

    result = evaluate(
        np.array([0, 1, 1, 2]),
        np.array([8, 2, 3, 4]),
        binary(np.full(4, 0.5)),
        binary(np.full(4, 0.55)),
        binary(np.array([0, 1, 1, np.nan])),
        0.01,
        2,
    )
    assert result["streams"] == result["blocks"] == 3
    assert result["resolved_rows"] == 4 and result["missing"] == 1
    assert result["mean_gain"] == pytest.approx((-0.0525 + 0.0475) / 3)


def test_missing_mark_is_distinct_from_a_missed_order_or_flat_result():
    from research.liquidity.risk import states

    entry = dict(
        fill=np.array([0, 1, 1, 1, 1], bool),
        observed=np.array([1, 0, 1, 1, 1], bool),
        mark=np.array([0, 0, -0.003, 0, 0.003]),
    )
    np.testing.assert_array_equal(states(entry), [0, 1, 2, 3, 3])


def test_risk_uses_only_available_labels_and_stable_ties():
    from research.liquidity.risk import low_half, predict

    cut = np.array([0, 179, 180, 180, 180])
    p = predict(cut, [("a", "b", "c")] * 5, np.array([2, 0, 0, 3, 1]), 3)
    np.testing.assert_array_equal(p[:2], 0.25)
    np.testing.assert_allclose(p[2:, 0, 2], 0.4)
    np.testing.assert_array_equal(p[2], p[4])
    take = low_half(cut, np.array(["b", "a", "z", "a", "m"]), np.array([0.2, 0.1, 0.4, 0.4, 0.5]))
    np.testing.assert_array_equal(take, [False, False, False, True, False])


def test_season_freeze_includes_only_released_observations():
    cut = np.array([0, 120, 240, 360])
    y = np.array([1, 2, 3, 0])
    paths = [("group",)] * 4
    frozen = stream(cut, paths, y, 1, freeze=120)
    active = stream(cut, paths, y, 1)
    np.testing.assert_array_equal(active[:2], frozen[:2])
    np.testing.assert_array_equal(frozen[1], frozen[-1])
    assert (active[2:] != frozen[2:]).any()
    with pytest.raises(ValueError):
        stream(cut, paths, np.array([0, -1, 0, 1]), 1)
