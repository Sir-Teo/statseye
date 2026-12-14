import numpy as np
import pytest

from research.revisions.archive import TIMES, terminal
from research.revisions.economics import simulate
from research.revisions.models import carry, first, fit, memory, pos
from research.revisions.project import rebuild
from research.revisions.select import choose, shock
from statseye.learn import ROLE


def test_shock_uses_only_previously_listed_players_and_aggregates():
    changes, loss = shock(
        {"a": 30, "b": 20, "c": 25},
        {"a": "Questionable", "b": "Doubtful", "x": "Out"},
        {"a": "Out", "b": "Available", "c": "Out"},
    )
    assert changes == ["a", "b"]
    assert loss == pytest.approx(-2)


def test_selection_excludes_late_or_revised_player_and_resolves_ties():
    markets = {
        ("a", "pts"): [(11, "z", 0, 0), (10, "a", 0, 1), (10, "0", 345, 0)],
        ("a", "ast"): [(3, "b", 0, 1)],
        ("b", "pts"): [(20, "c", 0, 0)],
        ("c", "pts"): [(1, "d", 0, 1)],
    }
    x = np.zeros((3, len(ROLE)))
    x[:, ROLE.index("role_min")] = [30, 28, 9]
    x[:, ROLE.index("pts_10")] = [10, 20, 1]
    rows = list(
        choose(markets, dict(a=0, b=1, c=2), x, {"b": "Questionable"}, {"b": "Available"}, 1000)
    )
    assert [(r["ticker"], r["common"]) for r in rows] == [("b", False), ("a", True)]
    for v in markets.values():
        for i, (k, t, start, y) in enumerate(v):
            v[i] = (k, t, start, 1 - y)
    assert [
        r["ticker"]
        for r in choose(
            markets, dict(a=0, b=1, c=2), x, {"b": "Questionable"}, {"b": "Available"}, 1000
        )
    ] == ["b", "a"]


def test_rebuild_erases_later_report_and_own_loss():
    x = np.zeros((3, len(ROLE)))
    x[:, ROLE.index("role_min")] = [30, 28, 10]
    x[0, ROLE.index("other_points")] = 777
    x[0, ROLE.index("out")] = 1
    z = rebuild(
        x,
        dict(a=0, b=1, c=2),
        dict(a=10, b=20, c=5),
        dict(a="Questionable", b="Questionable", c="Out"),
        "a",
    )
    assert z[ROLE.index("out")] == 0 and z[ROLE.index("questionable")] == 1
    assert z[ROLE.index("other_points")] == 15
    assert z[ROLE.index("other_minutes")] == 24
    assert z[ROLE.index("other_max")] == 14
    assert x[0, ROLE.index("other_points")] == 777


def test_invalid_intervening_bar_and_stale_price():
    px = np.full((2, len(TIMES), 2), np.nan)
    seen = np.zeros(px.shape[:2], bool)
    seen[:, pos(-2)] = True
    px[:, pos(-2)] = [0.5, 0.51]
    seen[1, pos(-1)] = True
    result, age = carry(px, seen)
    assert age[0, pos(0)] == 2
    assert np.isnan(result[0, pos(1)]).all()
    assert np.isnan(result[1, pos(0)]).all()
    with pytest.raises(ValueError, match="duplicate"):
        terminal("x", dict(ticker="x", candlesticks=[dict(end_period_ts=120)] * 2))


def test_first_valid_decision_consumes_the_ticker():
    use = first(
        np.array(["a", "b", "a", "b"]),
        np.array([20, 10, 10, 20]),
        np.array([True, False, True, True]),
    )
    np.testing.assert_equal(use, [False, False, True, True])


def fixture():
    n = 90
    t = np.repeat(1700000000 + np.arange(3) * 604800, 30)
    mid = np.full((n, len(TIMES)), 0.495)
    asks = np.stack((mid + 0.005, 1.005 - mid), axis=2)
    return dict(
        ts=t,
        ready=t + 45000,
        old=np.full(n, 0.45),
        new=np.full(n, 0.55),
        pid=np.tile(np.arange(30), 3),
        stat=np.full(n, "pts"),
        y=np.arange(n) % 2,
        paid=(np.arange(n) % 2).astype(float),
        lead=np.full(n, 15),
        delta=np.full(n, 15.0),
        ticker=np.arange(n),
        event=np.arange(n),
        width=np.full_like(mid, 0.01),
        mid=mid,
        age=np.zeros_like(mid),
        asks=asks,
        bars=asks.copy(),
    )


def test_no_future_quote_or_settlement_leakage():
    d = fixture()
    selected = np.ones(90, bool)
    use, p, valid, pred = fit(d, selected, 0)
    assert valid.sum() == 30
    d["mid"][60:, pos(1) :] = 0.99
    d["y"][60:] = 1
    d["paid"][:] = 0
    d["bars"][:] = np.nan
    later, other, valid2, after = fit(d, selected, 0)
    np.testing.assert_equal(use, later)
    np.testing.assert_equal(valid, valid2)
    for k, v in dict(**p, **pred).items():
        np.testing.assert_equal(v, dict(**other, **after)[k])


def test_expanding_waits_for_game_release_and_separates_stats():
    d = fixture()
    d["ready"][0] = d["ts"][-1] + 1
    d["stat"][32] = "ast"
    values = memory(d, np.ones(90, bool), d["mid"][:, pos(0)], d["ts"])
    assert values[30] == 0 and values[32] == 0
    assert values[31] == pytest.approx(0.25 * (1 - 0.495))


def test_first_limit_and_fractional_cash_after_receipt_delay():
    d = fixture()
    keep = np.arange(90) == 0
    d["paid"][0] = 0.6
    d["bars"][0, pos(3), 0] = np.nan
    d["bars"][0, pos(5), 0] = 0.51
    d["bars"][0, pos(7), 0] = 0.49
    p = {"test": np.full(90, 0.56)}
    report = simulate(d, keep, p, 2)["test"]
    assert report["100/1"]["seen"] == 0
    assert report["100/3"]["matched"] == 0
    assert report["100/5"]["net"] == pytest.approx(0.09)
    assert report["100/5"]["fractional"] == 1
    assert simulate(d, keep, p, 2, True)["test"]["100/1"]["matched"] == 1


def test_report_weighting_uses_one_vote_per_update():
    from research.revisions.coverage import response

    d = fixture()
    d["year"] = np.full(90, 2027)
    d["mid"][:2, pos(5)] += 0.03
    d["mid"][2, pos(5)] -= 0.01
    d["age"][2, pos(-5)] = 1
    ids = np.arange(90)
    ids[1] = 0
    result = response(d, ids, np.arange(90) < 3)
    assert result["three"]["reports"] == 2
    assert result["first"]["paths"]["pairs"]["after"]["delta"] == pytest.approx(0.01)
    assert result["exact"]["paths"]["pairs"]["after"]["delta"] == pytest.approx(0.03)


def test_ineligible_future_mark_never_erases_fixed_signal():
    d = fixture()
    d["width"][:, pos(10)] = np.nan
    d["mid"][:, pos(10)] = np.nan
    use, p, coverage, _ = fit(d, np.ones(90, bool), 0)
    assert use.all() and not coverage.any()
    response = simulate(d, use, {"half": p["half"]}, 0)["half"]["100/1"]
    assert response["matched"] == 90 and response["marked_n"] == 0


def test_publication_latency_deduplicates_game_rows():
    from research.revisions.clock import latency

    t = "2026-12-14T01:00:00Z"
    a = latency([(t, "2026-12-14T01:03:01Z"), (t, "2026-12-14T01:01:31Z")])
    assert a["publications"] == 1 and a["seconds"][2] == 91 and a["under_120"] == 1
    with pytest.raises(ValueError, match="received before"):
        latency([(t, "2026-12-14T00:59:59Z")])


def test_first_book_cannot_be_replaced_and_old_market_must_be_observed():
    from datetime import timedelta

    from research.revisions.pilot import source
    from statseye.core import instant

    ts = instant("2026-12-14T23:00:00Z")
    report = dict(published_at="2026-12-14T23:00:00Z", at="2026-12-14T23:01:30Z")

    def book(offset, name):
        at = ts + timedelta(seconds=offset)
        return at + timedelta(seconds=1), at, dict(value=dict(quotes={name: []}))

    tape = [
        book(-700, "eligible"),
        book(-650, "newer"),
        book(89, "early"),
        book(90, "first"),
        book(91, "better"),
    ]
    _, b, seen = source(tape, report)
    assert seen == {"eligible"} and set(b["value"]["quotes"]) == {"first"}
    assert source(tape[:3], report) is None


def test_reject_late_or_changed_pilot_record(tmp_path):
    from research.revisions.pilot import decisions
    from statseye.core import canonical, digest

    item = dict(
        reason="ready",
        model="abc",
        cutoff="2026-12-14T23:00:00Z",
        issued="2026-12-14T23:01:00Z",
        expires="2026-12-14T23:01:00Z",
        tip="2026-12-15T00:00:00Z",
        lines=[dict(key="x")],
    )
    path = tmp_path / (digest(canonical(item)) + ".json")
    path.write_text(canonical(item))
    with pytest.raises(ValueError, match="late"):
        decisions(tmp_path, "abc")
    item["issued"] = "2026-12-14T23:00:59Z"
    path.write_text(canonical(item))
    with pytest.raises(ValueError, match="drift"):
        decisions(tmp_path, "abc")


def test_first_signal_beats_later_bigger_edge_and_duplicate_bootstrap():
    from research.revisions.stress import bootstrap, earliest

    d = dict(
        event=np.array(["a", "a", "a", "b"]),
        ts=np.array([10, 20, 10, 15]),
        ticker=np.array(["B", "A", "C", "D"]),
    )
    a = earliest(d, np.arange(4), np.ones(4, bool), np.array([0.2, 0.8, 0.3, 0.1]))
    np.testing.assert_equal(a, [False, False, True, True])
    z = bootstrap(
        np.array([[-1.0, -1.0, 0.0], [1.0, 1.0, 0.0], [2.0, 2.0, 0.0]]),
        np.ones(3),
        np.arange(3),
        256,
    )
    assert z[0] == z[1] and z[2] is None


def test_paper_worker_ignores_late_window_and_never_backfills(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from research.revisions import pilot
    from statseye.core import instant

    at = instant("2026-12-14T23:03:00Z")
    db = SimpleNamespace(watermark=2, view=lambda *a, **kw: None)
    s = SimpleNamespace(data=dict(starts_at="2026-12-14T23:30:00Z", status="scheduled"))
    pair = ({}, dict(published_at="2026-12-14T23:00:00Z", at="2026-12-14T23:01:00Z"))
    monkeypatch.setattr(pilot, "facts", lambda *a: ({"g": s}, {}))
    monkeypatch.setattr(pilot, "now", lambda: at)
    monkeypatch.setattr(pilot, "history", lambda *a: [pair])
    monkeypatch.setattr(pilot, "books", lambda *a: [])
    monkeypatch.setattr(
        pilot,
        "project",
        lambda *a: dict(reason="ready", expires="2026-12-14T23:03:00Z", lines=[dict(key="k")]),
    )
    for _ in range(2):
        out = pilot.record(db, SimpleNamespace(scope=None), {}, "model", tmp_path)
        assert out["issued"] == 0 and out["reports"] == 1
    (row,) = pilot.decisions(tmp_path, "model")
    assert row["reason"] == "late_or_ineligible"
