import numpy as np
import pytest

from research.arena.data import checksum
from research.replication import archive, attribution, sports


def test_calendar_split_is_aligned_to_utc_weeks():
    t = archive.START
    w = 7 * 86400
    at = t + np.array([-1, 0, w - 1, w, 2 * w])
    d = dict(year=np.array([2026] * 4 + [2027]), at=at)
    np.testing.assert_array_equal(archive.eligible(d), [0, 1, 1, 1, 0])
    np.testing.assert_array_equal(sports.split(at), [1, 1, 1, 0, 0])
    with pytest.raises(ValueError, match="weeks"):
        sports.split(at[1:3])


def test_credited_thresholds_do_not_enter_unresolved_subsets():
    p = np.array([0.25, 0.4, 0.6, 0.75, 0.5, 0.12])
    groups = attribution.groups(
        p, np.array([1, 1, 1, 1, 0, 1], bool), np.array([0, 2, 1, 0.2, 3, np.nan]), p < 0.5
    )
    np.testing.assert_array_equal(groups["central"], [1, 1, 1, 1, 0, 0])
    np.testing.assert_array_equal(groups["even"], [0, 1, 1, 0, 0, 0])
    assert groups["unknown"].sum() == 1 and groups["active"].sum() == 2
    assert not (groups["reached"] & groups["active"]).any()


def test_occupation_and_price_reasons_reconcile_including_resume():
    d = dict(
        event=np.arange(5),
        paid=np.ones(5),
        actual=np.ones(5),
        first=np.arange(5) < 2,
        cut=np.zeros(5),
        after=np.array([60, 61, 62, 75, 80]),
    )
    bars = np.full((5, 9, 5), 0.5)
    bars[:, 4, 0] = [0.48, np.nan, 0.51, 0.49, 0.49]
    bars[:, 4, 4] = [1, 1, 1, 0, 1]
    r = attribution.explain(d, bars, np.ones(5, bool), np.zeros(5, int), np.full(5, 0.1))
    first = r["delays"]["1"]
    assert all(x["n"] == 1 for x in first["reasons"].values())
    assert first["matches"] == 1 and first["net"] == pytest.approx(0.49)
    assert r["delays"]["3"]["matches"] == 0


def test_frozen_design():
    assert checksum(archive.HERE / "design.md") == archive.PLAN
    assert checksum(archive.HERE / "attribution.md") == attribution.PLAN
