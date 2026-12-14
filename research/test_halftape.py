import json

import numpy as np
import pytest

from research.arena.data import checksum
from research.halftape import archive, grade
from research.passive.tape import SECOND


def decision(rows, side=0, until=122):
    a = np.array([(round(t * SECOND), *rest) for t, *rest in rows], int).reshape(-1, 4)
    return grade.match(a, side, 4500, 4400, 1, until)


def test_first_trade_has_strict_clock_and_all_tied_prices():
    assert not any(decision([]))
    assert not decision([(1, 4200, 100, 0), (61, 4500, 100, 0)])[0]
    assert not decision([(2, 4200, 100, 0)], until=2)[0]
    assert decision([(1.000001, 4500, 80, 0), (1.000001, 4400, 20, 0)])[0]
    assert not decision([(3, 4500, 100, 0), (3, 4501, 1, 0), (4, 4200, 300, 0)])[0]
    assert not decision([(3, 4500, 99, 0), (4, 4500, 100, 0)])[0]
    assert decision([(2, 2000, 300, 0), (3, 5500, 100, 1)], 1)[0]


def test_queue_and_sweeps_have_distinct_sides_and_censoring():
    assert decision([(2, 4400, 1100, 1)]) == [False, True, True, False, False]
    assert decision([(3, 4400, 10099, 1), (120, 4399, 1, 1)])[3:] == [True, False]
    assert decision([(120.999, 5601, 100, 0)], 1) == [False, True, True, True, True]
    assert not any(decision([(121, 4300, 100, 1), (121.5, 4200, 100, 1)]))
    assert not any(decision([(3, 4401, 100, 1)]))


def test_volume_boundaries_and_partial_prices():
    bars = np.zeros((9, 5))
    bars[4:9, 4] = [np.nan, 1.15, 0, 0.5, 0]
    a = np.array([[60 * SECOND, 3000, 115, 0], [300 * SECOND, 3000, 10, 0]])
    np.testing.assert_array_equal(archive.verify(a, bars), [0, 0, 0, -50, 0])


def test_missing_is_zero_and_official_payout_includes_fractional_label():
    d = dict(
        paid=np.array([0.0, 0.5, 1.0]),
        actual=np.array([0, 1, 1]),
        event=np.array([0, 0, 1]),
        first=np.array([True, True, False]),
    )
    keep = np.array([True, True, True])
    result = grade.settle(
        d, np.array([1, 1, 1]), np.array([True, True, False]), np.array([0.455, 0.43, 0.5]), 0.07
    )
    np.testing.assert_allclose(result[2], [0.52, 0.05, 0])
    s = grade.summary(d, keep, result)
    assert s["signals"] == 3 and s["matches"] == 2 and s["conflicts"] == 1
    assert s["net"] == pytest.approx(0.57) and s["without_best"] == 0


def test_protocol_pin():
    assert archive.PLAN == checksum(archive.HERE / "plan.md")
    for name in ("recent", "earlier"):
        folder = archive.HERE / name
        ref = json.loads((folder / "grade.json").read_text())
        assert ref["plan"] == archive.PLAN and ref["source"] == checksum(folder / "archive.json")
        assert set(map(int, ref["cases"])) == set(grade.DELAYS)
        archive_info = json.loads((folder / "archive.json").read_text())
        assert archive_info["sources"] == checksum(folder / "sources.json")
        assert ref["candles"]["all"]["signals"] == archive_info["contracts"]
        for delay in ref["cases"].values():
            for arm in grade.PRIMARY:
                record = delay[arm]["player"]
                assert record["signals"] == ref["candles"]["player"]["signals"]
                assert record["net"] == pytest.approx(record["gross"] - record["fees"])
                assert record["net"] == pytest.approx(record["first"] + record["last"])
                assert record["vs_random"] == pytest.approx(
                    (record["net"] - record["opposite"]["net"]) / 2
                )
