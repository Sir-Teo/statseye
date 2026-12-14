import gzip
import hashlib
import json
from types import SimpleNamespace

import numpy as np
import pytest

from research.flow import live
from research.flow.archive import inverse, matrix, pair
from research.flow.depth import grade, signal
from research.flow.features import activity, panel, quotes
from research.flow.fit import train
from research.flow.score import route, settlement
from statseye.core import canonical, digest


def test_invert_away_and_verify_contract():
    k = "KXNBAGAME-26DEC14NYKBOS-BOS"
    a = inverse(k)
    assert a.endswith("-NYK")
    row = dict(
        event_ticker=k.rsplit("-", 1)[0],
        market_type="binary",
        status="finalized",
        settlement_value_dollars="0",
        open_time="2026-12-10T00:00:00Z",
    )
    assert pair(k, {k: row, a: row}, 1)[0] == a
    with pytest.raises(ValueError, match="settlement"):
        pair(k, {k: row, a: row}, 0)
    bar = dict(
        end_period_ts=600,
        price=dict(mean_dollars="0.31"),
        volume_fp="7",
        yes_ask=dict(close_dollars=".31"),
        yes_bid=dict(close_dollars=".30"),
    )
    m = matrix(dict(ticker=a, candlesticks=[bar]), a, 600, 0, True)
    np.testing.assert_allclose(m[63], [0.70, 0.31, 0.69, 7, 1])
    np.testing.assert_allclose(activity(m)[63], [7, 7, -7])
    with pytest.raises(ValueError, match="duplicate"):
        matrix(dict(ticker=a, candlesticks=[bar, bar]), a, 600, 0, True)


def test_missing_quotes_and_invalidation():
    bars = np.full((1, 2, 6, 5), np.nan)
    bars[..., 4] = 0
    bars[:, :, 0] = [0.5, 0.51, 0.50, 10, 1]
    bars[0, 0, 1, 4] = 1
    px, age = quotes(bars)
    assert np.isnan(px[0, 0, 1:]).all()
    np.testing.assert_equal(age[0, 1], [0, 1, 2, np.nan, np.nan, np.nan])


def fixture(n=4):
    b = np.full((n, 2, 89, 5), [0.5, 0.51, 0.5, 10, 1])
    b[:, 1] = [0.51, 0.50, 0.50, 10, 1]
    return dict(
        bars=b,
        lead=np.full((n, 4, 3), 0.495),
        event=np.arange(n),
        year=np.full(n, 2026),
        cut=1700000000 + np.arange(n) * 604800,
        paid=np.ones(n),
    )


def test_later_prices_and_volume_do_not_change_features():
    data = fixture()
    d = panel(data)
    for j in (75, 30, 10):
        copy = fixture()
        copy["bars"][:, :, 63 + 31 - j :] = [0.72, 0.29, 0.71, 999, 1]
        if j > 30:
            copy["lead"][:, 2, 0] = 0.715
        changed = panel(copy)
        mask = d["lead"] == j
        for k in ("pressure", "interactions", "movement", "offers"):
            np.testing.assert_array_equal(d[k][mask], changed[k][mask])
        assert not np.array_equal(d["future"][mask], changed["future"][mask])
    data["bars"][:, 1, 63] = [0.3, 0.71, 0.29, 6, 1]
    mask = d["lead"] == 30
    np.testing.assert_equal(panel(data, 1)["pressure"][mask], panel(fixture(), 1)["pressure"][mask])


def test_outcomes_and_missing_future_do_not_choose_decisions():
    d = panel(fixture())
    d["paid"][d["game"] == 0] = 0
    a, n = train(d, settlement=True, warmup=1)
    d["paid"][d["game"] >= 2] = 0
    b, m = train(d, settlement=True, warmup=1)
    np.testing.assert_array_equal(n, m)
    np.testing.assert_array_equal(a["pressure"][d["game"] <= 2], b["pressure"][d["game"] <= 2])
    assert not np.array_equal(a["pressure"][n == 3], b["pressure"][n == 3])
    d["future"][d["game"] == 3] = np.nan
    p, counts = train(d, trees=False, warmup=1)
    assert np.all(counts[d["game"] == 3] == 3)
    assert np.isfinite(p["pressure"][d["game"] == 3]).all()


def test_routing_never_switches_after_decision():
    d = panel(fixture(1))
    d["offers"][:] = [[0.49, 0.52], [0.52, 0.49]]
    d["delayed"][:] = [[0.50, 0.51], [0.46, 0.55]]
    _, limit, later = route(d["offers"], d["delayed"])
    np.testing.assert_allclose(limit[0], [0.49, 0.49])
    np.testing.assert_allclose(later[0, 0], [0.50, 0.55])
    result = settlement(
        d, {"home": np.full((14, 1), 0.7), "average": np.full((14, 1), 0.60)}, d["lead"] == 30
    )
    assert result["execution"]["home"]["100/1"]["worse"] == 1


def test_depth_signal_and_first_response():
    book = ([(0.5, 1)], [(0.51, 9)])
    q, v, *_ = signal(book)
    assert q == pytest.approx(0.495) and v == pytest.approx(0.004)
    assert signal(([(0.5, 0.99)], [(0.51, 9)])) is None

    def row(t, books):
        return dict(at=t, source=t, issued=1 if t == 0 else None, tip=600, books=books, keys={"x"})

    tape = [row(0, {"x": book}), row(60, {"x": book}), row(62, {}), row(65, {"x": book})]
    assert grade({"g": tape}, True)["60"]["missing"] == 1


def test_live_records_and_checks_predictions(tmp_path, monkeypatch):
    s = dict(participants=["b", "a"], status="scheduled", starts_at="2026-12-15T00:00:00Z")
    ts = live.epoch(s["starts_at"]) - 3600
    row = dict(
        starts=s["starts_at"],
        teams=s["participants"],
        finished="2026-12-14T22:59:00Z",
        lines=[
            dict(kind="prop", key="x", expires="2026-12-14T23:01:00Z"),
            dict(kind="prop", key="stale", expires="2026-12-14T23:00:00Z"),
        ],
    )
    (spec,) = live.batches(
        {"g": s}, {"a": "NYK", "b": "BOS"}, SimpleNamespace(latest=lambda _: row), "trial", ts
    )
    assert len(spec["keys"]) == 3 and spec["keys"][-1] == "x"
    body = canonical(
        dict(
            orderbooks=[
                dict(ticker="x", orderbook_fp=dict(yes_dollars=[[0.49, 9]], no_dollars=[[0.5, 1]]))
            ]
        )
    ).encode()
    sha = hashlib.sha256(body).hexdigest()
    (tmp_path / (sha + ".gz")).write_bytes(gzip.compress(body))
    key = digest(canonical(spec))
    (tmp_path / (key + ".attempt")).write_text(canonical(spec))
    (tmp_path / (key + ".json")).write_text(
        canonical(dict(spec=spec, sha=sha, start=ts, source=ts, received=ts + 1))
    )
    monkeypatch.setattr(live, "fetch", lambda *a: None)
    monkeypatch.setattr(live.time, "time", lambda: ts + 2)
    assert live.snapshot(spec, tmp_path) == "issued"
    assert live.replay(tmp_path)["counts"]["forecasts"] == 1
    path = tmp_path / (key + ".issued")
    r = json.loads(path.read_text())
    r["prices"]["x"][0] = 0.7
    path.write_text(canonical(r))
    with pytest.raises(ValueError, match="drift"):
        live.replay(tmp_path)


def test_first_signal_and_same_contract_exit():
    from research.flow.value import first, scenario

    d = panel(fixture(1))
    d["offers"][:] = [[0.52, 0.49], [0.48, 0.53]]
    d["delayed"][:] = [[0.47, 0.54], [0.48, 0.53]]
    d["delayed"][0, 1, 1, 0] = 0.49
    d["delayed"][0, 2, 1, 1] = 0.50
    orders = first(d, np.full(14, 0.65), 100)
    assert orders["ix"].tolist() == [0]
    a = scenario(d, orders, 100, 0)["all"]
    assert a["matched"] == 1 and a["held"] == pytest.approx(0.50)
    assert a["round_trip"] == pytest.approx(-0.02)
    b = scenario(d, orders, 100, 1)["all"]
    assert b["matched"] == 0 and b["signals"] == 1
    quiet = first(d, np.full(14, 0.5), 100)
    assert scenario(d, quiet, 100, 0)["all"]["signals"] == 0


def test_weekly_fit_embargo_and_late_outcomes():
    d = panel(fixture())
    d["release"][d["game"] == 0] = d["time"].max() + 1
    p, n = train(d, trees=False, warmup=1)
    assert n[d["game"] == 1].max() == 0
    target = d["game"] == 2
    assert n[target].max() == 1
    d["future"][d["game"] == 0] = 0.1
    altered, _ = train(d, trees=False, warmup=1)
    np.testing.assert_equal(p["pressure"], altered["pressure"])


def test_autoregression_uses_only_prior_games_and_preserves_pair_mean():
    from research.flow.convergence import parts, persistence

    data = panel(fixture())
    data["future"][:, 0] = 0.4975
    data["future"][:, 1] = 0.5025
    rho = persistence(data, 1)
    assert np.isnan(rho[data["game"] == 0]).all()
    np.testing.assert_allclose(rho[data["game"] > 0], 0.5)
    data["future"][data["game"] >= 2, :2] = [0.4, 0.6]
    r = persistence(data, 1)
    np.testing.assert_equal(r[data["game"] <= 2], rho[data["game"] <= 2])
    np.testing.assert_equal(r[data["game"] == 3], 1.0)
    pair = data["m"].copy()
    decomposed = parts(pair)
    np.testing.assert_allclose(2 * parts(decomposed), pair)
    decomposed[:, 1] *= 0.5
    np.testing.assert_allclose((2 * parts(decomposed)).mean(axis=1), pair.mean(axis=1))


def test_paired_holdout_rejects_bad_first_batch():
    from research.flow.holdout import grade, pick

    def snap(t, a, b):
        return dict(
            target=t, receipt=t + 2, source=t + 1, tip=10000, pair=np.array([a, b]), tight=True
        )

    first = snap(5500, 0.6, 0.4)
    later = snap(5830, 0.55, 0.45)
    r = grade({"g": [first, later]}, 0.5)
    assert r["scores"]["all"]["n"] == 1
    assert r["scores"]["tight"]["model"] == pytest.approx(0)
    assert r["scores"]["all"]["carry"] == pytest.approx(25)
    bad = dict(first, pair=None)
    assert pick([bad, snap(5530, 0.5, 0.5)], 5500, 10000) is None
    assert pick([dict(first, source=5499)], 5500, 10000) is None
    assert grade({"g": [first, dict(later, tip=11000)]}, 0.5)["missed"] == {"rescheduled": 14}
