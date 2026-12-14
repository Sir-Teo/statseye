import numpy as np
import pytest

from research.participation.data import LEADS
from research.redistribution.controls import shuffle
from research.redistribution.features import (
    TARGETS,
    anchor,
    context,
    groups,
    observations,
    responses,
    team_features,
    teams,
)
from research.redistribution.fit import LIMITS, rolling
from statseye.learn import ROLE


def test_shots_and_team_opportunity_share_include_unprofiled_teammates():
    a = dict(min=30, team_id="t", pts=20, reb=5, ast=6, fg3m=1, fga=12, fta=5, tov=2)
    b = dict(a, fga=6, fta=0, tov=1)
    box = dict(teams={"t": {"fga": 18}}, players={"a": a, "b": b, "c": dict(a, min=0)})
    result = observations(box)["t"]
    assert set(result) == {"a", "b"}
    np.testing.assert_allclose(result["a"], [30, 20, 5, 6, 1, 31, 12, 16.2, 16.2 / 23.2])
    x, total = context(["a", "d"], [result])
    assert total == pytest.approx(23.2) and not x[0, 1].any()
    assert anchor(np.ones((2, 6)), x, total)[1, 7] == pytest.approx(0.44)
    with pytest.raises(ValueError, match="attempts"):
        observations(dict(box, teams={"t": {"fga": 15}}))


def test_history_is_read_only_before_release_and_resets_by_season():
    def v(m):
        return [m] + [1.0] * (len(TARGETS) - 1)

    raw = {j: {"t": {"a": v(m)}} for j, m in enumerate((10, 100, 30, 50, 20))}
    x = np.zeros((3, len(ROLE)))
    x[:, ROLE.index("home")] = 1
    x[:, ROLE.index("role_min")] = [10, 10, 50]
    d = dict(
        pg=np.array([1, 2, 4]),
        px=x,
        year=np.array([2023, 2023, 2023, 2024, 2024]),
        cut=np.array([0, 2, 3, 100, 120]),
        ready=np.array([1, 4, 5, 110, 130]),
        event=np.array(["a", "b", "c", "d", "e"]),
        pids=np.array(["a"] * 3),
        home=np.array(["t"] * 5),
        away=np.array(["u"] * 5),
    )
    a = list(teams(d, raw))
    raw[1]["t"]["a"] = v(1)
    b = list(teams(d, raw))
    for first, second in zip(a, b, strict=True):
        np.testing.assert_equal(first[5], second[5])
    assert [r[5][:, 0, 0].tolist() for r in a] == [[10.0], [10.0], [50.0]]


def test_pair_effect_only_uses_teammates_and_prior_active_games():
    past = np.zeros((4, 2, len(TARGETS)))
    past[:, :, 0] = [[10, 30], [30, 0], [0, 30], [0, 0]]
    base = np.zeros((2, len(TARGETS)))
    base[:, 0] = [20, 30]
    original = responses(past, base, np.ones(2))
    inactive = responses(past, base, np.zeros(2))
    # The subject historically plays longer when the second player sits.
    assert inactive[0, 0] > 0 > original[0, 0]
    assert inactive[0, 0] == pytest.approx(5 / 3)
    assert original[0, 0] == pytest.approx(-5 / 3)
    np.testing.assert_allclose(original[0], responses(past, base, np.array([0.0, 1.0]))[0])
    past[2:, 1, 0] = 70
    np.testing.assert_allclose(original[0], responses(past, base, np.ones(2))[0])
    np.testing.assert_equal(responses(past[:, :1], base[:1], np.ones(1)), np.zeros((1, 34)))


def test_team_depth_excludes_own_appearance():
    past = np.ones((10, 3, len(TARGETS)))
    base = np.full((3, len(TARGETS)), 10.0)
    base[:, 0] = [30, 20, 10]
    before = team_features(past, base, np.ones(3))
    after = team_features(past, base, np.array([0.0, 1.0, 1.0]))
    np.testing.assert_allclose(before[0], after[0])
    assert before[1, 0] == 180 and after[1, 0] == 210


def test_shuffle_never_borrows_own_value_and_preserves_totals():
    for n in (1, 2, 3, 14):
        ids = shuffle(n, np.random.default_rng(3))
        np.testing.assert_equal(np.diag(ids), np.arange(n))
        np.testing.assert_equal(np.sort(ids, axis=1), np.tile(np.arange(n), (n, 1)))
        if n > 2:
            assert (ids == np.arange(n)).sum() == n
        past = np.ones((5, n, 9))
        np.testing.assert_allclose(responses(past, np.ones((n, 9)), np.ones(n), control=ids), 0)


def test_weekly_forecasts_do_not_use_future_or_nonparticipant_results():
    t = np.array([1000.0, 1000.0, 1000.0, 604800.0, 1209600.0])
    release = t + 100
    release[1] = 800000.0
    x = np.zeros((len(t), 1))
    baseline = np.full((len(t), len(TARGETS)), 10.0)
    baseline[:, -1] = 0.15
    y = baseline + 10
    y[2] = 0.0

    def model():
        return rolling(t, release, x, baseline, y, minimum=1)

    a, log = model()
    assert [k["train"] for k in log] == [0, 1, 3]
    np.testing.assert_allclose(a[3] - baseline[3], LIMITS)
    y[1] = 1
    y[2, 1:] = 1e6
    b, _ = model()
    np.testing.assert_array_equal(a[:4], b[:4])
    assert not np.array_equal(a[4], b[4])
    y[-1] = 2e6
    np.testing.assert_equal(model()[0], b)
    with pytest.raises(ValueError, match="clock"):
        rolling(t, t, x, baseline, y)


def test_reporting_cohorts_exclude_changed_own_listing():
    paths = np.zeros((len(LEADS), 4, 23))
    paths[LEADS.index(30), :, 6] = [10, 0, 11, 9]
    paths[LEADS.index(90), :, 6] = [0, 10, 0, 0]
    paths[LEADS.index(30), 2, 1] = 1
    d = dict(
        px=np.zeros((4, len(ROLE))),
        pg=np.arange(4),
        paths=paths,
        **{k: np.arange(4) for k in ("year", "event", "cut", "ready", "pids")},
    )
    masks = groups(d)
    assert masks["changed"].tolist() == [True, True, False, False]
    assert masks["lost"].sum() == masks["returned"].sum() == 1
