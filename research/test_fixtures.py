"""Exercise the prospective path without touching the recorder or making requests."""

import csv
import io
from datetime import timedelta

import numpy as np
import pytest

from research.fixtures.feed import FIXTURES, RESULTS, SCOPE, START, Batch, updates
from research.fixtures.record import ingest, pending
from research.fixtures.replay import design
from research.fixtures.teams import CLASSES, DAY, Form, Game, correct, result
from research.fixtures.trial import Trial, grade, issue
from statseye import Ledger
from statseye.consensus import Consensus

T = START + timedelta(hours=10)
TIP = START + timedelta(hours=17)
FINAL = TIP + timedelta(hours=5)


def model():
    m = Consensus("soccer", CLASSES, "Avg", (("B365", 0.2),), START, "fixture")
    return Trial(
        [],
        dict(coefficients=dict(coef=dict(full=[0] * 9, history=[0] * 7, outcome_fit=[0] * 9))),
        m,
    )


def batch(when=T, final=False, dup=False, **changes):
    r = dict(
        Div="G1",
        Date="14/12/2026",
        Time="17:00",
        HomeTeam="A",
        AwayTeam="B",
        AvgH=2.0,
        AvgD=3.0,
        AvgA=4.0,
        B365H=2.1,
        B365D=3.1,
        B365A=4.1,
        AvgCH="",
        AvgCD="",
        AvgCA="",
    )
    if final:
        r.update(FTHG=2, FTAG=1, FTR="H", AvgCH=2.1, AvgCA=4.2, AvgCD=3.3)
    r.update(changes)
    f = io.StringIO()
    w = csv.DictWriter(f, list(r))
    w.writeheader()
    w.writerows([r] * (2 if dup else 1))
    return Batch(RESULTS if final else FIXTURES, f.getvalue().encode(), when, when, when)


def put(db, b):
    return ingest(db, b, clock=lambda: b.received)


def test_prospective_pairing_only_first_receipt_and_result_revision(tmp_path):
    m = model()
    with Ledger(tmp_path / "run.sqlite") as db:
        assert put(db, batch())["inserted"] == 2
        assert issue(db, m, lambda: T) == 1
        before = grade(db, m, T)
        assert before["verified"] == 1 and before["groups"]["transfer"]["pending"] == 1
        assert put(db, batch(T + timedelta(minutes=1), AvgH=3))["inserted"] == 1
        assert issue(db, m, lambda: T + timedelta(minutes=1)) == 0
        assert pending(db, TIP + timedelta(days=2)) == ["G1"]
        put(db, batch(FINAL, True, AvgH=2.5, AvgCA=""))
        after = grade(db, m, FINAL)
        g = after["groups"]["transfer"]
        assert g["outcome"]["n"] == 1 and g["close"]["n"] == 0 and g["early_changed"] == 1
        assert before["rows"][0]["models"] == after["rows"][0]["models"]
        assert after["rows"][0]["outcome"] == [0, 0, 1]
        later = FINAL + timedelta(days=1)
        put(db, batch(later, True, FTAG=2, FTR="D"))
        assert pending(db, later) == []
        current = grade(db, m, later)
        assert current["rows"][0]["outcome"] == [0, 1, 0]
        assert current["groups"]["transfer"]["close"]["n"] == 1
        assert current["rows"][0]["result_revision"] == 2
        assert grade(db, m, T)["rows"] == before["rows"]
        assert len(list(db.view(SCOPE).changes(later, kind="prediction"))) == 1


@pytest.mark.parametrize("move", ["schedule", "final"])
def test_moved_kickoff_is_ungraded(tmp_path, move):
    with Ledger(tmp_path / "run.sqlite") as db:
        m = model()
        put(db, batch())
        issue(db, m, lambda: T)
        if move == "schedule":
            put(db, batch(T + timedelta(minutes=5), Time="17:30"))
        put(db, batch(FINAL, True, Time="17:30" if move == "final" else "17:00"))
        summary = grade(db, m, FINAL)["groups"]["transfer"]
        assert summary["invalid"] == 1 and summary["outcome"]["n"] == summary["close"]["n"] == 0


def test_cutoff_data_quality_and_forecast_reproduction(tmp_path):
    for b in (
        batch(AvgH=1),
        batch(AvgCD=2),
        batch(FTHG=1),
        batch(TIP),
        batch(FINAL, True, FTR="A"),
        batch(TIP + timedelta(minutes=15), True),
    ):
        assert updates(b)[0] == []
    with pytest.raises(ValueError, match="duplicate"):
        updates(batch(dup=True))
    with Ledger(tmp_path / "run.sqlite") as db:
        put(db, batch())
        assert issue(db, model(), lambda: TIP - timedelta(minutes=29)) == 0
    with Ledger(tmp_path / "other.sqlite") as db:
        m = model()
        put(db, batch())
        issue(db, m, lambda: T)
        m.id = "bad"
        with pytest.raises(ValueError, match="audit"):
            grade(db, m, T)


def test_seven_day_history_boundary_and_independent_goals():
    g = Game("L", "A", "B", 1, 4, 0, (0.3, 0.2, 0.5), (0.2, 0.2, 0.6))
    h = Game("L", "A", "B", 1, 4, 0, (0.5, 0.2, 0.3), (0.6, 0.2, 0.2))
    d = dict(
        league=np.array(["L"] * 3),
        home=np.array(["A"] * 3),
        away=np.array(["B"] * 3),
        tip=np.array([1, 7 * DAY, 7 * DAY + 1]),
        year=np.array([2026] * 3),
    )
    for k in ("Avg", "B365", "PS", "BW", "Max"):
        d[k] = np.tile([3.0, 3.0, 2.0], (3, 1))
    x, p = design(d, [g])
    y, q = design(d, [h])
    np.testing.assert_array_equal(x[:2], y[:2])
    np.testing.assert_array_equal(p, q)
    np.testing.assert_array_equal(p[0], p[1])
    assert not np.allclose(x[2], y[2]) and p[2, 2] > p[1, 2]
    np.testing.assert_allclose(p.sum(1), 1)
    assert result(1.0, 2.0) == pytest.approx(result(2.0, 1.0)[::-1])
    assert sum(correct([0.2, 0.2, 0.6], [[2, 5, -1]], [3])) == pytest.approx(1)
    state = Form()
    state.learn(g)
    with pytest.raises(ValueError, match="order"):
        state.features("L", "A", "B", 0)


def test_rebuild_from_bytes_and_detect_tampering(tmp_path):
    from research.fixtures.audit import rebuild

    m = model()
    with Ledger(tmp_path / "run.sqlite") as db:

        def add(b):
            path = tmp_path / (b.sha + ".csv")
            path.write_bytes(b.body)
            put(db, b)
            return path

        path = add(batch())
        issue(db, m, lambda: T)
        receipt = rebuild(db, tmp_path, m, T)
        assert receipt["predictions"] == 1
        add(batch(T + timedelta(minutes=5), AvgH=2.1))
        add(batch(FINAL, True))
        assert rebuild(db, tmp_path, m, FINAL, receipt)["facts"] == 5
        with pytest.raises(ValueError, match="receipt"):
            rebuild(db, tmp_path, m, FINAL, dict(receipt, chain="fake"))
        path.write_bytes(path.read_bytes() + b"\n")
        with pytest.raises(ValueError, match="source integrity"):
            rebuild(db, tmp_path, m, FINAL, receipt)


def test_history_requires_both_release_and_embargo():
    from research.fixtures.driver import movements

    d = dict(
        cut=np.array([0, DAY, 7 * DAY, 8 * DAY, 9 * DAY]),
        ready=np.array([9 * DAY, 2 * DAY, 20 * DAY, 20 * DAY, 20 * DAY]),
        keys=[("A", "B")] * 5,
        target=np.tile([1, 0], (5, 1)),
        close=np.tile([0.3, 0.7], (5, 1)),
        market=np.tile([0.5, 0.5], (5, 1)),
        league=["L"] * 5,
    )
    v = movements(d, 7)
    assert list(v[:3]) == [0, 0, 0] and 0 < v[3] < v[4]
    d["league"][4] = "elsewhere"
    assert movements(d, 7)[4] == 0


def test_costs_never_choose_the_side_and_no_bet_on_ties():
    from research.fixtures.tennis import returns

    p = np.array([0.6, 0.4, 0.5, 0.4, 0.6])
    q = np.full(5, 0.5)
    c = np.array([0.9, 0.2, 0.6, 0.6, 0.2])
    y = np.array([1, 0, 1, 1, 0])
    np.testing.assert_allclose(returns(p, q, c, y), [1, 1, np.nan, -1, -1])
    np.testing.assert_allclose(
        returns(p, q, c, y, fee=0.02, cost=0.005, delay=0.5),
        [(1 / 0.705 - 1) * 0.98, (1 / 0.655 - 1) * 0.98, np.nan, -1, -1],
    )
    np.testing.assert_allclose(returns(1 - p, 1 - q, 1 - c, 1 - y), returns(p, q, c, y))
    assert np.isnan(returns(p, q, c, y, cost=0.5)).all()


def test_fixed_single_quote_rule_skips_ties_and_incomplete_books():
    from research.fixtures.earlier import pay

    p = np.tile([0.25, 0.25, 0.5], (6, 1))
    odds = np.array(
        [[5.0, 2.0, 2.0], [5, 5, 2], [5, 2, np.nan], [4, 3, 2.06], [5, 2, 3], [4, 2, 3]]
    )
    y = np.array([0, 0, 0, 0, 2, 0])
    np.testing.assert_allclose(pay(p, odds, y), [3.92, np.nan, np.nan, np.nan, 1.96, -1])


def test_secondary_comparison_is_locked_before_start_and_regrades(tmp_path):
    from research.fixtures.shadow import adjust, compare

    m = model()
    b = batch()
    with Ledger(tmp_path / "run.sqlite") as db:
        put(db, b)
        issue(db, m, lambda: T)
        prefix = dict(watermark=db.watermark, predictions=1, chain="first")
        lock = compare(db, m, T, prefix)["receipt"]
        with pytest.raises(ValueError, match="freeze"):
            compare(db, m, TIP, prefix)
        put(db, batch(FINAL, True))
        row = compare(db, m, FINAL, prefix, lock)
        assert row["groups"]["transfer"]["outcome"]["delta"] == 0
        with pytest.raises(ValueError, match="locked"):
            compare(db, m, FINAL, prefix, dict(lock, pin={}))
    p = adjust(dict(features=dict(history=[0, 0, 0.08]), models=dict(anchor=[0.3, 0.3, 0.4])))
    assert p == pytest.approx([0.296, 0.3, 0.404])
