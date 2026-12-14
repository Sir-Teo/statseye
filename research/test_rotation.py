import numpy as np

from research.rotation.forecast import fit_weights, inputs
from statseye.learn import ROLE


def test_budget_is_per_team_and_game_and_excludes_self():
    x = np.zeros((5, len(ROLE)))
    x[:, ROLE.index("home")] = [1, 1, 0, 0, 1]
    x[:, ROLE.index("fraction")] = 1
    d = dict(pg=np.array([0, 0, 0, 0, 1]), px=x)
    means = np.full((5, 6), 10.0)
    flags = np.zeros((5, 4))
    ref = inputs(d, means, flags)
    x[1, ROLE.index("out")] = 1
    other = inputs(d, means, flags)
    j = len(ROLE) + 6 + 4 + 5 + 1
    np.testing.assert_equal(ref[:, j], [220, 220, 220, 220, 230])
    assert other[0, j] == 230 and other[1, j] == 220
    np.testing.assert_equal(ref[2:], other[2:])


def test_blend_segment_or_anchor():
    a = np.array([[1.0, 1.0, 1.0, 1.0], [1.0, 0.0, 0.0, 0.0]])
    b = np.array([[1.0, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 1.0]])
    y = np.array([[1.0, 0.2, 1.0, -1.0], [1.0, 0.4, 1.0, -1.0]])
    w = fit_weights(y, a, b)
    np.testing.assert_allclose(w, [[1, 0], [0.2, 0.4], [0.5, 0.5], [0, 0]])


def test_exported_trees_match_numeric_predictor():
    from research.rotation.export import forest, tree_data
    from research.rotation.forecast import estimator

    rng = np.random.default_rng(41)
    x = rng.standard_normal((600, 5))
    model = estimator().fit(x, x[:, 0] ** 2 + np.sin(x[:, 3]))
    params = dict(intercept=np.full(6, model._baseline_prediction.item()))
    for j in range(6):
        params[f"tree{j}"], params[f"start{j}"] = tree_data(model)
    values = rng.standard_normal((60, 5))
    np.testing.assert_allclose(
        forest(values, params), np.tile(model.predict(values)[:, None], (1, 6)), atol=1e-12
    )


def test_pilot_matching_clocks_and_identity():
    from datetime import timedelta
    from types import SimpleNamespace

    import pytest

    from research.rotation.pilot import admissible, match
    from statseye.core import canonical, digest, instant, stamp

    tip = instant("2026-12-15T00:00:00Z")
    deadline = tip - timedelta(minutes=30)
    s = SimpleNamespace(
        data=dict(starts_at=stamp(tip), participants=["A", "B"], status="scheduled")
    )
    row = dict(
        event="e",
        starts=stamp(tip),
        teams=["A", "B"],
        watermark=3,
        snapshot="a",
        cutoff=stamp(deadline - timedelta(seconds=178)),
        finished=stamp(deadline - timedelta(seconds=175)),
    )
    assert admissible(row, s, deadline)
    assert not admissible(row, s, deadline + timedelta(microseconds=1))
    assert not admissible(dict(row, teams=["B", "A"]), s, deadline)
    valid = dict(width=0.01, published=deadline.timestamp() - 120, expires=stamp(tip))
    lines = [
        valid,
        dict(valid, width=0.02),
        dict(valid, published=deadline.timestamp() - 121),
        dict(valid, expires=stamp(deadline)),
    ]
    item = dict(
        row,
        model="m",
        trial="t",
        decision=digest(canonical(row)),
        lines=lines,
        finished=stamp(deadline),
    )
    assert match(item, row, deadline, "m", "t") == [valid]
    assert match(item, dict(row, watermark=4), deadline, "m", "t") is None
    with pytest.raises(ValueError):
        match(dict(item, finished=stamp(deadline + timedelta(seconds=1))), row, deadline, "m", "t")
    with pytest.raises(ValueError):
        match(item, row, deadline, "other", "t")


def test_first_qualifying_book_is_binding():
    import pytest

    from research.rotation.grade import delayed
    from statseye.core import instant

    at = instant("2026-12-14T23:30:00Z")
    t = at.timestamp()
    line = dict(pid="p", key="k", threshold=20, stat="pts")
    valid = {"k": ["p", 19.5, 0.6, 0.41]}
    tape = {
        "pts": [
            (t + 64, t + 63, t + 95, {}),
            (t + 75, t + 74, t + 95, valid),
            (t + 190, t + 187, t + 240, valid),
        ]
    }
    v = delayed([line], tape, at)
    assert np.isnan(v[0, 0]).all() and np.isnan(v[0, 2]).all()
    np.testing.assert_allclose(v[0, 1], [0.6, 0.41])
    with pytest.raises(ValueError):
        delayed([dict(line, threshold=21)], tape, at)
