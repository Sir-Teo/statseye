import json
from datetime import UTC, datetime
from email.utils import format_datetime
from types import SimpleNamespace

import numpy as np
import pytest

from research.halftime import forecast, grade, inputs, pilot
from research.intermission import receipts
from statseye.journal import Journal

GAME = dict(
    espn="99",
    event="002",
    tip=0,
    home="BOS",
    away="NYK",
    teams=["a", "b"],
    markets=["KXNBAGAME-26DEC14NYKBOS-BOS"],
)


def at(sec):
    return datetime.fromtimestamp(sec, UTC)


def summary(n=2, period=2):
    h = dict(
        id="99",
        competitions=[
            dict(
                date="1970-01-01T00:00Z",
                status=dict(period=period),
                competitors=[
                    dict(team=dict(abbreviation=v), id=c, homeAway=k)
                    for v, c, k in [("BOS", "x", "home"), ("NY", "y", "away")]
                ],
            )
        ],
    )
    body = dict(
        players=[
            dict(statistics=[dict(athletes=[dict(athlete=dict(displayName="Name", id="23"))])])
        ]
    )
    play = dict(period=dict(number=2), team=dict(id="x"), clock=dict(displayValue="1:00"), text="")
    score = dict(
        play,
        type=dict(text="Made Shot"),
        scoreValue=n,
        scoringPlay=True,
        shootingPlay=True,
        participants=[dict(athlete=dict(id="23"))],
    )
    end = dict(play, id="last", type=dict(text="End Period"), homeScore=n, awayScore=0)
    return dict(header=h, boxscore=body, plays=[score, end])


def price(**change):
    prefix = "KXNBAPTS-26DEC14NYKBOS"
    v = dict(
        ticker=prefix + "-BOSNAME-3",
        event_ticker=prefix,
        status="active",
        market_type="binary",
        strike_type="greater",
        floor_strike=2.5,
        yes_sub_title="Name: 3+",
        yes_ask_dollars=".45",
        no_ask_dollars=".56",
        yes_bid_size_fp=2,
        yes_ask_size_fp=1,
        open_time=at(15).isoformat(),
        updated_time=at(3000).isoformat(),
        close_time=at(5000).isoformat(),
    )
    return dict(markets=[v | change])


def mark(t, body, server=None):
    return inputs.Mark(t, t - 1, t, server or format_datetime(at(t)), "test", body)


def setup():
    track = inputs.Tracker(GAME)
    track.accept(mark(3001, summary()), False)
    track.accept(mark(3150, summary(3)), False)
    track.accept(mark(3160, price()), True)
    mass = {k: [0.2] * 5 for k in forecast.STATS}
    parent = dict(
        hash="parent",
        finished=at(-1800).isoformat(),
        watermark=101,
        minutes={"1": 32},
        players={"1": dict(team="a", mass=mass)},
    )
    src = SimpleNamespace(
        rows={"99": GAME},
        mapping=SimpleNamespace(teams={"BOS": "a", "NYK": "b"}, player=lambda n: "1"),
        parent=lambda g: parent,
    )
    tree = SimpleNamespace(predict=lambda x, v, fallback: fallback)
    models = {k: dict(weights=[1, 0, 0, 0], minutes=tree, role=tree) for k in mass}
    return track, src, models


def test_live_window_freezes_first_credit_and_skips_late_issue():
    track, src, models = setup()
    assert track.cut == 3180
    track.accept(mark(3180, summary(period=3)), False)
    r = pilot.issue(track, src, models, 3, lambda: 3181)
    assert r["people"]["1"]["state"]["pts"] == 2
    assert r["lines"][0]["mid"] == pytest.approx(0.445)
    assert r["pins"]["first"]["at"] == 3001 and r["pins"]["play"]["at"] == 3150
    for times in ([3179, 3181], [3181, 3196], [3182, 3181]):
        assert pilot.issue(track, src, models, 3, iter(times).__next__) is None
    track.accept(mark(3175, summary(period=3)), False)
    assert track.state(3181) == "resumed"


def test_missing_price_or_missing_play():
    track, src, models = setup()
    for bad in [
        mark(3170, None),
        mark(3155, price(), format_datetime(at(3156))),
        mark(3170, price(), "invalid"),
        mark(3170, price(), format_datetime(at(3134))),
        mark(3170, price(yes_bid_size_fp=0)),
        mark(3170, price(updated_time=at(3199).isoformat())),
    ]:
        track.price = bad
        r = pilot.issue(track, src, models, 3, lambda: 3181)
        assert r["people"] and not r["lines"]
    track.accept(mark(3175, None), False)
    assert pilot.issue(track, src, models, 3, lambda: 3181) is None
    with pytest.raises(ValueError):
        inputs.verify_game(summary(), dict(GAME, tip=1))


def test_end_to_end_receipt_journal_and_labels(tmp_path):
    _, src, models = setup()
    db = receipts.source.connect(tmp_path / "raw.sqlite")
    try:
        for t, body in [
            (3001, summary()),
            (3150, summary(3)),
            (3160, price()),
            (3182, summary(period=3)),
        ]:
            book = "markets" in body
            key = "prices" if book else "99"
            endpoint = receipts.url(GAME) if book else receipts.source.ESPN + "summary?event=99"

            def request(url, body=body, t=t):
                return json.dumps(body).encode(), t, format_datetime(at(t))

            assert receipts.source.capture(db, key, endpoint, request, lambda t=t: t - 1) is None
        stream = inputs.Stream(src.rows)
        stream.read(db, through=3)
        r = pilot.issue(stream.games["99"], src, models, 3, lambda: 3180.5)
        with Journal(tmp_path / "j.sqlite", "trial") as journal:
            journal.append("halftime", "002", r, after=journal.initial)
            rows = [e.payload for e in journal.replay()]
        assert grade.replay(rows, src, db, models)["games"] == 1
        with pytest.raises(ValueError, match="mismatch"):
            grade.replay([dict(r, lines=[])], src, db, models)
        stats = dict(pts=3, reb=0, ast=1, fg3m=0, min=12, team_id="a")
        label = SimpleNamespace(
            event_id="002",
            effective_at=at(0),
            available_at=at(35000),
            data=dict(players={"1": stats, "2": dict(stats, team_id="b")}),
        )
        assert grade.summarize(rows, {"002": label}, 43199)["pending"] == ["002"]
        result = grade.summarize(rows, {"002": label}, 43200)
        assert result["graded"] == ["002"] and result["points"]["tight"]["n"] == 1
        assert result["points"]["tight"]["mid"]["brier"] == pytest.approx((1 - 0.445) ** 2)
        assert np.isfinite(result["sports"]["pts"]["role"]["rps"])
    finally:
        db.close()


def test_persistence_waits_for_fresh_post_issue_requests_and_confirms_pause():
    from research.halftime import persistence as audit

    track, src, models = setup()
    row = pilot.issue(track, src, models, 3, lambda: 3182)
    line = dict(row["lines"][0], quarter=0.52)
    row["lines"] = [dict(line, key="z"), line]
    signals = audit.select(row)
    assert len(signals) == 1 and signals[0]["key"] == line["key"] and signals[0]["side"] == 0
    good = mark(3200, price())
    check = mark(3220, summary())

    def run(books, plays=(check,), now=3272):
        return audit.check(row, GAME, src.mapping, [track.first, *plays], books, signals, 0, now)

    assert run([good], now=3271)["state"] == "pending"
    assert run([mark(3183, None), good])["lines"][0]["state"] == "visible"
    assert run([mark(3184, None), good])["state"] == "failed or stale price"
    assert run([mark(3200, price(), format_datetime(at(3182)))])["state"] == "failed or stale price"
    assert run([mark(3227, price())])["state"] == "missing price"
    assert run([good], [mark(3245, summary())])["state"] == "missing confirmation"
    assert run([good], [mark(3190, summary(period=3)), check])["state"] == "resumed"
    assert run([good], [mark(3203, None), check])["state"] == "failed confirmation"
    assert run([mark(3200, price(yes_ask_dollars=".46")), good])["lines"][0]["state"] == "worse"
    assert run([mark(3200, price(yes_ask_size_fp=0))])["lines"][0]["state"] == "missing"
