"""Public tape integrity, order side, priority, timing and residual position accounting."""

import numpy as np
import pytest

from research.passive.archive import trades
from research.passive.evaluate import choose, execution, matched, offers, positions, volume
from research.passive.exit import report, value
from research.passive.tape import SECOND, decode, reconcile


def trade(**kw):
    return dict(
        dict(
            ticker="test",
            trade_id="7",
            created_time="1970-01-01T00:01:00.000001Z",
            taker_book_side="ask",
            taker_side="no",
            taker_outcome_side="no",
            yes_price_dollars="0.5900",
            no_price_dollars="0.4100",
            count_fp="3.75",
            is_block_trade=False,
        ),
        **kw,
    )


def test_decode_time_money_volume_and_blocks():
    a, n = decode([trade(), trade(trade_id="8", is_block_trade=True)], "test", 0)
    np.testing.assert_array_equal(a, [[60 * SECOND + 1, 5900, 375, 1]])
    assert n == 1
    bars = np.zeros((25, 5))
    bars[1, 3:] = 3.75, 1
    seen, delta = reconcile(a, bars)
    assert seen.sum() == 1 and not delta.any()
    bars[1, 3] = 3.76
    assert reconcile(a, bars)[1][1] == -1
    with pytest.raises(ValueError, match="identity"):
        decode([trade(), trade()], "test", 0)


@pytest.mark.parametrize(
    "field,val",
    [
        ("ticker", "wrong"),
        ("taker_outcome_side", "yes"),
        ("taker_book_side", "bid"),
        ("no_price_dollars", "0.4"),
        ("count_fp", "0.001"),
        ("count_fp", "0"),
        ("created_time", "1970-01-02T00:00:00Z"),
        ("created_time", "1970-01-01T00:01:00"),
    ],
)
def test_trade_drift(field, val):
    with pytest.raises(ValueError):
        decode([trade(**{field: val})], "test", 0)


def test_pagination():
    class Fixture:
        def get(self, endpoint, **params):
            assert endpoint == "historical/trades"
            if params.get("cursor") == "token":
                return dict(cursor="", trades=[trade(trade_id="8")])
            return dict(cursor="token", trades=[trade()])

    assert [u["trade_id"] for u in trades(Fixture(), "test", 0, 2000)] == ["7", "8"]
    with pytest.raises(ValueError, match="straddles"):
        list(trades(Fixture(), "test", 0, 1400))

    class Loop:
        def get(self, *args, **kwargs):
            return dict(cursor="token", trades=[])

    with pytest.raises(ValueError, match="cursor"):
        list(trades(Loop(), "test", 0, 2000))


def test_queue_and_direction():
    # Buy yes at .59 or no at .40. A buy of the same outcome does not fill us.
    a = np.array(
        [
            [60 * SECOND, 5800, 100, 1],
            [60 * SECOND + 1, 5900, 9999, 1],
            [61 * SECOND, 5900, 100, 0],
            [62 * SECOND, 5800, 99, 1],
            [63 * SECOND, 6000, 100, 0],
            [64 * SECOND, 6100, 200, 0],
            [360 * SECOND, 5800, 50, 1],
        ]
    )
    at, through = volume(a, 0, 5900, 60, 360)
    assert (at, through) == (9999, 99)
    assert matched(at, through, 0) and not matched(at, through, 100)
    assert matched(10001, 99, 100) and not matched(10001, 99, None)
    assert matched(0, 100, None) and matched(0, 100, 1000)
    assert volume(a, 1, 4000, 60, 360) == (100, 200)
    assert volume(a, 0, 5900, 62, 360) == (0, 0)


def test_quotes_and_latency():
    asks = np.array([[0.60, 0.41], [0.60, 0.42], [np.nan, 0.41], [0.60, 0.40], [0.59, 0.40]])
    eligible, limits = offers(asks)
    np.testing.assert_array_equal(eligible, [True, False, False, False, False])
    np.testing.assert_array_equal(limits[0], [5900, 4000])
    bars = np.zeros((1, 25, 5))
    bars[0, 0, :2] = asks[0]
    d = dict(
        bars=bars,
        tape=np.array([[60 * SECOND + 1, 5900, 10100, 1], [361 * SECOND, 5800, 100, 1]]),
        offsets=[0, 2],
    )
    _, _, hits = execution(d, 1)
    assert hits["main"].tolist() == [[True, False]]
    assert not hits["deep"].any()
    assert not execution(d, 1, latency=1)[2]["first"].any()
    d["bars"][:, 1:, :2] = 0.33
    np.testing.assert_array_equal(execution(d, 1)[2]["main"], hits["main"])


def test_missing_exit_preserves_inventory_and_opposite_prices():
    n = 4
    entry = np.tile([0.59, 0.40], (n, 1))
    hits = np.array([[1, 0], [1, 0], [0, 1], [0, 0]], bool)
    exit_hits = np.array([[0, 1], [1, 0], [0, 0], [1, 1]], bool)
    asks = np.array([[0.66, 0.35], [0.61, 0.40], [np.nan, np.nan], [0.4, 0.61]])
    bids = np.tile([0.62, 0.37], (n, 1))
    paid = np.array([0, 0, 0, 1])
    v = value(paid, asks, entry, hits, bids, exit_hits, rate=0)
    side = np.array([0, 0, 1, 0])
    c = choose(v, side)
    np.testing.assert_allclose(c["net"], [0.04, 0.01 - 0.0168, 0.60, 0])
    np.testing.assert_allclose(c["settle_residual"], [0.04, -0.59, 0.60, 0])
    s = report(c, np.ones(n, bool))
    assert (s["entry"], s["paired"], s["crossed"], s["held"]) == (3, 1, 1, 1)
    assert np.isclose(s["net"], s["paired_net"] + s["residual_net"])
    d = dict(lead=np.tile([[[0.55, 0.01, 0.0]] * 4], (n, 1, 1)), paid=paid)
    p = positions(d, np.ones(n, bool), entry, hits)
    np.testing.assert_allclose(choose(p, side)["gross"], [-0.04, -0.04, 0.05, 0])


def test_resting_order_never_switches_and_rejoining_locks_first_hit():
    from research.passive.patience import close

    windows = {}
    for j in (22, 23, 24):
        valid = np.array([True, j > 22])
        bids = np.array([[0.40 + j / 100, 0.59 - j / 100]] * 2)
        hit = np.array([[j >= 23, j == 24]] * 2)
        for size in (1, 25 - j):
            windows[j, size] = (valid, bids, dict(main=hit))
    posted, bids, hits = close(22, "rest", "main", windows)
    assert posted.all() and hits["main"].tolist() == [[False, False], [True, False]]
    np.testing.assert_allclose(bids, [[0, 0], [0.63, 0]])
    _, bids, hits = close(22, "rejoin", "main", windows)
    assert hits["main"].all()
    np.testing.assert_allclose(bids, [[0.63, 0.35], [0.63, 0.35]])


def test_waiting_at_limit_has_no_access_to_future_quotes_or_trades():
    tape = np.array(
        [[61 * SECOND, 5900, 100, 1], [91 * SECOND, 5900, 10100, 1], [390 * SECOND, 5800, 300, 1]]
    )
    bars = np.full((1, 25, 5), np.nan)
    bars[0, 0, :2] = [0.60, 0.41]
    d = dict(bars=bars, tape=tape.copy(), offsets=[0, len(tape)])
    _, bid, hits = execution(d, 1)
    assert hits["main"].tolist() == [[True, False]]
    assert not hits["through"].any()
    bars[0, 1:, :2] = [0.01, 0.99]
    d["tape"][-1, 1:] = [100, 100000, 1]
    _, same, counter = execution(d, 1)
    np.testing.assert_array_equal(same, bid)
    for k in hits:
        np.testing.assert_array_equal(counter[k], hits[k])
    assert not execution(d, 1, latency=35)[2]["main"].any()


def test_paired_amount_is_invariant_to_realized_outcome_and_last_ask():
    bids = np.array([[0.40, 0.59]])
    hits = np.array([[True, False]])
    later = np.array([[0.45, 0.54]])
    done = np.array([[False, True]])
    a = value(np.array([0.0]), np.array([[0.2, 0.81]]), bids, hits, later, done)
    b = value(np.array([1.0]), np.array([[np.nan, np.nan]]), bids, hits, later, done)
    np.testing.assert_allclose(a["net"], b["net"])
    assert a["net"][0, 0] == pytest.approx(1 - 0.4042 - 0.5444)
    assert not b["held"].any()
    assert a["cross_only"][0, 0] < 0 < b["cross_only"][0, 0]


def test_displayed_bid_uses_opposite_ask_size():
    from research.passive.depth import sample, stats

    book = ([(0.60, 5.0)], [(0.41, 10000.0)])
    tape = np.array([[3 * SECOND, 5900, 601, 1], [5 * SECOND, 6000, 601, 0]])
    rows = sample(book, tape, 0)
    assert rows[0][0] == 10000 and not rows[0][1]["display"]
    assert rows[1][0] == 5 and rows[1][1]["display"]
    assert stats(rows)["matches"]["display"] == 1
    assert not any(a["display"] for _, a in sample(book, tape, 5))
    assert not sample(([], [(0.41, 5)]), tape, 0)


def test_forward_depth_respects_verified_receipt(tmp_path, monkeypatch):
    from research.arena.data import checksum
    from research.passive import depth
    from statseye.core import canonical, digest

    key = "KXNBAGAME-26DEC14NYKBOS-BOS"
    spec = dict(
        keys=[key, depth.inverse(key)],
        plan=checksum(depth.W7 / "forward.md"),
        event="one",
        tip=3600,
        target=2000,
    )
    path = tmp_path / (digest(canonical(spec)) + ".attempt")
    path.write_text(canonical(spec))
    assert not depth.prospective(tmp_path)
    monkeypatch.setattr(depth, "read", lambda *_: ("observed", {key: "book"}, 0.5))
    assert depth.prospective(tmp_path)[key, 3600] == [(2000.5, "book")]
    path.write_text(canonical(dict(spec, target=2350)))
    with pytest.raises(ValueError, match="unverified"):
        depth.prospective(tmp_path)
