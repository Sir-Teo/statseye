from datetime import UTC, datetime, timedelta

import pytest

from statseye.observation import ObservationModel

T = datetime(2026, 1, 1, tzinfo=UTC)
D = timedelta(days=1)


def test_shared_release_counts_once_and_missing_group_is_never_a_negative_label():
    m = ObservationModel()
    m.observe(["league"], [(["team"], None)] * 100, observed=False, issued_at=T, available_at=T + D)
    p = m.forecast(["league"], ["team"], at=T + D)
    assert p.coverage[0] == pytest.approx(1 / 3)
    assert p.conditional == (0.5, 0.5)
    assert p.direct[0] == pytest.approx(1 / 102)
    assert p.joint == p.coverage[-1] * 0.5
    m.observe(["league"], [(["team"], True)] * 2, observed=True, issued_at=T, available_at=T + D)
    p = m.forecast([], [], at=T + D)
    assert p.coverage == (0.5,) and p.conditional == (0.75,) and p.joint == 0.375
    with pytest.raises(ValueError):
        m.forecast([], [], at=T)


@pytest.mark.parametrize(
    ("available", "rows"),
    [
        (True, []),
        (False, [([], False)]),
        (True, [([], None)]),
        (True, [([], 1)]),
        (True, [([], False), ([" "], True)]),
        (1, [([], True)]),
    ],
)
def test_invalid_group_is_atomic(available, rows):
    m = ObservationModel()
    before = m.forecast([], [], at=T)
    with pytest.raises(ValueError):
        m.observe([], rows, observed=available, issued_at=T, available_at=T + D)
    assert before == m.forecast([], [], at=T)


def test_past_update_does_not_change_conditional_history():
    m = ObservationModel()
    m.observe([], [([], None)], observed=False, issued_at=T, available_at=T + 2 * D)
    with pytest.raises(ValueError):
        m.observe([], [([], True)], observed=True, issued_at=T, available_at=T + D)
    assert m.forecast([], [], at=T + 2 * D).conditional == (0.5,)
