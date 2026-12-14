"""Small artificial histories exercise visibility, identities and the frozen scorer."""

import numpy as np
import pytest

from research.memory.data import DAY, history
from research.memory.export import INPUTS, State, predict, rates
from research.memory.personal import innovations
from research.memory.robust import missing
from research.memory.snaps import signals


def test_history_parallel_games_and_late_boxes():
    cut = np.array([6, 2, 2, 4, 6, 9])
    release = np.array([9, 6, 5, 8, 7, 11])
    identities = np.array(["A", "A", "B", "A", "A", "A"])
    x = np.arange(6.0)[:, None] + 1
    h = history(identities, cut, release, cut + 1, x, np.ones_like(x), [2])
    np.testing.assert_array_equal(h.rate()[:5, 0, 0], [2, 0, 0, 0, 2])
    assert h.exposure[0, 0, 0] == pytest.approx(0.5**1.5)
    assert h.numerator[5, 0, 0] == pytest.approx((1 + 5) * 0.5 + 2 * 0.125 + 4 * 0.25)


def test_missing_boxes_chosen_by_game_identity():
    events = np.array([f"ev-{i}" for i in range(100)])
    chosen = missing(events)
    assert chosen.any() and not chosen.all()
    np.testing.assert_array_equal(missing(np.repeat(events[::-1], 3)), np.repeat(chosen[::-1], 3))


def test_nfl_history_does_not_see_current_unit_volume():
    cut = np.arange(4) * DAY
    d = dict(
        cut=cut,
        ready=cut + 2 * DAY,
        volume=np.full(4, 660),
        y=np.array([33, 0, 1, 2]),
        p=np.full(4, 0.7),
        m=np.full(4, 30),
        pid=np.array(["1"] * 4),
        team=np.array(["A", "A", "B", "A"]),
    )
    x = signals(d)
    np.testing.assert_array_equal(x[0], x[1])
    assert x[2, 0] != x[0, 0]
    assert x[2, 18] == x[0, 18]
    d["volume"][1] = 111
    y = signals(d)
    np.testing.assert_array_equal(y[:3], x[:3])
    assert (x[3] != y[3]).any()


def roster():
    cut = np.array([0, 0, 2 * DAY, 2 * DAY])
    y = np.zeros((4, 9))
    y[0, :2] = [20, 12]
    v = np.zeros((4, 16))
    v[0, [0, 1, 5, 7]] = [20, 12, 6, 6]
    base = np.full((4, 9), 2.0)
    base[:, 0] = 30
    base[:, 1] = 10
    base[:, 8] = 0.1
    d = dict(
        pid=np.array(["100", "200", "100", "300"]),
        team=np.array(["A", "A", "A", "A"]),
        cut=cut,
        ready=cut + 45000,
        y=y,
        base=base,
        status15=np.zeros((4, 5)),
    )
    d.update({"30": np.ones(4), "15": np.ones(4)})
    return d, base, v


def test_personal_estimate_is_centered_on_todays_minutes():
    d, base, _ = roster()
    row = innovations(d, base, d["pid"], 0)
    assert not row[[0, 1, 3]].any()
    weight = 0.5 ** ((2 * DAY - 900) / (8 * DAY))
    assert row[2, 0] == pytest.approx(-10 * weight / (5 + weight))
    assert row[2, 1] == pytest.approx((12 * 30 - 20 * 10) * weight / (120 + 20 * weight))


def test_export_rejects_leaks_and_duplicate_updates():
    d, base, v = roster()
    history = State(d, base, v)
    for bad in ([0, 0], [2], [-1]):
        with pytest.raises(ValueError):
            history.snapshot(DAY, np.array(bad))
    a = history.snapshot(DAY, np.array([0, 1]))
    assert "300" not in a["rate_keys"]
    with pytest.raises(ValueError):
        history.snapshot(3 * DAY, np.array([1]))
    with pytest.raises(ValueError):
        history.snapshot(DAY - 1, np.array([], int))
    key = np.array(["100", "300"])
    first = rates(a, "rate", key, DAY)
    assert not first.exposure[1].any()
    np.testing.assert_allclose(
        rates(a, "rate", key, 9 * DAY).numerator[:, 0], first.numerator[:, 0] / 2
    )
    with pytest.raises(ValueError):
        rates(a, "rate", key, DAY - 1)


def test_frozen_scorer_uses_pregame_fields_only():
    d, base, v = roster()
    a = State(d, base, v).snapshot(DAY, np.array([0, 1]))
    a.update(beta=np.zeros((128, 9)), bias=np.arange(9.0))
    row = {k: d[k][2:].copy() for k in INPUTS}
    pred = predict(a, row, base[2:], 2 * DAY)
    np.testing.assert_allclose(pred[:, 0], 30)
    np.testing.assert_allclose(pred[:, 1], 11)
    row["pid"][1] = row["pid"][0]
    with pytest.raises(ValueError):
        predict(a, row, base[2:], 2 * DAY)
