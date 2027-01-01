"""Opting into Blend must select the same model for future fixtures and historical checks."""

import csv
import io
import json
import os
import shutil
import threading
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")

from statseye import cli
from statseye.adaptive import upcoming
from statseye.gui import history, league
from statseye.gui.desk import Desk, Needed, Opened
from statseye.gui.read import Refused, read
from statseye.gui.server import Server
from statseye.gui.work import WORK
from statseye.league_blend import DRAW_MODES, SPORTS

HEADER = "date,competition,season,home,away,home_score,away_score,neutral\n"
PAST = "".join(f"2025-01-{i:02},League,1,A,B,{i % 2},{1 - i % 2},1\n" for i in range(1, 23))
GAMES = HEADER + PAST + "2025-03-01T10:00,League,2,New,A,,,1\n"
TIED = GAMES.replace(",A,B,1,0,1", ",A,B,0,0,1", 1)


def now(what, *given):
    return SimpleNamespace(state="done", value=WORK[what](*given))


@pytest.mark.parametrize("draws", DRAW_MODES)
@pytest.mark.parametrize("promotion", (False, True))
def test_blend_replay_matches_fixtures_and_ignores_same_day_results(draws, promotion):
    options = dict(sport="soccer", draws=draws, promotion=promotion)
    rows = list(csv.DictReader(io.StringIO(GAMES)))
    past, fixture = rows[:-1], rows[-1]
    later = fixture | dict(date="2025-03-01T12:00", away="B")
    games = upcoming(past + [fixture, later], **options)
    assert len(games) == 2
    for g in games:
        assert (g["through"], g["prior"], g["home_games"]) == ("2025-01-22", 22, 0)
    for won in (0, 1):
        results = [r | dict(home_score=won, away_score=1 - won) for r in (fixture, later)]
        checked = list(history.replay([*past, *results][::-1], adaptive=True, **options))
        for forecast, game in zip(checked[-2:], games, strict=True):
            assert (forecast.home, forecast.away) == (game["home"], game["away"])
            assert forecast.prediction == (game["win"], game["level"], game["lose"])
        report = league.compare(past + results, **options)
        assert report["debut"]["n"] == 2
        assert report["debut"]["adaptive"] == pytest.approx(
            sum(history._error(g.prediction, g.outcome) for g in checked[-2:]) / 2
        )


def test_blend_options_separate_jobs_and_keep_the_original_answer():
    file = Opened(read(GAMES.encode()), run=now)
    file.learn("adaptive", "League")
    original = file.ask("adaptive", {"about": "League"})
    keys = set()
    for sport in SPORTS:
        for draws in DRAW_MODES:
            options = dict(about="League", sport=sport, draws=draws)
            with pytest.raises(Needed) as needed:
                file.ask("adaptive", options)
            key = file.learn("adaptive", **options)
            assert key == needed.value.key and key not in keys
            keys.add(key)
            answer = file.ask("adaptive", options)
            assert file.ask("adaptive", options) is answer
            assert answer["games"] == upcoming(file.file.rows, **options)
            with pytest.raises(Needed):
                file.ask("adaptive_history", options)
            with pytest.raises(Needed):
                file.ask("adaptive_promotion", options)
    assert file.ask("adaptive", {"about": "League"}) is original


def test_invalid_model_combinations_cannot_silently_fall_back():
    file = Opened(read(GAMES.encode()), run=now)
    for options in (
        dict(sport="unknown"),
        dict(sport="tennis", draws="maybe"),
        dict(draws="never"),
    ):
        with pytest.raises(Refused):
            file.learn("adaptive", **options)
        with pytest.raises(Refused):
            file.ask("adaptive", options)
    with pytest.raises(Refused):
        file.learn("who", sport="soccer")
    with pytest.raises(ValueError, match="Blend"):
        list(history.replay(file.file.rows, sport="soccer"))
    with pytest.raises(ValueError, match="Blend"):
        list(history.replay(file.file.rows, adaptive=True, draws="allowed"))
    with pytest.raises(ValueError, match="Blend"):
        upcoming(file.file.rows, draws="allowed")


def test_blend_cli_prints_the_selected_method_and_probabilities(tmp_path, capsys):
    path = tmp_path / "league.csv"
    path.write_text(GAMES, encoding="utf-8")
    for mode in DRAW_MODES:
        args = ["adaptive", str(path), "--promotion", "--blend", "soccer", "--draws", mode]
        assert cli.main(args) == 0
        text, err = capsys.readouterr()
        assert not err and "Blend" in text and f"draws {mode}" in text and "promotion on" in text
        (g,) = upcoming(
            list(csv.DictReader(io.StringIO(GAMES))), sport="soccer", promotion=True, draws=mode
        )
        assert f"home win {g['win']:.1%}" in text and f"draw {g['level']:.1%}" in text
        assert f"away win {g['lose']:.1%}" in text


@pytest.mark.parametrize(
    "args",
    [
        ["--draws", "auto"],
        ["--blend"],
        ["--blend", "unknown"],
        ["--blend", "soccer", "--draws", "sometimes"],
        ["--blend", "other", "--blend", "soccer"],
        ["--blend", "other", "--draws", "never", "--draws", "allowed"],
    ],
)
def test_invalid_blend_flags_are_usage_errors(args, capsys):
    assert cli.main(["adaptive", "games.csv", *args]) == 2
    assert "statseye adaptive" in capsys.readouterr().err


def test_draw_conflict_fails_forecast_and_comparison_without_emitting_output(tmp_path, capsys):
    path = tmp_path / "games.csv"
    path.write_text(TIED, encoding="utf-8")
    args = ["adaptive", str(path), "--blend", "basketball"]
    assert cli.main([*args, "--draws", "never"]) == 1
    text, err = capsys.readouterr()
    assert not text and "draw" in err.lower()
    with pytest.raises(ValueError, match="draw"):
        league.compare(read(TIED.encode()).rows, sport="basketball", draws="never")
    assert cli.main(args) == 0
    assert "draw 0.0%" not in capsys.readouterr().out


def test_score_saved_blend_uses_metadata_and_saved_probabilities(tmp_path, capsys, monkeypatch):
    path, results = tmp_path / "blend.json", tmp_path / "results.csv"
    results.write_text(HEADER + "2025-03-01,League,2,New,A,2,1,1\n", encoding="utf-8")
    saved = dict(
        format="statseye-fixtures-v1",
        version="0.1.0",
        saved_at="2025-01-28T09:00:00Z",
        method="adaptive-blend",
        sport="soccer",
        draws="auto",
        promotion=False,
        games=[
            dict(
                date="2025-03-01",
                through="2025-01-22",
                about="League",
                home="New",
                away="A",
                win=0.3,
                level=0.2,
                lose=0.5,
            )
        ],
    )
    monkeypatch.setattr(history.Blend, "forecast", lambda *_: pytest.fail("No refitting"))
    args = ["score-saved", str(path), str(results)]
    path.write_text(json.dumps(saved))
    assert cli.main(args) == 0
    text = capsys.readouterr().out
    assert "Blend · sport soccer · draws auto · promotion off" in text
    assert "saved chance 30.00%" in text and "Mean half Brier score 0.390000" in text
    path.write_text(json.dumps(saved | dict(draws="unknown")))
    assert cli.main(args) == 1
    out, err = capsys.readouterr()
    assert not out and "Blend" in err


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER for Chrome")
def test_blend_in_browser_switches_model_and_exports_choices():
    from playwright.sync_api import sync_playwright

    with Server(Desk(), 0) as server, sync_playwright() as playwright:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = playwright.chromium.launch(
                executable_path=shutil.which(os.environ["STATSEYE_BROWSER"])
            )
            page = browser.new_page(viewport={"width": 360, "height": 850})
            page.goto(server.address)
            page.locator("input[type=file]").set_input_files(
                {"name": "season.csv", "mimeType": "text/csv", "buffer": GAMES.encode()}
            )
            page.get_by_role("tab", name="Adaptive league").click()
            panel = page.get_by_role("tabpanel")
            model = panel.get_by_label("Forecast model")
            assert model.input_value() == "adaptive"
            assert not panel.get_by_label("Sport").is_visible()
            model.select_option("blend")
            panel.get_by_label("Sport").select_option("soccer")
            panel.get_by_label("Draw rule").select_option("allowed")
            panel.get_by_label("Promotion and relegation").check()
            panel.get_by_role("region", name="Blend forecasts").wait_for()
            with page.expect_download() as action:
                panel.get_by_role("button", name="Download CSV").click()
            with action.value.path().open(encoding="utf-8-sig") as f:
                (record,) = csv.DictReader(f)
            panel.get_by_text("Save forecasts for later scoring").click()
            with page.expect_download() as action:
                panel.get_by_role("button", name="Save forecasts JSON").click()
            export = json.loads(action.value.path().read_text())
            assert record["promotion"] == "1" and export["promotion"] is True
            assert export["games"][0]["date"] == "2025-03-01"
            for name, value in [
                ("method", "adaptive-blend"),
                ("sport", "soccer"),
                ("draws", "allowed"),
            ]:
                assert export[name] == record[name] == value
            assert float(record["level"]) == pytest.approx(export["games"][0]["level"], abs=1e-4)
            panel.get_by_role("button", name="Compare forecasts").click()
            panel.get_by_role("columnheader", name="Blend").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            panel.get_by_label("Draw rule").select_option("never")
            panel.get_by_role("button", name="Compare forecasts").wait_for()
            assert not panel.get_by_role("columnheader", name="Blend").count()
            model.select_option("adaptive")
            panel.get_by_role("region", name="Adaptive forecasts").wait_for()
            page.get_by_role("button", name="Open another file").click()
            page.locator("input[type=file]").set_input_files(
                {"name": "tied.csv", "mimeType": "text/csv", "buffer": TIED.encode()}
            )
            page.get_by_role("tab", name="Adaptive league").click()
            model.select_option("blend")
            panel.get_by_label("Draw rule").select_option("never")
            panel.get_by_text("Draws are disabled", exact=False).first.wait_for()
            assert not panel.get_by_role("button", name="Download CSV").count()
            panel.get_by_label("Draw rule").select_option("auto")
            panel.get_by_role("region", name="Blend forecasts").wait_for()
            assert not panel.get_by_text("Draws are disabled", exact=False).count()
            browser.close()
        finally:
            server.shutdown()


def test_basketball_matchup_history_agrees_for_future_games_and_replay():
    from statseye.adaptive import league_days
    from statseye.league_blend import Blend

    rows = list(csv.DictReader(io.StringIO(GAMES)))[:-1]
    rows[-1]["away"] = "C"
    fixture = rows[0] | dict(date="2025-01-23", home_score="", away_score="")
    options = dict(sport="basketball", draws="never")
    (future,) = upcoming([*rows, fixture], **options)
    completed = fixture | dict(home_score=101, away_score=99)
    scored = list(history.replay([*rows, completed], adaptive=True, **options))[-1]
    assert scored.prediction == (future["win"], future["level"], future["lose"])
    days = list(league_days({r["date"]: [r] for r in [*rows, completed]}))
    model = Blend([g for day in days[:-1] for g in day.games], **options)
    game = days[-1].games[0].contest
    assert model._match(game).basketball_gap < 0
    assert scored.prediction == model.forecast(game)


def test_tennis_return_after_loss_matches_replay_and_expires_on_future_dates():
    from statseye.adaptive import league_days
    from statseye.league_blend import Blend

    rows = list(csv.DictReader(io.StringIO(HEADER + PAST)))
    rows.append(rows[0] | dict(date="2025-01-23", away="C", home_score=1, away_score=0))
    fixtures = [
        rows[0] | dict(date=f"2025-01-{day}", home="C", home_score="", away_score="")
        for day in (27, 28)
    ]
    options = dict(sport="tennis", draws="never")
    near, far = upcoming([*rows, *fixtures[::-1]], **options)
    model = Blend(
        [g for day in league_days({r["date"]: [r] for r in rows}) for g in day.games], **options
    )
    for row, forecast, edge in zip(fixtures, (near, far), (-1, 0), strict=True):
        complete = row | dict(home_score=1, away_score=0)
        game = next(league_days({row["date"]: [complete]})).games[0].contest
        assert model._match(game).tour_loss_edge == edge
        played = list(history.replay([*rows, complete], adaptive=True, **options))[-1]
        assert played.prediction == (forecast["win"], forecast["level"], forecast["lose"])
        assert played.prediction == model.forecast(game)


def test_college_home_adjustment_matches_upcoming_and_replay_on_the_same_date():
    from statseye import any_sport
    from statseye.league_blend import Blend

    rows = list(
        csv.DictReader(
            io.StringIO(
                HEADER + "2025-09-01,League,1,A,X,21,7,0\n"
                "2025-09-01,League,1,B,Y,14,17,0\n"
                "2025-09-08,League,1,A,B,,,0\n"
            )
        )
    )
    # The app starts historical scoring after 20 earlier results.
    rows[2:2] = [rows[0] | dict(home=f"H{i:02}", away=f"V{i:02}") for i in range(18)]
    fixture = rows[-1]
    model = Blend(
        [any_sport.day_game(r["date"], r, i) for i, r in enumerate(rows[:-1])],
        sport="college-football",
    )
    c = any_sport.day_game(fixture["date"], fixture | dict(home_score=0, away_score=1), 0).contest
    assert model._match(c).football.home_reduction == 0.40
    expected = model.forecast(c)
    (p,) = upcoming(rows, sport="college-football")
    assert (p["win"], p["level"], p["lose"]) == expected
    for score in ("0", "35"):
        same_day = fixture | dict(home="Y", away="A", home_score=score, away_score="7")
        completed = fixture | dict(home_score="14", away_score="3")
        games = list(
            history.replay(
                [*rows[:-1], same_day, completed], adaptive=True, sport="college-football"
            )
        )
        assert next(g.prediction for g in games if g.home == "A" and g.away == "B") == expected
