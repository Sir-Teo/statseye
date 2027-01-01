import numpy as np
import pytest

from research.allocation import counts, data, market, minutes, nfl, roles, scenario, transfer
from statseye_lab.allocation import Workload, allocate


@pytest.mark.parametrize("cap", [48, 100])
def test_active_set_matches_public_api(cap):
    rng = np.random.default_rng(2101)
    c = np.repeat(np.arange(150), 15)
    m = rng.uniform(0, cap, len(c))
    p = rng.choice([0.0, 0.05, 0.1, 0.8, 1.0], len(c))
    f = transfer.protect(m, cap)
    f[::11] = 0
    lo = minutes.total(c, p * m * (f == 0))
    hi = lo + minutes.total(c, p * cap * (f > 0))
    target = rng.uniform(lo, hi)
    batch = minutes.reconcile(c, p, m, f, target, cap=cap)
    for i, t in enumerate(target):
        roster = {str(j): Workload(p[j], m[j], cap, f[j]) for j in np.flatnonzero(c == i)}
        expected = [v.conditional for v in allocate(roster, t).values()]
        np.testing.assert_allclose(batch[c == i], expected, atol=1e-10, rtol=0)


def test_stored_tree_split():
    fit = {"bias": 0, "trees": [[[0, 1.0, 1, 2], [-1.0], [1.0]]]}
    values = data.probability(fit, np.array([[1.0], [1.0 + 1e-15]]))
    assert values[0] < 0.5 < values[1]


def test_weekly_gates_block_current_feedback():
    monday = 345600
    cut = np.repeat([monday, monday + 3600, monday + 7 * 86400], 5000)
    ready = cut + 60
    x = np.ones((len(cut), 1))
    y = np.full(len(cut), 215.0)
    np.testing.assert_array_equal(
        minutes.covered(x, y, cut, ready), np.repeat([240, 240, 215], 5000)
    )
    q = np.full(len(cut), 20.0)
    out = roles.regress(x, np.full(len(cut), 35.0), q, cut, ready)
    np.testing.assert_allclose(out, np.repeat([20, 20, 26], 5000))


def test_counterfactual_and_count_saturation():
    base = np.full((4, 9), 10.0)
    p = np.array([1.0, 1.0, 0.5, 0.5])
    a, mu = scenario.override(["a", "b", "c", "d"], p, base, {"a": 0.0, "b": 0.8})
    assert a.tolist() == [0.0, 0.8, 0.5, 0.5]
    assert a @ mu[:, 0] == pytest.approx(p @ base[:, 0])
    np.testing.assert_array_equal(base, 10.0)
    assert np.all(mu[:, 1] <= 15.0)
    np.testing.assert_array_equal(
        counts.scale(base, np.array([0.0, 10.0, 30.0, 48.0]))[:, 1], [5, 10, 15, 15]
    )
    with pytest.raises(ValueError):
        scenario.override(["a", "b", "c", "d"], p, base, {"missing": 1})
    with pytest.raises(ValueError):
        scenario.override(["a", "b", "c", "d"], p, base, dict.fromkeys("abcd", 0.0))


def test_no_current_or_unreleased_roster():
    rows = [(i * 7 * 86400, 2023, str(i), "team", {"a": (20 + i, 0)}) for i in range(3)]
    rows.extend(
        [
            (21 * 86400, 2023, "3", "team", {"b": (90, 0)}),
            (22 * 86400, 2023, "4", "team", {"b": (70, 0)}),
            (28 * 86400, 2023, "5", "team", {"a": (20, 0)}),
        ]
    )
    d = nfl.panel(rows, 0, 48)
    assert d["pid"].tolist() == ["a", "a", "a", "b"]
    assert d["y"].tolist() == [0, 0, 20, 0]
    np.testing.assert_array_equal(d["lags"][0], [-1, -1, -1, 20, 21, 22])
    np.testing.assert_array_equal(d["lags"][0], d["lags"][1])


def test_decisions_do_not_require_fills_or_future_outcomes():
    n = 120
    d = dict(
        cut=np.arange(n) * 86400,
        bars=np.full((n, 89, 2), 0.51),
        pay=np.zeros(n),
        raw=np.full(n, 0.6),
        new=np.full(n, 0.7),
    )
    p, valid = market.decision(d, 79)
    assert valid.sum() == 20
    d["pay"][-1] = 1
    d["bars"][:, 80:] = np.nan
    d["bars"][-2, 79] = np.nan
    q, keep = market.decision(d, 79)
    assert not keep[-2]
    for k, a in p.items():
        np.testing.assert_array_equal(q[k][:-2], a[:-2])


def test_regular_locks_report_infeasibility():
    from research.allocation.regulars import predict

    d = {"club": np.array([0, 0, 1, 1]), "15": np.ones(4)}
    q = {"raw": np.array([35.0, 20.0, 33.0, 30.0]), "learned15": np.array([36.0, 21.0, 20.0, 29.0])}
    p, short = predict(d, q)
    np.testing.assert_array_equal(p["lock"], [35, 22, 33, 30])
    np.testing.assert_array_equal(short, [0, -14])
    np.testing.assert_allclose(minutes.total(d["club"], p["soft"]), [57, 49])
