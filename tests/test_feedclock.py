from dataclasses import FrozenInstanceError

import pytest
from hypothesis import given
from hypothesis import strategies as st

from statseye.feedclock import FeedClock


def test_waits_for_entire_prefix_never_resurrects_stale_revisions():
    seq = [2, 10, 10, 3, None, 20]
    clock = FeedClock(seq)
    seq.clear()
    assert clock.released == (2, 10, 10, 10)
    assert clock.as_of(2) is None
    assert clock.as_of(11, lag=1) == 0
    assert clock.as_of(11, max_age=8) == 3
    assert clock.as_of(11, max_age=7) is None
    assert clock.as_of(21) == 3
    assert FeedClock([]).as_of(100) is None
    with pytest.raises(FrozenInstanceError):
        clock.stamps = (0,)


@pytest.mark.parametrize("bad", [True, float("nan"), float("inf"), "0"])
def test_rejects_invalid_inputs(bad):
    with pytest.raises(ValueError):
        FeedClock([bad])
    with pytest.raises(ValueError):
        FeedClock([]).as_of(bad)
    for key in ("max_age", "lag"):
        for v in (bad, -1):
            with pytest.raises(ValueError):
                FeedClock([]).as_of(10, **{key: v})


@given(
    st.lists(st.one_of(st.none(), st.integers(-10, 10))),
    st.integers(-10, 20),
    st.integers(0, 5),
    st.integers(0, 20),
)
def test_matches_sequential_replay(stamps, deadline, lag, age):
    expected = None
    for i, stamp in enumerate(stamps):
        if stamp is None or stamp >= deadline - lag:
            break
        expected = i if deadline - stamp <= age else None
    assert FeedClock(stamps).as_of(deadline, lag=lag, max_age=age) == expected
