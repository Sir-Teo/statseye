import json
from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from research.execution import live
from research.execution.attribution import carried, decompose, scenario
from research.execution.bars import parse, path
from research.execution.depth_check import continuity
from statseye.core import canonical, digest, instant


def bar(ts, b=0.4, a=0.41):
    return dict(
        end_period_ts=ts,
        yes_bid=dict(close=b, low=0.36),
        yes_ask=dict(close=a, high=0.45),
        volume="1.25",
    )


def test_bars_inversion_and_invalid_observations():
    quote, adverse, volume = parse(bar(120))
    np.testing.assert_allclose(quote, [0.41, 0.6])
    np.testing.assert_allclose(adverse, [0.45, 0.64])
    assert volume == 1.25
    prices, _, seen, _ = path([bar(120), bar(180, 0.5), bar(360)], 60)
    assert np.isnan(prices[1:4]).all()
    np.testing.assert_equal(seen, [True, True, False, False, True])
    with pytest.raises(ValueError):
        path([bar(120), bar(120)], 60)
    with pytest.raises(ValueError):
        path([bar(121)], 60)


def fixture():
    c = np.array(
        [
            [0.40, 0.49, 0.6, np.nan, 0.41],
            [0.40, 0.41, 0.4, 0.39, np.nan],
            [0.40, 0.50, 0.41, 0.4, 0.42],
            [np.nan, 0.41, 0.4, 0.39, 0.40],
            [0.50, 0.4, 0.4, 0.5, 0.41],
            [np.nan, 0.4, 0.4, 0.5, np.nan],
        ]
    )
    return dict(
        close=c,
        limit=np.full(6, 0.41),
        unit=100,
        worst=c,
        seen=np.isfinite(c),
        age=np.zeros(6),
        volume=np.ones_like(c),
        active=np.ones(6, bool),
        payout=np.array([0.0, 1.0, 0.0, 1.0, 1.0, 0.5]),
    )


def test_components_exhaust_union_and_price_difference():
    o = fixture()
    result = decompose(o, 4)
    assert all(r["n"] == 1 for r in result["components"].values())
    assert result["unmatched_both"] == 1
    assert result["components"]["common"]["change"] == pytest.approx(-0.01)
    assert result["common_price"] + result["common_fee"] == pytest.approx(-0.01)
    o["payout"] = 1 - o["payout"]
    assert decompose(o, 4)["components"]["common"]["change"] == pytest.approx(-0.01)


def test_grace_cannot_skip_invalid_or_worse_and_never_reads_later():
    o = fixture()
    o["seen"][3, 0] = True
    result = scenario(o, 0)
    assert result["exact"]["matched"] == 3
    assert result["one_minute_grace"]["matched"] == 4
    assert result["confirmation"]["matched"] == 1
    assert result["two_minute"]["matched"] == 4
    o["close"][:, 2:] = 0.01
    assert scenario(o, 0) == result


def test_carried_staleness_and_invalid_stop():
    o = fixture()
    o["age"][5] = 120
    o["seen"][3, 0] = True
    assert np.isnan(carried(o, 0)[[3, 5]]).all()
    assert carried(o, 4)[1] == 0.39
    assert not continuity({60: [np.nan, np.nan]}, 0, 60, 0, 0.41, 0)
    assert not continuity({60: [0.5, 0.51]}, 0, 120, 0, 0.41, 0)
    assert not continuity({}, 0, 120, 0, 0.41, -1)
    assert continuity({}, 0, 60, 0, 0.41, -1)


def test_partial_depth_not_a_match_and_pending_settlement():
    rows = [
        dict(key="a", asks=[0.41, 0.60], sports=0.47),
        dict(key="b", asks=[0.41, 0.60], sports=0.32),
    ]
    books = {"a": ([(0.39, 0.5), (0.42, 8)], []), "b": ([], [(0.58, 0.75), (0.60, 0.75)])}
    r = live.simulate(rows, books, {}, "sports", 100)
    assert r["net"] is None and r["partial"] == r["pending"] == 1
    settled = live.simulate(rows, books, {"b": 0.25}, "sports", 100)
    assert settled["net"] == pytest.approx(0.14) and settled["matched"] == 1
    assert settled["visible_10"] == 0


def test_book_capture_and_replay(tmp_path, monkeypatch):
    calls = []

    class Response:
        headers = {"Date": "Mon, 14 Dec 2026 23:30:16 GMT"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self, n):
            return json.dumps(
                dict(
                    orderbooks=[
                        dict(
                            ticker="p",
                            orderbook_fp=dict(
                                no_dollars=[[".60", "10"]], yes_dollars=[[".39", "2"]]
                            ),
                        )
                    ]
                )
            ).encode()

    def request(url, timeout):
        calls.append(url)
        return Response()

    at = instant("2026-12-14T23:30:00Z")
    lines = [dict(key="p", sports=0.6, corrected=0.5, asks=[0.41, 0.60])]
    records = {"event": (at, "original", lines)}
    monkeypatch.setattr(live, "urlopen", request)
    monkeypatch.setattr(live.time, "time", lambda: at.timestamp() + 16.5)
    live.capture(records, at, tmp_path)
    assert not calls
    for _ in range(2):
        live.capture(records, at + timedelta(seconds=16.5), tmp_path)
    assert len(calls) == 1 and "orderbooks?" in calls[0]
    later = at + timedelta(hours=3)
    grade = live.evaluate(
        records,
        {"event": SimpleNamespace(available_at=later)},
        later,
        tmp_path,
        lambda r: {"p": 1.0},
    )
    spec = next(live.chunks("event", at, "original", lines, 15))
    assert live.read(spec, tmp_path)[0] == "observed"
    r = grade["scenarios"]["15"]["methods"]["sports/100"]
    assert r["net"] == pytest.approx(0.58) and r["visible_10"] == 1
    assert grade["scenarios"]["30"]["requests"] == {"missed": 1}
    next(tmp_path.glob("*.gz")).write_bytes(b"corrupt")
    with pytest.raises(OSError):
        live.read(spec, tmp_path)


def test_stale_or_interrupted_request_cannot_be_replaced(tmp_path, monkeypatch):
    at = instant("2026-12-14T23:30:00Z")
    spec = next(live.chunks("e", at, "pin", [dict(key="ticker")], 60))
    key = digest(canonical(spec))
    t = spec["target"]
    monkeypatch.setattr(live.time, "time", lambda: t + 1)
    monkeypatch.setattr(live, "urlopen", lambda *a, **kw: pytest.fail("second attempt"))
    (tmp_path / (key + ".attempt")).write_text(canonical(spec))
    live.fetch(spec, tmp_path)
    assert live.read(spec, tmp_path)[0] == "incomplete"
    for time_args in [(t - 1, t, t + 1), (t, t - 1, t), (t, t + 8, t + 21), (t, t, t + 16)]:
        start, pub, recv = time_args
        row = dict(start=start, source=pub, received=recv, spec=spec)
        (tmp_path / (key + ".json")).write_text(json.dumps(row))
        assert live.read(spec, tmp_path)[0] == "stale"
