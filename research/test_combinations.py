from collections import Counter
from datetime import UTC, datetime

import numpy as np
import pytest

from research.combinations.grade import bounds, history, price, settle
from research.combinations.graph import weights
from research.combinations.sample import candidates


def test_selection_chronology_and_sides_are_price_blind():
    def stamp(t):
        return datetime.fromtimestamp(t, UTC).isoformat()

    keys = ["KXNBAAST-X-A-2", "KXNBAPTS-X-A-5"]
    m = dict(
        ticker="combo",
        mve_collection_ticker="KXMVECROSSCATEGORY-R",
        market_type="binary",
        mve_selected_legs=[
            dict(market_ticker=k, event_ticker=k.split("-A")[0], side=s)
            for k, s in zip(keys, ("yes", "no"), strict=True)
        ],
        status="finalized",
        settlement_value_dollars="1",
        open_time=stamp(1),
    )
    r = dict(
        ticker="combo",
        trade_id="a",
        is_block_trade=False,
        created_time=stamp(110),
        yes_price_dollars=".7",
        no_price_dollars=".3",
        count_fp="1",
        taker_outcome_side="no",
    )
    late = dict(
        r, trade_id="b", created_time=stamp(116), yes_price_dollars=".2", no_price_dollars=".8"
    )
    block = dict(r, trade_id="c", created_time=stamp(105), is_block_trade=True)
    counts = Counter()
    trades = list(
        candidates([late, r, block], {"combo": m}, {k: 100 for k in keys}, 100, counts, set())
    )
    assert counts == dict(repeated=1, same=1, block=1)
    assert len(trades) == 1 and trades[0]["id"] == "a" and trades[0]["taker"] == "no"
    assert trades[0]["legs"] == [[keys[0], True], [keys[1], False]]
    assert settle(trades[0], {keys[0]: (1, 1), keys[1]: (1, 0)}) == "binary"
    assert settle(trades[0], {keys[0]: (1, 1), keys[1]: (1, 1)}) == "conflict"
    assert settle(trades[0], {keys[0]: (1, 1), keys[1]: (1, 0.5)}) == "partial"


def test_group_multiplies_across_players_and_forbids_impossible_outcome():
    a = dict(pid=("g", "p"), stat="pts", strike=9, prob=0.62, width=0.01)
    b = dict(a, stat="fg3m", strike=3, prob=0.3)
    c = dict(b, pid=("g", "q"))
    tables = {"pts_fg3m": np.ones((6, 6))}
    out = price([(a, False), (b, True), (c, True)], tables)
    assert out["repeat"] and out["tight"]
    assert out["base"] == pytest.approx(0.38 * 0.3 * 0.3)
    assert out["tree"] == out["feasible"] == 0.0
    other = price([(a, True), (c, False)], tables)
    assert not other["repeat"]
    assert other["tree"] == pytest.approx(0.62 * 0.7)
    assert price([(a, True), (a, True)], tables) is None


def test_quotes_ignore_future_and_unopened_market(tmp_path, monkeypatch):
    from research.combinations import grade

    monkeypatch.setattr(grade, "ROOT", tmp_path)
    np.save(tmp_path / "players.npy", ["a", "b", "c"])
    bars = np.zeros((3, 1, 5, 5))
    bars[..., 4] = 1
    bars[..., :2] = [0.61, 0.4]
    bars[0, 0, -1, :2] = np.nan
    data = dict(
        cut=np.array([100, 100, 300]),
        bars=bars,
        event=["g", "g", "h"],
        stat=["pts"] * 3,
        levels=np.array([[3.5]] * 3),
    )
    rows = [dict(cut=100, legs=[("a", True), ("b", True), ("c", False)])]
    extra = bars[2, 0].copy()
    extra[:, :2] = [0.41, 0.6]
    f = history(
        data,
        {k: (j, 0) for j, k in enumerate("abc")},
        rows,
        {"a": (1, 0), "b": (150, 0), "c": (1, 1)},
        {(100, "c"): extra},
    )
    assert (100, "a", 0) not in f
    assert f[100, "a", 1]["prob"] == pytest.approx(0.605)
    assert (100, "b", 0) not in f
    assert f[100, "c", 0]["prob"] == pytest.approx(0.405)


def test_released_log_scores_only():
    cut = np.array([1, 3, 3, 5])
    ready = np.array([3, 4, 6, 7])
    obs = np.array([[0.2, 0.8], [0.7, 0.3], [0.4, 0.6], [0.8, 0.2]])
    w = weights(cut, ready, obs)
    assert w[0, 0] == 0.5 and w[1, 0] < 0.5
    np.testing.assert_equal(w[1], w[2])
    obs[2:] = 0.001
    np.testing.assert_equal(w, weights(cut, ready, obs))


def test_date_intervals_weight_by_count():
    x = np.arange(20).repeat(3)
    assert bounds(x, dict(loss=np.ones(len(x)))) == {"loss": [1, 1]}


def test_availability_and_empty_receipts_clear_stale_offers():
    from research.combinations.receipt import recorded

    key = "KXNBAAST-X-H-2"
    spec = dict(event="g", player="p", opened=1.0, stat="ast", strike=2)
    book = dict(stat="ast", quotes={key: ["p", 1.5, 0.61, 0.4]}, expires_at="1970-01-01T00:03:20Z")
    row = dict(withdrawn=False, published_at="1970-01-01T00:00:55Z", value=book)
    history = {("g", "KXNBAAST"): [(60, row), (65, dict(row, value=dict(book, quotes={})))]}
    assert recorded(history, 59, key, spec) is None
    assert recorded(history, 60, key, spec)["prob"] == pytest.approx(0.605)
    assert recorded(history, 65, key, spec) is None
    history["g", "KXNBAAST"].pop()
    assert recorded(history, 176, key, spec) is None
    assert recorded(history, 60, key, dict(spec, opened=61)) is None
    with pytest.raises(ValueError, match="line mismatch"):
        recorded(history, 60, key, dict(spec, player="other"))


def test_signed_leg_price_envelopes():
    from research.combinations.transfer import predict

    a = dict(pid=("g", "p"), stat="ast", strike=2, prob=0.62, width=0.02)
    b = dict(a, pid=("g", "q"), prob=0.3)
    p = predict([(a, False), (b, True)], {})
    assert p["free"] == pytest.approx((0, 0.31))
    assert p["product"] == pytest.approx((0.37 * 0.29, 0.39 * 0.31))
    assert p["pairwise"] == pytest.approx(0.38 * 0.3)


def test_capture_rejects_late_writes_and_tampering(tmp_path):
    import time

    from research.combinations.pilot import commit, restore

    t = int(time.time()) + 12
    clock = iter([t - 2, t + 0.1])
    assert not commit({}, t, "trial", tmp_path, clock=lambda: next(clock))
    assert restore(tmp_path, {}, t, "trial", {}) is None
    assert commit({}, t, "trial", tmp_path)
    assert restore(tmp_path, {}, t, "trial", {}) == {}
    with pytest.raises(FileExistsError):
        commit({}, t, "trial", tmp_path)
    with pytest.raises(ValueError, match="snapshot drift"):
        restore(tmp_path, {}, t, "wrong", {})
    p = tmp_path / f"{t}.json"
    p.write_text(p.read_text().replace("trial", "new"))
    with pytest.raises(ValueError, match="snapshot drift"):
        restore(tmp_path, {}, t, "new", {})


def test_frozen_window_has_15_second_input_delay():
    from research.combinations.pilot import freeze

    v = dict(
        event_id="g",
        subject="KXNBAPTS",
        value=dict(stat="pts", quotes={"q": 1}, expires_at="1970-01-01T00:05:00Z"),
        withdrawn=False,
        published_at="1970-01-01T00:00:40Z",
        received_at="1970-01-01T00:00:41Z",
        ready_at="1970-01-01T00:00:42Z",
    )
    records = {("g", "KXNBAPTS"): [(49, v), (51, dict(v, withdrawn=True))]}
    games = {"test": dict(tip=1000, event="g")}
    assert freeze(records, games, 64)["KXNBAPTS-test"]["quotes"] == {"q": 1}
    assert freeze(records, games, 66) == {}
