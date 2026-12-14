from datetime import UTC, datetime, timedelta

import pytest

from statseye.backoff import Backoff

AT = datetime(2026, 1, 2, tzinfo=UTC)
BEFORE = AT - timedelta(days=1)


def test_group_counts_and_cold_start():
    model = Backoff(("na", "move", "stay"), strength=3)
    assert model.forecast([], at=AT) == ((1 / 3, 1 / 3, 1 / 3),)
    model.observe(["a", "b"], "move", issued_at=BEFORE, available_at=AT)
    model.observe(["c", "b"], "na", issued_at=BEFORE, available_at=AT)
    top, section, sub = model.forecast(["a", "b"], at=AT)
    assert top == pytest.approx([0.4, 0.4, 0.2])
    assert section == pytest.approx([0.3, 0.55, 0.15])
    assert sub == pytest.approx([0.225, 0.6625, 0.1125])
    assert model.forecast(["c", "new"], at=AT)[-1] == pytest.approx([0.55, 0.3, 0.15])
    assert model.forecast(["unused", "b"], at=AT)[-1] == top


def test_release_errors_cannot_modify_history():
    model = Backoff(["a", "b"])
    model.observe(["x"], "b", issued_at=BEFORE, available_at=AT)
    expected = model.forecast(["x"], at=AT)
    with pytest.raises(ValueError):
        model.forecast([], at=BEFORE)
    for path, outcome, issued, release in [
        (["x"], "c", BEFORE, AT),
        (["x", ""], "a", BEFORE, AT),
        ("xx", "a", BEFORE, AT),
        (["x"], "a", AT, AT),
        ([], "a", BEFORE, BEFORE + timedelta(seconds=1)),
    ]:
        with pytest.raises(ValueError):
            model.observe(path, outcome, issued_at=issued, available_at=release)
    assert model.forecast(["x"], at=AT) == expected


@pytest.mark.parametrize(
    "names,prior,strength",
    [
        (["t"], 1, 30),
        ("ab", 1, 30),
        (["a", "a"], 1, 30),
        (["a", "b"], float("nan"), 30),
        (["a", "b"], 1, 0),
        (["a", "b"], 1, True),
    ],
)
def test_no_invalid_histograms(names, prior, strength):
    with pytest.raises(ValueError):
        Backoff(names, prior=prior, strength=strength)
