from contextlib import ExitStack, closing
from datetime import timedelta
from types import SimpleNamespace as Obj

import numpy as np
import pytest

from research.race.store import Store
from research.visibility import archive, grade, ledger, pilot
from research.visibility.project import remembered
from statseye.core import canonical, digest, instant, stamp

TIP = instant("2026-12-15T00:00:00Z")
SEC = timedelta(seconds=1)
EVENT = "0022600355"


def test_missing_adverse_stress_counts():
    out = archive.stress(np.array([0.5, -0.2, 0.35, -0.4]), 0.55)
    assert out["min_losses"] == 2
    assert out["equal"] == pytest.approx(0.55 + 0.25 * 0.25)
    assert out["adverse"] == pytest.approx(0.55 - 0.3 + 0.25 * 0.85)
    assert archive.stress(np.array([0.5, -0.1]), 0.11)["min_losses"] is None
    assert archive.stress(np.array([]), -0.1)["min_losses"] == 0
    with pytest.raises(ValueError):
        archive.stress(np.array([np.nan]), 0.0)


def test_common_and_volume_masks():
    prices = np.array(
        [
            [0.45, 0.45, 0.45, 0.45, 0.45],
            [0.45, 0.45, 0.45, 0.45, 0.6],
            [np.nan, 0.35, 0.45, 0.45, 0.45],
        ]
    )
    o = dict(
        active=np.ones(3, bool),
        limit=np.full(3, 0.5),
        close=prices,
        worst=prices,
        age=np.zeros(3),
        seen=np.isfinite(prices),
        volume=np.zeros_like(prices),
        unit=100,
        payout=np.ones(3),
    )
    for _, k, _, matches in archive.measure(o):
        if k == "volume":
            assert not matches.any()
        if k == "common":
            np.testing.assert_array_equal(matches, [True, False, False])


def test_history_lookup_no_prior():
    a = dict(ids=np.array(["b", "d"]), minutes=np.array([[1.0, 2.0], [3.0, 4.0]]))
    np.testing.assert_array_equal(
        remembered(a, ["b", "a", "d", "c", "z"], "minutes"),
        [[1.0, 2.0], [0, 0], [3, 4], [0, 0], [0, 0]],
    )


def line(lead, deadline):
    return dict(
        key="test",
        pid="p",
        team="a",
        threshold=1,
        stat="pts",
        width=0.01,
        mid=0.495,
        asks=[0.5, 0.51],
        updated=False,
        published=stamp(deadline - 120 * SEC),
        expires=stamp(deadline + 30 * SEC),
        **{k: 0.61 for k in ledger.names(lead)},
    )


def test_quantity_and_pending_results():
    lines = [dict(line(15, TIP), key=k) for k in "abcde"]
    books = dict(
        a=([(0.49, 0.3), (0.50, 1.0)], []),
        b=([(0.5, 0.5), (0.51, 20)], []),
        c=([], []),
        d=([(0.51, 88)], []),
    )
    result = grade.depth_result(lines, books, {}, "W12", 100)
    assert result["net"] is None and result["pending"] == 1
    assert all(result[k] == 1 for k in ["matched", "worse", "missing", "empty", "partial"])
    assert grade.depth_result(lines, books, {"a": 0.5}, "W12", 100)["net"] == pytest.approx(-0.02)
    quotes = np.array([[0.49, 0.52], [0.52, 0.49], *[[np.nan, np.nan]] * 3])
    later = grade.price_result(lines, quotes, {}, "W12", 100)
    assert (
        later["missing"] == 3
        and later["worse"] == 1
        and later["matched"] == 1
        and later["net"] is None
    )


def schedule():
    return Obj(
        event_id=EVENT, data=dict(starts_at=stamp(TIP), participants=["a", "b"], status="scheduled")
    )


@pytest.mark.parametrize("lead", [30, 15])
def test_issue_pair_grade_and_mismatch(tmp_path, monkeypatch, lead):
    deadline = TIP - timedelta(minutes=lead)
    s = schedule()
    with ExitStack() as stack:
        src, w4, feed, dest = [
            stack.enter_context(closing(Store(tmp_path / key, key)))
            for key in ("source", "w4", "feed", "dest")
        ]
        row = dict(
            event=EVENT,
            teams=["a", "b"],
            starts=stamp(TIP),
            cutoff=stamp(deadline - 55 * SEC),
            finished=stamp(deadline - 50 * SEC),
            snapshot="snap",
            watermark=1,
            lines=[],
        )
        src.append(row)
        key = digest(canonical(row))
        parent = dict(row, source=key, finished=stamp(deadline - 40 * SEC))
        feed.append(parent)
        a = dict(versions=dict(source="source", W11="feed", W12="feed"))
        monkeypatch.setattr(ledger, "late_check", lambda *a: None)
        monkeypatch.setattr(ledger, "early_check", lambda *a: None)
        v = line(lead, deadline)
        monkeypatch.setattr(ledger, "questions", lambda *args: [v])
        args = (None, None, a, src, feed, dest, s, lead)
        times = iter([deadline - SEC, deadline + SEC])
        assert not ledger.issue(*args, clock=lambda: next(times))
        assert dest.first() is None
        assert ledger.issue(*args, clock=lambda: deadline)
        assert not ledger.issue(*args, clock=lambda: deadline)
        pair = src, feed, w4, dest, s, lead
        if lead == 30:
            assert ledger.choose(*pair)[0] == "missing_W4"
            control = dict(
                v,
                published=instant(v["published"]).timestamp(),
                corrected=v["W4"],
                sports=v["sports_W4"],
            )
            w4.append(
                dict(
                    row,
                    decision=key,
                    model="w4",
                    trial="source",
                    lines=[control],
                    finished=stamp(deadline - 30 * SEC),
                )
            )
        else:
            invalid = dest.latest(EVENT)
            invalid["lines"][0]["confirmed"] = 0.4
            with pytest.raises(ValueError, match="unsupported"):
                ledger.validate(invalid, s, lead, "dest")
            calls = []
            for delay in (14, 15, 36):
                pilot.measure(
                    s,
                    src,
                    feed,
                    w4,
                    dest,
                    deadline + delay * SEC,
                    fetch=lambda spec, _: calls.append(spec),
                )
            assert [v["target"] - deadline.timestamp() for v in calls] == [15, 30]
        assert ledger.choose(*pair)[0] == "recorded"
        monkeypatch.setattr(grade, "tape", lambda *a: {})
        monkeypatch.setattr(
            grade.depth, "read", lambda *a: ("observed", dict(test=([(0.49, 100)], [])), 1)
        )
        label = Obj(
            effective_at=TIP,
            available_at=TIP + 100 * SEC,
            data=dict(players=dict(p=dict(team_id="a", min=5, pts=3))),
        )
        args = ({EVENT: s}, {EVENT: label}, None, src, feed, w4, dest, lead)
        when = TIP + timedelta(hours=12)
        early = grade.evaluate(*args, when - SEC, settle=lambda rows: pytest.fail("premature"))
        assert early["coverage"]["pending"] == [EVENT]
        assert early["depth"]["60"]["models"]["W12/100"]["net"] is None
        ready = grade.evaluate(*args, when, settle=lambda rows: ({"test": 1}, {}))
        assert ready["all_scores"]["n"] == 1 and ready["all_scores"]["brier"][
            "W12"
        ] == pytest.approx(0.39**2)
        assert ready["depth"]["60"]["models"]["W12/100"]["net"] == pytest.approx(0.49)
        src.append(dict(row, finished=stamp(deadline - SEC)))
        assert ledger.choose(*pair)[0] == "missing_parent"


def test_clock_bounds_and_family():
    s = schedule()
    deadline = TIP - timedelta(minutes=15)
    assert pilot.due(s, 15, deadline - 240 * SEC)
    assert not pilot.due(s, 15, deadline + 321 * SEC)
    assert not pilot.due(s, 30, deadline)
    item = dict(
        event=EVENT,
        teams=["a", "b"],
        starts=stamp(TIP),
        cutoff=stamp(deadline - 180 * SEC),
        finished=stamp(deadline - SEC),
    )
    assert ledger.valid(item, s, 15, deadline)
    assert not ledger.valid(item, s, 15, deadline + SEC)
    assert not ledger.valid(dict(item, cutoff=stamp(deadline - 181 * SEC)), s, 15, deadline)
