import numpy as np
import pytest
from scipy.special import expit

from research.arena.followup import portable
from research.arena.players import boost
from research.arena.rotation import raw
from research.participation.counts import mixture
from research.participation.data import COLS, LEADS, REPORT, at, snapshot, team_history
from research.participation.fit import memory, roster, variants
from research.participation.spillover import clear, loss, reweight
from statseye.learn import ROLE


def test_report_cutoff_and_team_filter():
    rows = [
        (
            10,
            {
                "a": dict(team_id="x", status="Questionable", reason="Injury"),
                "b": dict(team_id="y", status="Out"),
            },
        ),
        (20, {"a": dict(team_id="x", status="Out")}),
    ]

    def view(t):
        return snapshot(
            at(rows, t), "x", ["a", "b"], np.array([20.0, 10.0]), np.array([8.0, 3.0]), t
        )

    assert not view(9).any()
    z = view(10)
    assert z[0, REPORT.index("questionable")] == 1
    assert z[:, REPORT.index("other_minutes")].tolist() == [0, 10]
    assert z[1, REPORT.index("other_points")] == 4
    assert view(20)[0, len(COLS) + 5] == 1
    rows[-1][1]["a"]["status"] = "Available"
    np.testing.assert_array_equal(z, view(10))
    with pytest.raises(ValueError, match="future"):
        snapshot(rows, "x", ["a"], np.ones(1), np.ones(1), 10)


def test_team_games_include_absences_and_streak():
    past = [({"a": (21, 9)}, {}), ({}, {"a": "Out"}), ({"b": (22, 3)}, {})]
    h = team_history(["a", "b"], past)
    np.testing.assert_allclose(h[0, :5], [7, 3, -2, 1, 1])
    assert h[0, 10] == 1 and h[0, 8] == pytest.approx(1 / 3)
    assert h[1, 2] == 1


def test_depth_is_leave_one_out_and_team_local():
    x = np.zeros((3, len(ROLE)))
    x[:, ROLE.index("fraction")] = 1
    x[:, ROLE.index("role_min")] = [25, 17, 20]
    x[:, ROLE.index("min_10")] = [30, 20, 25]

    def generate():
        return roster(x, np.zeros((3, 16)), np.zeros((3, len(COLS) + 14)), np.array([0, 0, 1]))

    a = generate()
    x[1, ROLE.index("out")] = 1
    b = generate()
    np.testing.assert_array_equal(a[:, -9], [20, 30, 0])
    np.testing.assert_array_equal(b[:, -9], [0, 30, 0])
    np.testing.assert_array_equal(a[1:, -9:], b[1:, -9:])


def test_outage_strips_all_report_fields_only():
    x = np.ones((1, len(ROLE)))
    paths = np.full((len(LEADS), 1, len(COLS) + 14), 2.0)
    options = {name: (v, path) for name, v, path in variants(dict(px=x, paths=paths))}
    assert not options["outage"][0][:, COLS].any()
    assert not options["outage"][1].any()
    assert options["outage"][0][0, ROLE.index("min_10")] == 1
    assert (options["90"][0][:, COLS] == 2).all()
    np.testing.assert_array_equal(options["30"][0], x)


@pytest.mark.parametrize("weekly", [True, False])
def test_residual_update_only_after_release(weekly):
    n = 105
    cut = np.repeat([1000, 700000, 1600000], n)
    release = cut + 100
    release[n - 1] = 1000000
    d = dict(
        pg=np.arange(3 * n),
        cut=cut,
        ready=release,
        py=np.zeros((3 * n, 1)),
        px=np.zeros((3 * n, len(ROLE))),
        home=np.zeros(3 * n),
        away=np.ones(3 * n),
        pids=np.tile(np.arange(n), 3),
    )
    p = np.full(3 * n, 0.5)
    d["py"][: 2 * n : 2] = 1
    a = memory(d, p, weekly=weekly)
    d["py"][n - 1] = 0
    d["py"][2 * n :] = 1
    b = memory(d, p, weekly=weekly)
    np.testing.assert_equal(a[: 2 * n], b[: 2 * n])
    assert not np.array_equal(a[2 * n :], b[2 * n :])
    d["py"][2 * n :] = 0
    np.testing.assert_equal(memory(d, p, weekly=weekly), b)


def test_portable_classifier_against_training_runtime():
    rng = np.random.default_rng(15)
    x = rng.normal(size=(600, 4))
    model = boost(True).fit(x, x[:, 0] > x[:, 1])
    forest = portable(model)
    z = rng.normal(size=(50, 4))
    np.testing.assert_allclose(
        expit([raw(forest, row) for row in z]), model.predict_proba(z)[:, 1], atol=1e-12
    )


def test_clearing_retains_context_and_zeros_only_personal_news():
    start = len(ROLE) + 19
    z = np.ones((1, start + 23))
    out = clear(z, start)
    assert out[0, ROLE.index("available")] == 1 and not out[0, ROLE.index("out")]
    assert out[0, ROLE.index("other_minutes")] == 1
    assert out[0, start : start + 3].all() and not out[0, start + 3 : start + 14].any()
    assert out[0, -9:].all() and z.all()
    assert loss("Questionable", 0.4, 0.8) == 0.5
    assert loss("Out", 0.1, 0.01) == 0
    assert loss("Out", 0.025, 0) == 0.5
    assert loss("Available", 0.2, 0.9) == 0


def test_counterfactual_absence_excludes_own_role():
    x = np.zeros((3, len(ROLE)))
    x[:, ROLE.index("role_min")] = [35, 12, 20]
    out = reweight(x[0], "a", dict(a=1, b=1, c=0.5), dict(a=0, b=1, c=2), dict(a=25, b=3, c=8), x)
    assert out[ROLE.index("other_minutes")] == 22
    assert out[ROLE.index("other_max")] == 12
    assert out[ROLE.index("other_points")] == 7
    assert x[0, ROLE.index("other_minutes")] == 0


def test_zero_inclusive_distribution_keeps_active_zeros():
    pmf = np.tile([0.25, 0.75], (3, 1))
    np.testing.assert_equal(
        mixture(pmf, np.array([0.0, 0.5, 1.0])), [[1, 0], [0.625, 0.375], [0.25, 0.75]]
    )
    with pytest.raises(ValueError):
        mixture(pmf, np.array([1.0, 0.8, 1.1]))
