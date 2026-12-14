"""Temporal, financial and identity checks for G1–G4."""

import json
import sqlite3
from types import SimpleNamespace

import numpy as np
import pytest

from research.arena.data import checksum
from research.edge.archive import prices
from research.edge.execution import fee, intents, one_per_game, report
from research.edge.followup import SPEC, weight
from research.edge.live import after, simulate
from research.edge.models import reconcile, trust
from research.edge.news import changes, reaction, starters
from research.edge.venues import latest, lead, parse_props


def test_frozen():
    assert checksum(SPEC) == "434cfebf53079d90a822904b875740d5abe22654be804a0e8d4e1c27a0164eed"
    assert 0 < weight() < 1


def test_debit_rounding():
    assert fee(0.5) == pytest.approx(0.02)
    assert fee(0.5, unit=10000) == pytest.approx(0.0175)
    assert fee(0.05) == pytest.approx(0.01)
    assert fee(0.405, unit=100) == pytest.approx(0.025)
    assert fee(0.25, rate=0) == pytest.approx(0)


def test_order_direction():
    a = np.array([[0.5, 0.51]] * 4)
    use, side, _ = intents(np.array([0.53, 0.46, 0.52, 0.9]), a, np.array([1, 1, 1, 0], bool))
    assert use.tolist() == [True, True, False, False]
    assert side[:2].tolist() == [0, 1]
    with pytest.raises(ValueError):
        intents(np.array([0.5]), np.array([[0.2, 0.7]]), np.array([True]))


def test_limit_no_side_switch_or_imputation():
    a = np.array([[0.5, 0.51]] * 4)
    next_a = np.array([[0.49, 0.52], [0.5, 0.51], [0.51, 0.5], [np.nan, np.nan]])
    r = report(
        np.ones(4, bool),
        np.array([0, 1, 0, 1]),
        np.array(["a", "a", "b", "c"]),
        np.zeros(4),
        a,
        next_a,
        np.array([1, 0.2, 1, 0]),
        np.full(4, np.nan),
    )
    assert (r["signals"], r["observed"], r["matched"], r["games"]) == (4, 3, 2, 1)
    assert r["gross"] == pytest.approx(0.8)
    assert r["net"] == pytest.approx(0.76)


def test_one_per_game_before_execution():
    assert one_per_game(
        np.array([1, 1, 1, 0], bool), np.array([0.2, 0.3, 0.1, 0.9]), ["a", "a", "b", "c"]
    ).tolist() == [False, True, True, False]


def test_only_exact_end_can_match():
    def bar(t):
        return dict(
            end_period_ts=t, yes_bid=dict(close_dollars=".42"), yes_ask=dict(close_dollars=".43")
        )

    v = prices([bar(t) for t in (100, 159, 161, 280)], 100)
    assert np.isnan(v[0]).all()
    np.testing.assert_allclose(v[1], [0.43, 0.58])
    with pytest.raises(ValueError):
        prices([bar(160)] * 2, 100)


def test_first_snapshot_no_cherry_picking():
    tape = [(62, 59, 80, {"old": 1}), (65, 60, 80, {}), (66, 61, 80, {"better": 1})]
    assert after(tape, 60) == (65, {})
    assert after([(155, 150, 200, {})], 60) is None
    assert after([(65, 60, 65, {})], 60) is None


def test_live_nonparticipant_payout_and_key():
    r = dict(
        asks=[0.5, 0.51],
        event="A",
        time=100,
        key="x",
        line=2.5,
        stat="ast",
        player="p",
        width=0.01,
        age=0,
        mid=0.495,
        joint=0.5,
        independent=0.9,
        fallback=0.8,
        informed=0.6,
        routed=0.6,
    )
    book = {"other": ["p", 2.5, 0.5, 0.5]}
    tape = {("A", "ast"): [(161, 160, 350, book)]}
    out = simulate([r], tape, {"x": 0.3}, 30)
    assert (
        out["no_minutes"] == 1
        and out["retrospective"]["n"] == 0
        and out["delays"]["1"]["available"] == 0
    )
    book["x"] = ["p", 3.5, 0.5, 0.5]
    with pytest.raises(ValueError):
        simulate([r], tape, {"x": 0.3}, 30)
    book["x"] = ["p", 2.5, 0.5, 0.5]
    out = simulate([r], tape, {"x": 0.3}, 30)
    assert out["delays"]["1"]["scores"]["independent"]["net"] == pytest.approx(-0.22)


def test_joint_identity():
    q = np.full((1, 4), 0.5)
    line = np.array([[20.0, 4.0, 6.0, 30.0]])
    sd = np.array([[6.0, 3.0, 2.0]])
    first, _ = reconcile(line, q, q * 0.02, sd, np.eye(3))
    np.testing.assert_allclose(first, q)
    line[0, 3] = 27
    p, loc = reconcile(line, q, q * 0.02, sd, np.eye(3))
    assert p[0, 3] > 0.5 and np.all(p[0, :3] < 0.5)
    assert loc[0, :3].sum() == pytest.approx(loc[0, 3])
    other, _ = reconcile(line, q, q * 0.02, sd, 0.5 * np.eye(3) + 0.5)
    assert not np.allclose(p, other)


def test_training_only_uses_matured_labels():
    rng = np.random.default_rng(53)
    n = 460
    times = 1794787200 + np.arange(-440, 20) * 6000
    d = dict(
        cut=times,
        y=rng.random(n),
        opportunity=rng.random(n),
        midpoint=rng.random(n),
        stat=np.array(["pts"] * n),
        age=np.zeros(n),
        width=np.full(n, 0.01),
    )

    def fit():
        return trust(d, d["opportunity"], np.zeros((n, 2)), np.zeros((n, 8)))

    v, log = fit()
    assert len(log) > 0 and all(f["released"] <= f["start"] for f in log)
    d["y"][times + 45000 > 1794787200] = 1000
    w, _ = fit()
    for k in v:
        np.testing.assert_equal(v[k], w[k])


def test_updates_and_duplicate_announcement():
    def f(status):
        return dict(players={"p": dict(team_id="t", status=status)})

    assert list(changes([("e", 1, f("Q")), ("e", 2, f("Q")), ("e", 3, f("Out"))])) == [
        ("e", 3, "p", "t", "Q", "Out")
    ]
    tape = {str(k): [0.48, 0.49, 0] for k in range(-120, 0)}
    tape["-30"] = [0.8, 0.81, 0]
    r = reaction([("e", -1800)] * 2, {"e": [0, tape]})
    assert r["windows"] == 1 and r["mean_abs_change"]["after1"] == 0


def test_only_confirmed_starters():
    db = sqlite3.connect(":memory:")
    db.execute("create table facts(event,subject,available,body,kind,revision)")
    for i in range(3):
        players = {
            str(j): dict(
                position="G" if i or j else "", lineupStatus="Confirmed", rosterStatus="Active"
            )
            for j in range(5)
        }
        db.execute(
            "insert into facts values('e','t','2026-12-12T12:00:00Z',?,'lineup',?)",
            (json.dumps(dict(value=dict(players=players))), i),
        )
    assert len(list(starters(db))) == 1
    db.close()


def test_source_expiry_and_withdrawal():
    tape = [(100, 99, 120, 0.4), (112, 110, 112, None), (150, 140, 200, 0.6)]
    assert latest(tape, 99) is None and latest(tape, 110) == 0.4 and latest(tape, 112) is None
    assert latest([(12, 10, 251, 0.4)], 131) is None
    assert latest([(5, 10, 60, 0.4)], 11) is None
    s = lead([("g", 0.3, 0.4, 0.3, 0.35)])
    assert s["other_blend"] < s["other_static"] and s["exchange_static"] < s["exchange_blend"]


def test_cross_market_requires_direction_and_line():
    catalog = SimpleNamespace(player=lambda n: "p")
    m = dict(
        active=True,
        closed=False,
        acceptingOrders=True,
        sportsMarketType="points",
        gameStartTime="2026-12-14T02:00:00Z",
        updatedAt="2026-12-14T01:00:00Z",
        bestBid=0.53,
        bestAsk=0.55,
        question="A: Points O/U 2.5",
        description='will resolve to "Yes" if A scores more than 2.5',
        outcomes='["Yes","No"]',
        line=2.5,
    )

    def read():
        return parse_props([dict(slug="x", markets=[m])], "x", 1797213600, catalog)

    assert ("p", "pts", 2.5) in read()
    m["line"] = 3.5
    assert read() == {}
    m.update(line=2.5, outcomes='["No","Yes"]')
    assert read() == {}


def test_shadow_decision_deadline_and_freeze():
    from research.edge.watch import forward

    rule = json.loads(SPEC.read_text())
    r = dict(
        event="test",
        starts="2026-12-14T02:00:00Z",
        finished="2026-12-14T01:30:00Z",
        lines=[
            dict(
                kind="prop",
                key="a",
                width=0.01,
                expires="2026-12-14T01:31:00Z",
                mid=0.5,
                independent=0.8,
            )
        ],
    )
    assert forward(r, rule)["predictions"]["a"] == pytest.approx(0.5 + weight() * 0.3)
    r["lines"][0]["width"] = 0.02
    assert not forward(r, rule)["predictions"]
    for finished in ["2026-12-14T01:30:01Z", rule["decided_at"]]:
        r["finished"] = finished
        assert forward(r, rule) is None
