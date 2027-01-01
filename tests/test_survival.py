import pytest
from hypothesis import given
from hypothesis import strategies as st

from statseye_lab.survival import project_survival


@given(st.lists(st.floats(0, 1), max_size=28))
def test_survival_projection_never_increases_consistent_squared_loss(p):
    levels = range(len(p))
    fit = project_survival(levels, p)
    assert all(a >= b for a, b in zip(fit, fit[1:], strict=False))
    assert sum(fit) == pytest.approx(sum(p))
    assert project_survival(levels, fit) == fit
    for i in range(len(p) + 1):
        old = sum((q - (j < i)) ** 2 for j, q in enumerate(p))
        new = sum((q - (j < i)) ** 2 for j, q in enumerate(fit))
        assert new <= old + 1e-12


def test_pool_unequal_blocks_and_check_alignment():
    assert project_survival([-1, 1, 2, 3], [0.2, 0.4, 0.9, 0.1]) == pytest.approx(
        [0.5, 0.5, 0.5, 0.1]
    )
    for x, p in [
        ([2, 1], [0.9, 0.8]),
        ([1, 1], [0.6, 0.4]),
        ([1, 2], [0.5]),
        ([1], [float("nan")]),
        ([float("inf")], [0.2]),
    ]:
        with pytest.raises(ValueError):
            project_survival(x, p)
