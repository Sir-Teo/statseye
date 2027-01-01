"""Save all four forecasts together and grade the downloaded rounds in the local page."""

import csv
import json
import math
import os
import shutil
import threading
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("numpy")

from statseye.gui.server import Server

pytestmark = pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER")
HEADER = "date,competition,season,home,away,home_score,away_score\n"
PAST = "".join(f"2023-01-{i:02},League,1,A,B,{i % 2},{1 - i % 2}\n" for i in range(1, 11))
DAY1 = "2024-02-01,League,2,=F3,A,,\n2024-02-01,League,2,C,D,,\n"
DAY2 = "2024-02-03,League,2,B,A,,\n2024-02-03,League,2,E,F,,\n"


@pytest.fixture(scope="module")
def app():
    from playwright.sync_api import sync_playwright

    with Server(port=0) as server, sync_playwright() as playwright:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            executable = shutil.which(os.environ["STATSEYE_BROWSER"])
            assert executable
            browser = playwright.chromium.launch(executable_path=executable)
            yield browser, server.address
            browser.close()
        finally:
            server.shutdown()


@pytest.fixture
def page(app):
    browser, address = app
    page = browser.new_page(viewport={"width": 320, "height": 820}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        page.goto(address)
        yield page
        assert not errors
    finally:
        page.close()


def view(page, csv_data, rule="score"):
    header = HEADER.replace("_score", f"_{rule}")
    page.locator("input[type=file]").set_input_files(
        {"name": "league.csv", "mimeType": "text/csv", "buffer": (header + csv_data).encode()}
    )
    page.get_by_role("tab", name="Adaptive league").click()
    track = page.get_by_role("region", name="Track forecasts")
    assert not track.count()
    page.get_by_label("Forecast model").select_option("blend")
    page.get_by_label("Sport").select_option("soccer")
    page.get_by_label("Promotion and relegation").check()
    track.wait_for()
    return track


def save(page, track):
    with page.expect_response("**/api/round?*") as response, page.expect_download() as action:
        track.get_by_role("button", name="Save round JSON").press("Enter")
    raw = action.value.path().read_bytes()
    assert raw == response.value.body()
    data = json.loads(raw)
    assert data["id"][:12] in action.value.suggested_filename
    return data, {
        "name": action.value.suggested_filename,
        "mimeType": "application/json",
        "buffer": raw,
    }


def responsive(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_round_preview_date_selection_and_utc_cutoff(page):
    # The future fixture is eligible without accidentally issuing the historical fixture.
    future = (datetime.now(UTC).date() + timedelta(days=3)).isoformat()
    track = view(page, PAST + DAY1 + f"{future},League,3,A,<i>New</i>,,\n")
    date = track.get_by_label("Fixture date")
    date.wait_for()
    assert date.input_value() == future
    track.get_by_text("Preview all four models").click()
    table = track.get_by_role("table", name="Forecast probabilities for A vs <i>New</i>")
    table.wait_for()
    assert not track.locator("i").count()
    responsive(page)
    data, _ = save(page, track)
    assert data["mode"] == "prospective"
    (game,) = data["games"]
    assert game["date"] == future
    assert data["promotion"] and data["sport"] == "soccer"
    assert set(game["probabilities"]) == {"quick", "adaptive", "blend", "challenger"}
    row = table.get_by_role("row").filter(has_text="Debut model")
    assert row.locator("td").all_inner_texts() == [
        f"{v:.1%}" for v in game["probabilities"]["challenger"]
    ]
    date.select_option("2024-02-01")
    assert track.get_by_role("button", name="Save round JSON").is_disabled()
    assert data["id"][:12] not in track.inner_text()
    responsive(page)
    page.get_by_label("Forecast model").select_option("adaptive")
    assert not track.count()
    page.get_by_role("button", name="Open another file").click()
    track = view(page, PAST + DAY1)
    track.get_by_label("Fixture date").wait_for()
    assert "null" not in track.inner_text()


def test_saved_rounds_report_on_mobile_and_desktop_then_recover_from_a_bad_file(page):
    track = view(page, PAST + DAY1 + DAY2)
    practice = track.get_by_label("Practice with historical dates")
    track.get_by_text("Preview all four models").click()
    preview = track.get_by_label("Fixture to preview")
    assert preview.locator("option:checked").inner_text() == "=F3 vs A"
    preview.select_option(label="C vs D")
    practice.check()
    assert preview.is_visible() and preview.locator("option:checked").inner_text() == "C vs D"
    first, one = save(page, track)
    assert first["mode"] == "practice" and len(first["games"]) == 2
    responsive(page)
    track.get_by_label("Fixture date").select_option("2024-02-03")
    second, two = save(page, track)
    assert first["id"] != second["id"]
    page.get_by_role("button", name="Open another file").click()
    track = view(page, DAY1.replace("=F3,A,,", "=F3,A,1,0") + "2024-02-03,League,2,B,A,2,1\n")
    upload = track.get_by_label("Choose saved rounds")
    upload.set_input_files([one, two])
    track.get_by_role("heading", name="Practice results · League").wait_for()
    assert "Highest score wins" in track.inner_text()
    assert "null" not in track.inner_text()
    assert track.locator("dd").all_inner_texts() == ["2", "1", "1"]
    assert "Small samples" in track.inner_text()
    choose = track.get_by_label("Scored games to compare")
    choose.select_option("debut")
    assert "1 completed game" in track.inner_text()
    game = next(g for g in first["games"] if g["home"] == "=F3")
    table = track.get_by_role("table", name="Model scores")
    for name, method in [
        ("Quick", "quick"),
        ("Adaptive", "adaptive"),
        ("Blend", "blend"),
        ("Debut model", "challenger"),
    ]:
        p = game["probabilities"][method]
        brier = ((1 - p[0]) ** 2 + p[1] ** 2 + p[2] ** 2) / 2
        credit = (p[0] == max(p)) / p.count(max(p))
        row = table.get_by_role("row").filter(has_text=name)
        assert row.locator("td").all_inner_texts() == [
            f"{brier:.6f}",
            f"{-math.log(p[0]):.4f}",
            f"{credit:.1%}",
        ]
    track.get_by_text("Review all saved games").click()
    track.get_by_label("Match status").select_option("unmatched")
    assert "E vs F" in track.inner_text()
    track.get_by_label("Match status").select_option("scored")
    track.locator("summary").filter(has_text="=F3 vs A").click()
    assert first["id"][:12] in track.inner_text()
    track.get_by_text("Round IDs and recorded times").click()
    assert second["id"] in track.inner_text()
    responsive(page)
    page.set_viewport_size({"width": 1280, "height": 850})
    responsive(page)
    with page.expect_download() as export:
        track.get_by_role("button", name="Download all games CSV").click()
    with export.value.path().open(encoding="utf-8-sig") as f:
        games = list(csv.DictReader(f))
    assert len(games) == 4
    assert {r["status"] for r in games} == {"scored", "unplayed", "unmatched"}
    entrant = next(g for g in games if g["home"] == "'=F3")
    assert entrant["round ID"] == first["id"]
    assert entrant["result rule"] == "score"
    assert entrant["experience at forecast time"] == "Debut · 0 vs 5+ games"
    assert entrant["Debut model differs from Blend"] == "1"
    assert float(entrant["Debut model home"]) == game["probabilities"]["challenger"][0]
    with page.expect_download() as export:
        track.get_by_role("button", name="Download all scores CSV").click()
    with export.value.path().open(encoding="utf-8-sig") as f:
        results = list(csv.DictReader(f))
    assert {r["model"] for r in results} == {"Quick", "Adaptive", "Blend", "Debut model"}
    assert {r["result rule"] for r in results} == {"score"}
    assert len([r for r in results if r["group"] == "All scored games"]) == 4
    upload.set_input_files([one, two | {"buffer": b"{broken"}])
    track.locator(".refused").wait_for()
    assert not track.get_by_role("table", name="Model scores").count()
    upload.set_input_files(two)
    track.get_by_role("table", name="Model scores").wait_for()
    assert not track.locator(".refused").count()
    assert track.locator("dd").all_inner_texts() == ["1", "0", "1"]


def test_pending_rounds_and_input_errors_never_show_misleading_scores(page):
    future = (datetime.now(UTC).date() + timedelta(days=3)).isoformat()
    track = view(page, PAST + DAY1 + f"{future},League,3,A,B,,\n")
    # A job still running cannot supply a round. The original settings remain usable.
    downloads = []
    page.on("download", lambda download: downloads.append(download.suggested_filename))
    page.route("**/api/round?*", lambda r: r.fulfill(status=202, json={"needs": "blend"}), times=1)
    track.get_by_role("button", name="Save round JSON").click()
    track.get_by_text("No round was saved.", exact=False).wait_for()
    assert downloads == []
    _, real = save(page, track)
    track.get_by_label("Fixture date").select_option("2024-02-01")
    track.get_by_label("Practice with historical dates").check()
    _, practice = save(page, track)
    upload = track.get_by_label("Choose saved rounds")
    upload.set_input_files(real | {"buffer": b"\xff"})
    track.get_by_text("Could not read", exact=False).wait_for()
    upload.set_input_files([real, practice])
    track.get_by_text("Score practice rounds separately", exact=False).wait_for()
    assert not track.locator("dd").count()
    upload.set_input_files([real, real | {"name": "copy.json"}])
    track.get_by_role("heading", name="Prospective results · League").wait_for()
    assert "No completed games matched" in track.inner_text()
    assert "1 repeat ignored" in track.inner_text()
    assert track.locator("dd").all_inner_texts() == ["0", "1", "0"]
    assert not track.get_by_role("table", name="Model scores").count()
    assert not track.get_by_role("button", name="Download all scores CSV").count()
    assert not track.locator(".refused").count()
    responsive(page)


@pytest.mark.parametrize(
    "rule,title", [("low_score", "Lowest score wins"), ("elapsed", "Fastest time wins")]
)
def test_first_saved_date_and_scoring_rule_survive_multiple_rounds(page, rule, title):
    # F3 plays twice with no prior history. D's first scheduled game is never reported.
    past = PAST.replace(",0,", ",2,").replace(",0\n", ",2\n")
    later = "2024-02-03,League,2,B,=F3,,\n2024-02-03,League,2,D,A,,\n"
    track = view(page, past + DAY1 + later, rule)
    page.get_by_text("Save forecasts for later scoring").click()
    with page.expect_download() as action:
        page.get_by_role("button", name="Save forecasts JSON").click()
    assert json.loads(action.value.path().read_text())["result_rule"] == rule
    track.get_by_label("Practice with historical dates").check()
    assert "zero games in the results used for that forecast" in track.inner_text()
    assert "Add earlier scores and reopen the CSV" in track.inner_text()
    first, one = save(page, track)
    assert first["result_rule"] == rule
    track.get_by_label("Fixture date").select_option("2024-02-03")
    _, two = save(page, track)
    scores = "2024-02-01,League,2,=F3,A,8,9\n" + later.replace(",,\n", ",10,9\n")
    page.get_by_role("button", name="Open another file").click()
    track = view(page, scores, rule)
    track.get_by_label("Choose saved rounds").set_input_files([two, one])
    choose = track.get_by_label("Scored games to compare")
    choose.select_option("debut")
    assert title in track.inner_text()
    assert "3 completed games" in track.inner_text()
    choose.select_option("first_scheduled")
    assert "1 completed game" in track.inner_text()
    assert "another newcomer" in track.inner_text()
    responsive(page)
    with page.expect_download() as export:
        track.get_by_role("button", name="Download all games CSV").click()
    with export.value.path().open(encoding="utf-8-sig") as f:
        games = list(csv.DictReader(f))
    assert {row["result rule"] for row in games} == {rule}
    (debut,) = [row for row in games if row["First saved date · 0 vs 5+"] == "1"]
    assert debut["date"] == "2024-02-01" and debut["outcome"] == "home"
    with page.expect_download() as export:
        track.get_by_role("button", name="Download all scores CSV").click()
    with export.value.path().open(encoding="utf-8-sig") as f:
        groups = list(csv.DictReader(f))
    assert {row["result rule"] for row in groups} == {rule}
    subset = [row for row in groups if row["group"] == "First saved date · 0 vs 5+"]
    assert len(subset) == 4 and all(row["games"] == "1" for row in subset)
    page.get_by_role("button", name="Open another file").click()
    track = view(page, scores)
    track.get_by_label("Choose saved rounds").set_input_files(one)
    track.locator(".refused").wait_for()
    assert title in track.inner_text()
    assert not track.get_by_role("table", name="Model scores").count()


def test_practice_walkthrough_uses_the_same_json_for_grading_and_download(page):
    page.get_by_role("button", name="Try a practice round").press("Enter")
    tab = page.get_by_role("tab", name="Track rounds")
    tab.wait_for()
    assert tab.get_attribute("aria-selected") == "true"
    table = page.get_by_role("table", name="Forecast probabilities for Ashwick vs Laurel")
    table.wait_for()
    responsive(page)
    with page.expect_download() as action:
        page.get_by_role("button", name="Save practice JSON").press("Enter")
    text = action.value.path().read_text()
    record = json.loads(text)
    assert record["mode"] == "practice"
    assert record["sport"] == "soccer" and record["promotion"]
    assert len(record["games"]) == 3 and record["prior"] == 30
    with page.expect_request("**/api/score-rounds?*") as request:
        page.get_by_role("button", name="Reveal practice results").press("Enter")
    assert request.value.post_data_json == [text]
    page.get_by_role("heading", name="Practice results").wait_for()
    assert page.locator(".round-report dd").all_inner_texts() == ["3", "0", "0"]
    with page.expect_download() as second:
        page.get_by_role("button", name="Save practice JSON").click()
    assert second.value.path().read_text() == text
    with page.expect_download() as results:
        page.get_by_role("button", name="Download results CSV").click()
    with results.value.path().open() as f:
        assert len(list(csv.DictReader(f))) == 3
    responsive(page)
    page.get_by_role("button", name="Try your own CSV").press("Enter")
    page.get_by_text("Use a spreadsheet or CSV file").click()
    page.locator(".drop").wait_for()


def test_track_rounds_reopens_folder_then_prepares_next_round(page, tmp_path):
    page.set_viewport_size({"width": 890, "height": 840})
    requests = []
    page.on("request", lambda request: requests.append(request.url))

    def track(rows):
        page.locator(".drop input").set_input_files(
            {"name": "weekly.csv", "mimeType": "text/csv", "buffer": (HEADER + rows).encode()}
        )
        page.get_by_role("tab", name="Track rounds").click()
        return page.get_by_role("region", name="Track rounds", exact=True)

    section = track(PAST + DAY1)
    assert page.locator(".tabs[role=tablist]").evaluate("e => e.scrollWidth <= e.clientWidth")
    section.get_by_label("Sport").select_option("soccer")
    section.get_by_label("Draw rule").select_option("allowed")
    section.get_by_label("Promotion and relegation").check()
    calculate = section.get_by_role("button", name="Calculate forecasts")
    calculate.press("Enter")
    section.get_by_label("Practice with historical dates").check()
    first, file = save(page, section)
    folder = tmp_path / "League"
    folder.mkdir()
    (folder / file["name"]).write_bytes(file["buffer"])
    (folder / "copy.json").write_bytes(file["buffer"])
    (folder / "ignored.txt").write_bytes(b"ignored")
    nested = folder / "other"
    nested.mkdir()
    (nested / "invalid.json").write_bytes(b"ignored in subfolder")
    page.get_by_role("button", name="Open another file").click()
    section = track(PAST + DAY1.replace("=F3,A,,", "=F3,A,1,0") + DAY2)
    upload = section.get_by_label("Choose folder")
    requests.clear()
    with page.expect_request("**/api/score-rounds?*") as request:
        upload.set_input_files(folder)
    assert request.value.post_data_json == [file["buffer"].decode()] * 2
    section.get_by_role("heading", name="Practice results · League").wait_for()
    assert not any("adaptive" in url for url in requests)
    assert "2 repeats ignored" in section.inner_text()
    assert "Results through 10 January 2023" in section.inner_text()
    assert section.locator("dd").all_inner_texts() == ["1", "1", "0"]
    page.get_by_role("tab", name="Strengths").click()
    page.get_by_role("tab", name="Track rounds").click()
    section.get_by_role("button", name="Use these settings for the next round").press("Enter")
    assert section.get_by_label("Sport").input_value() == "soccer"
    assert section.get_by_label("Draw rule").input_value() == "allowed"
    assert section.get_by_label("Promotion and relegation").is_checked()
    calculate.click()
    section.get_by_label("Practice with historical dates").check()
    assert section.get_by_label("Fixture date").input_value() == "2024-02-03"
    assert "Excluded 1 unscored match on or before the last result date" in section.inner_text()
    second, _ = save(page, section)
    assert second["through"] == "2024-02-01"
    assert second["id"] != first["id"]
    assert second["sport"] == "soccer" and second["draws"] == "allowed" and second["promotion"]
    assert (folder / file["name"]).read_bytes() == file["buffer"]
    responsive(page)
    upload.set_input_files(nested)
    section.get_by_text("Check invalid.json").wait_for()
    assert not section.locator("dd").count()
    section.get_by_label("Choose saved rounds").set_input_files(file)
    section.get_by_role("heading", name="Practice results · League").wait_for()
    assert not section.locator(".refused").count()
    page.set_viewport_size({"width": 320, "height": 820})
    responsive(page)


def test_rounds_keeps_rescheduled_and_unplayed_games_out_of_the_score(page):
    page.get_by_role("button", name="Try a practice round").click()
    with page.expect_download() as action:
        page.get_by_role("button", name="Save practice JSON").click()
    original = action.value.path().read_bytes()
    page.get_by_role("button", name="Open another file").click()
    data = (
        "date,home,away,home_score,away_score\n"
        "2025-09-06,Ashwick,Laurel,2,1\n"
        "2025-09-13,Cinder,Briar,0,2\n"
        "2025-09-06,Eastfen,Dunrow,,\n"
    )
    page.locator(".drop input").set_input_files(
        {"name": "partial.csv", "mimeType": "text/csv", "buffer": data.encode()}
    )
    page.get_by_role("tab", name="Track rounds").click()
    report = page.locator(".round-report")
    assert not report.count()
    assert not page.get_by_role("button", name="Calculate forecasts").count()
    page.get_by_label("Choose saved rounds").set_input_files(
        {"name": "saved.json", "mimeType": "application/json", "buffer": original}
    )
    report.wait_for()
    assert report.locator("dd").all_inner_texts() == ["1", "1", "1"]
    assert "1 completed game" in report.inner_text()
    assert "Every fixture has a result" not in report.inner_text()
    report.get_by_label("Match status").select_option("unmatched")
    assert "Cinder vs Briar" in report.inner_text()
    assert "Eastfen vs Dunrow" not in report.inner_text()
    report.get_by_label("Match status").select_option("unplayed")
    assert "Eastfen vs Dunrow" in report.inner_text()
    responsive(page)
    # The previous test exercises native directory selection. Deliver the CSV-only
    # selection synchronously here to check rejection before any scoring request.
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    page.get_by_label("Choose folder").evaluate(
        """(input, data) => {
            const csv = new File([data], "league.csv", {type: "text/csv"});
            Object.defineProperty(csv, "webkitRelativePath", {value: "League/league.csv"});
            const files = new DataTransfer();
            files.items.add(csv);
            input.files = files.files;
            input.dispatchEvent(new Event("change", {bubbles: true}));
        }""",
        data,
    )
    page.locator(".refused").get_by_text("No round JSON files here", exact=False).wait_for()
    assert not report.count()
    assert not any("/api/score-rounds" in url for url in requests)
