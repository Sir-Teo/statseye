"""Adversarial timing, ablation, coverage, routing and inference tests for E1."""

import json
import sqlite3
from contextlib import closing
from datetime import timedelta
from types import SimpleNamespace as Obj

import numpy as np
import pytest

from research.arena.data import checksum
from research.race.evaluate import EXTRA, paired, report, resolve, sample, weekly
from research.race.models import HERE, PROTOCOL, over
from research.race.project import eligible, finalize, game_lines, game_probs, health, player_lines
from research.race.store import Store
from research.race.width import correct
from statseye.core import canonical, instant, stamp
from statseye.exchange import EXCHANGE
from statseye.nba_feeds import SOURCE

TIP = instant("2026-12-13T20:00:00Z")
D = TIP - timedelta(minutes=30)


def decision(dt=0, tip=TIP, event="g"):
    finish = tip - timedelta(minutes=30) + timedelta(seconds=dt)
    estimate = dict(winner=0.6, margin=2.0, total=218.0)
    line = dict(
        expires=stamp(tip), price=0.5, independent=0.72, fallback=0.35, informed=0.55, routed=0.55
    )
    player = dict(play=0.7, minutes=18.0)
    rows = [
        dict(line, kind=k, line=v) for k, v in (("winner", 0.0), ("margin", 5.0), ("total", 215.5))
    ]
    rows.append(
        dict(
            line,
            kind="prop",
            stat="pts",
            player="pid",
            line=12.5,
            width=0.04,
            **dict.fromkeys(EXTRA, 0.6),
        )
    )
    return dict(
        event=event,
        teams=["h", "a"],
        starts=stamp(tip),
        finished=stamp(finish),
        cutoff=stamp(finish - timedelta(seconds=1)),
        estimates=dict(independent=estimate, fallback=estimate),
        players={"pid": dict(healthy=True, independent=player, fallback=player)},
        lines=rows,
    )


def fixtures(tip=TIP):
    s = Obj(
        data=dict(status="final", starts_at=stamp(tip), participants=["h", "a"]),
        source=SOURCE,
        event_id="g",
    )
    label = Obj(
        data=dict(
            teams={"h": {"pts": 110}, "a": {"pts": 105}}, players={"pid": dict(min=31, pts=13)}
        ),
        event_id="g",
        source=SOURCE,
        revision=1,
        available_at=tip + timedelta(hours=3),
    )
    return s, label


class Feed:
    watermark = 10

    def __init__(self, tip=TIP):
        self.s, self.label = fixtures(tip)

    def at(self, at, kind):
        if kind == "schedule":
            return [self.s]
        return [self.label] if at >= self.label.available_at else []


@pytest.fixture
def store(tmp_path):
    log = Store(tmp_path / "trial.db", "test")
    yield log
    log.close()


def test_frozen():
    assert checksum(HERE / "plan.md") == PROTOCOL


def test_insert_and_deadlines(store):
    store.append(decision(-181))
    assert store.select("g", TIP, D) is None
    store.append(decision(-180))
    assert store.select("g", TIP, D)["finished"] == stamp(D - timedelta(seconds=180))
    store.append(decision())
    store.append(decision(1))
    assert store.select("g", TIP, D) == decision()
    assert store.latest("g") == decision(1)
    assert store.select("g", TIP + timedelta(seconds=1), D) is None
    with pytest.raises(ValueError, match="regression"):
        store.append(decision())
    for sql in ["UPDATE decisions SET event='e'", "DELETE FROM decisions"]:
        with pytest.raises(sqlite3.IntegrityError):
            store.db.execute(sql)
    store.db.execute("DROP TRIGGER immutable")
    store.db.execute("UPDATE decisions SET hash='tampered' WHERE id=1")
    with pytest.raises(ValueError, match="integrity"):
        list(store.rows())


def test_no_cherry_picking(store):
    store.append(decision(-120))
    newer = decision(-30)
    newer["lines"][0]["expires"] = stamp(D)
    store.append(newer)
    s, label = fixtures()
    games, groups, skips = sample(store, {"g": s}, {"g": label}, TIP + timedelta(days=1), 30)
    assert groups == {"graded": ["g"]}
    assert skips == {"expired": 1, "push": 1}
    assert [c["kind"] for c in games[0][1]] == ["total", "prop"]
    s.data["status"] = "postponed"
    assert sample(store, {"g": s}, {}, TIP, 30)[1] == {"excluded": ["g"]}
    s.data.update(status="final", starts_at=stamp(TIP + timedelta(seconds=31)))
    assert sample(store, {"g": s}, {}, TIP, 30)[1] == {"missed": ["g"]}


def test_complete_scorecard_and_correction(store):
    store.append(decision())
    feed = Feed()
    assert report(store, feed, D)["leads"]["30"]["events"] == {"pending": ["g"]}
    at = TIP + timedelta(days=1)
    out = report(store, feed, at)
    canonical(out)
    v = out["leads"]["30"]
    assert v["skipped"]["push"] == 1
    assert v["scores"]["prop"]["scores"]["informed"]["brier"] == pytest.approx(0.45**2)
    assert v["all_candidates"]["routed_minutes_mae"]["mean"] == 13
    assert out["leads"]["5"]["events"]["missed"] == ["g"]
    feed.label.revision += 1
    feed.label.data["players"]["pid"]["pts"] = 4
    updated = report(store, feed, at)["leads"]["30"]
    assert updated["scores"]["prop"]["scores"]["informed"]["brier"] == pytest.approx(0.55**2)
    assert updated["labels"]["g"]["revision"] == 2
    assert store.latest("g") == decision()


def test_label_embargo(store):
    feed = Feed()
    prior = dict(gram=np.eye(3).tolist(), rhs=np.zeros(3).tolist())
    store.append(decision())
    # Sunday evening's game has a label before the next Monday but is not 12 hours old.
    assert weekly(store, feed, TIP + timedelta(days=1), prior)["additional"] == 0
    assert weekly(store, feed, TIP + timedelta(days=8), prior)["additional"] == 1
    feed.label.available_at = D
    with pytest.raises(ValueError):
        resolve(decision(), feed.label, D)
    feed.label.available_at = TIP + timedelta(hours=3)
    feed.label.data["players"]["pid"]["min"] = 0
    assert resolve(decision(), feed.label, D)[1]["no_minutes"] == 1


def test_expiration_and_clock():
    row = decision()
    row["lines"][0]["expires"] = stamp(D)
    assert len(finalize(row, D)["lines"]) == 3
    assert finalize(decision(), TIP) is None
    with pytest.raises(ValueError):
        finalize(decision(), D - timedelta(seconds=2))


def test_unavailable_and_empty():
    teams = ["h", "a"]
    assert set(health(teams, None, D, D).values()) == {"missing"}
    report = Obj(
        published_at=D,
        data=dict(coverage={"h": "reported", "a": "pending"}, players={}, unresolved=[]),
    )
    assert health(teams, report, D, D) == {"h": "healthy", "a": "pending"}
    report.data["unresolved"].append({"team_id": "h"})
    assert health(teams, report, D, D)["h"] == "unresolved"
    report.published_at = D - timedelta(minutes=46)
    assert health(teams, report, D, D)["h"] == "stale"
    assert health(teams, report, D, D - timedelta(seconds=151))["h"] == "collector_stale"


def test_skip_started_and_historical():
    s, _ = fixtures()
    s.kind = "schedule"
    s.data["status"] = "scheduled"
    snap = Obj(mode="recorded", facts=[s], cutoff=D, event_id="g")
    assert eligible(snap, set()) is s
    assert eligible(snap, {"g"}) is None
    snap.mode = "historical"
    assert eligible(snap, set()) is None
    snap.mode = "recorded"
    for fact in (Obj(kind="lineup", source=SOURCE, data={"game_status": 2}), Obj(kind="result")):
        snap.facts = [s, fact]
        assert eligible(snap, set()) is None


def test_price_and_news_independence():
    def m(key):
        v = dict(intercept=0.2, weights={key: 0.25})
        return dict.fromkeys(("total", "margin", "winner"), v)

    models = dict(independent=m("lost_points"), fallback=m("rating"))
    x = dict(lost_points=1, rating=2, previous_price_rating=3)

    def run():
        return game_probs(models, x, [200, 0, 0, 0, 0])

    initial = run()
    x["previous_price_rating"] = 2000
    assert run() == initial
    x["lost_points"] = 20
    assert run()["fallback"] == initial["fallback"]
    assert run()["independent"] != initial["independent"]


def test_spread_and_push():
    assert over(5.0, 5.0, [-1, 0, 0, 1]) == 0.5
    assert over(5.0, 5.0, [0, 1, 1]) == pytest.approx(2.5 / 3)
    frame = dict(
        markets=[
            dict(
                market="spread",
                source=SOURCE,
                subject="espn.100.spread",
                state="active",
                probabilities=dict(home=0.51),
                line=-4.5,
                expires_at=stamp(TIP),
                revision=1,
            )
        ]
    )
    estimates = dict(independent={"margin": 5}, fallback={"margin": 3})
    models = dict.fromkeys(estimates, dict(margin_errors=[0, 0, 0]))
    r = game_lines(frame, models, estimates, False)[0]
    assert r["line"] == 4.5 and r["independent"] > r["fallback"] == r["routed"]
    frame["markets"][0]["state"] = "expired"
    assert not game_lines(frame, models, estimates, False)


def test_player_threshold_and_routing():
    book = dict(
        expires_at=stamp(TIP),
        stat="pts",
        quotes={"a": ["pid", 0.5, 0.52, 0.52], "b": ["pid", 1.5, 0.12, 0.90]},
    )
    snap = Obj(cutoff=D, facts=[Obj(kind="player_book", source=EXCHANGE, data=book, revision=3)])
    pmfs = dict(
        independent=dict(pts=np.array([[0.2, 0.5, 0.3]])),
        fallback=dict(pts=np.array([[0.8, 0.1, 0.1]])),
    )
    spec = dict(
        market=dict(coefficients=[0.0, 0.0, 0.2], calibration=[0.0, 0.0]),
        midpoint=dict(coefficients=[0.0, 0.0, 0.2]),
        width=dict(price_width=[0.0] * 4, width_model=[0.0] * 6),
    )

    def run(healthy):
        return player_lines(
            snap, {"pid": 0}, pmfs, {"pid": {"healthy": healthy}}, spec, [0.0, 0.0, 0.3]
        )

    (row,) = run(True)
    assert row["key"] == "a" and row["informed"] == row["routed"] == pytest.approx(0.56)
    assert row["adaptive"] == pytest.approx(0.59)
    assert run(False)[0]["routed"] == pytest.approx(0.2)
    book["expires_at"] = stamp(D)
    assert run(True) == []


def test_width_bound_and_pricing_control():
    settings = json.loads((HERE / "width.json").read_text())
    a, b = [correct(settings, 0.55, p, 0.02) for p in (0.1, 0.9)]
    assert a["price_width"] == b["price_width"]
    assert a["width_model"] != b["width_model"]
    assert 0.541 - 1e-12 <= a["bounded"] <= b["bounded"] <= 0.561 + 1e-12


def test_whole_week_inference():
    cases = [
        dict(starts=stamp(TIP + timedelta(weeks=i)), event=str(i), price=0.5, informed=0.6, y=1)
        for i in range(9)
    ]
    assert "interval975" not in paired(cases[:7], ("price", "informed"))["vs_price"]["informed"]
    summary = paired(cases, ("price", "informed"))
    assert summary["vs_price"]["informed"]["interval975"] == pytest.approx([-0.09, -0.09])
    canonical(summary)


def test_ready_after_full_cohort(store):
    from research.race.evaluate import monday, review

    first = monday(TIP)
    store.append(decision(tip=TIP, event="pilot"))
    origin = first + timedelta(days=7)
    games = {}
    for w in range(16):
        for j in range(25):
            tip = origin + timedelta(weeks=w, hours=6, minutes=j)
            k = f"g{w}-{j}"
            row = decision(tip=tip, event=k)
            store.append(row)
            s, label = fixtures(tip)
            s.event_id = label.event_id = k
            games[k] = s, label

    class Many:
        def at(self, at, kind):
            return [a if kind == "schedule" else b for a, b in games.values()]

    boundary = origin + timedelta(weeks=17)
    assert review(store, Many(), boundary - timedelta(days=1))["state"] == "collecting"
    r = review(store, Many(), boundary)
    assert r["state"] == "reviewed" and r["both_pass"]
    assert r["matched"]["prop"]["games"] == 400
    assert review(store, Many(), boundary + timedelta(weeks=3)) == r


def test_board_rejects_expired_and_before_price():
    from research.race.board import comparison

    row = decision()
    row["health"] = {"h": "healthy", "a": "pending"}
    assert comparison(row, "winner", D)[0] == 0.5
    assert comparison(row, "winner", TIP) == [None, 0.6, None, 0.6, 0.6]
    assert comparison(row, "total", TIP) == [None] * 5


def test_race_isolation_and_no_late_writes(tmp_path):
    path = tmp_path / "isolated.sqlite"
    with pytest.raises(ValueError, match="late"):
        with closing(Store(path, "one")) as a:
            a.append(decision(1800))
    with closing(Store(path, "one")) as a:
        a.append(decision())
    with closing(Store(path, "two")) as b:
        assert b.first() is None
        assert b.select("g", TIP, D) is None


def test_service_rejects_input_race_and_handles_item_failure(store):
    from research.race.service import issue

    class Engine:
        def prepare(self, view, at):
            pass

        def project(self, snap, heartbeat, adaptive):
            return decision()

    s, _ = fixtures()
    s.data["status"] = "scheduled"
    view = Obj(
        watermark=10,
        ledger=Obj(watermark=11),
        at=lambda t, kind: [s],
        snapshot=lambda *args, **kwargs: Obj(),
    )
    rows, errors = issue(Engine(), view, store, D, {}, clock=lambda: D)
    assert not rows and errors and store.first() is None
    view.ledger.watermark = 10
    rows, errors = issue(Engine(), view, store, D, {}, clock=lambda: D)
    assert len(rows) == 1 and not errors
    assert store.select("g", TIP, D) == decision()


def test_frozen_development_scores():
    r = json.loads((HERE / "experiments.json").read_text())
    assert r["plan"] == PROTOCOL and len(r["players"]["fits"]) == 4
    full = r["players"]["strata"]["all"]
    assert full["n"] == 9933 and full["games"] == 160
    assert full["scores"]["d3"]["brier"] == pytest.approx(0.2366182821)
    assert full["scores"]["width"]["brier"] < full["scores"]["market"]["brier"]
    assert all(v["n"] == 355 for v in r["games"].values())
    h = json.loads((HERE / "holdout.json").read_text())
    assert h["all"]["n"] == 508 and len(h["by_game"]) == 8
    assert h["all"]["brier"]["informed"] > h["all"]["brier"]["market"]
