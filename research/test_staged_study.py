import numpy as np

from research.arena.data import checksum
from research.stages import efficiency, study


def test_eligibility_retains_all_starts():
    later = np.array([[0.51, 0.5], [0.52, 0.49], [0.46, 0.55], [np.nan, np.nan], [0.65, 0.51]])
    a = study.prepare(np.tile([0.51, 0.5], (5, 1)), later, np.zeros(5), np.zeros(5), np.ones(5))
    np.testing.assert_array_equal(a["y"], [1, 3, 2, 0, 0])
    np.testing.assert_array_equal(study.contexts(a), np.tile([1, 1, 0, 0], (5, 1)))


def test_condition_on_possible_workloads_only():
    week = np.arange(6)
    p = np.full((6, 3), 1 / 3)
    rate = np.full(6, 0.5)
    a = np.array([1, 2, 0, 1, 2, 2])
    b = np.array([1, 0, 0, 1, 1, 0])

    def forecast(a, b):
        return efficiency.predict(p, p, rate, week, week + 2, a, b)

    orig = forecast(a, b)
    later = forecast(np.where(week >= 2, 2, a), np.where(week >= 2, 2, b))
    for k in ("offset", "workload"):
        np.testing.assert_array_equal(orig[k][:4], later[k][:4])
        assert (orig[k][4:] != later[k][4:]).any()
    assert np.all(orig["offset"].std(1) < 1e-12)
    assert orig["workload"][-1].std() > 0


def test_plans_are_pinned():
    assert checksum(study.HERE / "plan.md") == study.PLAN
    assert checksum(study.HERE / "efficiency.md") == efficiency.PLAN
