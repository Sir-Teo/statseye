from datetime import timedelta

import numpy as np
import pytest

from research.coherent import pilot, project
from research.test_retention import AT, EVENT, SEC, book, schedule
from statseye import Ledger
from statseye.core import Fact, stamp
from statseye.journal import Journal
from statseye.nba_feeds import SOURCE

TIP = AT + pilot.LEAD
RELEASE = TIP + timedelta(hours=12)


def parameters():
    return dict(
        weights=dict.fromkeys(project.STATS, [1.0, 0.0, 0.0, 0.0]),
        corr=np.eye(5),
        rank=dict.fromkeys(("tree", "fitted"), np.full((2, 2, 2), 0.125)),
        density=np.ones((2, 2)),
    )


def parent():
    mass = dict(
        pts=[0.1, 0.1, 0.4, 0.4],
        reb=[0.5, 0.5],
        ast=[0.5, 0.5],
        fg3m=[0.6, 0.4],
        pra=[0.1, 0.1, 0.1, 0.2, 0.2, 0.3],
    )
    return dict(
        finished=stamp(TIP - pilot.w19.LEAD),
        watermark=1,
        players={k: dict(team=team, mass=mass) for k, team in zip("pqr", "abb", strict=True)},
    )


def result(at=RELEASE + SEC, revision=1):
    return Fact(
        scope=pilot.SCOPE,
        event_id=EVENT,
        source=SOURCE,
        kind="result",
        revision=revision,
        received_at=at,
        effective_at=TIP,
        value=dict(
            players={
                k: dict(team_id=t, min=5, pts=3, reb=0, ast=1, fg3m=1)
                for k, t in [("p", "a"), ("q", "b")]
            }
        ),
    )


def test_pra_withheld_through_scoring():
    params = parameters()
    roster = parent()["players"]
    context = dict(player="p", stat="pts", strike=3, mid=0.7, width=0.02, age=1.0)
    target = dict(context, stat="pra", strike=4, width=0.01)
    pred = project.project(params, roster, [context, target])
    assert pred == project.project(params, roster, [context])
    assert pred == project.project(params, roster, [context, dict(target, mid=0.1, age=2.0)])
    row = dict(teams=["a", "b"], players=pred, lines=[context, target])
    box = result().data["players"]
    scores = project.summarize([project.score(row, params, box)])
    assert (scores["appearances"], scores["withdrawn"], scores["tight"]) == (2, 1, 1)
    assert scores["scores"]["quoted"]["n"] == 1
    assert scores["scores"]["no_context"]["n"] == 1
    assert scores["brier"]["midpoint"] == pytest.approx(0.09)
    box["p"]["pts"] = 2
    with pytest.raises(ValueError, match="impossible"):
        project.score(row, params, box)


@pytest.mark.parametrize("void", [True, False])
def test_pinned_quotes_restart_and_grade(tmp_path, monkeypatch, void):
    source = parent()
    monkeypatch.setattr(pilot, "chain", lambda *args: ({}, source))
    with Ledger(tmp_path / "facts") as db, Journal(tmp_path / "log", "trial") as journal:
        db.append([schedule(tip=TIP), book(1, -15), book(2, -14, 0.60)])
        args = db, (), None, parameters(), journal
        trial = pilot.Trial(*args)
        assert not trial.issue(EVENT, TIP, lambda: AT - 16 * SEC)
        times = iter([AT - 3 * SEC, AT - SEC, AT])
        assert not trial.issue(EVENT, TIP, lambda: next(times))
        assert trial.issue(EVENT, TIP, lambda: AT - 4 * SEC)
        assert not trial.issue(EVENT, TIP, lambda: AT - 2 * SEC)
        assert trial.rows[EVENT]["lines"][0]["mid"] == pytest.approx(0.545)
        db.append([book(3, -12, 0.45), result()])
        if void:
            db.append([schedule(2, 10, TIP + SEC)])
        restarted = pilot.Trial(*args)
        assert restarted.rows == trial.rows
        assert restarted.cycle(lambda: RELEASE - SEC)["pending"] == [EVENT]
        if not void:
            assert restarted.cycle(lambda: RELEASE)["pending"] == [EVENT]
        out = restarted.cycle(lambda: RELEASE + SEC)
        assert not out["errors"]
        assert out["graded"] == int(not void)
        assert out["void"] == ([EVENT] if void else [])
        db.append([result(RELEASE + 2 * SEC, 2)])
        again = pilot.Trial(*args)
        assert again.grades == restarted.grades
        assert again.cycle(lambda: RELEASE + 3 * SEC)["head"] == out["head"]
        source["finished"] = stamp(AT - 70 * SEC)
        with pytest.raises(ValueError, match="forecast integrity"):
            pilot.Trial(*args)


def test_no_backfill_and_recheck_schedule(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "chain", lambda *args: None)
    with Ledger(tmp_path / "facts") as db, Journal(tmp_path / "log", "trial") as journal:
        db.append([schedule(tip=TIP)])
        trial = pilot.Trial(db, (), None, parameters(), journal)
        assert not trial.issue(EVENT, TIP, lambda: AT - SEC)
        monkeypatch.setattr(pilot, "chain", lambda *args: ({}, parent()))
        db.append([schedule(2, -10, TIP + SEC)])
        assert not trial.issue(EVENT, TIP, lambda: AT - 2 * SEC)
        assert not trial.issue(EVENT, TIP, lambda: AT + 5 * SEC)
        assert trial.cycle(lambda: AT + 5 * SEC)["missed"] == [EVENT]
        assert list(journal.replay()) == []


def test_latest_empty_book_clears_quote(tmp_path):
    with Ledger(tmp_path / "db") as db:
        db.append([book(1, -60), book(2, -16, None), book(3, -14)])
        _, lines = project.offers(db, EVENT, AT, db.watermark)
        assert lines == []


def test_transfer_updates_only_source_marginal():
    from research.coherent.transport import replace_source

    table = np.array([[0.4, 0.1], [0.15, 0.35]])
    np.testing.assert_allclose(replace_source(table, np.array([0.5, 0.5])), table.sum(0))
    np.testing.assert_allclose(replace_source(table, np.array([0.0, 1.0])), [0.3, 0.7])
    with pytest.raises(ValueError):
        replace_source(table, np.array([0.4, 0.4]))
    with pytest.raises(ValueError):
        replace_source(np.array([[1.0, -1.0], [1.0, 1.0]]), np.array([0.5, 0.5]))
