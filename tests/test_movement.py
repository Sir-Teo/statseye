from datetime import UTC, datetime, timedelta

import pytest

from statseye_lab.movement import Movement

T = datetime(2025, 1, 1, tzinfo=UTC)
DAY = timedelta(days=1)


def test_late_pair_decays_from_start_and_sign_reverses():
    history = Movement(half_life=DAY, prior=1)
    assert history.difference("a", "b", cutoff=T) == 0
    history.observe("a", "b", [0.5, 0.5], [0.4, 0.6], started_at=T, available_at=T + DAY)
    assert history.difference("a", "b", cutoff=T + DAY) == pytest.approx(0.2 / 1.5)
    history.observe("c", "a", [0.5, 0.5], [0.6, 0.4], started_at=T - DAY, available_at=T + DAY)
    assert history.difference("a", "x", cutoff=T + DAY) == pytest.approx(0.15 / 1.75)
    assert history.difference("x", "a", cutoff=T + 2 * DAY) == pytest.approx(-0.075 / 1.375)
    with pytest.raises(ValueError, match="cutoff"):
        history.difference("other", "x", cutoff=T)
    with pytest.raises(ValueError, match="cutoff"):
        history.observe("c", "b", [0.5, 0.5], [0.5, 0.5], started_at=T, available_at=T)


def test_draw_and_input_validation():
    m = Movement()
    m.observe("a", "b", [0.3, 0.3, 0.4], [0.2, 0.4, 0.4], started_at=T, available_at=T)
    for p, q in [
        ([0, 1], [1, 0]),
        ([1, 1, 1], [0, 0, 1]),
        ([0, 1, 0], None),
        ([0, 1, 0], [0, 1]),
        ([0, 1, 0], [0, 1, float("nan")]),
    ]:
        with pytest.raises(ValueError):
            m.observe("a", "b", p, q, started_at=T, available_at=T)
    for key in ["", "a"]:
        with pytest.raises(ValueError):
            m.difference("a", key, cutoff=T)
    with pytest.raises(ValueError):
        m.observe("a", "b", [0, 1, 0], [0, 1, 0], started_at=T, available_at=T - DAY)
    assert m.difference("a", "b", cutoff=T) == pytest.approx(0.04)
    for kw in (dict(prior=0), dict(prior=True), dict(half_life=-DAY)):
        with pytest.raises(ValueError):
            Movement(**kw)


def test_projection_ages_without_admitting_later_prices():
    m = Movement(half_life=DAY, prior=1)
    m.observe("a", "b", [0.5, 0.5], [0.4, 0.6], started_at=T, available_at=T + DAY)
    with pytest.raises(ValueError, match="cutoff"):
        m.difference("a", "b", cutoff=T, project_to=T + 2 * DAY)
    with pytest.raises(ValueError, match="projection"):
        m.difference("a", "b", cutoff=T + DAY, project_to=T)
    assert m.difference("a", "b", cutoff=T + DAY, project_to=T + 2 * DAY) == pytest.approx(
        0.1 / 1.25
    )
