from datetime import timedelta
from types import SimpleNamespace

import pytest

from research.price_trial import pilot
from research.price_trial.project import load, project, receipts, targets
from statseye import Ledger, Scope
from statseye.core import Fact, canonical, digest, instant, stamp
from statseye.exchange import EXCHANGE

AT = instant("2026-12-14T23:30:00Z")
LINE = dict(
    key="KXNBAPTS-ABC-B-1",
    player="p",
    threshold=1,
    stat="pts",
    published=stamp(AT - timedelta(seconds=100)),
    expires=stamp(AT + timedelta(seconds=60)),
    width=0.01,
    mid=0.5,
)
PARENT = dict(
    event="0021",
    teams=["a", "b"],
    starts=stamp(AT + pilot.LEAD),
    cutoff=stamp(AT - timedelta(seconds=90)),
    finished=stamp(AT - timedelta(seconds=10)),
    players={"p": {"mass": {"pts": [0.4, 0.6]}}},
    snapshot="d",
    watermark=7,
)


def test_issue_no_backfill_or_duplicate(tmp_path, monkeypatch):
    s = SimpleNamespace(
        event_id="0021",
        data=dict(starts_at=PARENT["starts"], status="scheduled", participants=["a", "b"]),
    )
    monkeypatch.setattr(pilot, "chain", lambda *args: (dict(lines=[LINE]), PARENT))
    dest = pilot.Store(tmp_path / "test.db", "trial")
    try:
        args = ([], dest, s, "test", load())
        clock = iter([AT, AT + timedelta(microseconds=1)])
        assert not pilot.issue(*args, clock=lambda: next(clock))
        assert dest.latest("0021") is None
        assert pilot.issue(*args, clock=lambda: AT)
        assert not pilot.issue(*args, clock=lambda: AT)
        row = dest.latest("0021")
        assert row["parent"] == digest(canonical(PARENT)) and len(row["predictions"]) == 1
        for bad in (
            dict(row, finished=stamp(AT + timedelta(seconds=1))),
            dict(row, parent="drift"),
            dict(row, snapshot="other"),
        ):
            with pytest.raises(ValueError):
                pilot.verify(bad, PARENT, "trial", AT)
    finally:
        dest.close()


def test_invalid_or_stale_offers():
    def predict(*lines):
        return project(load(), dict(lines=lines), PARENT, AT)

    assert not predict(
        dict(LINE, width=0.02),
        dict(LINE, published=stamp(AT - timedelta(seconds=121))),
        dict(LINE, expires=stamp(AT)),
    )
    for lines in ((LINE, LINE), (dict(LINE, stat="ast"),), (dict(LINE, published=stamp(AT)),)):
        with pytest.raises(ValueError):
            predict(*lines)


def test_first_target_book_never_cherry_picks(tmp_path):
    scope = Scope("basketball", "nba", "2027")

    def book(rev, sec, quotes, pub):
        return Fact(
            scope=scope,
            event_id="x",
            source=EXCHANGE,
            kind="player_book",
            revision=rev,
            value=dict(stat="pts", quotes=quotes, expires_at=stamp(AT + timedelta(seconds=120))),
            subject="KXNBAPTS",
            published_at=AT + timedelta(seconds=pub),
            received_at=AT + timedelta(seconds=sec),
        )

    offers = {LINE["key"]: ["p", 0.5, 0.7, 0.31]}
    pred = project(load(), dict(lines=[LINE]), PARENT, AT)
    with Ledger(tmp_path / "inputs.sqlite") as db:
        db.append([book(1, 1, offers, -1), book(2, 2, {}, 1), book(3, 4, offers, 3)])
        with pytest.raises(ValueError):
            receipts(db, scope, "x", AT, AT)
        views = receipts(db, scope, "x", AT, AT + timedelta(seconds=90))
        assert views["KXNBAPTS"][0]["revision"] == 2
        label = targets(pred, views)
        assert label[0]["status"] == "absent_ticker"
        summary = pilot.summarize([(pred, label)])
        assert "exact" not in summary["scores"] and summary["scores"]["flat"]["mse"]["initial"] == 0
        views["KXNBAPTS"][1].update(offers)
        assert targets(pred, views)[0]["target"] == pytest.approx(0.695)
        with pytest.raises(ValueError):
            targets([dict(pred[0], player="wrong")], views)


def test_equal_game_metric_keeps_unequal_sizes():
    a = dict(key="a", initial=0.5, price=0.3, sports=0.2)
    y = dict(key="a", target=0.2, status="observed")
    scores = pilot.summarize([([a], [y]), ([a] * 3, [dict(y, target=0.5)] * 3)])["scores"]["exact"]
    assert scores["games"] == 2 and scores["n"] == 4
    assert scores["mse"]["initial"] == pytest.approx(0.09 / 4)
    assert scores["equal_game"]["initial"] == pytest.approx(0.09 / 2)
