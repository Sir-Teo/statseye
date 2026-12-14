"""H1 causality, order book, provider and forward validation."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from research.arena.data import checksum
from research.next import shadow
from research.next.depth import levels, walk
from research.next.experiment import indicators
from research.next.history import consensus, paired
from research.next.joint import CELLS, conditional, dependence, distribution, features, fit
from research.next.liquidity import depth_stats, observation, sportsbook
from statseye.core import canonical, digest, instant


def test_bid_inversion_and_sweep():
    yes, no = levels(dict(yes_dollars=[[".47", "5"]], no_dollars=[[".48", "20"], [".52", "1.5"]]))
    assert yes == [(0.48, 1.5), (0.52, 20.0)] and no == [(0.53, 5.0)]
    assert not walk(yes, 5, 0.50)["full"]
    assert walk(yes, 5)["mean"] == pytest.approx((1.5 * 0.48 + 3.5 * 0.52) / 5)
    assert walk([], 1)["mean"] is None
    with pytest.raises(ValueError):
        walk(yes, 0)


@pytest.mark.parametrize(
    "bad", [[[".55", 1]], [[".45", 0]], [[".45", "nan"]], [[".45", 1], [".45", 2]]]
)
def test_invalid_depth(bad):
    with pytest.raises(ValueError):
        levels(dict(yes_dollars=bad, no_dollars=[[".5", 2]]))


def snap(at, book=None):
    return dict(at=at, source=at - 1, keys={"x"}, books={} if book is None else {"x": book})


def test_no_search_past_first_missing_offer():
    assert observation([snap(60), snap(63), snap(65, 42)], "x", 60) == (63, None)
    assert observation([snap(106, 2)], "x", 60) is None
    assert observation([snap(105, 2)], "x", 60) == (105, 2)


def test_depth_age_and_size():
    book = ([(0.49, 3)], [(0.52, 1)])
    d = depth_stats({"e": [snap(0, book), snap(61, book), snap(106)]})["scenarios"]
    assert d["60s_1"]["opportunities"] == d["60s_1"]["full_at_limit"] == 2
    assert d["60s_10"]["full_at_limit"] == 0


def test_latest_independent_panel_no_stale_backfill():
    tape = {2: {"a": 0.1, "b": 0.3, "c": 0.4}, 4: {"a": 0.1}, 7: {"a": 0.5, "b": 0.8, "c": 0.9}}
    assert consensus(tape, 3, 1) == 0.3
    assert consensus(tape, 4, 10) is None
    assert consensus(tape, 10, 2) is None
    assert paired(-110, -110) == pytest.approx(0.5)


def test_provider_identity_and_live_filter():
    tip = "2026-12-14T02:00:00Z"
    base = dict(
        event_id=73,
        period="event",
        book_id=99,
        market_id="id",
        type="moneyline",
        is_live=False,
        odds=-110,
        value=0,
    )
    pair = [dict(base, side="away", team_id=1), dict(base, side="home", team_id=2)]
    g = dict(
        id=73,
        status="scheduled",
        real_status="scheduled",
        home_team_id=2,
        away_team_id=1,
        teams=[dict(id=2, abbr="B"), dict(id=1, abbr="A")],
        start_time=tip,
        markets={"99": {"event": {"moneyline": pair}}},
    )

    def records():
        return sportsbook(
            g, {"h": "B", "a": "A"}, 1797209000, {"e": dict(starts_at=tip, participants=["h", "a"])}
        )

    assert records()[0]["p"] == pytest.approx(0.5)
    for bad in [
        dict(is_live=True),
        dict(team_id=2),
        dict(event_id=74),
        dict(period="half"),
        dict(book_id=123),
        dict(market_id="another"),
    ]:
        pair[0] = dict(base, side="away", team_id=1) | bad
        assert records() == []


def test_joint_one_count_identity():
    m = np.array([0.5, 0.5])
    p = distribution([m, m, m], np.eye(3), [1, 1, 1, 2])
    assert p.sum() == 1
    for combo, prob in zip(CELLS, p, strict=True):
        if prob:
            assert combo[-1] == (combo[:3].sum() >= 2)
    assert np.allclose(p @ CELLS, 0.5, atol=0.005)
    q = np.array([0.45, 0.4, 0.6, 0.5])
    r = conditional(p, q)
    for j in range(4):
        new = q.copy()
        new[j] = 0.9
        assert conditional(p, new)[j] == pytest.approx(r[j])
    with pytest.raises(ValueError):
        distribution([m, m, m * 2], np.eye(3), [1, 1, 1, 1])


def test_no_switching_questions():
    row = dict(
        event="e",
        pid="p",
        stat="ast",
        threshold=3,
        midpoint=0.45,
        age=0,
        width=0.01,
        cut=10,
        ticker="a",
    )
    assert features([row], {("e", "p"): 0}, {}, np.eye(3)) == {}
    with pytest.raises(ValueError):
        features([row, row], {("e", "p"): 0}, {}, np.eye(3))


def test_embargo_on_dependence_and_fit():
    n = 170
    cut = np.r_[np.zeros(140), np.ones(30)]
    rng = np.random.default_rng(0)
    y = rng.random((n, 4))
    q = rng.random(n)
    pmfs = {s: np.full((n, 2), 0.5) for s in ("pts", "reb", "ast")}
    design = {"x": q[:, None]}
    base = fit(design, q, y[:, 1], cut, 45000)
    corr = dependence(pmfs, y, cut, 45000)
    y[140:, 1:] = 1e4
    np.testing.assert_equal(dependence(pmfs, y, cut, 45000), corr)
    assert base == fit(design, q, y[:, 1], cut, 45000) and base["n"] == 140


def test_news_time_bounds():
    row = dict(event="e", pid="p", cut=4000)
    updates = [("e", 400, "p"), ("e", 4001, "p"), ("other", 3999, "p"), ("e", 3100, "x")]
    assert indicators([row], updates).tolist() == [[1, 0, 0]]
    assert indicators([row], updates + [("e", 4000, "p")]).tolist() == [[1, 1, 1]]


def test_only_original_prospective_record(monkeypatch, tmp_path):
    monkeypatch.setattr(shadow, "FOLDER", tmp_path)
    deadline = instant("2026-12-14T01:30:00Z")
    row = dict(event="e", finished="2026-12-14T01:29:05Z")
    store = SimpleNamespace(trial="test")
    key = digest(canonical(row))
    path = tmp_path / (key + ".json")
    assert shadow.select(row, deadline, store) is None
    line = dict(width=0.01, expires="2026-12-14T01:30:05Z", published=deadline.timestamp() - 120)
    r = dict(
        decision=key,
        event="e",
        trial="test",
        model=checksum(shadow.MODEL),
        issued="2026-12-14T01:29:59Z",
        lines=[line, line | dict(width=0.02)],
    )
    path.write_text(json.dumps(r))
    assert shadow.select(row, deadline, store) == [line]
    path.write_text(json.dumps(r | dict(issued="2026-12-14T01:30:01Z")))
    with pytest.raises(ValueError):
        shadow.select(row, deadline, store)


def test_depth_settles_only_same_market():
    line = dict(
        key="x",
        mid=0.495,
        independent=0.9,
        informed=0.5,
        discrete=0.7,
        revision=0.8,
        asks=[0.5, 0.51],
    )
    tape = [snap(61, ([(0.49, 1)], [(0.52, 5)]))]
    r = shadow.evaluate([line], 0, tape, {"y": 1})
    assert r["settled"] == 0 and r["independent"]["visible_at_limit"] == 1
    assert r["revision"]["graded"]["matched"] == 0
    assert shadow.evaluate([line], 0, tape, {"x": 1})["revision"]["graded"]["net"] == pytest.approx(
        0.4925
    )


def test_discovery_no_lookahead():
    from research.next.discovery import price_tests

    key = "KXNBAGAME-A"

    def book(t, p):
        return dict(at=t, source=t - 1, keys={key}, books={key: ([(p, 10)], [(1.01 - p, 20)])})

    tape = {"e": [book(6, 0.51), book(10, 0.91), book(308, 0.81), book(311, 0.52)]}
    lines = [
        dict(event="e", received=9, source=8, market="moneyline", line=0, book=k, p=0.515)
        for k in range(3)
    ]
    out = price_tests(tape, lines)
    assert out["paired"] == 1 and out["mse"]["carry"] == pytest.approx(0.0001)
    assert price_tests(tape, lines[:2])["paired"] == 0
