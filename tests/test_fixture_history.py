"""Each refit must be a real fixture forecast from the information available that day."""

import csv
import json
import os
import shutil
import threading
from copy import deepcopy
from itertools import groupby

import pytest

pytest.importorskip("numpy")

from statseye import cli
from statseye.gui import answer, history, samples
from statseye.gui.desk import Desk, Opened
from statseye.gui.read import Refused, read
from statseye.gui.server import Server
from statseye.gui.work import WORK


def _rows(name="futsal"):
    return read(samples.csv_of(name).encode()).rows


def _upcoming(rows, date):
    return [
        r if r["date"][:10] < date else r | dict(home_score="", away_score="")
        for r in rows
        if r["date"][:10] <= date
    ]


def test_every_refit_matches_the_fixture_table_and_keeps_the_quick_comparisons():
    rows = _rows()
    original = deepcopy(rows)
    refit = WORK["fixture_history"](rows)
    quick = WORK["history"](rows)
    assert refit["refit"] and refit["scored"] == quick["scored"] == 24
    assert refit["warmup"] == quick["warmup"] == 20
    assert refit["baseline"] == quick["baseline"] and refit["rating"] == quick["rating"]
    for day, events in groupby(refit["events"], key=lambda e: e["date"]):
        games = answer.who(_upcoming(rows, day)).coming()["games"]
        expected = {(g["home"], g["away"]): g for g in games}
        for event in events:
            home, _, away = event["names"]
            g = expected.pop((home, away))
            assert event["prediction"] == [g["win"], g["level"] or 0.0, g["lose"]]
            assert event["prior"] == g["prior"]
        assert not expected
    assert rows == original
    assert refit["events"][-1]["prediction"][2] == pytest.approx(0.57861877)
    assert quick["events"][-1]["prediction"][2] == pytest.approx(0.52303276)


def test_refit_masks_same_day_scores_and_statistics_but_retains_pregame_inputs(monkeypatch):
    rows = _rows()[:22]
    for r in rows:
        r.update(
            home_known_rank="42",
            away_known_rank="5",
            home_shots="7",
            away_shots="2",
            home_players="A;B",
            away_players="C;D",
            line="3",
        )
    rows[-2]["date"] = rows[-2]["date"][:10] + "T23:00"
    rows[-1]["date"] = rows[-1]["date"][:10] + "T06:00"
    original = answer.who
    calls = []

    def observe(given, about):
        calls.append(given)
        assert len(given) == 22
        assert given[0]["home_shots"] == "7"
        for r in given[-2:]:
            assert r["home_score"] == r["away_score"] == ""
            assert "home_shots" not in r and "line" not in r
            assert r["home_known_rank"] == "42" and r["away_players"] == "C;D"
        return original(given, about)

    monkeypatch.setattr(answer, "who", observe)
    first = list(history.replay(rows, refit=True, timestamps=True))
    assert len(calls) == 1
    for row in rows[-2:]:
        row.update(home_score="999", away_score="0", line="99", home_shots="1000")
    changed = list(history.replay(rows[::-1], refit=True, timestamps=True))
    assert len(calls) == 2
    assert [e.prediction for e in first] == [e.prediction for e in changed]
    assert all(g.prior == 20 for g in first)
    expected = original(_upcoming(rows, rows[-1]["date"][:10])).coming()["games"]
    for g, match in zip(sorted(first, key=lambda g: g.date), expected, strict=True):
        assert (g.home, g.away, g.prediction[0]) == (match["home"], match["away"], match["win"])


def test_fixture_check_respects_selected_competition_and_ignores_later_results():
    games = [r | {"competition": "Cup"} for r in _rows()[:22]]
    other = [r | {"competition": "League", "date": "2024-12-01"} for r in _rows()[:12]]
    rows = other + games
    with pytest.raises(ValueError, match="Choose one"):
        history.check(rows, refit=True)
    with pytest.raises(ValueError, match="20 results"):
        history.check(rows, "League", refit=True)
    day = games[-1]["date"][:10]
    expected = answer.who(_upcoming(rows, day), "Cup").coming()["games"]
    future = games[0] | dict(date="2025-12-31", home_score="999", home_known_rank="1")
    replayed = list(history.replay(rows + [future], "Cup", refit=True))
    assert len(replayed) == 3
    assert replayed[-1].prior == 22
    for result in replayed[:2]:
        (fixture,) = [g for g in expected if g["home"] == result.home]
        assert result.prediction[0] == fixture["win"]
        assert result.prior == 20


def test_refit_does_not_change_race_checks():
    class NoJob:
        def __init__(self, what, *args):
            assert what == "look"

    file = Opened(read(samples.csv_of("golf").encode()), run=NoJob)
    with pytest.raises(Refused):
        file.learn("fixture_history")
    with pytest.raises(Refused):
        file.ask("fixture_history", {})


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_save_then_score_and_switch_between_replays(tmp_path, capsys):
    from playwright.sync_api import sync_playwright

    fixtures = samples.written(_upcoming(_rows(), "2025-05-10"))
    with Server(Desk(), 0) as server, sync_playwright() as playwright:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            browser = playwright.chromium.launch(
                executable_path=shutil.which(os.environ["STATSEYE_BROWSER"])
            )
            page = browser.new_page(viewport={"width": 320, "height": 780})
            page.goto(server.address)
            page.locator("input[type=file]").set_input_files(
                {"name": "fixtures.csv", "mimeType": "text/csv", "buffer": fixtures.encode()}
            )
            page.get_by_role("tab", name="Games to come").click()
            page.get_by_text("Save forecasts for later scoring").click()
            with page.expect_download() as action:
                page.get_by_role("button", name="Save forecasts JSON").press("Enter")
            path = tmp_path / "forecasts.json"
            action.value.save_as(path)
            data = json.loads(path.read_text())
            assert data["result_rule"] == "score"
            assert len(data["games"]) == 2
            assert data["games"][1]["lose"] == pytest.approx(0.57861877)
            results = tmp_path / "results.csv"
            results.write_text(samples.csv_of("futsal"), encoding="utf-8")
            assert cli.main(["score-saved", str(path), str(results)]) == 0
            assert "saved chance 57.86%" in capsys.readouterr().out
            page.get_by_role("button", name="Open another file").click()
            page.locator("input[type=file]").set_input_files(results)
            page.get_by_role("tab", name="Check forecasts").click()
            method = page.get_by_label("Replay method")
            for mode, probability in (("quick", 0.52303276), ("refit", 0.57861877)):
                method.select_option(mode)
                page.get_by_role("button", name="Run check").press("Enter")
                page.get_by_text("Review individual forecasts", exact=True).press("Enter")
                with page.expect_download() as action:
                    page.get_by_role("button", name="Download event CSV").press("Enter")
                assert (
                    action.value.suggested_filename
                    == ("refit" if mode == "refit" else "forecast") + "-events.csv"
                )
                with action.value.path().open(encoding="utf-8-sig") as stream:
                    (match,) = [
                        r
                        for r in csv.DictReader(stream)
                        if r["date"] == "2025-05-10" and r["name"] == "Eastfen"
                    ]
                assert float(match["forecast"]) == pytest.approx(probability)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            method.select_option("quick")
            page.get_by_text("Review individual forecasts", exact=True).wait_for()
            browser.close()
        finally:
            server.shutdown()
            thread.join()
