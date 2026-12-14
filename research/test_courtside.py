"""Cross-check the forward scorer on small CPU-only fixtures with no external inputs."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from research.courtside import books, grade, model, pilot, project
from research.courtside.dress import pages
from research.test_retention import AT, EVENT, SEC, TIP, book, schedule
from statseye import Ledger
from statseye.core import Fact, canonical, stamp
from statseye.journal import Journal
from statseye.nba_feeds import SOURCE

TAG = "26DEC14TORCHA"
SETTINGS = dict(
    params=[-1.0, 20.0, 17.0, 19.0, 0.05, 0.15, 0.12, 0.08, 0.04, 0.02, 0.01],
    reserve=np.full(128, 1 / 128).tolist(),
)
EST = dict(margin=-3.0, total=212.0)
Q = [("winner", 0, 1, 0.57, 0.01), ("total", 218.5, 1, 0.51, 0.02), ("margin", 4.5, -1, 0.26, 0.05)]


def test_snapshots_use_server_and_receipt_clocks_without_retries():
    calls = []

    def request(url):
        calls.append(url)
        return b"{}", AT - 20 * SEC

    for t in (AT - 76 * SEC, AT, AT + SEC):
        assert books.capture(books.SERIES[0], TAG, AT, request, lambda t=t: t) == {
            "error": "outside_window"
        }
    assert not calls
    times = iter([AT - 60 * SEC, AT - 19 * SEC])
    result = books.capture(books.SERIES[0], TAG, AT, request, lambda: next(times))
    assert result["body"] == "{}" and result["received"] == stamp(AT - 19 * SEC)
    assert len(calls) == 1 and "KXNBAGAME-" + TAG in calls[0]


@pytest.mark.parametrize(
    "field,delta", [("published", -121), ("published", -52), ("received", 1), ("start", -77)]
)
def test_bad_clock_loses_only_one_family(field, delta):
    data = pages(TAG, AT)
    data[books.SERIES[1]][field] = stamp(AT + delta * SEC)
    q, coverage = books.read(data, TAG, AT)
    assert len(q) == 2 and coverage[books.SERIES[1]] == "invalid snapshot time"


@pytest.mark.parametrize(
    "bad",
    ["cursor", "event", "duplicate", "inverted", "closed", "wide", "line", "json", "inactive"],
)
def test_malformed_incomplete_or_ineligible_books(bad):
    data = pages(TAG, AT)
    series = books.SERIES[1]
    page = data[series]
    obj = json.loads(page["body"])
    r = obj["markets"][0]
    if bad == "cursor":
        obj["cursor"] = "more"
    elif bad == "event":
        r["event_ticker"] = "other"
    elif bad == "duplicate":
        obj["markets"].append(r)
    elif bad == "inverted":
        r["yes_bid_dollars"] = "0.99"
    elif bad == "closed":
        r["close_time"] = stamp(AT)
    elif bad == "wide":
        r["yes_bid_dollars"] = "0.1"
    elif bad == "line":
        r["floor_strike"] = 3.5
    elif bad == "inactive":
        r["status"] = "settled"
    page["body"] = canonical(obj) if bad != "json" else "{"
    q, coverage = books.read(data, TAG, AT)
    assert {r[0] for r in q} == {"total", "winner"} and coverage[series] != 1


def test_keep_home_winner_only_and_do_not_reverse_away_spread():
    data = pages(TAG, AT)
    page = data[books.SERIES[0]]
    obj = json.loads(page["body"])
    obj["markets"].append(dict(obj["markets"][0], ticker=books.SERIES[0] + "-" + TAG + "-TOR"))
    page["body"] = canonical(obj)
    q, counts = books.read(data, TAG, AT)
    assert list(counts.values()) == [1, 1, 1]
    assert q[1][:3] == ("margin", 4.5, -1)
    assert q[1][4] == pytest.approx(0.02)
    assert q[0][3] == pytest.approx(0.555)


def test_locked_outcomes_absent_axes_and_hashes():
    laws = project.game(SETTINGS, EST, Q)
    assert len(laws) == 7
    assert project.summarize(laws)["locked"]["winner"] == pytest.approx(0.57)
    for m in laws.values():
        assert not m.mass[model.GRID.margin_bound].any()
    row = dict(estimates=EST, quotes=Q, laws=project.summarize(laws))
    result = grade.score_games(SETTINGS, row, (100, 110))
    assert result["midpoint"]["winner"] == pytest.approx(result["locked"]["winner"])
    with pytest.raises(ValueError, match="changed game prediction"):
        grade.score_games(SETTINGS, dict(row, quotes=Q[1:]), (100, 110))
    absent = project.game(SETTINGS, EST, [])
    assert set(absent) == {"base", "balanced", "all"}
    np.testing.assert_array_equal(absent["base"].mass, absent["all"].mass)
    assert "simple" not in project.game(SETTINGS, EST, Q[:1])


def test_player_exclusion_and_target_support():
    p = model.padded([[0.6, 0.4], [0.2, 0.8]])
    assert p.shape == (2, 128) and p.min() > 0
    laws = project.game(SETTINGS, EST, Q)
    parent = dict(
        teams=["a", "b"],
        quotes=Q,
        laws=project.summarize(laws),
        estimates=EST,
        roster={
            pid: dict(team=team, D1=m.tolist()) for pid, team, m in zip("pq", "ab", p, strict=True)
        },
    )
    late = {pid: dict(team=t, p={"full": 0.64}) for pid, t in zip("pq", "ab", strict=True)}
    out = project.players(SETTINGS, parent, late)
    assert set(out["forecasts"]["D1"]) == {"raw", *model.ARMS}
    snapshot = canonical(out)
    project.questions(out, [dict(key="a", stat="pts", player="p", strike=1, ask=[0.65, 0.36])])
    assert canonical(out) == snapshot
    with pytest.raises(ValueError, match="roster"):
        project.players(SETTINGS, parent, {"q": late["q"]})
    with pytest.raises(ValueError, match="prior"):
        model.padded([[0.6, 0.2]])


def test_one_question_per_game_tie_break_and_caps():
    base = ([[0.8, 0.2]], [0.7])
    full = ([[0.2, 0.8]], [0.7])
    players = dict(ids=["p"], forecasts=dict(D1=dict(raw=base, base=base, all=full)))
    lines = [dict(key=k, stat="pts", player="p", strike=1, ask=[0.51, 0.50]) for k in "ba"]
    x = project.questions(players, lines)
    assert x["signals"]["D1"]["key"] == "a" and x["signals"]["D1"]["side"] == 0
    assert x["lines"][0]["probs"]["D1"]["revision"] == pytest.approx(0.585)
    assert x == project.questions(players, lines[::-1])
    with pytest.raises(ValueError, match="duplicate"):
        project.questions(players, lines * 2)
    assert not project.questions(players, [])["signals"]


def test_delays_use_first_matching_receipt_and_preserve_pinned_absence(tmp_path):
    with Ledger(tmp_path / "db") as db:
        db.append([book(1, 62, 0.57), book(2, 65, 0.39), book(3, 181, 0.5)])
        order = dict(key="KXNBAPTS-TEST-A-1", side=0, limit=0.55)
        q = dict(
            signals={"D1": order}, lines=[dict(key=order["key"], strike=1, player="p", mid=0.55)]
        )
        row = dict(event=EVENT, questions=q, deadline=stamp(AT))
        before = db.watermark
        db.append([book(4, 301, 0.51)])
        out = grade.delays(db, row, AT + 390 * SEC, before)
        assert not out["D1/1"]["possible"] and out["D1/3"]["possible"]
        assert out["D1/5"]["movement"] is None
        assert grade.delays(db, row, AT + 390 * SEC, db.watermark)["D1/5"]["possible"]


def test_label_validation_and_paired_aggregation():
    panel = dict(ids=["p", "q", "r"], teams=["a", "b", "a"])
    box = dict(
        teams={"a": {"pts": 100}, "b": {"pts": 90}},
        players={"p": dict(team_id="a", min=8, pts=12), "r": dict(team_id="b", min=10, pts=4)},
    )
    np.testing.assert_array_equal(grade.labels(panel, box), [[1, 12], [0, 0], [0, 0]])
    assert grade.box_score(["b", "a"], box) == (90, 100)
    with pytest.raises(ValueError, match="partial"):
        grade.labels(panel, dict(players={"p": box["players"]["p"]}))
    rows = [
        dict(
            lead=30,
            void=False,
            game={"all": {"exact": 7 + i}, "base": {"exact": 8}, "simple": {"exact": 7.5}},
        )
        for i in range(2)
    ]
    del rows[1]["game"]["simple"]
    report = grade.report(rows + [dict(void=True)])
    assert report["games"]["30/all_vs_simple/exact"] == dict(mean=-0.5, n=1)
    assert report["games"]["30/all_vs_base/exact"] == dict(mean=-0.5, n=2)


class Source:
    def select(self, event, tip, at):
        return dict(
            model="e",
            event=event,
            teams=["a", "b"],
            starts=stamp(tip),
            watermark=1,
            cutoff=stamp(at - 60 * SEC),
            finished=stamp(at - 20 * SEC),
            estimates={"independent": EST},
            players={},
        )


def make_exp(db):
    return pilot.Experiment(
        db,
        Source(),
        SimpleNamespace(select=lambda *a: None),
        SimpleNamespace(model="e"),
        {},
        SETTINGS,
    )


def test_forecast_window_restart_and_changed_tip(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "tag_for", lambda *a: TAG)
    with Ledger(tmp_path / "db") as db, Journal(tmp_path / "j", "unit") as log:
        s = schedule()
        db.append([s])
        test = pilot.Trial(make_exp(db), log)
        test.step(s, 30, lambda: AT + 44 * SEC)
        assert not test.exp.rows
        late = iter([AT + 46 * SEC, AT + 48 * SEC, AT + 61 * SEC])
        test.step(s, 30, lambda: next(late))
        assert not test.exp.rows
        test.step(s, 30, lambda: AT + 46 * SEC)
        test.step(s, 30, lambda: AT + 47 * SEC)
        row = test.exp.rows[pilot.key(EVENT, 30)]
        assert row["missing"] == "roster" and not row["quotes"]
        assert len(list(log.replay())) == 1
        db.append([schedule(2, 61, TIP + SEC)])
        with pytest.raises(ValueError, match="early grade"):
            test.exp.resolve(row, TIP + 43199 * SEC, db.watermark)
        out = test.exp.resolve(row, TIP + 43200 * SEC, db.watermark)
        assert out["void"]
        test.save("grade", pilot.key(EVENT, 30), out)
        restarted = pilot.Trial(make_exp(db), log)
        assert restarted.head == test.head and restarted.exp.grades == test.exp.grades
        monkeypatch.setattr(Source, "select", lambda *a: None)
        with pytest.raises(ValueError, match="drift"):
            pilot.Trial(make_exp(db), log)


def test_already_started_blocks_decision(tmp_path):
    with Ledger(tmp_path / "db") as db:
        db.append(
            [
                schedule(),
                Fact(
                    scope=pilot.SCOPE,
                    event_id=EVENT,
                    source=SOURCE,
                    kind="lineup",
                    subject="a",
                    received_at=AT,
                    revision=1,
                    value={"game_status": 2},
                ),
            ]
        )
        assert not pilot.eligible(db, EVENT, TIP, ["a", "b"], AT, db.watermark)
