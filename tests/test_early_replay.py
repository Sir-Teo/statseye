"""League comparisons can include the opening games without changing later forecasts."""

import csv
import os
import shutil
import threading
from datetime import date, timedelta
from itertools import permutations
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
BASKETBALL = EXAMPLE.with_name("basketball-rest.csv")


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
    assert short["adaptive"] == pytest.approx(0.310996172989 if sport else 0.322435491321)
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
    for key, checked in (("quick", quick), ("selected", selected)):
        top = later["picks"][key]
        assert top["n"] == sum(b["n"] for b in top["bands"]) == len(checked)
        assert top["forecast"] == pytest.approx(
            sum(max(g.prediction) for g in checked) / len(checked)
        )
        credit = 0
        for g in checked:
            best = max(g.prediction)
            tied = [i for i, p in enumerate(g.prediction) if best - p <= 1e-12]
            credit += (g.outcome in tied) / len(tied)
        assert top["observed"] == pytest.approx(credit)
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


def test_basketball_replay_compares_the_same_games_with_and_without_rest():
    rows = read(BASKETBALL.read_bytes()).rows
    result = league.forecast(rows, sport="basketball", collect_replay=True)
    assert [g.get("back_to_back") for g in result["games"]] == ["home", "away", None]
    report = result["_bands"]
    assert report == league.compare(rows[::-1], sport="basketball", include_early=True)
    assert "back_to_back" not in league.compare(rows, sport="soccer", include_early=True)["all"]
    # In the last three dates, Briar played on the 14th and 15th,
    # Eastfen and Ashwick on the 15th and 16th.
    adjusted = report["standard"]["back_to_back"]
    assert adjusted["n"] == 3
    # Both v35 forecasts include the venue adjustment. Removing rest alone
    # reverses the ±0.25 log-odds shift on the three affected fixtures.
    assert adjusted["before"] == pytest.approx(0.1423730175)
    assert adjusted["after"] == pytest.approx(0.1323692499)


@pytest.fixture
def league_page():
    if not os.getenv("STATSEYE_BROWSER"):
        pytest.skip("set STATSEYE_BROWSER for Chrome")
    from playwright.sync_api import sync_playwright

    with Server(Desk(), 0) as server, sync_playwright() as playwright:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = playwright.chromium.launch(
                executable_path=shutil.which(os.environ["STATSEYE_BROWSER"])
            )
            page = browser.new_page(viewport={"width": 320, "height": 820})
            page.goto(server.address)
            yield page
        finally:
            server.shutdown()


@pytest.mark.parametrize("sport", ["basketball", "ice-hockey"])
def test_back_to_back_fixtures_and_download_identify_the_correct_side(league_page, sport):
    page = league_page
    page.locator("input[type=file]").set_input_files(BASKETBALL)
    page.get_by_role("tab", name="Adaptive league").click()
    panel = page.get_by_role("tabpanel")
    panel.get_by_label("Forecast model").select_option("blend")
    panel.get_by_label("Sport", exact=True).select_option(sport)
    badges = panel.locator(".meet .name").filter(has_text="Back-to-back")
    badges.first.wait_for()
    assert [cell.splitlines()[0] for cell in badges.all_inner_texts()] == ["Ashwick", "Laurel"]
    with page.expect_download() as action:
        panel.get_by_role("button", name="Download CSV").click()
    with action.value.path().open(encoding="utf-8-sig") as source:
        assert [r["back-to-back side"] for r in csv.DictReader(source)] == ["home", "away", ""]
    panel.get_by_role("button", name="Compare forecasts").click()
    panel.get_by_text("Across 3 affected games", exact=False).wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_sort_and_filter_keep_the_three_models_attached_to_the_same_matchup(league_page):
    page = league_page
    teams = ["Ashwick", "Cinder", "Eastfen", "Briar", "Firth"]
    rows = EXAMPLE.read_text().splitlines()[:-3]
    rows.extend(f"2025-01-01,2025,{a},{b},," for a, b in permutations(teams, 2))
    page.locator("input[type=file]").set_input_files(
        {"name": "fixtures.csv", "mimeType": "text/csv", "buffer": "\n".join(rows).encode()}
    )
    page.get_by_role("tab", name="Adaptive league").click()
    panel = page.get_by_role("tabpanel")
    panel.get_by_label("Forecast model").select_option("blend")
    panel.get_by_label("Sport", exact=True).select_option("soccer")
    panel.get_by_label("Order by").select_option("disagreement")
    panel.get_by_label("Find a side").fill("bri")
    panel.get_by_role("button", name="View matchup").first.click()
    dialog = page.get_by_role("dialog")
    assert dialog.get_by_role("heading").inner_text() == "Eastfen vs Briar"
    assert dialog.locator("tbody tr td:first-of-type").all_inner_texts() == [
        "49.7%",
        "61.1%",
        "48.5%",
    ]
    assert "12.6 percentage points" in dialog.inner_text()
    dialog.get_by_role("button", name="Close").click()
    assert not dialog.is_visible()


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


def test_comparison_switches_between_history_ranges_in_the_browser(league_page):
    page = league_page
    page.locator("input[type=file]").set_input_files(EXAMPLE)
    page.get_by_role("tab", name="Adaptive league").click()
    panel = page.get_by_role("tabpanel")
    panel.get_by_label("Forecast model").select_option("blend")
    panel.get_by_label("Sport").select_option("soccer")
    panel.get_by_label("Promotion and relegation").check()
    compare = panel.get_by_role("button", name="Compare forecasts")
    compare.wait_for()
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    opener = panel.get_by_role("button", name="View matchup Ashwick vs Laurel")
    opener.click()
    detail = page.get_by_role("dialog", name="Matchup forecasts")
    assert "Only 1 earlier game in the 70–80% range" in detail.inner_text()
    assert "Draw · 6.7 percentage points" in detail.inner_text()
    assert detail.locator("tr.focus td").all_inner_texts() == ["71.5%", "15.8%", "12.7%"]
    assert detail.evaluate("d => d.scrollWidth <= d.clientWidth")
    page.keyboard.press("Escape")
    assert opener.evaluate("b => document.activeElement === b")
    assert not any("/api/" in url for url in requests)
    compare.click()
    fixture = panel.locator(".meet tbody tr").first.inner_text()
    assert all(p in fixture for p in ("71.5%", "15.8%", "12.7%"))
    choice = panel.get_by_label("Earlier league results")
    assert choice.input_value() == "standard"
    assert not any("/api/learn?" in url for url in requests)
    panel.get_by_text("9 games on 3 dates").wait_for()
    choice.select_option("2-19")
    panel.get_by_text("18 games on 6 dates").wait_for()
    panel.get_by_text("3 games used only for training", exact=False).wait_for()
    panel.get_by_role("row").filter(has_text="Both under 5 games").wait_for()
    assert "0.310996" in panel.get_by_role("row").filter(has_text="All games").inner_text()
    panel.get_by_text("Compare by date", exact=True).click()
    with page.expect_download() as action:
        panel.get_by_role("button", name="Download daily scores CSV").click()
    with action.value.path().open(encoding="utf-8-sig") as source:
        daily = list(csv.DictReader(source))
    assert len(daily) == 6 and sum(int(d["games"]) for d in daily) == 18
    assert {d["sport"] for d in daily} == {"soccer"}
    assert sum(float(d["Blend half Brier"]) for d in daily) / 6 == pytest.approx(0.31099617)
    assert daily[0]["largest gap home"] == "Eastfen"
    assert daily[0]["actual outcome"] == "draw"
    assert float(daily[0]["game Blend draw"]) == pytest.approx(0.2233691118)
    choice.select_option("all")
    picks = panel.get_by_role("region", name="Correct top picks")
    assert picks.locator("strong").all_inner_texts() == ["55.6%", "51.9%"]
    picks.get_by_text("Check confidence by range").click()
    picks.get_by_label("Show top picks for").select_option("quick")
    picks.get_by_role("region", name="Quick top picks by forecast range").wait_for()
    with page.expect_download() as action:
        picks.get_by_role("button", name="Download both models’ picks CSV").click()
    with action.value.path().open(encoding="utf-8-sig") as source:
        bands = list(csv.DictReader(source))
    for name, correct in (("Blend", 15), ("Quick", 14)):
        part = [b for b in bands if b["model"] == name]
        assert sum(int(b["games"]) for b in part) == 27
        assert sum(float(b["correct credit"]) for b in part) == correct
    assert "Leaving out 14 Sep 2024 puts Quick ahead." in panel.inner_text()
    assert panel.get_by_role("table", name="Half Brier by game and by date").is_visible()
    slider = panel.get_by_role("slider", name="Date to inspect")
    slider.wait_for()
    assert slider.get_attribute("aria-valuetext") == "14 September 2024"
    example = panel.get_by_role("table", name="Forecasts for Eastfen vs Ashwick")
    assert example.locator(".focus td").all_inner_texts() == ["22.3%", "0.0%"]
    slider.press("ArrowRight")
    assert "Firth vs Briar" in panel.locator(".date-inspector").inner_text()
    panel.get_by_role("button", name="Reset date to 14 Sep 2024").click()
    assert slider.evaluate("e => document.activeElement === e")
    assert panel.get_by_role("button", name="Previous date").is_disabled()
    slider.press("End")
    assert slider.get_attribute("aria-valuetext") == "9 November 2024"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    choice.select_option("2-19")
    assert slider.get_attribute("max") == "5"
    assert picks.get_by_label("Show top picks for").input_value() == "quick"
    assert "/ 18" in picks.inner_text()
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
    assert "Only one date was checked" in panel.inner_text()
    assert choice.input_value() == "2-19"
    panel.get_by_text("Compare by date", exact=True).click()
    panel.locator(".date-inspector").wait_for()
    assert not slider.count()
    assert not panel.get_by_role("button", name="Next date").count()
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


def test_daily_scores_use_whole_dates_and_omit_without_refitting():
    rows = games(10)
    for i in (4, 5, 6):
        rows[i]["date"] = rows[3]["date"] + f"T0{i}:00"
    report = league.compare(rows[::-1], sport="soccer", include_early=True)
    group = report["all"]
    daily = report["daily"]
    assert [d["prior"] for d in daily] == [2, 3, 7, 8, 9]
    assert [d["n"] for d in daily] == [1, 4, 1, 1, 1]
    for method in ("quick", "adaptive"):
        assert group[method] == pytest.approx(sum(d[method] * d["n"] for d in daily) / 8)
        assert group["by_date"][method] == pytest.approx(sum(d[method] for d in daily) / 5)
    remaining = {}
    for omitted in daily:
        keep = [d for d in daily if d is not omitted]
        total = sum((d["adaptive"] - d["quick"]) * d["n"] for d in keep)
        remaining[omitted["date"]] = total / sum(d["n"] for d in keep)
    for key, extreme in (("low", min), ("high", max)):
        assert group["omission"][key] == pytest.approx(extreme(remaining.values()))
        assert group["omission"][key + "_date"] == extreme(remaining, key=remaining.get)
    assert league.compare(rows[:3], include_early=True)["all"]["omission"] is None


@pytest.mark.parametrize("promotion", [False, True])
@pytest.mark.parametrize("sport,draws", [("soccer", "auto"), ("basketball", "allowed")])
def test_blend_preview_shares_one_fit_with_only_the_matching_replay(promotion, sport, draws):
    jobs = []

    def now(what, *given):
        jobs.append(what)
        return SimpleNamespace(state="done", value=WORK[what](*given))

    raw = EXAMPLE.read_text().replace("date,", "competition,date,").replace("\n202", "\nA,202")
    raw += "B,2024-09-10,2024,Cinder,Ashwick,7,0\n"
    opened = Opened(read(raw.encode(), "league.csv"), run=now)
    method = "adaptive_promotion" if promotion else "adaptive"
    opts = dict(about="A", sport=sport, draws=draws)
    key = opened.learn(method, **opts)
    forecast = opened.ask(method, opts)
    assert {k: v for k, v in forecast.items() if k != "pick_bands"} == league.forecast(
        opened.file.rows, promotion=promotion, future_only=True, **opts
    )
    assert "_bands" not in forecast
    assert sum(b["n"] for b in forecast["pick_bands"]) == 27
    assert opened.learn(method + "_bands", **opts) == key
    assert opened.ask(method + "_bands", opts) == league.compare(
        opened.file.rows, promotion=promotion, include_early=True, **opts
    )
    assert jobs == ["look", method]
    other = "adaptive" if promotion else "adaptive_promotion"
    for question, options in (
        (other + "_bands", opts),
        (method + "_history", opts),
        (method + "_bands", {"about": "A"}),
        (method + "_bands", opts | {"about": "B"}),
        (method + "_bands", opts | {"sport": "tennis"}),
        (method + "_bands", opts | {"draws": "never"}),
    ):
        with pytest.raises(Needed):
            opened.ask(question, options)


@pytest.mark.parametrize("sport", [None, "soccer"])
def test_date_example_matches_the_blank_fixtures_and_preserves_game_identity(sport):
    past = games(6)
    today = [
        dict(
            date=f"2024-01-07T{hour}:00",
            home="New",
            away="Team 1",
            neutral="1",
            game_id=game_id,
            home_score=score,
            away_score="1",
        )
        for hour, game_id, score in [(12, "match a", "2"), (18, "match b", "0")]
    ]
    fixtures = [r | dict(home_score="", away_score="") for r in today]
    paired = league.forecast(past + fixtures, sport="soccer")["round_games"]
    expected = []
    for raw, issued in zip(today, paired, strict=True):
        ps = issued["probabilities"]
        outcome = 0 if raw["home_score"] == "2" else 2
        selected = ps["blend" if sport else "adaptive"]
        expected.append(
            dict(
                home="New",
                away="Team 1",
                when=raw["date"],
                game_id=raw["game_id"],
                neutral=True,
                outcome=outcome,
                quick=ps["quick"],
                selected=selected,
                quick_error=history._error(ps["quick"], outcome),
                selected_error=history._error(selected, outcome),
            )
        )
    answer = max(expected, key=lambda e: abs(e["quick_error"] - e["selected_error"]))
    for batch in (today, today[::-1]):
        report = league.compare(past + batch, sport=sport, include_early=True)
        assert report["daily"][-1]["example"] == answer


@pytest.mark.parametrize("sport", [None, "soccer"])
def test_comparison_requires_two_earlier_games_including_a_win(sport):
    rows = games(3)
    for row in rows:
        row["date"] = "2024-01-01"
    assert not league.forecast(rows, sport=sport)["can_compare"]
    rows[-1]["date"] = "2024-01-02"
    assert league.forecast(rows, sport=sport)["can_compare"]
    rows[0]["home_score"] = "1"
    assert not league.forecast(rows, sport=sport)["can_compare"]
