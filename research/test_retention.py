from datetime import timedelta

import numpy as np
import pytest

from research.retention import pilot
from research.retention.archive import carry
from research.retention.books import SCOPE, SEC, observe, snapshot
from research.retention.limits import alternatives
from research.retention.model import aggregate, initialize
from statseye import Ledger
from statseye.core import Fact, instant, stamp
from statseye.exchange import EXCHANGE
from statseye.journal import Journal
from statseye.nba_feeds import SOURCE
from statseye.observation import ObservationModel

AT = instant("2026-12-14T23:30:00Z")
TIP = AT + timedelta(minutes=30)
EVENT = "002test"
SERIES = "KXNBAPTS"
KEY = SERIES + "-TEST-A-1"


def book(rev, sec, yes=0.55, *, publish=None):
    return Fact(
        scope=SCOPE,
        event_id=EVENT,
        source=EXCHANGE,
        kind="player_book",
        subject=SERIES,
        revision=rev,
        published_at=AT + (sec if publish is None else publish) * SEC,
        received_at=AT + sec * SEC,
        value=dict(
            stat="pts",
            expires_at=stamp(AT + (sec + 180) * SEC),
            quotes={} if yes is None else {KEY: ["p", 0.5, yes, 1.01 - yes]},
        ),
    )


def schedule(rev=1, delta=-800, tip=TIP):
    return Fact(
        scope=SCOPE,
        event_id=EVENT,
        source=SOURCE,
        kind="schedule",
        revision=rev,
        received_at=AT + delta * SEC,
        value=dict(participants=["a", "b"], status="scheduled", starts_at=stamp(tip)),
    )


def test_cutoff_first_receipt_and_pinned_feedback(tmp_path):
    with Ledger(tmp_path / "facts.db") as db:
        db.append([book(1, -100, 0.54), book(2, -15), book(3, -14, 0.59)])
        lines = snapshot(db, EVENT, AT, db.watermark)["lines"]
        assert lines[0]["moved"] and lines[0]["ask"][0] == 0.55
        before = db.watermark
        db.append([book(4, 300, publish=299), book(5, 302, None), book(6, 303, 0.4)])
        with pytest.raises(ValueError):
            observe(db, EVENT, AT, lines, AT + 389 * SEC, db.watermark)
        assert (
            observe(db, EVENT, AT, lines, AT + 390 * SEC, before)["outcomes"][0]["status"]
            == "absent_series"
        )
        result = observe(db, EVENT, AT, lines, AT + 390 * SEC, db.watermark)
        assert result["outcomes"][0]["status"] == "absent_ticker"
        assert result["books"][SERIES]["revision"] == 5


def test_cancel_stale_after_a_one_sided_update():
    a = np.array([[0.51, 0.5], [0.52, 0.49]])
    bars = np.full((2, 5, 5), np.nan)
    bars[:, :, 4] = 0
    bars[1, 1, 4] = 1
    bars[0, 4] = [0.45, 0.56, 0, 1, 1]
    out = alternatives(a, np.array([1, 0]), bars, 2)
    assert np.isnan(out["exact"]).all() and np.isnan(out["short"]).all()
    np.testing.assert_array_equal(out["carry"][0], a[0])
    assert np.isnan(out["carry"][1]).all()
    np.testing.assert_array_equal(
        carry(a, bars), alternatives(a, np.array([1, 0]), bars, 5)["carry"]
    )


@pytest.mark.parametrize("change", [False, True])
def test_recovery_after_issue_and_void_if_rescheduled(tmp_path, monkeypatch, change):
    monkeypatch.setattr(pilot, "seed", ObservationModel)
    with Ledger(tmp_path / "db") as db, Journal(tmp_path / "log", "test") as log:
        db.append([schedule(), book(1, -50)])
        trial = pilot.Trial(db, log)
        assert not trial.issue(EVENT, TIP, 30, lambda: AT - 16 * SEC)
        times = iter([AT - 2 * SEC, AT + SEC])
        assert not trial.issue(EVENT, TIP, 30, lambda: next(times))
        assert trial.issue(EVENT, TIP, 30, lambda: AT - 10 * SEC)
        assert not trial.issue(EVENT, TIP, 30, lambda: AT - 5 * SEC)
        trial = pilot.Trial(db, log)
        if change:
            db.append([schedule(2, 60, TIP + 600 * SEC)])
        db.append([book(2, 320, 0.54)])
        trial.feedback(lambda: AT + 389 * SEC)
        assert len(trial.pending) == 1
        trial.feedback(lambda: AT + 390 * SEC)
        again = pilot.Trial(db, log)
        assert not again.pending and again.head == trial.head
        assert len(again.void) == int(change)
        if not change:
            assert again.grades[0]["matches"] == 1
            assert aggregate(again.grades)["quotes"] == 2


def test_seed_uses_only_released_feedback():
    def run(first):
        rows = []
        for i, offset in enumerate((0, 404, 405)):
            rows.append(
                dict(
                    event=str(i),
                    deadline=stamp(AT + offset * SEC),
                    lead=30,
                    lines=[
                        dict(key=KEY, stat="pts", ask=[0.5, 0.51], age=50, prior=1, moved=False)
                    ],
                    books={SERIES: dict(valid=True)},
                    outcomes=[
                        dict(key=KEY, status="observed", ask=first if i == 0 else [0.5, 0.51])
                    ],
                )
            )
        return initialize(rows)[2]

    a, b = run([0.4, 0.61]), run([0.6, 0.41])
    assert a[:2] == b[:2] and a[2] != b[2]


def test_final_gate_requires_coverage_and_separate_dates(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "seed", ObservationModel)
    with Journal(tmp_path / "gate", "test") as log:
        trial = pilot.Trial(None, log)
        for i in range(100):
            trial.grades.append(
                dict(
                    event=str(i),
                    day=str(i % 20),
                    lead=30,
                    series=1,
                    refreshed=1,
                    quotes=2,
                    visible=2,
                    matches=1,
                    errors=dict(
                        joint=0.2,
                        direct=0.4,
                        pooled=0.5,
                        constant=1.0,
                        activity=0.3,
                        static=0.4,
                        **{"global": 0.45},
                        coverage=0.1,
                        base=0.12,
                    ),
                )
            )
        trial.issued = set(map(str, range(100)))
        assert not trial.report(pilot.UNTIL - SEC, set(), [])["passed"]
        assert not trial.report(pilot.UNTIL, set(map(str, range(112))), [])["passed"]
        result = trial.report(pilot.UNTIL, set(), [])
        assert result["passed"] and len(result["intervals"]) == 5
        for row in trial.grades:
            row["errors"]["direct"] = 0.19
        assert not trial.report(pilot.UNTIL, set(), [])["passed"]


def test_orientation_and_separate_missing_depth_slots():
    from research.retention.depth import candles, rows, summarize

    class Fake:
        def read(self, path, **kwargs):
            assert kwargs["market_tickers"] == "home,visitor"
            return {
                "markets": [
                    dict(
                        market_ticker=k,
                        candlesticks=[
                            dict(
                                end_period_ts=4200,
                                yes_bid={"close_dollars": 0.59},
                                yes_ask={"close_dollars": 0.6},
                                volume_fp="3",
                            ),
                            dict(
                                end_period_ts=4260,
                                yes_bid={"close_dollars": 0.61},
                                yes_ask={"close_dollars": 0.62},
                                volume_fp="0",
                            ),
                        ],
                    )
                    for k in ("home", "visitor")
                ]
            }

    g = dict(
        tip=6000,
        contracts=[dict(key="home", reverse=False), dict(key="visitor", reverse=True), {}, {}],
    )
    h = candles(Fake(), g)
    np.testing.assert_allclose(h["visitor"][4200][:2], [0.41, 0.6])
    a = dict(at=4200.5, offers={"visitor": [0.41, 0.6]})
    obs = {
        29: dict(status="observed", source=4260, at=4261, offers={"visitor": [0.39, 0.62]}),
        27: dict(status="missed", offers={}),
        25: dict(status="observed", source=4500, at=4502, offers={}),
    }
    out = list(rows("e", 6000, a, 30, obs, h))
    result = summarize(out)
    assert result["30/1/aligned"]["exact"]["both"] == 1
    assert result["30/3/all"]["missing_book"] == 1
    assert result["30/3/received"]["contracts"] == 0
    assert result["30/5/received"]["absent_ticker"] == 1
    assert result["30/5/received"]["short"]["only_bar"] == 0
    assert result["30/5/received"]["carry"]["only_bar"] == 1


def test_factor_scores_ignore_absent_books_only_in_conditional_target():
    from research.retention.transfer import factor

    p = np.tile([0.5, 0.1, 0.2, 0.2], (4, 3, 1))
    q = factor(np.array(["a"] * 4), p, np.arange(4))
    assert q["visibility"]["n"] == 4 and q["visibility"]["matches"] == 3
    assert q["conditional"]["n"] == 3 and q["conditional"]["matches"] == 2
    assert q["conditional"]["brier"]["recent"] == pytest.approx((0.4**2 * 2 + 0.6**2) / 3)
