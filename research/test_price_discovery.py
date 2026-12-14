import json
from dataclasses import replace

import numpy as np
import pytest

from research.arena.data import checksum
from research.discovery import costs, forward, freeze, model, panel, retained
from research.halftime import persistence, pilot
from research.intermission import receipts
from research.test_halftime import GAME, mark, price, setup, summary
from statseye.journal import Journal


def test_price_boundaries_and_inactive_volume():
    bars = np.zeros((3, 9, 5))
    bars[:, 3, :2] = [0.5, 0.51]
    bars[:, 8, :2] = [0.61, 0.4]
    bars[:, 8, 4] = [1, 0, 10]
    data = dict(
        bars=bars, market=np.full(3, 0.495), cut=np.zeros(3), after=np.array([301, 301, 300])
    )
    y = panel.target(data, 5)
    np.testing.assert_array_equal(y["observed"], [1, 1, 0])
    np.testing.assert_array_equal(y["active"], [1, 0, 0])
    np.testing.assert_allclose(y["net"], [0.06, 0.06, 0])


def test_equal_time_history_and_release():
    t = np.array([0, 0, 5, 5, 10])
    x = np.ones((len(t), 1))
    actual = np.full((len(t), 2), 0.03)
    got = model.predict(x, t, t + 5, actual)
    np.testing.assert_array_equal(got[:2], np.zeros((2, 2)))
    np.testing.assert_allclose(got[2:], 0.03)
    after = retained.forecast(x, t, t + 6, actual[:, 0], np.full(len(t), 0.5))
    np.testing.assert_allclose(after, [0, 0, 0, 0, 0.01])


def test_ladder_uses_only_same_participant_and_stat():
    d = dict(
        participant=np.array([0, 0, 0, 0, 1]),
        market=np.array([0.2, 0.5, 0.7, 0.9, 0.8]),
        stat=np.array(["pts", "pts", "pts", "ast", "pts"]),
        strike=np.array([5, 3, 1, 2, 4]),
    )
    z = model.neighbors(d, np.arange(5) / 10, np.ones(5, bool), np.zeros(5))
    np.testing.assert_allclose(z[:, 4], [0, -0.05, 0, 0, 0])
    np.testing.assert_allclose(z[:, 7], [0.15, 0.1, 0.05, 0, 0])
    assert z[3, 0] == z[3, 1] == 0


def test_no_switch_and_fallback_to_payout():
    bars = np.full((3, 9, 5), np.nan)
    bars[:, 3, :2] = [0.51, 0.5]
    bars[:, 4, :2] = [0.5, 0.51]
    bars[2, 4, :2] = [0.53, 0.48]
    bars[:, 4, 4] = 1
    bars[:, 8, :2] = [0.65, 0.36]
    bars[:, 8, 4] = [1, 0, 5]
    d = dict(
        bars=bars,
        event=np.arange(3),
        cut=np.zeros(3),
        after=np.full(3, 301),
        first=np.array([0, 1, 1], bool),
        paid=np.array([0, 1, 0]),
        actual=np.array([0, 1, 0]),
    )
    take, side, _ = costs.intend(bars[:, 3, :2], np.full(3, 0.1), np.ones(3, bool))
    result, net = costs.simulate(d, take, side, 1)
    assert result["exits"] == result["held"] == 1
    np.testing.assert_allclose(net, [0.10, 0.48, 0], atol=1e-12)


def test_live_roundtrip_and_missed_deadlines(tmp_path):
    _, sources, models = setup()
    weights = json.loads((freeze.HERE / "freeze.json").read_text())["weights"]
    db = receipts.source.connect(tmp_path / "source.sqlite")
    try:

        def add(t, body):
            book = "markets" in body
            url = receipts.url(GAME) if book else receipts.source.ESPN + "summary?event=99"
            x = mark(t, body)

            def receive(_):
                return json.dumps(body).encode(), t, x.server

            assert (
                receipts.source.capture(db, "prices" if book else "99", url, receive, lambda: t - 1)
                is None
            )

        for t, b in [
            (2980, price()),
            (3001, summary()),
            (3100, price()),
            (3150, summary()),
            (3160, price()),
        ]:
            add(t, b)
        feed = pilot.Stream(sources.rows)
        feed.read(db, through=5)
        row = pilot.issue(feed.games["99"], sources, models, 5, lambda: 3181)
        with Journal(tmp_path / "parent.sqlite", "parent") as parent:
            parent.append("halftime", "002", row, after=parent.initial)
            entry = next(parent.replay())
        args = (entry, db, GAME, sources.mapping, weights)
        record = forward.record(*args, clock=lambda: 3182)
        assert record["prior"]["1"]["seq"] == 3
        assert len(record["lines"]) == 1
        for t in (3180, 3200, 3300):
            assert forward.record(*args, clock=lambda t=t: t) is None
        assert forward.record(*args, clock=iter([3183, 3200]).__next__) is None
        add(3210, summary())
        add(3220, price(yes_ask_dollars=".49", no_ask_dollars=".52"))
        add(3240, summary(period=3))
        add(3340, summary())
        add(3345, price())
        forward.verify(record, *args)
        with pytest.raises(ValueError, match="different issue"):
            forward.verify(dict(record, lines=[]), *args)
        plays, books = persistence.stream(db, GAME)

        def check(h, now, quoted=books):
            return forward.endpoint(record, row, GAME, sources.mapping, plays, quoted, h, now)

        assert check(1, 3239)[0]["status"] == "pending"
        status, lines = check(1, 3240)
        assert status["status"] == "checked"
        assert forward.outcomes(record, lines, 1)[0]["observed"] == pytest.approx(0.04)
        assert (
            check(1, 3240, [*books[:4], replace(books[3], at=3238, body=None)])[0]["status"]
            == "missing price"
        )
        assert check(3, 3360)[0]["status"] == "resumed"
        result = forward.grade([(record, row, GAME, sources.mapping, plays, books)], 3360)
        assert result["summary"]["1"]["all"]["moved"] == 1
        assert result["summary"]["3"]["all"]["moved"] == 0
        assert result["summary"]["5"]["all"]["n"] == 0
    finally:
        db.close()


def test_protocol_hashes():
    assert checksum(panel.HERE / "plan.md") == panel.PLAN
    assert checksum(panel.HERE / "retained.md") == retained.PLAN
    assert checksum(panel.HERE / "forward.md") == freeze.PLAN
