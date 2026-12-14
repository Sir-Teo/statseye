import os
import shutil

import numpy as np
import pytest

from research.arena.data import checksum
from research.endgame import context, data, pregame, sampler, soccer
from research.paths import engine
from statseye.finish import Finish


def test_integration_comeback_direction_and_conservation():
    # An initial home lead of 3 is always erased in these observed segments.
    f = Finish(48, 12, prior=0.01, reflect=False)
    f.update([3] * 50, [0] * 50, [3] * 50)
    extra = np.zeros(201)
    extra[105] = 1
    final, prob, tie = pregame.integrate(f, np.array([3.0]), 0.01, extra, True)
    joint = f.joint([3])[0]
    h, a = np.indices(joint.shape)
    expected = joint[3 + h == a].sum()
    assert tie[0] == pytest.approx(expected)
    assert tie[0] > 0.99
    assert final[0, 100] == 0
    assert final[0, 105] >= tie[0]
    assert final[0] @ prob[0] == pytest.approx(tie[0])


def test_clock_boundary_ignores_later_plays_and_unfinished_events():
    prior = [(3, 0, 1, 2), (4, 6001, -1, 3), (4, 8000, 1, 2)]
    later = [(4, 6000, 1, 2), (4, 0, -1, 2), (5, 8000, 1, 3)]
    assert context.prefix(prior + later, 60) == context.prefix(prior, 60) == (1, -1)
    assert context.prefix(prior + [(4, 6001, 1, 0)], 60) == (1, 0)
    assert context.prefix(prior[::-1], 60) == (1, -1)


def test_previous_side_reflection_and_fallback():
    c = context.Context()
    c.update(*(np.array(v) for v in ([1, 1, 1], [1, 1, 1], [0, 0, 1], [2, 2, 2])))
    result = c.predict(np.array([1, -1, 1]), np.array([1, -1, 0]))
    m, t = result["previous"]
    np.testing.assert_allclose(m[0], m[1, ::-1])
    np.testing.assert_allclose(t[0], t[1])
    np.testing.assert_allclose(m[2], result["lead"][0][2])
    assert not np.allclose(m[0], m[2])
    np.testing.assert_allclose(t.sum(1), 1)


def test_history_releases_and_paired_trace(tmp_path, monkeypatch):
    if shutil.which(os.environ.get("CXX", "c++")) is None:
        pytest.skip("requires C++17")
    seq = np.zeros((3, 64, 5), np.uint8)
    seq[:, 0] = [0, 0, 2, 2, 0]
    seq[:, 1] = [1, 1, 3, 3, 1]
    d = dict(
        valid=np.array([True, False, True]),
        ready=np.array([10, 12, 20]),
        lead=np.zeros((3, 3), int),
        lengths=np.full(3, 2),
        seq=seq,
    )
    bank = sampler.history(d, 19)
    assert len(bank) == 1 and len(sampler.history(d, 20)) == 2
    with pytest.raises(ValueError):
        sampler.history(d, 20, lag=1)
    monkeypatch.setattr(sampler, "ROOT", tmp_path)
    monkeypatch.setattr(engine, "ROOT", tmp_path)
    sampler.compile_sampler()
    engine.compile_engine()
    x = np.zeros((2, 2, 20, 8))
    x[:, :, :5] = [1.0, 1.0, 48.0, 20.0, 6.0, 5.0, 1.0, 15.0]
    q = np.zeros((2, 2, 21, 21))
    q[:, :, 5, 5] = 1
    game = dict(counts=np.array([5, 5]), event=["example"], game=np.array([[225.0, 2.0]]), x=x, q=q)
    p, b, t = engine.simulate(game, [0], draws=1, trace=True)
    old, box, trace = sampler.simulate(game, [0], bank, draws=1, trace=True, replace=False)
    for a, v in zip((p, b, t), (old, box, trace), strict=True):
        np.testing.assert_array_equal(a, v)
    m, box, trace = sampler.simulate(game, [0], bank, draws=1, trace=True)
    np.testing.assert_array_equal(trace[:46], t[:46])
    np.testing.assert_array_equal(trace[-1, 3:5], m[0, 0, 4:6])
    assert (trace[47, 3:5] - trace[45, 3:5]).sum() == 5
    m, b, _ = sampler.simulate(game, [0], bank, draws=250, overrides={(1, 1): 0.0})
    assert not b[:, :, 1, 1].any()
    bank[0, 1] = 0
    with pytest.raises(RuntimeError, match="length"):
        sampler.simulate(game, [0], bank, draws=1)


def test_second_half_scoring():
    mu = np.array([[1, 1], [1, 2.0]])
    p = soccer.poisson_table(mu)
    stats = soccer.scores(np.zeros((2, 2, 2), int), p)
    np.testing.assert_allclose(stats["exact"], [2, 3], atol=1e-12)
    np.testing.assert_allclose(np.exp(-stats["result"]), np.trace(p, axis1=1, axis2=2))
    assert np.isfinite(stats["total"]).all()


def test_protocol_hashes():
    assert data.PLAN == checksum(data.HERE / "plan.md")
    assert context.DESIGN == checksum(data.HERE / "context.md")
    assert soccer.DESIGN == checksum(data.HERE / "soccer.md")


def test_explorer_symmetry_dates_and_all_controls():
    from research.endgame.explorer import ASOF, build

    d = dict(
        valid=np.array([True, True, True]),
        ready=np.array([ASOF, ASOF - 20, ASOF + 1]),
        last=np.ones((3, 3, 2), int),
    )
    lead = np.array([[1, 2, 3], [0, 0, 1], [0, 4, 5]])
    side = np.ones_like(lead)
    result = build(d, lead, side)
    assert result["games"] == 2 and len(result["rows"]) == 369
    for k, v in result["rows"].items():
        t, m, s = map(int, k.split("/"))
        other = result["rows"][f"{t}/{-m}/{-s}"]
        np.testing.assert_allclose(v["state"], other["state"][::-1], atol=1e-12)
        np.testing.assert_allclose(v["hist"], other["hist"][::-1], atol=1e-12)
        assert v["points"] == pytest.approx(other["points"])
