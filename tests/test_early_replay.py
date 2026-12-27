"""League comparisons can include the opening games without changing later forecasts."""

import os
import shutil
import threading
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")

from statseye.gui import history, league
from statseye.gui.desk import Desk, Needed, Opened
from statseye.gui.read import read
from statseye.gui.server import Server
from statseye.gui.work import WORK
from statseye.league_blend import Blend

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "adaptive.csv"


def games(n):
    return [
        dict(
            date=str(date(2024, 1, 1) + timedelta(days=i)),
            home=f"Team {i % 5}",
            away=f"Team {(i + 1) % 5}",
            home_score=str(i % 3),
            away_score="1",
        )
        for i in range(n)
    ]


@pytest.mark.parametrize("sport", [None, "soccer"])
def test_opening_games_match_the_release_example_and_leave_later_forecasts_intact(
    monkeypatch, sport
):
    rows = read(EXAMPLE.read_bytes(), "example.csv").rows
    options = dict(promotion=True, sport=sport)
    # Keep the previous two independent replays as a per-game reference.
    quick = list(history.replay(rows))
    selected = list(history.replay(rows, adaptive=True, **options))
    original = league.compare(rows, **options)
    issued = []
    components = Blend.components

    def capture(self, game):
        probabilities = components(self, game)
        if self.prior >= 20:
            issued.append((probabilities[0], probabilities[2 if sport else 1]))
        return probabilities

    monkeypatch.setattr(Blend, "components", capture)
    report = league.compare(rows[::-1], include_early=True, **options)
    assert report["warmup"] == 3
    assert (report["all"]["n"], report["all"]["dates"]) == (27, 9)
    short = report["2-19"]
    assert (short["n"], short["dates"]) == (18, 6)
    assert short["quick"] == pytest.approx(0.335752460387)
    assert short["adaptive"] == pytest.approx(0.313468639200 if sport else 0.322435491321)
    later = report["standard"]
    assert (later["n"], later["dates"]) == (9, 3)
    assert later == report["20-99"] and "100+" not in report
    assert short["experience"]["both_new"]["n"] == 12
    for group in (short, later, report["all"]):
        parts = group["experience"].values()
        assert sum(part["n"] for part in parts) == group["n"]
        for key in ("quick", "adaptive"):
            weighted = sum(part[key] * part["n"] for part in parts) / group["n"]
            assert weighted == pytest.approx(group[key])
    assert original["all"] == {k: later[k] for k in ("n", "quick", "adaptive")}
    assert len(issued) == 9
    for pair, old, new in zip(issued, quick, selected, strict=True):
        assert pair == (old.prediction, new.prediction)


def test_minimum_requires_a_win_and_a_whole_later_date():
    rows = games(4)
    rows[:2] = [r | {"home_score": "1"} for r in rows[:2]]
    for incomplete in (rows[:2], rows[:3], rows[:3] + [rows[3] | {"date": rows[2]["date"]}]):
        with pytest.raises(ValueError, match="at least 2 results .* including a win"):
            league.compare(incomplete, include_early=True)
    report = league.compare(rows, include_early=True)
    assert report["warmup"] == 3
    assert report["all"] == report["2-19"]
    assert report["all"]["n"] == report["all"]["dates"] == 1
    assert "standard" not in report
    with pytest.raises(ValueError, match="at least 20 results"):
        league.compare(rows)
    with pytest.raises(ValueError, match="draw"):
        league.compare(rows, sport="basketball", draws="never", include_early=True)


def test_cutoffs_use_whole_dates_and_all_games_have_the_same_weight():
    rows = games(103)
    rows[20]["date"] = rows[19]["date"] + "T22:00"
    rows[100]["date"] = rows[99]["date"] + "T14:00"
    report = league.compare(rows, sport="soccer", include_early=True)
    assert report["warmup"] == 2
    for band, n, dates in (
        ("2-19", 19, 18),
        ("20-99", 80, 79),
        ("100+", 2, 2),
        ("standard", 82, 81),
        ("all", 101, 99),
    ):
        assert (report[band]["n"], report[band]["dates"]) == (n, dates)
    for method in ("quick", "adaptive"):
        summed = sum(report[k][method] * report[k]["n"] for k in ("2-19", "20-99", "100+"))
        assert report["all"][method] == pytest.approx(summed / 101)


def test_a_newcomers_two_games_on_one_date_use_only_earlier_results():
    rows = games(6)
    today = [
        rows[0] | dict(date="2024-01-07T08:00", home="New"),
        rows[1] | dict(date="2024-01-07T17:00", away="New"),
    ]
    # Both opponents must have at least five earlier appearances.
    for row in rows:
        row.update(home="Team 1", away="Team 2")
    blank = [r | dict(home_score="", away_score="") for r in today]
    forecasts = league.forecast(rows + blank, sport="soccer")["round_games"]
    for home in ("0", "99"):
        completed = [r | dict(home_score=home, away_score="1") for r in today]
        report = league.compare(rows + completed[::-1], sport="soccer", include_early=True)
        first = report["2-19"]["experience"]["debut"]
        assert first["n"] == 2
        for method, key in (("blend", "adaptive"), ("quick", "quick")):
            errors = [
                history._error(g["probabilities"][method], 2 if home == "0" else 0)
                for g in forecasts
            ]
            assert first[key] == pytest.approx(sum(errors) / 2)


def test_extended_worker_keeps_competitions_and_cached_standard_replay_separate():
    def now(what, *given):
        return SimpleNamespace(state="done", value=WORK[what](*given))

    raw = EXAMPLE.read_text().replace("date,", "competition,date,").replace("\n202", "\nA,202")
    raw += "B,2024-09-10,2024,Cinder,Ashwick,7,0\n"
    opened = Opened(read(raw.encode(), "league.csv"), run=now)
    opts = dict(about="A", sport="soccer", draws="auto")
    opened.learn("adaptive_promotion_history", **opts)
    with pytest.raises(Needed):
        opened.ask("adaptive_promotion_bands", opts)
    opened.learn("adaptive_promotion_bands", **opts)
    report = opened.ask("adaptive_promotion_bands", opts)
    assert report["warmup"] == 3 and report["all"]["n"] == 27
    assert opened.ask("adaptive_promotion_history", opts)["all"]["n"] == 9
    for changed in ({"about": "B"}, {"sport": "tennis"}, {"draws": "allowed"}):
        with pytest.raises(Needed):
            opened.ask("adaptive_promotion_bands", opts | changed)


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER for Chrome")
def test_comparison_switches_between_history_ranges_in_the_browser():
    from playwright.sync_api import sync_playwright

    with Server(Desk(), 0) as server, sync_playwright() as playwright:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = playwright.chromium.launch(
                executable_path=shutil.which(os.environ["STATSEYE_BROWSER"])
            )
            page = browser.new_page(viewport={"width": 340, "height": 800})
            page.goto(server.address)
            page.locator("input[type=file]").set_input_files(EXAMPLE)
            page.get_by_role("tab", name="Adaptive league").click()
            panel = page.get_by_role("tabpanel")
            panel.get_by_label("Forecast model").select_option("blend")
            panel.get_by_label("Sport").select_option("soccer")
            panel.get_by_label("Promotion and relegation").check()
            panel.get_by_role("button", name="Compare forecasts").click()
            choice = panel.get_by_label("Earlier league results")
            assert choice.input_value() == "standard"
            panel.get_by_text("9 games on 3 dates").wait_for()
            choice.select_option("2-19")
            panel.get_by_text("18 games on 6 dates").wait_for()
            panel.get_by_text("3 games used only for training", exact=False).wait_for()
            panel.get_by_role("row").filter(has_text="Both under 5 games").wait_for()
            assert "0.313469" in panel.get_by_role("row").filter(has_text="All games").inner_text()
            panel.get_by_label("Forecast model").select_option("adaptive")
            panel.get_by_role("button", name="Compare forecasts").click()
            assert choice.input_value() == "2-19"
            assert "0.322435" in panel.get_by_role("row").filter(has_text="All games").inner_text()
            choice.select_option("all")
            panel.get_by_text("27 games on 9 dates").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            # A league with no fixtures and just two match dates still has one date to check.
            page.get_by_role("button", name="Open another file").click()
            raw = b"\n".join(EXAMPLE.read_bytes().splitlines()[:7])
            page.locator("input[type=file]").set_input_files(
                {"name": "short.csv", "mimeType": "text/csv", "buffer": raw}
            )
            page.get_by_role("tab", name="Adaptive league").click()
            panel.get_by_role("button", name="Compare forecasts").click()
            panel.get_by_text("3 games on 1 date").wait_for()
            assert choice.input_value() == "2-19"
            # A sparse, changing league. Both sides have 15 games before the shift.
            page.get_by_role("button", name="Open another file").click()
            form = "date,home,away,home_score,away_score\n" + "".join(
                f"2025-01-{i + 1:02d},A,B,{int(i >= 10)},{int(i < 10)}\n" for i in range(17)
            )
            page.locator("input[type=file]").set_input_files(
                {"name": "form.csv", "mimeType": "text/csv", "buffer": form.encode()}
            )
            page.get_by_role("tab", name="Adaptive league").click()
            panel.get_by_role("button", name="Compare forecasts").click()
            row = panel.get_by_role("row").filter(has_text="After a change in form")
            assert row.get_by_role("cell").first.inner_text() == "2"
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            browser.close()
        finally:
            server.shutdown()


def test_form_uses_prior_dates_only_and_resets_at_the_season_boundary():
    # Ten losses, then two wins and three losses. The change is exactly 40 points.
    rows = [
        dict(
            date=f"2025-01-{i + 1:02d}",
            season="one",
            home="A",
            away="B",
            home_score=int(i in {10, 11}),
            away_score=int(i not in {10, 11}),
        )
        for i in range(15)
    ]
    last = rows[-1] | dict(date="2025-01-16", home_score=1, away_score=0)

    def compare(other):
        return league.compare(rows + other, include_early=True, sport="soccer")

    assert "swing" not in compare([])["all"]
    assert "swing" not in compare([last | dict(season="two")])["all"]
    assert "swing" not in compare([last | dict(away="New")])["all"]
    two = [last, last | dict(home="B", away="A", home_score=0, away_score=1)]
    score = compare(two)["2-19"]["swing"]
    assert score["n"] == 2
    assert score == compare(two[::-1])["all"]["swing"]
    assert "standard" not in compare(two)
    # Turn a win into a draw. This falls below the threshold.
    rows[10]["home_score"] = 0
    assert "swing" not in compare([last])["all"]
