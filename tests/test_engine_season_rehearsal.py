"""A synthetic evaluator must never learn from its target season."""

import json
import shutil
from dataclasses import replace
from datetime import timedelta
from math import fsum
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")
from test_engine_season_rounds import other
from test_engine_season_travel import four

from statseye.core import stamp
from statseye.engine.season import __main__ as command
from statseye.engine.season import dynamics, places
from statseye.engine.season import rehearsal as r

assert four
TICK = timedelta(microseconds=1)


@pytest.fixture(scope="module")
def issued(tmp_path_factory):
    root = tmp_path_factory.mktemp("rehearsal")
    r.run(root, r.LAST)
    return root


def test_calendar_is_locked_to_local_noon_and_strictly_after_publication(tmp_path):
    assert r.run(tmp_path, r.PUBLICATION)["issued"] == []
    first, second, third, last = r.calendar()
    assert first - r.PUBLICATION == timedelta(days=7)
    assert [a.astimezone(r.ZONE).hour for a in r.calendar()] == [12] * 4
    assert second - first == timedelta(days=7, hours=1)
    assert last == r.LAST and third - second == timedelta(days=7)
    assert not r.run(tmp_path, first - TICK)["issued"]
    assert r.run(tmp_path, first)["issued"] == [stamp(first)]
    assert r.run(tmp_path, first + TICK)["issued"] == [stamp(first)]
    assert r.run(tmp_path, second)["issued"] == [stamp(first), stamp(second)]
    with pytest.raises(ValueError, match="future"):
        r.run(tmp_path, first)


def test_result_lock_before_opening_the_league(monkeypatch, tmp_path):
    monkeypatch.setattr(places, "league", lambda *a, **k: pytest.fail("read before lock"))
    with pytest.raises(ValueError, match="locked"):
        r.run(tmp_path, r.LOCK - TICK, score=True)
    with pytest.raises(ValueError, match="closed"):
        r.run(tmp_path, r.LOCK)
    assert not list(tmp_path.iterdir())


def test_no_real_season_or_other_cutoff(four):
    with pytest.raises(ValueError, match="invented"):
        r._issue(replace(four, invented=False), r.calendar()[0])
    with pytest.raises(ValueError, match="scheduled"):
        r._issue(four, r.calendar()[0] + TICK)


def test_an_outcome_reversed_after_issue_cannot_change_a_forecast(four, tmp_path, monkeypatch):
    monkeypatch.setattr(dynamics, "chosen", lambda *a: pytest.fail("cannot select a pace"))
    at = r.calendar()[0]
    late = four.read(at).season.remaining[-1].id

    def reverse(f, value):
        if f.kind == "result" and f.event_id == late:
            (a, x), (b, y) = value["score"].items()
            return {"score": {a: y, b: x}}
        return value

    changed = other(
        four, tmp_path / "changed.sqlite", back=timedelta(), season="2027", change=reverse
    )
    assert four.read(r.LOCK).season.table() != changed.read(r.LOCK).season.table()
    assert r._issue(four, at) == r._issue(changed, at)


def test_missing_game_is_excluded_for_both_teams_at_that_cutoff(four):
    at = r.calendar()[0]
    season = four.read(at).season
    missing = season.remaining[-1]
    less = replace(season, fixtures=tuple(f for f in season.fixtures if f != missing))

    def read(cutoff):
        assert cutoff == at
        return SimpleNamespace(season=less)

    held = r._issue(SimpleNamespace(invented=True, key=four.key, read=read), at)
    assert held["owed"] == dict.fromkeys(missing.sides, 1)
    assert held["excluded"] == dict.fromkeys(missing.sides, "incomplete schedule")
    assert len(held["rows"]) == 2
    assert all(set(pair) == set(r.WAYS) for pair in held["rows"].values())
    assert not r._issue(four, at)["owed"]


@pytest.mark.parametrize("fault", ["plan", "missing", "duplicate", "changed"])
def test_scoring_requires_all_issues_and_the_original_settings(issued, tmp_path, fault):
    folder = shutil.copytree(issued, tmp_path / "run")
    first = sorted(folder.glob("issue-*"))[0]
    if fault == "plan":
        plan = folder / "plan.json"
        plan.write_text(json.dumps(json.loads(plan.read_text()) | {"pace": 1}))
    elif fault == "missing":
        first.unlink()
    elif fault == "duplicate":
        shutil.copyfile(first, folder / "issue-extra.json")
    else:
        data = json.loads(first.read_text())
        next(iter(data["rows"].values())).pop("moving")
        first.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="changed|missing|differs"):
        r.run(folder, r.LOCK, score=True)
    assert not (folder / "report.json").exists()


def test_same_forecasts_and_scores_on_resume_with_no_replacement(issued, tmp_path, monkeypatch):
    monkeypatch.setattr(dynamics, "chosen", lambda *a: pytest.fail("cannot select a pace"))
    left = shutil.copytree(issued, tmp_path / "left")
    right = tmp_path / "right"
    r.run(right, r.calendar()[0])
    r.run(right, r.LAST)
    assert r.run(left, r.LOCK, score=True) == r.run(right, r.LOCK + TICK, score=True)
    report = left / "report.json"
    raw = report.read_bytes()
    assert raw == (right / "report.json").read_bytes()
    result = json.loads(raw)
    assert result["pairs"] == len(result["rows"]) == 12
    assert len(result["excluded"][stamp(r.LAST)]) == 4
    delta = (
        fsum(
            row["said"]["moving"]["score"] - row["said"]["frozen"]["score"]
            for row in result["rows"]
        )
        / 12
    )
    assert result["difference"] == pytest.approx(delta)
    with pytest.raises(ValueError, match="already"):
        r.run(left, r.LOCK, score=True)
    assert report.read_bytes() == raw


def test_command_uses_only_an_invented_clock(tmp_path, capsys):
    args = ["rehearse", "--into", str(tmp_path), "--at", stamp(r.PUBLICATION)]
    assert command.main(args) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "synthetic rehearsal"
    assert command.main([*args, "--score"]) == 2
    assert "locked" in capsys.readouterr().err


@pytest.mark.parametrize("status", ["canceled", "upcoming", "unresolved"])
def test_schedule_revisions_use_only_the_as_of_listing(four, status):
    at = r.calendar()[0]
    original = four.read(at).season
    game = original.remaining[0]
    revised = replace(game, starts=game.starts + timedelta(days=3), status=status)
    snapshot = replace(
        original, fixtures=tuple(revised if f.id == game.id else f for f in original.fixtures)
    )
    place = SimpleNamespace(
        invented=True, key=four.key, read=lambda _: SimpleNamespace(season=snapshot)
    )
    if status == "unresolved":
        with pytest.raises(ValueError, match="unusable"):
            r._issue(place, at)
        return
    issue = r._issue(place, at)
    assert issue["snapshot"] != original.id
    assert set(issue["excluded"]) == (set(game.sides) if status == "canceled" else set())
    assert set(issue["rows"]) == set(original.competition.ids) - set(issue["excluded"])
