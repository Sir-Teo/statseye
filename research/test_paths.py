"""Synthetic NBA games and grouped time cutoffs. No archived data required."""

import json
import os
import shutil
from unittest.mock import patch

import numpy as np
import pytest

from research.arena.data import checksum
from research.paths import engine, overtime, pairs, scenario, score, transfer
from research.paths.data import HERE, MAX, PLAN, SLOTS


@pytest.fixture(scope="module")
def kernel(tmp_path_factory):
    if shutil.which(os.environ.get("CXX", "c++")) is None:
        pytest.skip("C++17 compiler unavailable")
    with patch.object(engine, "ROOT", tmp_path_factory.mktemp("paths")):
        engine.compile_engine()
        yield


@pytest.fixture
def games():
    n = 10
    x = np.zeros((2, 4, MAX, 8))
    x[:, :, :n] = [0.9, 0.5, 24.0, 11.0, 5.0, 3.0, 1.0, 9.0]
    q = np.zeros((2, 4, MAX + 1, MAX + 1))
    law = np.ones((n + 1, n + 1))
    np.fill_diagonal(law, 0.0)
    law[-1, -1] = 1.0
    q[:, :, : n + 1, : n + 1] = law / law.sum()
    return dict(
        event=np.array(["game-a", "game-b"]),
        game=np.array([[227.0, -2.0], [236.0, 3.0]]),
        counts=np.array([n] * 4),
        x=x,
        q=q,
    )


def test_path_order_and_trace_reconcile(kernel, games):
    m, b, t = engine.simulate(games, [0, 1], draws=512)
    assert t is None
    assert (m[:, :, 0] > 0).any()
    v, w, _ = engine.simulate(games, [1, 0], draws=7)
    np.testing.assert_array_equal(m[::-1, :7], v)
    np.testing.assert_array_equal(b[::-1, :7], w)
    v, w, t = engine.simulate(games, [0], draws=1, trace=True)
    np.testing.assert_array_equal(v, m[:1, :1])
    np.testing.assert_array_equal(w, b[:1, :1])
    assert t.shape == (48 + 5 * int(v[0, 0, 0]), 15)
    assert (np.diff(t[:, 3:5], axis=0) >= 0).all()
    np.testing.assert_array_equal(t[47, 3:5], v[0, 0, 2:4])
    np.testing.assert_array_equal(t[-1, 3:5], v[0, 0, 4:6])
    assert t[47, 2] == v[0, 0, 1]
    for j in range(2):
        on = t[:, 5 + 5 * j : 10 + 5 * j]
        assert all(len(set(r)) == 5 for r in on)
        np.testing.assert_array_equal(np.bincount(on.ravel(), minlength=SLOTS), w[0, 0, j, :, 0])
        entries = sum(len(set(new) - set(old)) for old, new in zip(on[:-1], on[1:], strict=True))
        assert entries == v[0, 0, 6 + j]


def test_absences_and_reserve_support(kernel, games):
    initial = games["x"].copy()
    overrides = {(0, i): 0 for i in range(10)}
    overrides[1, 3] = 1.0
    m, b, _ = engine.simulate(games, [0], draws=64, overrides=overrides)
    assert (m[:, :, 10] == 5).all()
    assert not b[:, :, 0, :10].any()
    assert (b[:, :, 0, 10:15, 0] == 48 + 5 * m[:, :, 0, None]).all()
    assert (b[:, :, 1, 3, 0] > 0).all()
    np.testing.assert_array_equal(initial, games["x"])
    m = m.copy()
    m[0, 0, 4] += 1
    with pytest.raises(ValueError, match="score mismatch"):
        engine.audit(m, b)


def test_invalid_paths(games):
    with pytest.raises(ValueError, match="invalid request"):
        engine.simulate(games, [0, 1], draws=1, overrides={(0, 1): 0})
    with pytest.raises(ValueError, match="override"):
        engine.record(games, 0, 1, 290, {(1, 10): 0.5})
    games["q"][1, 0, 0, [0, 1]] = games["q"][1, 0, 0, [1, 0]]
    with pytest.raises(ValueError, match="self-pair"):
        engine.record(games, 0, 1, 290)
    games["counts"][0] = MAX + 1
    with pytest.raises(ValueError, match="roster size"):
        engine.record(games, 0, 1, 290)


def test_scenario_players():
    keys = [["A"], ["B", "C"]]
    assert scenario.assignment(keys, [("B", 0), ("C", 0.9)]) == {(1, 0): 0, (1, 1): 0.9}
    for changes in ([("X", 0)], [("A", np.nan)], [("B", 0), ("B", 1)]):
        with pytest.raises(ValueError):
            scenario.assignment(keys, changes)
    with pytest.raises(ValueError):
        scenario.assignment([["A"], ["A"]], [])


def test_future_labels_stay_out_of_weekly_fits():
    cut = 345600 + np.arange(9) * 604800 + 6 * 86400
    ready = cut + 43200
    a = np.zeros((len(cut), 1))
    b = np.ones_like(a)
    y = np.full_like(a, 0.2)
    _, w = score.fit(cut, ready, a, b, y)
    _, delayed = score.fit(cut, ready, a, b, y, 48 * 3600)
    assert w[0] == delayed[1] == 0 and w[1] == delayed[2] == 0.1
    d = dict(
        p=np.full(len(cut), 0.5),
        q=np.full(len(cut), 0.5),
        y=b.ravel().copy(),
        z=b.ravel(),
        cut=cut,
        ready=ready,
        x=np.hstack([b, b, b]),
    )
    base = transfer.learn(d, 0)
    d["y"][4:] = 0
    change = transfer.learn(d, 0)
    for k in ("pooled", "constant", "role", "paths"):
        np.testing.assert_array_equal(base[k][:5], change[k][:5])
        assert base[k][-1] != change[k][-1]


def test_ot_support_and_weights():
    m = np.tile([-20, -9, -1, 5, 11, 21], 2)
    ot = np.repeat([False, True], 6)
    p = np.ones(201)
    p[100] = 0
    p /= p.sum()
    first, second, key = overtime.project(m, ot, p, 0.05)
    assert key == "both"
    for w in (first, second):
        assert w.sum() == pytest.approx(1)
        assert w[ot].sum() == pytest.approx(0.05)
    assert second[m > 0].sum() == pytest.approx(0.5)
    assert second[m <= -15].sum() == pytest.approx(p[:86].sum())
    assert overtime.project(m, ot & False, p, 0.05)[2] == "no_overtime_overlap"
    assert overtime.project(np.sign(m), ot, p, 0.05)[2] == "empty_band"


def test_association_is_smoothed():
    a = np.array([[True, False], [True, False], [False, False]])
    b = np.array([[True, False], [False, True], [True, False]])
    np.testing.assert_allclose(pairs.association(a, b), [np.log(9), -np.log(9), 0], atol=1e-14)


def test_protocol_pins():
    assert checksum(HERE / "plan.md") == PLAN
    assert checksum(HERE / "followup.md") == overtime.FOLLOW
    manifest = json.loads((HERE / "engine.json").read_text())
    assert manifest["data"] == checksum(HERE / "data.json")
    assert manifest["kernel"] == checksum(HERE / "path.cpp")


def test_sports_weekly_cutoffs():
    from research.paths.sports import PROTOCOL, blend

    assert checksum(HERE / "sports.md") == PROTOCOL
    cut = 345600 + 604800 * np.array([0, 0, 1, 2])
    ready = cut + np.array([1, 604801, 1, 1])
    experts = np.tile([[0.4, 0.1, 0.1, 0.4], [0.1, 0.4, 0.4, 0.1]], (4, 1, 1))
    result = blend(cut, ready, experts, np.array([0, 1, 2, 0]))
    np.testing.assert_allclose(result[:2], 0.25)
    np.testing.assert_allclose(result[2], [0.34, 0.16, 0.16, 0.34])
    np.testing.assert_allclose(result[3], [0.16, 0.34, 0.34, 0.16])


def test_standalone_report_escapes_labels_and_toggles():
    from research.paths.report import render

    trace = [[0, 0, 2, 4, 2, *range(5), *range(5)]]
    line = [48, 5, 2, 1, 1, 5, 2, 0]
    roster = [dict(name='<script>"', play=0.7, override=0.0) for _ in range(5)]
    run = dict(trace=trace, mean_box=[[line] * 5] * 2, home_win=0.6, score=[110.0, 108.0])
    page = render(
        dict(
            teams=["A&B", "C"],
            runs=dict(baseline=run, scenario=run),
            rosters=[roster, roster],
            asof="2026-01-01",
            event="X",
            seed=1,
            draws=3,
            win_delta=0.0,
            simulation_se=0.0,
        )
    )
    assert "<script>" not in page and "A&amp;B" in page
    assert page.count('type="radio"') == 2 and page.count("<section id=") == 2
    assert page.count('title="Minute 1 ') == 20
