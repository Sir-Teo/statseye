"""Synthetic checks for threshold alignment, time boundaries and economic accounting."""

import numpy as np
import pytest

from research.bridge.archive import batches
from research.bridge.evaluate import signals, simulate
from research.bridge.forecast import questions
from research.bridge.ladder import conflicts, neighbors, snapshot, task
from research.bridge.meta import small_spread
from research.flow.archive import OFFSETS


def test_two_strike_conventions_and_team_reversal():
    tag = "26MAR25WASUTA"
    r = dict(
        floor_strike=1.5,
        strike_type="greater",
        market_type="binary",
        ticker="KXNBASPREAD-" + tag + "-WAS1",
        rules_primary="by more than 1.5 points",
    )
    assert small_spread(r, tag, True) == -1
    assert small_spread(r, tag, False) is None
    assert small_spread(dict(r, rules_primary="other"), tag, True) is None
    assert small_spread(dict(r, ticker="KXNBASPREAD-" + tag + "-UTA2"), tag, False) == 1
    assert small_spread(dict(r, floor_strike=2.5), tag, False) is None
    assert small_spread(dict(r, ticker="KXNBASPREAD-" + tag + "-TOR2"), tag, False) is None


def test_batched_download_exact_coverage():
    rows = {str(i): dict(cut=i // 66 * 7200) for i in range(240)}
    keys = []
    for group, left, right in batches(rows):
        assert len(group) <= 90 and len(group) * (89 + (right - left) // 60) <= 9300
        keys.extend(group)
    assert sorted(keys) == sorted(rows)


def test_brackets_ignore_missing_and_leave_target_out():
    x = np.array([[-3.0, -2.0, 1.0, 3.0, 6.0]])
    m = np.array([[0.8, np.nan, 0.55, 0.5, 0.54]])
    z = neighbors(x, m)
    assert z[0, 2, 0] == pytest.approx(0.6 - 0.55)
    assert z[0, 0, 1] == z[0, -1, 1] == 1
    assert z[0, 3, 4] == pytest.approx(0.04)
    assert z[0, 4, 5] == pytest.approx(-0.04)
    m[0, 2] = 0.2
    assert neighbors(x, m)[0, 2, 0] == pytest.approx(0.6 - 0.2)
    with pytest.raises(ValueError):
        neighbors(x[:, ::-1], m)


def data():
    b = np.tile([0.51, 0.50, 0.505, 10.0, 1.0], (1, 2, len(OFFSETS), 1))
    return dict(
        spread=b.copy(),
        winner=b.copy(),
        level=np.array([[-1.5, 1.5]]),
        cut=np.array([0]),
        date=np.array(["a"]),
        paid=np.array([[1, 0]]),
        win=np.array([1]),
    )


def test_clock_missing_and_invalid_feedback():
    d = data()
    t = 30 - 75 - int(OFFSETS[0])
    d["spread"][0, 0, t, :2] = [0.9, 0.11]
    d["winner"][0, 0, t + 5, :2] = np.nan
    d["winner"][0, 1, t + 5] = [np.nan, np.nan, np.nan, np.nan, 0]
    first = snapshot(d, 0)
    assert first["start"][0, 0] == pytest.approx(0.895)
    assert snapshot(d, 1)["start"][0, 0] == pytest.approx(0.505)
    q, _ = task(d, first, True)
    assert np.isnan(q["future"][0, 0])
    q, _ = task(d, first, False)
    assert len(q["time"]) == 28
    joined = dict(d, bars=np.stack((d["winner"], d["spread"]), axis=1), game=np.array([0]))
    row = questions(joined, 0)
    assert row["lead"][:2].tolist() == [75, 65]
    assert np.isnan(row["future"][0, 0]) and np.isfinite(row["future"][0, 1])


def test_order_time_side_limit_volume_and_exit_fee():
    d = data()
    q, raw = task(d, snapshot(d, 0), True)
    p = np.full(len(q["time"]), 0.5)
    p[0] = 0.45
    p[1] = 0.8
    orders, _ = signals(q, 0, p)
    assert len(orders) == 1 and orders[0][2:5] == (0, 0, 1)
    v = simulate(raw, q, 0, orders, 1, True)
    assert v["matched"] == v["exited"] == 1
    assert v["exit_net"] == pytest.approx(-0.05)
    assert v["held_net"] == pytest.approx(-0.52)
    t = q["grid"][0]
    d["winner"][0, 0, t + 1, 3] = 0
    assert simulate(raw, q, 0, orders, 1, True)["no_volume"] == 1
    d["winner"][0, 0, t + 5, :2] = np.nan
    assert simulate(raw, q, 0, orders, 1, False)["missing_exit"] == 1
    d["winner"][0, 0, t + 1, 1] = 0.52
    assert simulate(raw, q, 0, orders, 1, False)["worse"] == 1
    d["winner"][0, 0, t + 1, :2] = np.nan
    assert simulate(raw, q, 0, orders, 1, False)["absent"] == 1


def test_price_conflict_loses_one_leg_at_delay():
    d = data()
    s = snapshot(d, 0)
    s["time"] += 30 * 86400
    s["asks"][0, 0, 0] = 0.4
    s["asks"][0, 1, 1] = 0.55
    s["asks"][1, 0, 0] = 0.49
    result = conflicts(d, s)
    assert result["raw"] == 2 and result["after_fees"] == 1 and result["same_limits"] == 0
    d["spread"][0, 0, s["grid"][0] + 1, 0] = 0.39
    assert conflicts(d, s)["same_limits"] == 1


def test_frozen_prefix_rejects_future_observations():
    from research.bridge.later import one

    d = data()
    with pytest.raises(ValueError, match="future observations"):
        one(d, 75, 0, {})
    d["winner"][:] = np.nan
    d["spread"][:] = np.nan
    assert one(d, 75, 0, {}) == {}


def test_paper_screen_timing_and_missed_entries():
    from research.bridge.paper import grade, summary, top

    assert top([[(0.51, 4)], [(0.50, 1)]], True) == [0.50, 0.51]
    assert top([[(0.51, 0.9)], [(0.50, 4)]], False) is None
    first = dict(issued=1000, forecasts={"x": dict(carry=0.505, linked=0.60)})
    later = dict(issued=1300, forecasts={"x": dict(carry=0.505, linked=0.80)})
    h = {t: dict(offers={"x": [0.51, 0.50]}) for t in (75, 70)}
    h[73] = dict(status="observed", at=1120, source=1119, offers={"x": [0.51, 0.50]})
    m = {75: dict(status="observed", at=1330, source=1329, offers={"x": [0.6, 0.41]})}
    rows, trade = grade({75: first, 70: later}, h, m, 7000)
    assert trade["lead"] == 75 and trade["net"] == pytest.approx(0.04)
    assert summary(rows)["graded"] == 1 and summary(rows)["missing"] == 1
    m[75]["source"] = 1299
    assert grade({75: first}, h, m, 7000)[1]["status"] == "missing_exit"
    h[73]["offers"]["x"][0] = 0.52
    assert grade({75: first}, h, m, 7000)[1]["status"] == "worse"
    h[73]["source"] = 1089
    assert grade({75: first}, h, m, 7000)[1]["status"] == "missing_entry"


def test_full_dummy_paper_response_replays_without_network(tmp_path, monkeypatch):
    import gzip
    import hashlib
    import json
    import sqlite3

    from research.bridge import paper
    from statseye.core import canonical, digest

    path = tmp_path / "fixture.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE facts(batch,body,available,event,source,kind,revision)")
        db.execute(
            "INSERT INTO facts VALUES(1,?,?,'g','nba-observed-v1','schedule',1)",
            (
                canonical(
                    dict(
                        value=dict(
                            participants=["a", "b"],
                            status="scheduled",
                            starts_at="1970-01-01T03:00:00Z",
                        )
                    )
                ),
                "1970-01-01T00:00:00Z",
            ),
        )
    monkeypatch.setattr(paper, "read_db", lambda: sqlite3.connect(path))
    g = dict(
        teams=["a", "b"],
        date="1970-01-01",
        tip=10800,
        contracts=[
            dict(key=k, reverse=(k in ("a", "d")), level=v)
            for k, v in zip("abcd", [-1.5, 1.5, 0, 0], strict=True)
        ],
    )
    games = {"g": g}
    spec = next(s for s in paper.requests("test", games) if s["lead"] == 75 and not s["mark"])
    key = digest(canonical(spec))
    model = json.loads((paper.HERE / "frozen.json").read_text())["models"]["0"]

    def fake(s, folder):
        t = s["target"]
        body = canonical(
            dict(
                orderbooks=[
                    dict(
                        ticker=k,
                        orderbook_fp=dict(no_dollars=[[".49", "2"]], yes_dollars=[[".5", "3"]]),
                    )
                    for k in s["keys"]
                ]
            )
        ).encode()
        sha = hashlib.sha256(body).hexdigest()
        (folder / (sha + ".gz")).write_bytes(gzip.compress(body))
        (folder / (key + ".attempt")).write_text(canonical(s))
        (folder / (key + ".json")).write_text(
            canonical(dict(spec=s, start=t, received=t + 1, source=t, sha=sha))
        )

    monkeypatch.setattr(paper, "fetch", fake)
    monkeypatch.setattr(paper.time, "time", lambda: spec["target"] + 2)
    assert paper.issue(spec, g, {}, model, tmp_path) == "issued"
    assert paper.issue(spec, g, {}, model, tmp_path) == "already_attempted"
    assert paper.replay("test", games, model, tmp_path, lambda: 12000)["all"]["issued"] == 2
    issued = tmp_path / (key + ".issued")
    r = json.loads(issued.read_text())
    r["forecasts"]["a"]["linked"] = 0.35
    issued.write_text(canonical(r))
    with pytest.raises(ValueError, match="drift"):
        paper.replay("test", games, model, tmp_path, lambda: 12000)
