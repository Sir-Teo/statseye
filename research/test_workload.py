import numpy as np
import pytest

from research.arena.data import checksum
from research.workload import calendar, history, predict


def test_rounding_and_support():
    np.testing.assert_array_equal(
        calendar.group(np.array([0, 1, 2, 5, 6, 141, 142, 144, 192])),
        [0, 0, 1, 1, 2, 35, 36, 36, 36],
    )


def test_per_player_club_history_respects_release_and_season():
    w = 7 * 86400
    at = calendar.START + np.arange(6) * w
    d = {k: np.ones(6) for k in history.BASE}
    d.update(at=at, year=[2026] * 5 + [2027], team=list("aaabaa"), pid=[1] * 6)
    ready = at + np.array([w, w + 1, 3 * w, 1, 1, 1])
    h = history.previous(d, np.zeros((6, 10)), np.arange(6) * 2, ready)
    np.testing.assert_array_equal(h[:, 0], [0, 1, 1, 0, 2, 0])
    assert h[4, -2] == 2
    after = history.previous(d, np.zeros((6, 10)), np.array([0, 2, 100, 100, 100, 100]), ready)
    np.testing.assert_array_equal(h, after)


def test_substitutions_and_first_half_only():
    entry = dict(
        type=dict(text="Substitution"),
        period=dict(number=2),
        clock=dict(displayValue="2:00"),
        participants=[dict(athlete=dict(id=k)) for k in ("a", "b")],
        text="A enters the game for B",
    )
    sub = history.timing([entry])
    assert sub["b"] == [(22, 2, -1)]
    assert history.cues(sub["a"], 0, 2, 1)[7] == 2
    with pytest.raises(ValueError, match="late play"):
        history.timing([dict(entry, period=dict(number=3))])


def test_teammates_exclude_self_and_other_games():
    d = dict(
        event=[1, 1, 1, 2],
        team=list("aaba"),
        prior_minutes=np.arange(4) + 12,
        minutes=np.arange(4),
        foul=np.arange(4) + 2,
        finish=np.ones(4),
    )
    x = history.teammate(d)
    np.testing.assert_array_equal(x[:, 2], [13, 0, 0, 0])
    np.testing.assert_array_equal(x[:, 0], [1, 1, 0, 0])


def test_bounded_tilt_and_plans():
    p = np.ones((3, 37)) / 37
    q = predict.mean_shift(p, np.array([100, 18, -20]))
    np.testing.assert_allclose(q @ np.arange(37), [21, 18, 15])
    assert checksum(calendar.HERE / "plan.md") == calendar.PLAN
    assert checksum(calendar.HERE / "predict.md") == history.PLAN
