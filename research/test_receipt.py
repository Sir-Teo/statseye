import json
import sqlite3
from contextlib import closing
from datetime import timedelta
from types import SimpleNamespace as Obj

import numpy as np
import pytest

from research.race.evaluate import monday
from research.race.store import Store
from research.receipt import pilot, project
from research.receipt.grade import adapt, sample, summarize, validate
from research.receipt.seed import Trend
from research.receipt.transport import COLS, mask_path
from statseye.core import canonical, digest, instant, stamp

TIP = instant("2026-12-15T00:00:00Z")
DEADLINE = TIP - timedelta(minutes=30)
CUT = DEADLINE - timedelta(seconds=100)
EVENT = "0022600348"
SECOND = timedelta(seconds=1)


def schedule(tip=TIP):
    return Obj(
        event_id=EVENT, data=dict(starts_at=stamp(tip), participants=["x", "y"], status="scheduled")
    )


def source():
    return dict(
        event=EVENT,
        teams=["x", "y"],
        starts=stamp(TIP),
        cutoff=stamp(CUT),
        finished=stamp(CUT + SECOND),
        model="engine",
    )


def result():
    return Obj(
        available_at=TIP + timedelta(hours=3),
        effective_at=TIP,
        data=dict(
            teams=dict(x={}, y={}),
            players=dict(a=dict(team_id="x", min=25), c=dict(team_id="y", min=30)),
        ),
    )


def row():
    p = {k: 0.8 for k in project.METHODS}
    p["B1"] = 0.5
    design = [0.0, 0.0, 0.0, 0.8, 0.64, 0.0, 0.0, 0.0, 0.0, 0.0]
    return dict(
        event=EVENT,
        source=digest(canonical(source())),
        starts=stamp(TIP),
        teams=["x", "y"],
        cutoff=stamp(CUT),
        source_finished=stamp(CUT + SECOND),
        finished=stamp(CUT + 2 * SECOND),
        week=stamp(monday(CUT)),
        lead=30,
        model="trial",
        lines=[],
        report={},
        players={
            k: dict(team=t, p=dict(p), missing=True, conditional=30.0, design=design)
            for k, t in (("a", "x"), ("b", "y"))
        },
    )


def test_eligibility_requires_entire_forecast_inside_window():
    r = source()
    assert pilot.admissible(r, schedule(), 30, DEADLINE)
    for other in (
        dict(r, teams=["y", "x"]),
        dict(r, event="other"),
        dict(r, cutoff=stamp(DEADLINE - 181 * SECOND)),
        dict(r, finished=stamp(CUT - SECOND)),
    ):
        assert not pilot.admissible(other, schedule(), 30, DEADLINE)
    assert not pilot.admissible(r, schedule(), 30, DEADLINE + SECOND)
    assert not pilot.admissible(r, schedule(TIP + SECOND), 30, DEADLINE)
    assert not pilot.admissible(r, schedule(), 5, DEADLINE)


def test_atomic_issue_duplicate_and_late_completion(monkeypatch, tmp_path):
    monkeypatch.setattr(pilot, "project", lambda *args: row())
    with closing(Store(tmp_path / "test.sqlite", "trial")) as store:
        args = Obj(model="engine"), None, None, source(), "e1", store, Trend(), schedule(), 30
        times = iter([DEADLINE, DEADLINE + SECOND])
        assert not pilot.issue(*args, clock=lambda: next(times))
        assert store.first() is None
        assert pilot.issue(*args, clock=lambda: DEADLINE)
        assert not pilot.issue(*args, clock=lambda: DEADLINE)
        assert len(list(store.rows())) == 1
        with pytest.raises(sqlite3.IntegrityError):
            store.db.execute("DELETE FROM decisions")


def test_no_label_before_both_release_clocks_and_zero_minutes(tmp_path):
    with closing(Store(tmp_path / "test.sqlite", "trial")) as store:
        store.append(row())
        r = result()
        ready = TIP + timedelta(hours=12)

        def check(at):
            return sample(store, {EVENT: schedule()}, {EVENT: r}, at, 30)

        assert check(ready - SECOND)[1]["pending"] == [EVENT]
        r.available_at = ready + SECOND
        assert check(ready)[1]["pending"] == [EVENT]
        batches, coverage = check(ready + SECOND)
        assert coverage["graded"] == [EVENT]
        assert batches[0][2] == {"a": 25, "b": 0}
        scores = summarize(batches)
        assert scores["n"] == 2 and scores["scores"]["B1"]["minutes_mae"] == 12.5
        assert scores["vs_B1"]["full"]["interval95"] is None
        trained = adapt(Trend().export(), batches)
        assert trained.model.n == 2
        assert trained.values[0]["b"] == pytest.approx(-0.2)
        assert trained.values[0]["a"] == pytest.approx(0.05)
        r.data["players"].pop("c")
        assert check(ready + SECOND)[1]["invalid"] == [EVENT]


def test_missed_and_moved_tips_count_separately(tmp_path):
    with closing(Store(tmp_path / "test.sqlite", "trial")) as store:

        def check(tip):
            return sample(store, {EVENT: schedule(tip)}, {}, TIP + timedelta(days=1), 30)[1]

        assert check(TIP)["missed"] == [EVENT]
        store.append(row())
        assert check(TIP + SECOND)["changed"] == [EVENT]
        assert check(TIP)["pending"] == [EVENT]


def test_invalid_record_provenance():
    r = row()
    validate(r, "trial", 30)
    with pytest.raises(ValueError):
        validate(r, "other", 30)
    with pytest.raises(ValueError):
        validate(r, "trial", 5)
    r["report"] = dict(
        publication=stamp(CUT - SECOND), received=stamp(CUT), available=stamp(CUT + SECOND)
    )
    with pytest.raises(ValueError, match="late availability"):
        validate(r, "trial", 30)


def test_reasons_wrapped_or_ambiguous():
    catalog = Obj(teams={"NYK": "x"}, names={"newyork": "NYK"})
    rows = [
        ["12/14/2026 03:00", "", "New York", "A, A", "Out", "Rest"],
        ["", "", "", "", "", "Injury/Illness - Knee"],
        ["", "", "", "B, B", "Out", ""],
        ["", "", "", "", "", "Management"],
        ["", "", "", "C, C", "Out", ""],
        ["", "", "", "A, A", "Out", "Rest"],
        ["12/15/2026", "", "New York", "D, D", "Out", "Personal Reasons"],
    ]
    r = project.reasons(rows, catalog, "2026-12-14")
    assert r == {
        ("x", "A, A", "Out"): None,
        ("x", "B, B", "Out"): ("Injury/Illness", "Knee Management"),
        ("x", "C, C", "Out"): None,
    }


def test_reports_gate_receipt_watermark_and_withdrawal(monkeypatch):
    def unavailable(*args):
        raise ValueError("No local PDF")

    monkeypatch.setattr(project, "document", unavailable)
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""CREATE TABLE facts(scope,event,source,kind,subject,basis,batch,available,revision,body);
        CREATE TABLE batches(id,provenance);""")
        v = Obj(ledger=Obj(_db=db), scope=Obj(key="scope"), watermark=1)
        for n in range(1, 4):
            at = stamp(CUT + n * SECOND)
            body = dict(
                withdrawn=n == 3,
                received_at=at,
                published_at=stamp(CUT),
                value=dict(players={}, coverage={}, unresolved=[]),
            )
            db.execute("INSERT INTO batches VALUES(?,?)", (n, "{}"))
            db.execute(
                "INSERT INTO facts VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    "scope",
                    EVENT,
                    project.SOURCE,
                    "availability",
                    "_",
                    "recorded",
                    n,
                    at,
                    n,
                    json.dumps(body),
                ),
            )
        assert project.reports(v, EVENT, CUT) == ([], {})
        rows, meta = project.reports(v, EVENT, DEADLINE)
        assert len(rows) == 1 and meta["pdf_error"] == "No local PDF"
        v.watermark = 3
        assert project.reports(v, EVENT, CUT + 2 * SECOND)[1]["revision"] == 2
        assert project.reports(v, EVENT, DEADLINE) == ([], {})


def test_compact_design_does_not_learn_poll_frequency():
    x = np.ones((2, len(COLS) + 14))
    y = mask_path(x, compact=True)
    j = len(COLS)
    assert not y[:, j : j + 2].any() and not y[:, j + 3 : j + 8].any()
    assert y[:, j + 2].all() and y[:, j + 8 :].all() and x.all()
    assert not mask_path(x, blind=True)[:, j + 8 :].any()
    assert mask_path(x, blind=True)[:, : j + 8].all()


def test_stable_retains_changes_under_metadata_perturbations():
    from research.receipt.cadence import perturb
    from research.receipt.stable import stable

    j = len(COLS)
    x = np.zeros((3, j + 14))
    x[:2, 0] = 1
    x[0, 1] = 1
    x[:2, j:] = [180, 3, 1, 850, 180, 2, 1, 0.5, 1, 0, 0, 0, 0, 0]
    repeated = perturb(x, count=True, fresh=True, short=True)
    assert repeated[0, j + 4] == 13 and repeated[1, j + 4] == 180
    assert repeated[0, j + 1] == 12 and repeated[0, j + 3] == 360
    np.testing.assert_equal(repeated[2], x[2])
    np.testing.assert_equal(stable(repeated), stable(x))
    np.testing.assert_equal(stable(x)[:, j + 5 :], x[:, j + 5 :])
    assert stable(x)[0, j + 2] == 1


def test_vector_tree_threshold_and_nonfinite_input():
    from scipy.special import expit

    from research.receipt.cadence import predict

    tree = dict(bias=0.2, trees=[[[0, 1.0, 1, 2], [-0.5], [0.5]]])
    np.testing.assert_allclose(predict(tree, np.array([[1.0], [1.01]])), expit([-0.3, 0.7]))
    with pytest.raises(ValueError):
        predict(tree, np.array([[np.nan]]))
