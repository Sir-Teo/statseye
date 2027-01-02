"""The project site and the README: every link leads somewhere, and nothing private is in them."""

import csv
import json
import os
import re
import shutil
import subprocess
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby
from pathlib import Path
from statistics import mean
from urllib.parse import unquote

import pytest

pytest.importorskip("numpy")

from statseye import any_sport
from statseye.gui import answer
from statseye.gui.history import check as check_games
from statseye.gui.samples import SAMPLES
from tools import build_site, make_images, record_demo, round_story, season_story

ROOT = Path(__file__).resolve().parents[1]
ADDRESS = "https://someone.example/statseye/"


@pytest.fixture(scope="module")
def recording(tmp_path_factory):
    folder = tmp_path_factory.mktemp("demo")
    record_demo.write(folder)
    return folder


@pytest.fixture(scope="module")
def story():
    return season_story.record()


@pytest.fixture
def recorded(recording, story, monkeypatch):
    """A site of its own for each test, without replaying the scenarios every time."""
    monkeypatch.setattr(record_demo, "write", lambda to: shutil.copytree(recording, to))
    monkeypatch.setattr(season_story, "record", lambda: story)


@pytest.fixture
def site(tmp_path, recorded):
    build_site.build(tmp_path / "site")
    return tmp_path / "site"


def test_a_built_site_has_no_faults(site):
    assert build_site.faults(site) == []


def _compare_venues(page):
    """Changing the venue should compare the same two sides and keep keyboard focus."""
    page.get_by_role("tab", name="Two sides").press("Enter")
    answer = page.locator(".answer")
    chance = answer.locator(".three b").first
    assert chance.inner_text() == "52%"
    assert "null" not in answer.inner_text()
    assert not answer.locator(".venue-change").count()
    toggle = page.get_by_role("checkbox", name="Neutral ground")
    for start, end in (("52% at home", "42% on neutral ground"),
                       ("42% on neutral ground", "52% at home")):
        toggle.press("Space")
        change = answer.locator(".venue-change").inner_text()
        assert f"from {start} to {end}" in change
        assert change in page.locator("#said").text_content()
        assert toggle.evaluate("e => e === document.activeElement")
        assert chance.inner_text() == end.split()[0]
    page.get_by_role("button", name="Swap the two sides").press("Enter")
    assert not answer.locator(".venue-change").count()
    assert "null" not in answer.inner_text()


def _download_csv(button):
    """Use real keyboard exports without exceeding Chromium's burst limit on downloads."""
    with button.page.expect_download() as download:
        button.press("Enter", delay=125)  # At most eight exports per second, even on fast runners.
    return download.value


def _check_export(panel, report, outcome, label):
    """A changed outcome must also change the numbers in the downloaded table."""
    select = panel.get_by_role("combobox", name="Outcome")
    select.focus()
    select.select_option(outcome)
    assert select.evaluate("e => e === document.activeElement")
    top = outcome == "top"
    assert panel.locator(".pick-rate").is_visible() == top
    assert panel.get_by_role("table", name="Top picks by period").is_visible() == top
    if top:
        assert "most likely outcome" in panel.locator(".pick-rate").inner_text()
    bands = report["top"]["bands"] if top else report["calibration"][outcome]
    download = _download_csv(panel.get_by_role("button", name="Download CSV"))
    with download.path().open(encoding="utf-8-sig", newline="") as data:
        rows = list(csv.DictReader(data))
    unit = next(k.split()[0] for k in rows[0] if k.endswith(" in range"))
    assert (unit == "starts") == (outcome == "winner")
    for row, band in zip(rows, bands, strict=True):
        assert int(row[f"{unit} in range"]) == band["n"]
        assert int(row["dates checked"]) == report["dates"]
        assert int(row["training events"]) == report["warmup"]
        assert float(row["Elo half Brier"]) == pytest.approx(report["rating"], abs=0.000051)
        assert float(row[label]) == pytest.approx(band["observed"])
        assert float(row["mean forecast"]) == band["forecast"]
        actual = band["observed"] / band["n"]
        assert float(row["actual rate"]) == pytest.approx(actual)
        assert float(row["actual minus forecast"]) == pytest.approx(actual - band["forecast"])
        assert int(row["events with tied top picks"]) == report["top"]["tied"]
    total = report["entries"] if outcome == "winner" else report["scored"]
    assert sum(int(r[f"{unit} in range"]) for r in rows) == total
    assert panel.get_by_role("region").evaluate("e => e.scrollWidth <= e.clientWidth")


def _pick_percent(p):
    # The browser rounds a midpoint such as 31.25% up to 31.3%.
    return str(Decimal(p * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) + "%"


def _check_periods(panel, report, competition=""):
    scores = ("brier", "rating", "baseline")
    assert panel.locator(".results dd").all_inner_texts() == [f"{report[k]:.4f}" for k in scores]
    panel.get_by_text("Compare earlier and later dates").press("Enter")
    table = panel.get_by_role("table", name="Half Brier scores by period")
    assert table.locator("tbody td").all_inner_texts() == [
        f"{period[key]:.4f}" for key in scores for period in report["periods"]
    ]
    by_date = panel.get_by_role("table", name="Half Brier per date by period")
    if any(p["by_date"]["lightest"] < p["by_date"]["busiest"] for p in report["periods"]):
        assert by_date.locator("tbody td").all_inner_texts() == [
            f"{p['by_date'][key]:.4f}" for key in scores for p in report["periods"]
        ]
    else:
        assert by_date.count() == 0
    picks = panel.get_by_role("table", name="Top picks by period")
    halves = [p["top"] for p in report["periods"]]
    assert picks.locator("tbody td").all_inner_texts() == [
        *(_pick_percent(p["forecast"]) for p in halves),
        *(_pick_percent(p["observed"] / p["n"]) for p in halves),
        *(_points(p["observed"] / p["n"] - p["forecast"]) for p in halves),
    ]
    counts = picks.locator("thead small").all_inner_texts()
    for count, period in zip(counts, report["periods"], strict=True):
        assert count.startswith(f"{period['scored']} ")
        assert count.endswith(f"{period['dates']} dates")
    top = report["top"]
    assert f"{top['observed']:g} of {top['n']}" in panel.locator(".pick-rate").inner_text()
    omitted = top["leave_one_date"]
    assert f"{_points(omitted['low'])} to {_points(omitted['high'])}" in panel.inner_text()
    panel.get_by_text("Does the lead depend on one date?").press("Enter")
    intervals = panel.get_by_role("table", name="Half Brier differences with one date omitted")
    assert intervals.locator("tbody td").count() == 6
    assert intervals.locator("small").count() == 4
    assert intervals.get_by_role("button").count() == 4
    schedule = panel.get_by_role("table", name="Half Brier by result and by date")
    daily = report["by_date"]
    if daily["busiest"] > daily["lightest"]:
        assert schedule.locator("tbody td").all_inner_texts() == [
            f"{p[key]:.4f}" for key in scores for p in (report, daily)
        ]
    else:
        assert schedule.count() == 0
    assert panel.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    _check_daily_csv(panel, report, competition)
    _check_comparison_csv(panel, report, competition)


def _check_daily_csv(panel, report, competition):
    download = _download_csv(panel.get_by_role("button", name="Download daily CSV"))
    with download.path().open(encoding="utf-8-sig", newline="") as data:
        rows = list(csv.DictReader(data))
    assert len(rows) == report["dates"]
    days = groupby(report["events"], key=lambda e: e["date"])
    for row, (date, group) in zip(rows, days, strict=True):
        events = list(group)
        assert row["competition"] == competition and row["date"] == date
        assert int(row["events"]) == len(events)
        assert float(row["share of events"]) == len(events) / report["scored"]
        assert float(row["share of dates"]) == 1 / report["dates"]
        errors = ("brier", "rating_error", "baseline_error")
        for key, error in zip(("brier", "rating", "baseline"), errors, strict=True):
            label = _error_column(key, report)
            assert float(row[label]) == pytest.approx(mean(e[error] for e in events), abs=1e-14)


def _error_column(key, report):
    baseline = "Equal chances" if report["kind"] == "race_history" else "Earlier result rates"
    names = dict(brier="StatsEye", rating="Elo ratings", baseline=baseline)
    return names[key] + " half Brier"


def _check_comparison_csv(panel, report, competition=""):
    export = panel.get_by_role("button", name="Download comparison CSV")
    if not export.is_visible():
        panel.get_by_text("Compare earlier and later dates").press("Enter")
    download = _download_csv(export)
    with download.path().open(encoding="utf-8-sig", newline="") as data:
        rows = list(csv.DictReader(data))
    parts = ["Overall", "Earlier", "Later"] if report["periods"] else ["Overall"]
    assert [r["period"] for r in rows] == parts
    for row, period in zip(rows, [report, *report["periods"]], strict=True):
        assert row["competition"] == competition
        assert int(row["dates"]) == period["dates"]
        count = row.get("games checked") or row.get("races checked") or row["events checked"]
        assert int(count) == period["scored"]
        assert row["first date"] == period["first"] and row["last date"] == period["last"]
        assert float(row["StatsEye half Brier"]) == period["brier"]
        assert float(row["Elo ratings half Brier"]) == period["rating"]
        daily = period["by_date"]
        assert int(row["most events on a date"]) == daily["busiest"]
        assert int(row["fewest events on a date"]) == daily["lightest"]
        assert row["busiest date"] == daily["busiest_date"]
        for key in ("brier", "rating", "baseline"):
            assert float(row[_error_column(key, report) + " per date"]) == daily[key]
        top = period["top"]
        actual = top["observed"] / top["n"]
        assert float(row["top pick forecast"]) == top["forecast"]
        assert float(row["top pick actual"]) == actual
        assert float(row["top pick actual minus forecast"]) == actual - top["forecast"]
        assert int(row["events with tied top picks"]) == top["tied"]
        _check_breakdowns(row, period)
        _check_new_name_rates(row, period, report["events"])


def _new_name_rate(mixed, key):
    return sum(
        sum(p for p, n in zip(e[key], e["appearances"], strict=True) if n == 0) for e in mixed
    ) / len(mixed)


def _check_new_name_rates(row, period, events):
    mixed = [
        e
        for e in events
        if period["first"] <= e["date"] <= period["last"]
        and 0 in e["appearances"]
        and any(e["appearances"])
    ]
    assert int(row["mixed events"]) == len(mixed)
    assert int(row["mixed dates"]) == len({e["date"] for e in mixed})
    for label, key in (
        ("actual", "credit"),
        ("StatsEye forecast", "prediction"),
        ("Elo forecast", "rating"),
        ("baseline forecast", "baseline"),
    ):
        value = row["new names " + label]
        if mixed:
            assert float(value) == pytest.approx(_new_name_rate(mixed, key), abs=1e-15)
        else:
            assert value == ""


def _check_breakdowns(row, period):
    assert int(row["events with shared wins"]) == period["shared_wins"]
    for kind, label in (("single", "one top pick"), ("tied", "tied top picks")):
        group = period["pick_groups"][kind]
        assert int(row["events with " + label]) == (group["n"] if group else 0)
        if group:
            assert float(row[label + " forecast"]) == group["forecast"]
            assert float(row[label + " actual"]) == group["observed"] / group["n"]
        else:
            assert row[label + " forecast"] == row[label + " actual"] == ""
    other = "Equal chances" if "Equal chances half Brier" in row else "Earlier result rates"
    for kind, label in (("rating", "Elo ratings"), ("baseline", other)):
        start = "StatsEye minus " + label + " "
        comp = period["comparisons"][kind]
        assert float(row[start + "difference"]) == comp["difference"]
        for edge in ("low", "high"):
            date = row[start + edge + " omitted date"]
            if omitted := comp["omission"]:
                assert float(row[start + edge]) == omitted[edge]
                assert date == omitted[edge + "_date"]
            else:
                assert row[start + edge] == date == ""


def _points(gap):
    return f"{100 * gap:+.1f}".replace("-", "−") if abs(gap) >= 0.0005 else "0.0"


def _one_checked_date(panel, site):
    """Keep the overall pick rate when the replay has no second date to compare."""
    with (site / "demo/season.csv").open(encoding="utf-8", newline="") as data:
        one = check_games(list(csv.DictReader(data))[:25], details=True)
    assert one["dates"] == 1
    page = panel.page
    page.evaluate("t => { window.STATSEYE_RECORDED.files.season.answers.history = t; }", one)
    page.get_by_role("tab", name="Two sides").press("End")
    panel.get_by_text("Only one date was checked.", exact=False).wait_for()
    assert panel.locator(".pick-rate").is_visible()
    assert not panel.get_by_role("table", name="Top picks by period").count()
    assert "one date at a time" not in panel.inner_text()
    assert not panel.get_by_text("Does the lead depend on one date?").count()
    _check_comparison_csv(panel, one)


def _check_golf(panel, report):
    # The four newcomers started together. No event mixes new and returning names.
    assert not panel.get_by_text("New and returning names", exact=True).count()
    assert "can reverse StatsEye’s comparison with Elo ratings" in panel.inner_text()
    assert "Winners split credit in 2 events" in panel.inner_text()
    table = panel.get_by_role("table", name="One top pick compared with tied top picks")
    assert table.locator("thead small").all_inner_texts() == ["6 events", "2 events"]
    assert table.locator("tbody tr").nth(1).locator("td").all_inner_texts() == ["66.7%", "25.0%"]
    panel.get_by_text("Review individual forecasts", exact=True).press("Enter")
    review = panel.locator(".review")
    review.get_by_role("combobox", name="Show forecasts").select_option("tied")
    review.get_by_role("combobox", name="Review order").select_option("new")
    assert review.get_by_role("status").inner_text() == "1 of 2"
    assert "Round 12" in review.inner_text()
    assert "Top pick credit was 25.0%." in review.inner_text()
    _check_event_csv(
        review.get_by_role("button", name="Download event CSV"), report["events"], [1, 0], ""
    )
    earlier = review.get_by_role("combobox", name="Names seen on earlier dates")
    assert earlier.locator("option").all_inner_texts() == [
        "No filter (8)",
        "All names (7)",
        "No names (1)",
    ]
    counts = review.locator("tbody .appearances")
    assert counts.all_inner_texts() == ["1 earlier appearance"] * 4
    earlier.select_option("none")
    assert "Round 11" in review.inner_text() and "a name change" in review.inner_text()
    assert counts.all_inner_texts() == ["0 earlier appearances"] * 4
    assert review.locator(".subset dd").all_inner_texts() == [
        f"{report['events'][0][key]:.4f}" for key in ("brier", "rating_error", "baseline_error")
    ]
    export = review.get_by_role("button", name="Download event CSV")
    _check_event_csv(export, report["events"], [0], "")
    group = review.get_by_role("combobox", name="Show forecasts")
    group.select_option("one")
    assert review.get_by_role("status").inner_text() == "0 of 0" and export.is_disabled()
    assert not review.get_by_role("table").is_visible()
    assert not review.locator(".subset").is_visible()
    review.get_by_role("button", name="Reset filters").press("Enter")
    assert earlier.input_value() == "any" and group.input_value() == "all"
    assert review.get_by_role("combobox", name="Review order").input_value() == "new"
    assert review.get_by_role("status").inner_text() == "1 of 8" and export.is_enabled()
    assert review.get_by_role("searchbox").evaluate("e => e === document.activeElement")
    assert panel.page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _field_download(section, event, competition=""):
    """Every starter keeps the original probabilities and the identity of this field."""
    download = _download_csv(section.get_by_role("button", name="Download CSV"))
    with download.path().open(encoding="utf-8-sig", newline="") as data:
        rows = list(csv.DictReader(data))
    for row, entrant in zip(rows, event["field"], strict=True):
        assert row.get("competition", "") == competition
        assert row["event"] == event["title"]
        assert row["date"] == event["date"] and row["when"] == event["when"]
        assert row["on"] == event["on"] and row["repeat"] == "0"
        assert row["results through"] == event["through"]
        name = entrant["name"]
        assert row["name"] == ("'" + name if name.startswith("=") else name)
        assert float(row["chance to win"]) == entrant["win"]
        assert float(row["chance of the first three"]) == entrant["three"]
        assert float(row["chance to be out"]) == entrant["out"]
        assert float(row["place to expect"]) == entrant["place"]
        assert int(row["earlier starts"]) == entrant["appearances"]
    assert sum(float(r["chance to win"]) for r in rows) == pytest.approx(1, abs=1e-12)
    return download.suggested_filename


def _rival_download(panel, event, expected, competition=""):
    """A comparison downloads the selected entrant against everyone else in this event."""
    download = _download_csv(panel.get_by_role("button", name="Download rival CSV"))
    with download.path().open(encoding="utf-8-sig", newline="") as data:
        rows = list(csv.DictReader(data))
    names = [r["name"] for r in event["field"]]
    names = ["'" + name if name.startswith("=") else name for name in names]
    first = expected["first"]
    rivals = [(names[i], p) for i, p in enumerate(expected["rivals"]) if i != first]
    for row, (name, pair) in zip(rows, rivals, strict=True):
        assert row["first"] == names[first] and row["second"] == name
        assert int(row["first_earlier_starts"]) == event["field"][first]["appearances"]
        assert int(row["second_earlier_starts"]) == event["field"][names.index(name)]["appearances"]
        assert row["competition"] == competition and row["event"] == event["title"]
        assert row["on"] == event["on"] and row["repeat"] == "0"
        for key in ("date", "when", "through"):
            assert row[key] == event[key]
        for key in ("ahead", "both_out", "behind", "if_both", "independent_if_both"):
            assert (float(row[key]) if row[key] else None) == pair[key]
        assert row["shared"] == ", ".join(pair["shared"])


def _compare_entrants(section, event, forecast, n=0, competition=""):
    panel = section.locator("details.rivals")
    assert not panel.locator("select").count()
    panel.get_by_text("Compare two entrants").press("Enter")
    panel.locator("dd").first.wait_for()
    names = [r["name"] for r in event["field"]]
    assert panel.locator("dt").all_inner_texts() == [names[0] + " ahead", "Both DNF", names[1] + " ahead"]
    for x in event["field"][:2]:
        assert f'{x["name"]} · {x["appearances"]} earlier start' in panel.inner_text()
    expected = forecast.rivals(n, 0)
    pair = expected["rivals"][1]
    values = [pair[key] for key in ("ahead", "both_out", "behind")]
    bar = panel.locator(".bar3")
    widths = bar.evaluate("b => [...b.children].map(p => p.getBoundingClientRect().width / b.clientWidth)")
    assert widths == pytest.approx([p for p in values if p], abs=0.001)
    assert panel.locator("dd").all_inner_texts() == [
        f"{p:.2%}" if 0 < p < 0.1 else f"{p:.1%}" for p in values
    ]
    assert f"{pair['if_both']:.1%}" in panel.inner_text()
    assert "estimates can differ" in panel.inner_text()
    _rival_download(panel, event, expected, competition)
    assert section.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    return panel


def _race_pairs(page, events, forecast):
    """Each event owns its comparison, independent of filters and outstanding requests."""
    sections = page.locator("section.race")
    sections.first.get_by_role("searchbox").fill("Ada Finch")
    panel = _compare_entrants(sections.first, events[0], forecast)
    first = panel.get_by_role("combobox", name="First entrant")
    second = panel.get_by_role("combobox", name="Second entrant")
    second.select_option(label="Milo Crane")
    assert "crew “Tide”" in panel.inner_text()
    swap = panel.get_by_role("button", name="Swap entrants")
    before = panel.locator("dd").all_inner_texts()
    swap.press("Enter")
    assert swap.evaluate("e => e === document.activeElement")
    assert panel.locator("dd").all_inner_texts() == before[::-1]
    _rival_download(panel, events[0], forecast.rivals(0, int(first.input_value())))
    first.select_option(label="Nell Briar")  # Selecting the same entrant swaps them back.
    assert second.locator(":checked").inner_text() == "Milo Crane"
    assert panel.locator("dd").all_inner_texts() == before
    other = _compare_entrants(sections.last, events[1], forecast, n=1)
    assert panel.locator("dd").all_inner_texts() == before

    # Return to the previous entrant before an outstanding lookup can resolve.
    first.evaluate("""e => {
        for (const value of ['3', '0']) {
            e.value = value;
            e.dispatchEvent(new Event('change'));
        }
    }""")
    assert panel.locator("dd").all_inner_texts() == before
    page.evaluate("delete window.STATSEYE_RECORDED.files.races.answers['rivals?first=3&n=1']")
    other.get_by_role("combobox", name="First entrant").select_option("3")
    other.get_by_role("button", name="Try again").wait_for()
    assert not other.locator("dd").count()
    assert not other.get_by_role("button", name="Download rival CSV").is_visible()
    assert panel.locator("dd").all_inner_texts() == before
    page.evaluate(
        "row => { window.STATSEYE_RECORDED.files.races.answers['rivals?first=3&n=1'] = row; }",
        forecast.rivals(1, 3),
    )
    other.get_by_role("button", name="Try again").press("Enter")
    assert other.locator("dt").first.inner_text() == events[1]["field"][3]["name"] + " ahead"


def _large_fields(page):
    """Two sessions of the same event, each with 120 equally likely new starters."""
    stamps = ("2025-11-08T09:00:00+02:00", "2025-11-08 15:00:00+02:00")
    last = "=Archer 119 – Márta Kolárová-Schneider"
    rows = [r for r in SAMPLES["archery"][2]() if r["high_score"]]
    rows.extend(
        dict(date=when, race="Final", name=last if i == 119 else f"Archer {i:03d}",
             high_score="", on="outdoor")
        for when in stamps for i in range(120)
    )
    forecast = answer.race(rows)
    result = forecast.told()
    page.evaluate("data => { window.STATSEYE_RECORDED.files.archery.answers = data; }", {
        "races": result, "rivals?first=0&n=0": forecast.rivals(0, 0),
        "rivals?first=0&n=1": forecast.rivals(1, 0),
    })
    page.get_by_role("tab", name="Events").press("Enter")
    fields = page.locator("section.race")
    fields.first.wait_for()
    assert fields.count() == 2
    filenames = []
    for i, (stamp, event) in enumerate(zip(stamps, result["races"], strict=True)):
        section = fields.nth(i)
        assert "8 November 2025 at " + stamp[11:16] + " UTC+02:00" in section.inner_text()
        assert section.get_by_role("heading").inner_text() == "Final"
        table = section.get_by_role("table")
        assert table.locator("tbody tr td:first-of-type").all_inner_texts() == ["0.83%"] * 120
        height, visible, width, available = section.locator(".scroll").evaluate(
            "e => [e.scrollHeight, e.clientHeight, e.scrollWidth, e.clientWidth]"
        )
        assert height > visible
        assert width <= available
        section.get_by_role("combobox", name="Order by").select_option(label="Name")
        assert "120 of 120 entrants have no earlier start" in section.inner_text()
        assert table.locator("tbody th").first.inner_text().splitlines() == [last, "0 earlier starts"]
        search = section.get_by_role("searchbox", name="Find an entrant")
        search.fill("absent")
        assert not table.is_visible() and "No entrants match" in section.inner_text()
        search.fill("archer 119")
        assert table.locator("tbody th").all_inner_texts() == [last + "\n0 earlier starts"]
        assert "1 of 120 entrants" in section.inner_text()
        filenames.append(_field_download(section, event))
        panel = _compare_entrants(section, event, forecast, n=i)
        if event["field"][0]["name"] != last:
            panel.get_by_role("combobox", name="Second entrant").select_option(label=last)
        assert last + " ahead" in panel.locator("dt").all_inner_texts()
    assert filenames[0] != filenames[1]
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _check_event_csv(button, events, selected, competition):
    """The download includes every outcome of every match or field in the filtered order."""
    download = _download_csv(button)
    with download.path().open(encoding="utf-8-sig", newline="") as data:
        reader = csv.DictReader(data)
        assert (
            reader.fieldnames
            == (
                "replay date competition event prior home away neutral outcome name forecast elo "
                "baseline credit top_pick brier elo_error baseline_error when pick_weight pick_credit "
                "earlier_appearances"
            ).split()
        )
        rows = list(reader)
    assert [int(r["replay"]) for r in rows] == [i + 1 for i in selected for _ in events[i]["names"]]
    seen = set()
    for row in rows:
        replay = int(row["replay"])
        event = events[replay - 1]
        assert row["competition"] == competition
        assert row["event"] == event["event"] and row["date"] == event["date"]
        assert int(row["prior"]) == event["prior"]
        if event["event"]:
            assert row["outcome"] == "winner"
            assert not any(row[key] for key in ("home", "away", "neutral", "when"))
            n = event["names"].index(row["name"])
        else:
            assert [row["home"], "", row["away"]] == event["names"]
            assert row["when"] == event["when"]
            assert row["neutral"] == str(int(event["neutral"]))
            n = ("home", "draw", "away").index(row["outcome"])
            assert row["name"] == event["names"][n]
        assert (replay, n) not in seen
        seen.add((replay, n))
        earlier = event["appearances"][n]
        assert (earlier is None) == (row["outcome"] == "draw")
        assert row["earlier_appearances"] == ("" if earlier is None else str(earlier))
        assert row["top_pick"] == str(int(n in event["picks"]))
        weight = 1 / len(event["picks"]) if n in event["picks"] else 0
        assert float(row["pick_weight"]) == weight
        assert float(row["pick_credit"]) == event["credit"][n] * weight
        for column, key in (
            ("forecast", "prediction"),
            ("elo", "rating"),
            ("baseline", "baseline"),
            ("credit", "credit"),
        ):
            assert float(row[column]) == event[key][n]
        assert float(row["brier"]) == event["brier"]
        assert float(row["elo_error"]) == event["rating_error"]
        assert float(row["baseline_error"]) == event["baseline_error"]


def _check_new_names(panel, mixed, sample, actual):
    """Add all new names' chances per event before comparing the three methods."""
    overall = panel.locator("details.first-appearances")
    summary = overall.get_by_text("New and returning names", exact=True)
    summary.wait_for()
    assert not overall.locator("table").is_visible()
    summary.press("Enter")
    field = bool(mixed[0]["event"])
    text = overall.inner_text()
    assert sample in text
    assert f"{actual:.1%}" in overall.locator("strong").inner_text()
    assert ("exact entrant names" if field else "exact side names") in text
    assert "Same-day results" in text and "little history" in text
    assert "actual minus forecast in percentage points" in text
    table = overall.get_by_role("table", name="Win chances for new names")
    assert table.locator("tbody th").all_inner_texts() == [
        "StatsEye",
        "Elo ratings",
        "Equal chances" if field else "Earlier result rates",
    ]
    for i, key in enumerate(("prediction", "rating", "baseline")):
        chance = _new_name_rate(mixed, key)
        forecast = f"{chance:.2%}" if 0 < chance < 0.1 else f"{chance:.1%}"
        assert table.locator("tbody tr").nth(i).locator("td").all_inner_texts() == [
            forecast,
            _points(actual - chance),
        ]
    assert panel.page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    return overall


def _check_tied_credit(panel, competition):
    """A shared win by one of two tied favourites earns one quarter of a pick."""
    from statseye.gui.race_history import check

    rows = [
        dict(date=f"2025-01-{day:02d}", race="Sprint", name=name, place=str(place))
        for day, places in enumerate([(1, 1, 3)] * 10 + [(1, 3, 1), (1, 2, 3), (1, 2, 3)], 1)
        for name, place in zip({12: "ADE", 13: "XYZ"}.get(day, "ABC"), places, strict=True)
    ]
    # Two separate fields on the last date, with distinct starting times.
    for row in rows[-6:]:
        row["date"] = "2025-01-12T09:00" if row["date"].endswith("12") else "2025-01-12T10:00"
    report = check(rows, details=True)
    panel.page.evaluate(
        """([label, report]) => {
        window.STATSEYE_RECORDED.files.swimming.answers['history?about=' + label] = report;
    }""",
        [competition, report],
    )
    panel.page.get_by_role("tab", name="Check forecasts").press("Enter")
    overall = _check_new_names(panel, [report["events"][1]], "1 event on 1 date", 0)
    before = overall.inner_text()
    panel.get_by_text("Review individual forecasts", exact=True).press("Enter")
    review = panel.locator(".review")
    group = review.get_by_role("combobox", name="Show forecasts")
    group.wait_for()
    assert group.locator("option").all_inner_texts() == [
        "All forecasts (3)",
        "One top pick (1)",
        "Tied top picks (2)",
        "Shared first place (1)",
    ]
    group.select_option("one")
    assert "Replay #2" in review.inner_text()
    earlier = review.get_by_role("combobox", name="Names seen on earlier dates")
    assert earlier.locator("option").all_inner_texts() == [
        "No filter (3)",
        "All names (1)",
        "Some names (1)",
        "No names (1)",
    ]
    group.select_option("all")
    earlier.select_option("some")
    assert review.get_by_role("status").inner_text() == "1 of 1"
    assert "Replay #2" in review.inner_text()
    search = review.get_by_role("searchbox")
    search.fill("D")
    # Searching for D selects the whole field. Both D and E are new.
    expected = sum(report["events"][1]["prediction"][1:])
    assert f"Forecast {expected:.1%} · Actual 0.0% of wins" in review.locator(".mixed").inner_text()
    assert "0 earlier appearances" in review.locator("tbody th").first.inner_text()
    search.fill("X")
    assert not review.locator(".mixed").inner_text()
    assert overall.inner_text() == before
    _check_comparison_csv(panel, report, competition)
    review.get_by_role("button", name="Clear search").press("Enter")
    assert earlier.input_value() == "some" and "Replay #2" in review.inner_text()
    _check_event_csv(
        review.get_by_role("button", name="Download event CSV"), report["events"], [1], competition
    )
    earlier.select_option("any")
    group.select_option("tied")
    review.get_by_role("combobox", name="Review order").select_option("old")
    assert "Top pick credit was 25.0%." in review.inner_text()
    assert "1/2 of a win" in review.inner_text()
    assert "averaged across the 2 tied picks" in review.inner_text()
    assert review.get_by_role("status").inner_text() == "1 of 2"
    _check_event_csv(
        review.get_by_role("button", name="Download event CSV"),
        report["events"],
        [0, 2],
        competition,
    )
    panel.get_by_text("Does the lead depend on one date?").press("Enter")
    _check_daily_csv(panel, report, competition)
    panel.get_by_role("button", name="Review 2 events from 12 Jan 2025").press("Enter")
    _check_event_csv(
        review.get_by_role("button", name="Download event CSV"), report["events"], [1, 2], competition
    )
    assert panel.page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _check_draw_credit(panel):
    """A correctly picked draw earns full credit, even though neither side wins."""
    rows = [
        dict(
            date=f"2025-01-{day:02d}",
            home="Ash",
            away="Elm",
            home_score=str(int(day == 1)),
            away_score="0",
        )
        for day in range(1, 22)
    ]
    # Two draws on the same date give both methods identical errors across the two games.
    rows[-1]["date"] += "T09:00"
    rows[-1]["away"] = "Birch"
    rows.append(rows[-1] | {"date": "2025-01-21T16:00"})
    report = check_games(rows, details=True)
    panel.page.evaluate(
        "r => { window.STATSEYE_RECORDED.files.season.answers.history = r; }", report
    )
    panel.page.get_by_role("tab", name="Check forecasts").press("Enter")
    overall = _check_new_names(panel, report["events"], "2 games on 1 date", 0)
    assert "A draw gives neither side a win" in overall.inner_text()
    _check_comparison_csv(panel, report)
    panel.get_by_text("Review individual forecasts", exact=True).press("Enter")
    review = panel.locator(".review")
    assert "Top pick · Actual result" in review.locator("tbody th").nth(1).inner_text()
    assert not review.get_by_role("combobox", name="Names seen on earlier dates").count()
    assert not review.locator("tbody th").nth(1).locator(".appearances").count()
    assert "Top pick credit was 100.0%." in review.inner_text()
    assert "Actual 0.0% of matches won" in review.locator(".mixed").inner_text()
    order = review.get_by_role("combobox", name="Review order")
    for method in ("stats", "elo"):
        order.select_option("new")
        assert "Replay #2" in review.inner_text()
        assert review.locator("tbody .appearances").all_inner_texts() == [
            "20 earlier appearances", "0 earlier appearances"
        ]
        order.select_option(method)
        assert "Replay #1" in review.inner_text()
    search = review.get_by_role("searchbox", name="Search forecasts")
    search.fill("09:00")
    _check_event_csv(
        review.get_by_role("button", name="Download event CSV"), report["events"], [0], ""
    )
    overall.get_by_role("button", name="Review mixed forecasts").press("Enter")
    assert search.input_value() == "" and search.evaluate("e => e === document.activeElement")
    assert review.get_by_role("status").inner_text() == "1 of 2"
    assert order.input_value() == "elo"


def _check_futsal(page, sample):
    """A busy tournament changes the leader. Drill into that date with the keyboard."""
    page.goto("about:blank")
    page.goto(ADDRESS + "demo/index.html#futsal")
    report = sample["answers"]["history"]
    # A date in an unrelated side name must not put that game in the export.
    page.evaluate("""t => {
        t.events[0].names[0] = "2025-04-05";
        window.STATSEYE_RECORDED.files.futsal.answers.history = t;
    }""", report)
    page.get_by_role("tab", name="Check forecasts").press("Enter")
    panel = page.get_by_role("tabpanel", name="Check forecasts")
    _check_periods(panel, report)
    assert "Elo ratings had the lowest error per game. StatsEye had the lowest error per date." in panel.inner_text()
    assert panel.locator(".schedule td strong").all_inner_texts() == [
        f"{report['by_date']['brier']:.4f}", f"{report['rating']:.4f}"
    ]
    assert "10 games out of 24 (41.7%)" in panel.locator(".schedule").inner_text()
    events = report["events"]
    day = "2025-04-05"
    selected = [i for i, e in enumerate(events) if e["date"] == day]
    panel.get_by_role("button", name="Review 10 games from 5 Apr 2025").press("Enter")
    review = panel.locator(".review")
    search = review.get_by_role("searchbox")
    assert search.evaluate("e => e === document.activeElement") and search.input_value() == day
    assert review.get_by_role("status").inner_text() == "1 of 10"
    review.get_by_role("combobox", name="Review order").select_option("old")
    _check_event_csv(review.get_by_role("button", name="Download event CSV"), events, selected, "")
    group = review.get_by_role("combobox", name="Show forecasts")
    prior = review.get_by_role("combobox", name="Names seen on earlier dates")
    group.select_option("result")
    prior.select_option("some")
    assert review.get_by_role("status").inner_text() == "1 of 1"
    intervals = panel.get_by_role("table", name="Half Brier differences with one date omitted")
    intervals.get_by_role("button").first.press("Enter")
    omitted = report["comparisons"]["rating"]["omission"]["low_date"]
    assert search.input_value() == omitted
    assert group.input_value() == "all" and prior.input_value() == "any"
    assert review.get_by_role("combobox", name="Review order").input_value() == "old"
    count = sum(e["date"] == omitted for e in events)
    assert review.get_by_role("status").inner_text() == f"1 of {count}"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _check_running(page, sample):
    """Use earlier names to select mixed events, then narrow the check to a shared win."""
    page.goto("about:blank")
    page.goto(ADDRESS + "demo/index.html#running")
    section = page.locator("section.race")
    section.get_by_text("1 of 8 entrants has no earlier start", exact=False).wait_for()
    assert "0 earlier starts" in section.get_by_role("row", name=re.compile("Kai Dune")).inner_text()
    _field_download(section, sample["answers"]["races"]["races"][0])
    page.get_by_role("tab", name="Check forecasts").press("Enter")
    panel = page.get_by_role("tabpanel", name="Check forecasts")
    events = sample["answers"]["history"]["events"]
    mixed = [e for e in events if 0 in e["appearances"]]
    assert len(mixed) == 4
    overall = _check_new_names(panel, mixed, "4 events on 4 dates", 0.375)
    before = overall.inner_text()
    assert "1.5 of 4" in before and "Joint winners split one win" in before
    review = page.locator(".review")
    assert not review.locator("input").count()
    jump = overall.get_by_role("button", name="Review mixed forecasts")
    jump.press("Enter")
    earlier = review.get_by_role("combobox", name="Names seen on earlier dates")
    assert earlier.input_value() == "some" and earlier.evaluate("e => e === document.activeElement")
    assert review.get_by_role("status").inner_text() == "1 of 4"
    earlier.select_option("any")
    assert not review.locator(".mixed").inner_text()
    earlier.select_option("some")
    expected = sum(e["prediction"][e["appearances"].index(0)] for e in mixed) / len(mixed)
    forecast = f"{expected:.2%}" if expected < 0.1 else f"{expected:.1%}"
    assert f"Forecast {forecast} · Actual 37.5%" in review.locator(".mixed").inner_text()
    group = review.get_by_role("combobox", name="Show forecasts")
    group.select_option("result")
    assert "Actual 50.0% of wins" in review.locator(".mixed").inner_text()
    assert overall.inner_text() == before
    _check_comparison_csv(panel, sample["answers"]["history"])
    assert "Hugo Reed" in review.inner_text()
    _check_event_csv(review.get_by_role("button", name="Download event CSV"), events, [2], "")
    earlier.select_option("all")
    assert not review.locator(".mixed").inner_text()
    order = review.get_by_role("combobox", name="Review order")
    order.select_option("new")
    search = review.get_by_role("searchbox")
    search.fill("no such forecast")
    assert review.get_by_role("status").inner_text() == "0 of 0"
    jump.press("Enter")
    assert search.input_value() == "" and group.input_value() == "all"
    assert earlier.input_value() == "some" and earlier.evaluate("e => e === document.activeElement")
    assert review.get_by_role("status").inner_text() == "1 of 4"
    assert order.input_value() == "new" and "Replay #7" in review.inner_text()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _check_review(panel, report, competition=""):
    """Find an event, step through results and export while viewing the second one."""
    events = report["events"]
    panel.get_by_text("Review individual forecasts", exact=True).press("Enter")
    review = panel.locator(".review")
    search = review.get_by_role("searchbox", name="Search forecasts")
    order = review.get_by_role("combobox", name="Review order")
    previous = review.get_by_role("button", name="Previous", exact=True)
    forward = review.get_by_role("button", name="Next", exact=True)
    export = review.get_by_role("button", name="Download event CSV")
    table = review.get_by_role("table")
    status = review.get_by_role("status")
    group = review.get_by_role("combobox", name="Show forecasts")
    subset = review.locator(".subset")
    scores = ("brier", "rating_error", "baseline_error")

    def summary(indices):
        assert subset.is_visible()
        assert subset.locator("dd").all_inner_texts() == [
            f"{sum(events[i][k] for i in indices) / len(indices):.4f}" for k in scores
        ]

    def shown(event, position, count):
        assert status.inner_text() == f"{position} of {count}"
        earned = sum(event["credit"][i] for i in event["picks"]) / len(event["picks"])
        assert f"Top pick credit was {earned:.1%}." in review.inner_text()
        headings = table.locator("tbody th").all_inner_texts()
        assert len(headings) == len(event["names"])
        if competition:
            title = event["event"].removeprefix(event["date"] + " ")
            assert review.get_by_role("heading").inner_text() == title
            assert event["date"] in review.inner_text()
            assert all(any(name in h for h in headings) for name in event["names"])
        else:
            for i, heading in enumerate(headings):
                assert (event["names"][i] or "Draw") in heading
                assert ("Top pick" in heading) == (i in event["picks"])
                assert ("Actual result" in heading) == bool(event["credit"][i])
        assert table.locator("tfoot td").all_inner_texts() == [f"{event[k]:.4f}" for k in scores]
        assert panel.page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    assert order.locator("option:checked").inner_text() == "Biggest errors first"
    shown(max(events, key=lambda e: e["brier"]), 1, report["scored"])
    assert not subset.is_visible()
    assert previous.is_disabled()
    search.fill("no such forecast")
    assert status.inner_text() == "0 of 0" and not table.is_visible() and export.is_disabled()
    assert not subset.is_visible()
    review.get_by_role("button", name="Clear search").press("Enter")
    assert search.input_value() == "" and search.evaluate("e => e === document.activeElement")
    search.fill(report["first"])
    assert status.inner_text() == f"1 of {sum(e['date'] == report['first'] for e in events)}"
    if competition:
        search.fill("holly wren")
        assert status.inner_text() == f"1 of {len(events)}"
        assert not subset.is_visible()
        assert "Holly Wren" in table.locator("tbody th").first.inner_text()
        search.fill("Meet 2")
        selected = [i for i, e in enumerate(events) if "Meet 2" in e["event"]]
    else:
        name = "Ari Brindlewick" if report["any_neutral"] else "Juniper Hill"
        search.fill(name)
        selected = [i for i, e in enumerate(events) if name in e["names"]]
    assert 1 < len(selected) < len(events)
    order.select_option(label="Newest first")
    shown(events[selected[-1]], 1, len(selected))
    for method, sign in (("stats", 1), ("elo", -1)):
        order.select_option(method)
        ranked = sorted(
            selected, key=lambda i: (sign * (events[i]["brier"] - events[i]["rating_error"]), i)
        )
        shown(events[ranked[0]], 1, len(ranked))
        summary(ranked)
        _check_event_csv(export, events, ranked, competition)
    order.select_option(label="Oldest first")
    shown(events[selected[0]], 1, len(selected))
    forward.press("Enter")
    shown(events[selected[1]], 2, len(selected))
    _check_event_csv(export, events, selected, competition)
    previous.press("Enter")
    shown(events[selected[0]], 1, len(selected))
    special = [
        i for i, e in enumerate(events)
        if (max(e["credit"]) < 1 if competition else e["credit"][1] == 1)
    ]
    if not special:
        assert not group.count()
        return
    label = "Shared first place" if competition else "Drawn matches"
    group.select_option(label=f"{label} ({len(special)})")
    matching = [i for i in selected if i in special]
    shown(events[matching[0]], 1, len(matching))
    summary(matching)
    if not competition:
        assert "The draw gets all the result credit" in review.inner_text()
    order.select_option("new")
    _check_event_csv(export, events, matching[::-1], competition)
    search.fill("no such forecast")
    assert not table.is_visible() and export.is_disabled()
    assert not subset.is_visible()
    review.get_by_role("button", name="Clear search").press("Enter")
    assert group.input_value() == "result"
    assert order.input_value() == "new" and search.input_value() == ""
    shown(events[special[-1]], 1, len(special))
    summary(special)
    group.select_option("all")
    shown(events[-1], 1, len(events))
    assert not subset.is_visible()
    if competition:
        _check_tied_credit(panel, competition)
    else:
        _check_draw_credit(panel)


def test_practice_round_does_not_publish_save_times_or_hidden_identifiers():
    story = round_story.record()
    assert story == round_story.record()
    assert story["prior"] == 30 and len(story["games"]) == 3
    assert story["states"]["partial"]["statuses"] == ["scored", "unmatched", "unplayed"]
    assert story["states"]["partial"]["errors"]["quick"] == pytest.approx(0.03912401166)
    # Soccer v44, with promotion. Outcomes in display order are home, away, draw.
    probabilities = [g["probabilities"]["blend"] for g in story["games"]]
    expected = (
        sum(
            sum((value - (i == result)) ** 2 for i, value in enumerate(p)) / 2
            for p, result in zip(probabilities, (0, 2, 1), strict=True)
        )
        / 3
    )
    assert expected == pytest.approx(0.33581036727)
    assert story["states"]["final"]["errors"]["blend"] == pytest.approx(expected)
    assert "saved_at" not in json.dumps(story) and "round_id" not in json.dumps(story)


def _check_round(page, width):
    expected = round_story.record()
    assert page.locator("#round-day").inner_text() == "6 September 2025"
    assert page.locator("#round-fixtures .unmatched").inner_text() == "Check date"
    for method in ("quick", "adaptive", "blend", "challenger"):
        page.locator("#round-method").select_option(method)
        chances = page.locator(".fixture .chance").all_text_contents()
        assert len(chances) == 3
        for name, state in expected["states"].items():
            page.locator(f'[data-results="{name}"]').press("Enter")
            assert page.locator("#round-count").inner_text() == f"{state['scored']} of 3 scored"
            assert page.locator(".fixture .scored").count() == state["scored"]
            assert chances == page.locator(".fixture .chance").all_text_contents()
            if state["scored"]:
                assert f"{state['errors'][method]:.6f}" in page.locator("#round-error").inner_text()
            else:
                assert "Half Brier" not in page.locator("#round-error").inner_text()
            assert page.evaluate("document.documentElement.scrollWidth") <= width


def _check_explorer(page, width):
    """Follow the real links and check the active forecast fits inside the card."""
    page.goto(ADDRESS + "index.html")
    assert page.locator("#win").inner_text() == "73%"
    assert page.locator("#lose").inner_text() == "27%"
    for expected in (build_site.FIRST[::-1], build_site.FIRST):
        page.locator("#swap").press("Enter")
        for side, name in zip(("home", "away"), expected, strict=True):
            assert page.locator(f"#{side}").input_value() == name
            assert page.locator(f"#{side}-badge").get_attribute("href") == "#" + name
    _check_spread_roles(page)
    for view in ("stage", "round", "season", "race", "what-if"):
        page.locator(f'.modes a[href="#{view}"]').press("Enter")
        page.locator("#" + view).wait_for()
        assert page.locator(".panel:visible").count() == 1
        assert page.locator(".modes [aria-current]").get_attribute("href") == "#" + view
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        assert page.locator(".board").evaluate("e => e.scrollHeight <= e.clientHeight + 1")
        assert page.evaluate("document.body.scrollHeight") < 1500
        if view == "round":
            _check_round(page, width)
    assert page.locator("#places tbody tr").count() == 10
    assert page.locator("#riders tbody tr").count() == 6
    page.go_back()
    page.locator("#race").wait_for()
    page.get_by_role("link", name="Evidence").press("Enter")
    for name in ("Where Blend helped most", "Title chances happen about as often as told"):
        page.get_by_role("region", name=name, exact=True).wait_for()
    assert page.evaluate("document.body.scrollHeight") < 1500
    for section in page.locator("summary").all():
        section.press("Enter")
        assert page.evaluate("document.documentElement.scrollWidth") <= width
    for _ in range(2):
        page.get_by_role("link", name="Install").press("Enter")
        page.locator("#begin code").wait_for()
        page.locator("#begin summary").press("Enter")
        assert not page.locator("#begin code").is_visible()
    page.goto(ADDRESS + "index.html#what-if")
    page.locator("#what-if").wait_for()


def _check_spread_roles(page):
    """A reused chart must drop its slider semantics when only winners are known."""
    chart = page.locator("#plot")
    game = page.evaluate(
        "() => { const t = window.STATSEYE_INVENTED; return t.games[t.first.join(' ')]; }"
    )
    draw = "(host, game) => { window.StatsEye.spread(host, game); }"
    assert chart.get_attribute("role") == "slider"
    chart.press("ArrowRight")
    assert "of 100" in chart.get_attribute("aria-valuetext")

    chart.evaluate(draw, game | {"margin": False})
    assert chart.get_attribute("role") == "img"
    keys = ("tabindex", "aria-valuemin", "aria-valuemax", "aria-valuenow", "aria-valuetext")
    for event in (None, "pointermove", "pointerleave", "blur"):
        if event:
            chart.dispatch_event(event)
        for key in keys:
            assert chart.get_attribute(key) is None, (event, key)

    chart.evaluate(draw, game)
    assert chart.get_attribute("role") == "slider"
    assert chart.get_attribute("tabindex") == "0"
    chart.press("ArrowRight")
    assert "of 100" in chart.get_attribute("aria-valuetext")


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_the_offline_demo_can_be_used_by_keyboard_on_a_phone_and_desktop(site, story):
    from playwright.sync_api import sync_playwright

    chrome = shutil.which(os.environ["STATSEYE_BROWSER"])
    assert chrome, "STATSEYE_BROWSER must name a Chrome or Chromium executable"
    samples = record_demo.load(site / "demo")["files"]
    history = samples["season"]["answers"]["history"]
    races = answer.race(list(SAMPLES["races"][2]()))
    strokes = {
        label: answer.race([r for r in SAMPLES["swimming"][2]() if r["competition"] == label])
        for label in samples["swimming"]["file"]["found"]["competitions"]
    }
    files = {ADDRESS + f.relative_to(site).as_posix(): f for f in site.rglob("*") if f.is_file()}

    def serve(route):
        # Serve only the built files, under the same subdirectory as a Pages deployment.
        route.fulfill(path=files[route.request.url])

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome)
        errors = []
        for width, scheme in ((320, "light"), (1024, "dark")):
            page = browser.new_page(
                viewport={"width": width, "height": 850},
                color_scheme=scheme,
                reduced_motion="reduce",
                offline=True,
            )
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/*", serve)
            _check_explorer(page, width)
            for score, result in story["outcomes"].items():
                page.locator(f'[data-score="{score}"]').press("Enter")
                chance = result["refit"] / story["played"]
                assert page.locator("#title-chance").inner_text() == f"{chance:.1%}"
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            page.locator("#what-if a").press("Enter")
            coming = page.get_by_role("tab", name="Games to come")
            coming.press("Enter")
            fixtures = page.get_by_role("tabpanel", name="Games to come")
            fixtures.get_by_role("button", name="Download CSV").wait_for()
            assert "Save forecasts" not in fixtures.inner_text()
            assert not re.search(r"\b(false|null|undefined|NaN)\b", fixtures.inner_text())
            coming.press("End")
            panel = page.get_by_role("tabpanel", name="Check forecasts")
            panel.get_by_text(f"{history['scored']} games checked").wait_for()
            assert not re.search(r"\b(null|undefined|NaN)\b", panel.inner_text())
            _check_periods(panel, history)
            for element in (page.get_by_role("tablist"), panel.get_by_role("region")):
                assert element.evaluate("e => e.scrollWidth <= e.clientWidth")
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            select = panel.get_by_role("combobox", name="Outcome")
            assert select.input_value() == "top"
            for key, label in (("home", "home wins"), ("draw", "draws"), ("away", "away wins"),
                               ("top", "top pick credit")):
                _check_export(panel, history, key, label)
            _check_review(panel, history)
            _compare_venues(page)
            _one_checked_date(panel, site)
            page.goto("about:blank")
            page.goto(ADDRESS + "demo/index.html#singles")
            assert page.get_by_role("checkbox", name="Neutral ground").is_checked()
            page.get_by_role("tab", name="Two sides").press("End")
            _check_periods(panel, samples["singles"]["answers"]["history"])
            assert select.locator("option").all_text_contents() == [
                "Most likely outcome", "First side wins", "Second side wins"
            ]
            _check_export(panel, samples["singles"]["answers"]["history"], "away", "second side wins")
            _check_review(panel, samples["singles"]["answers"]["history"])
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            page.goto("about:blank")
            page.goto(ADDRESS + "demo/index.html#climbing")
            assert page.get_by_role("checkbox", name="Neutral ground").is_checked()
            page.get_by_text("Check how a match was scored").press("Enter")
            assert "Emma Rill won" in page.locator(".head").inner_text()
            assert "Fastest time wins" in page.locator(".head").inner_text()
            page.get_by_role("tab", name="Two sides").press("End")
            _check_periods(panel, samples["climbing"]["answers"]["history"])
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            page.goto("about:blank")
            page.goto(ADDRESS + "demo/index.html#golf")
            page.get_by_role("heading", name="Round 19").wait_for()
            assert "Lowest score wins" in page.locator(".head").inner_text()
            page.get_by_role("tab", name="Events").press("End")
            golf = samples["golf"]["answers"]["history"]
            _check_periods(panel, golf)
            _check_golf(panel, golf)
            _check_running(page, samples["running"])
            _check_futsal(page, samples["futsal"])
            page.goto("about:blank")
            page.goto(ADDRESS + "demo/index.html#races")
            first = page.locator("section.race").first
            event = samples["races"]["answers"]["races"]["races"][0]
            first.get_by_role("combobox", name="Order by").select_option(label="Best average place")
            expected = sorted(event["field"], key=lambda row: row["place"])
            names = first.locator("tbody th").all_inner_texts()
            assert [name.splitlines()[0] for name in names] == [row["name"] for row in expected]
            first.get_by_role("combobox", name="Order by").select_option(label="Fewest earlier starts")
            expected = sorted(event["field"], key=lambda row: row["appearances"])
            names = first.locator("tbody th").all_inner_texts()
            for name, row in zip(names, expected, strict=True):
                assert name.splitlines()[0] == row["name"]
                assert f'{row["appearances"]} earlier start' in name
            _field_download(first, event)
            _race_pairs(page, samples["races"]["answers"]["races"]["races"], races)
            page.get_by_role("tab", name="Races").press("ArrowRight")
            race = samples["races"]["answers"]["history"]
            panel.get_by_text("50 races checked").wait_for()
            assert "700 starts" in panel.inner_text() and "Equal chances" in panel.inner_text()
            assert not re.search(r"\b(null|undefined|NaN|home|away|games)\b", panel.inner_text())
            _check_periods(panel, race)
            assert select.input_value() == "top"
            _check_export(panel, race, "top", "top pick credit")
            _check_export(panel, race, "winner", "wins")
            panel.get_by_text("Review individual forecasts", exact=True).press("Enter")
            field = panel.get_by_role("region", name="All starters", exact=True)
            field.focus()
            assert field.evaluate("e => e.scrollHeight > e.clientHeight && e.scrollWidth <= e.clientWidth")
            assert field.locator("tbody tr").count() == 14
            last = field.locator("tbody th").last.inner_text().splitlines()[0]
            panel.get_by_role("searchbox", name="Search forecasts").fill(last)
            assert field.locator("tbody th").first.inner_text().splitlines()[0] == last
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            page.goto("about:blank")
            page.goto(ADDRESS + "demo/index.html#archery")
            page.get_by_role("heading", name="Round 31").wait_for()
            assert "Highest score wins" in page.locator(".head").inner_text()
            page.get_by_text("Check how results were ranked").press("Enter")
            ranking = page.get_by_role("table", name="Results converted to places")
            assert ranking.locator("tbody tr").count() == 8
            assert ranking.locator("tbody td").first.inner_text() == "1"
            assert "Round 30" in page.locator(".ranking").inner_text()
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            page.get_by_role("tab", name="Events").press("End")
            archery = samples["archery"]["answers"]["history"]
            panel.get_by_text("20 events checked").wait_for()
            assert "160 starts" in panel.inner_text()
            _check_periods(panel, archery)
            _check_export(panel, archery, "winner", "wins")
            _check_export(panel, archery, "top", "top pick credit")
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            _large_fields(page)
            page.goto("about:blank")
            page.goto(ADDRESS + "demo/index.html#swimming")
            picker = page.get_by_role("combobox", name="Competition")
            swimming = samples["swimming"]["answers"]
            for label, events in (("100 m backstroke", 20), ("100 m freestyle", 24)):
                picker.select_option(label)
                page.get_by_role("tab", name="Events").press("Enter")
                event = swimming[f"races?about={label}"]["races"][0]
                swimmers = page.get_by_role("tabpanel").locator(".race tbody .name")
                swimmers.first.wait_for()
                assert swimmers.first.inner_text().splitlines()[0] == event["field"][0]["name"]
                assert f'{event["field"][0]["appearances"]} earlier start' in swimmers.first.inner_text()
                assert f"{events} events," in page.locator(".head").inner_text()
                assert len(event["field"]) == 8
                _field_download(page.locator("section.race"), event, label)
                _compare_entrants(page.locator("section.race"), event, strokes[label], competition=label)
                page.get_by_role("tab", name="Events").press("End")
                report = swimming[f"history?about={label}"]
                panel.get_by_text(f"{label} · {events - 10} events checked").wait_for()
                _check_periods(panel, report, label)
                _check_export(panel, report, "top", "top pick credit")
                _check_review(panel, report, label)
                assert page.evaluate("document.documentElement.scrollWidth") <= width
            assert not errors
            page.close()
        browser.close()


def test_the_address_is_told_to_those_who_preview_a_link(tmp_path, recorded):
    build_site.build(tmp_path / "site", ADDRESS)
    text = (tmp_path / "site/index.html").read_text("utf-8")
    assert f'property="og:image" content="{ADDRESS}preview.png"' in text
    assert build_site.faults(tmp_path / "site", ADDRESS, private=["someone"]) == []
    assert build_site.faults(tmp_path / "site", private=[])  # nobody said whose address that is


def test_the_source_is_linked_only_where_it_was_told(tmp_path, recorded):
    source = "https://github.com/someone/statseye"
    build_site.build(tmp_path / "site", source=source)
    text = (tmp_path / "site/index.html").read_text("utf-8")
    assert f'<a href="{source}">' in text and f"git clone {source}\ncd statseye\n" in text
    assert build_site.COPY not in text
    stable = build_site.STABLE
    assert f'{source}/releases/download/v{stable}/StatsEye-{stable}.zip' in text
    assert f'./statseye-{stable}-py3-none-any.whl[fit]' in text
    assert build_site.faults(tmp_path / "site", private=["someone"], source=source) == []
    assert build_site.faults(tmp_path / "site", private=["someone"])  # nobody said it may be named
    with (tmp_path / "site/site.js").open("a", encoding="utf-8") as file:
        file.write(f"\nfetch('{source}')\n")
    assert build_site.faults(tmp_path / "site", private=["someone"], source=source)
    with pytest.raises(SystemExit):
        build_site.main(["--into", str(tmp_path / "x"), "--source", "https://example.org/a/b"])


def test_a_folder_with_something_in_it_is_left_alone(tmp_path):
    (tmp_path / "mine.txt").write_text("keep")
    with pytest.raises(SystemExit, match="not empty"):
        build_site.build(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["mine.txt"]


@pytest.mark.parametrize(
    "name, put, said",
    [
        ("index.html", '<a href="nowhere.html">x</a>', "nowhere.html is not there"),
        ("index.html", '<a href="../secret.html">x</a>', "secret.html is not there"),
        ("index.html", '<a href="#nowhere">x</a>', "names no place"),
        ("index.html", '<a href="/statseye/demo/index.html">x</a>', "below another address"),
        ("index.html", '<script src="//cdn.example.com/x.js"></script>', "another address"),
        ("index.html", '<img src="https://count.example.com/x.gif">', "another address"),
        ("404.html", '<img src="icon.svg">', "below another address"),
        ("site.css", "@import 'https://fonts.example.com/x';", "an address elsewhere"),
        ("site.css", "a{background:url(missing.png)}", "missing.png is not there"),
        ("site.js", "fetch('//api.example.com/x')", "an address elsewhere"),
        ("site.js", "/* /home/someone/file */", "a local path"),
        ("site.js", "/* a@b.example */", "an e-mail address"),
        ("site.js", "/* .data/nba.sqlite */", "a folder of data"),
        ("site.js", "/*\nfrom statseye.skill import Skill\n*/", "source code"),
        ("demo/league.csv", "2026-01-01,2026,Celtics,Lakers,1,2", "a real name"),
        ("site.js", "/* The Owner */", "has 'the owner' in it"),
        ("notes.py", "x = 1", "does not belong"),
    ],
)
def test_faults_are_found(site, name, put, said):
    with (site / name).open("a", encoding="utf-8") as file:
        file.write(f"\n{put}\n")
    assert any(said in fault for fault in build_site.faults(site, private=["the owner"]))


def test_a_demo_that_lacks_something_is_found(site):
    (site / "demo/races.csv").unlink()
    text = (site / "demo/recorded.js").read_text("utf-8")
    lost = "game?away=Fennick&home=Cindervale"
    (site / "demo/recorded.js").write_text(text.replace(f'"{lost}"', '"lost"'), "utf-8")
    found = build_site.faults(site, private=[])
    assert "demo/races.csv is not there" in found
    assert "the demo has no answer for Cindervale at home to Fennick in league" in found


@pytest.mark.parametrize("name", SAMPLES)
def test_the_demo_needs_a_history_check_for_every_sample(site, name):
    data = record_demo.load(site / "demo")
    answers = data["files"][name]["answers"]
    del answers[next(k for k in answers if k.startswith("history"))]
    script = record_demo.BEFORE + json.dumps(data) + record_demo.AFTER
    (site / "demo/recorded.js").write_text(script, "utf-8")
    assert any(
        issue.startswith(f"the demo has no history check for {name}")
        for issue in build_site.faults(site, private=[])
    )


def test_a_missing_or_misaligned_pair_comparison_is_found(site):
    data = record_demo.load(site / "demo")
    answers = data["files"]["swimming"]["answers"]
    key = "rivals?about=100 m freestyle&first=0&n=0"
    answers[key]["rivals"].reverse()
    del answers[key.replace("first=0", "first=1")]
    script = record_demo.BEFORE + json.dumps(data) + record_demo.AFTER
    (site / "demo/recorded.js").write_text(script, "utf-8")
    assert build_site.faults(site, private=[]) == [
        f"the demo has no complete comparison for swimming rivals?about=100 m freestyle&first={i}&n=0"
        for i in (0, 1)
    ]


def test_an_incomplete_competition_replay_is_found(site):
    data = record_demo.load(site / "demo")
    answers = data["files"]["swimming"]["answers"]
    answers["history?about=100 m freestyle"]["events"].pop()
    script = record_demo.BEFORE + json.dumps(data) + record_demo.AFTER
    (site / "demo/recorded.js").write_text(script, "utf-8")
    assert build_site.faults(site, private=[]) == [
        "the demo has incomplete forecast details for swimming?about=100 m freestyle"
    ]


def test_the_first_page_draws_what_the_command_says(site, recording, capsys):
    drawn = build_site.told(record_demo.load(recording))
    assert len(drawn["games"]) == 8 * 7
    assert all(len(game["dots"]) == 100 for game in drawn["games"].values())
    any_sport.main(str(recording / "league.csv"), *build_site.FIRST)
    shown = [*drawn["notes"], drawn["games"][" ".join(build_site.FIRST)]["text"]]
    assert capsys.readouterr().out.strip() == "\n".join(shown).strip()


def test_original_score_matches_the_recorded_season(site, story):
    script = (site / "invented.js").read_text("utf-8")
    drawn = json.loads(script.removeprefix("window.STATSEYE_INVENTED = ").removesuffix(";\n"))
    assert drawn["story"] == story
    team = next(s for s in drawn["season"] if s["name"] == story["home"])
    assert story["outcomes"]["0-0"]["refit"] / story["played"] == team["places"][0]
    page = (site / "index.html").read_text("utf-8")
    assert set(re.findall(r'data-score="(.*?)"', page)) == set(story["outcomes"])


def test_the_counts_on_the_page_are_those_of_the_documents():
    page = re.sub(r"<[^>]+>", " ", (ROOT / "site/evidence.html").read_text("utf-8"))
    page = re.sub(r"\s+", " ", page.replace("&nbsp;", " "))
    climb = (ROOT / "research/climb/README.md").read_text("utf-8")
    for games, way in (
        ("3,800", "86% → 94%"),
        ("4,954", "82% → 93%"),
        ("3,002", "75% → 91%"),
        ("3,800", "70% → 78%"),
    ):
        assert re.search(rf"\| {games} \|.*{way}", climb)
        assert re.search(rf"{games} {way.split()[-1]}", page)
    for count in (
        "37,865",
        "15,023",
        "12,072",
        "7,412",
        "5,153",
        "4,266",
        "4,061",
        "105,380",
        "2,615",
        "1,806",
        "26,000",
    ):
        assert count in climb and count in page
    # From scores alone: the first number of "no lines → lines", or the column of the sides alone.
    alone = {
        "NBA, 2017 to 2021": "72%",
        "NBA, 2011 to 2017": "84%",
        "College football, 2015 to 2019": "77%",
        "Tennis, men, 2001 to 2024": "58%",
        "Tennis, WTA, 2025 and 2026": "50%",
        "Tennis, women, 2007 to 2024": "61%",
    }
    for name, way in alone.items():
        assert re.search(rf"\| {name} \|.*\| {way} → \d+% \|", climb), name
    for name, way in (("NHL, 2013 to 2022", "81%"), ("MLB, 2014 to 2021", "53%"),
                      ("NFL, 2017 to 2026", "68%")):  # fmt: skip
        assert re.search(rf"\| {name} \| [\d,]+ \| {way} \|", climb), name
    for said in ("72%, 84%", "up to 6,000 81%", "100 to 2,500 77%", "up to 6,000 68%",
                 "100 to 2,500 58%", "50%, 61%", "up to 6,000 53%"):  # fmt: skip
        assert said in page, said
    readme = (ROOT / "README.md").read_text("utf-8")
    assert "NBA 72% and 84% of the way, college football 77%, men's tennis 58%" in readme
    assert "women's tennis 50% and 61%" in readme
    assert "the NHL 81%, the NFL 68% and baseball 53%" in readme
    ranges = (ROOT / "research/doubted/README.md").read_text("utf-8")
    assert re.search(r"\| 85% \| \*\*81%\*\* \|", ranges) and "85% intervals covered the final total 81%" in page
    assert re.search(r"\| 2026 \|.*\| 76% \|", ranges) and "Coverage fell to 76%" in page
    assert "28,100 forecasts" in (ROOT / "docs/race.md").read_text("utf-8") and "28,100" in page


def rows(name):
    """The rows of the tables of a page: the heading of each, and what stands in its cells."""
    text = (ROOT / "site" / name).read_text("utf-8")
    plain = lambda x: re.sub(r"<small>.*?</small>|<[^>]+>", "", x).replace("&rsquo;", "\u2019")  # noqa: E731
    return [
        (plain(head), [plain(c) for c in re.findall(r"<td.*?>(.*?)</td>", rest)], rest)
        for head, rest in re.findall(r'<tr><th scope="row">(.*?)</th>(.*?)</tr>', text)
    ]


def test_the_explorer_and_readme_report_the_release_replay():
    study = (ROOT / "research/league_blend/release.md").read_text("utf-8")
    readme = (ROOT / "README.md").read_text("utf-8").replace("**", "")
    evidence = (ROOT / "site/evidence.html").read_text("utf-8")
    reported = rows("evidence.html")[:3]
    assert [name for name, _, _ in reported] == ["2–19", "20–99", "100+"]
    with (ROOT / "research/league_blend/archive-v56.csv").open() as f:
        current = {
            r["sample"]: float(r["half_brier"])
            for r in csv.DictReader(f)
            if r["model"] == "Blend"
        }
    for bucket, (count, quick, blend), _ in reported:
        label = "100 or more" if bucket == "100+" else bucket
        assert f"| {label} earlier results | {count} | {quick} | {blend} |" in study
        prefix = re.escape(f"| {label} | {count} | {quick} |")
        updated = f"{current[bucket.replace('–', '-')]:.6f}"
        suffix = rf" 0\.\d{{6}} \| {re.escape(blend)} \| {re.escape(updated)} \|"
        assert re.search(prefix + suffix, readme)
    _, quick, blend = reported[0][1]
    improvement = f"{1 - float(blend) / float(quick):.2%}"
    assert improvement in evidence and improvement in study


def test_the_seasons_on_the_evidence_page_are_those_of_the_study():
    told = (ROOT / "research/history/trust.txt").read_text("utf-8").split("first four")[0]
    page = (ROOT / "site/evidence.html").read_text("utf-8")
    some = re.findall(r"(\d+%) to (\d+%): told ([\d.]+%), happened ([\d.]+%) of (\d+)", told)
    assert len(some) == 6
    for low, high, said, came, many in some:
        assert f'{low} to {high}</th><td>{many}</td><td>{said}</td><td><b>{came}</b>' in page
    seasons, _, held = re.match(r"(\d+) seasons, (\d+) forecasts.*for ([\d.]+%)", told).groups()
    assert f"replayed {seasons} soccer seasons" in page and f"It held <strong>{held}</strong>" in page


def test_the_first_page_has_the_numbers_of_the_evidence():
    alone, tuned = {}, {}
    for name, cells, _ in rows("evidence.html"):
        if len(cells) == 3 and cells[1].endswith("%") and "%" not in name:
            name = "Women\u2019s tennis" if name == "Tennis" else name
            (tuned if re.fullmatch(r"\d,\d{3}", cells[0]) else alone)[name] = cells[1]
    shown = rows("index.html")
    assert {n: c[0] for n, c, _ in shown if c[0] != "&ndash;"} == alone and len(alone) == 7
    assert {n: c[1] for n, c, _ in shown if c[1] != "&ndash;"} == tuned and len(tuned) == 4
    for _, cells, rest in shown:  # Each dot stands where its number says.
        assert re.findall(r"--at:(\d+%)", rest) == re.findall(r"\d+%", " ".join(cells[:2]))


def test_the_seasons_on_the_page_are_those_counted():
    told = json.loads((ROOT / "src/statseye/engine/season/others.json").read_text("utf-8"))
    found = [
        cells for _, cells, _ in rows("evidence.html") if re.fullmatch(r"\d+ of \d+", cells[0])
    ]
    assert found == [
        [f"{x['nearer']} of {x['seasons']}" for x in told["lines"]
         if x["what"] == what and x["share"] in (0.1, 0.5, 0.9)]
        for what in ("points", "top", "games", "first", "last")
    ]  # fmt: skip
    page = (ROOT / "site/index.html").read_text("utf-8")
    assert f"<b>{told['seasons']} seasons</b>" in page and f"of {told['leagues']} leagues" in page


def test_the_images_are_as_drawn():
    game = make_images.game()
    for name, dark in (("light", False), ("dark", True)):
        kept = (ROOT / f"docs/images/banner-{name}.svg").read_text("utf-8")
        assert kept == make_images.banner(game, dark)
        assert kept.count("<circle") == 100 + 2
    head = (ROOT / "site/preview.png").read_bytes()[:24]
    assert (int.from_bytes(head[16:20]), int.from_bytes(head[20:24])) == (1200, 630)


# The README and what it points to.


def anchors(path: Path) -> set[str]:
    """The names that GitHub gives the headings of a document."""
    found: dict[str, int] = {}
    text = re.sub(r"^```.*?^```", "", path.read_text("utf-8"), flags=re.S | re.M)
    for line in re.findall(r"^#{1,6} +(.+?) *#*$", text, re.M):
        line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)
        name = re.sub(r"[^\w\- ]", "", line.lower()).replace(" ", "-")
        found[name] = found.get(name, -1) + 1
        if found[name]:
            found[f"{name}-{found[name]}"] = 0
    return set(found)


GUIDES = sorted(f"docs/{p.name}" for p in (ROOT / "docs").glob("*.md"))


@pytest.mark.parametrize(
    "name",
    [
        "README.md",
        "research/README.md",
        "research/freeze/README.md",
        "research/freeze/plan.md",
        "research/league_blend/changelog.md",
        "research/league_blend/release.md",
        "research/league_blend/archive.md",
        "research/league_blend/records.md",
        "research/league_blend/carry.md",
        "research/league_blend/confidence.md",
        "research/league_blend/openings.md",
        "research/league_blend/unknown.md",
        "research/league_blend/spacing.md",
        "research/league_blend/width.md",
        "research/league_blend/gap.md",
        "research/league_blend/pooling.md",
        "research/league_blend/other_odds.md",
        "research/league_blend/draw_frequency.md",
        "research/league_blend/other_pace.md",
        "research/league_blend/other_steps.md",
        "research/league_blend/other_history.md",
        "research/league_blend/other_interval.md",
        "research/league_blend/settings.md",
        "research/league_blend/balance.md",
        "research/league_blend/draw_edge.md",
        "research/league_blend/draw_odds.md",
        "research/league_blend/soccer_totals.md",
        "research/league_blend/soccer_pace.md",
        "research/league_blend/soccer_venue.md",
        "research/league_blend/soccer_roles.md",
        "research/league_blend/soccer_curve.md",
        "research/league_blend/soccer_spread.md",
        "research/league_blend/soccer_scoring.md",
        "research/league_blend/soccer_hosts.md",
        "research/league_blend/soccer_attack.md",
        "research/league_blend/soccer_follow.md",
        "research/league_blend/soccer_dates.md",
        "research/league_blend/decisive.md",
        "research/league_blend/short.md",
        "research/league_blend/visitors.md",
        "research/league_blend/coverage.md",
        "research/league_blend/college_mix.md",
        "research/league_blend/college_home.md",
        "research/league_blend/college_hosts.md",
        "research/league_blend/college_gaps.md",
        "research/league_blend/college_margins.md",
        "research/league_blend/returns.md",
        "research/league_blend/field.md",
        "research/league_blend/handball.md",
        "research/league_blend/shifts.md",
        "research/league_blend/stability.md",
        "research/league_blend/other_schedule.md",
        "research/league_blend/form.md",
        "research/league_blend/workload.md",
        "research/league_blend/rematches.md",
        "research/league_blend/swing.md",
        "research/league_blend/close.md",
        "research/league_blend/surprises.md",
        "research/league_blend/switches.md",
        "research/league_blend/home_week.md",
        "research/league_blend/basketball_yesterday.md",
        "research/league_blend/basketball_gaps.md",
        "research/league_blend/basketball_standings.md",
        "research/league_blend/standings_picks.md",
        "research/league_blend/basketball_venue.md",
        "research/league_blend/basketball_agreement.md",
        "research/league_blend/basketball_openers.md",
        "research/league_blend/basketball_variance.md",
        "research/league_blend/basketball_road.md",
        "research/league_blend/basketball_margin_size.md",
        "research/league_blend/basketball_day_off.md",
        "research/league_blend/basketball_rematches.md",
        "research/league_blend/opponent_gaps.md",
        "research/league_blend/tour_records.md",
        "research/league_blend/tour_field.md",
        "research/league_blend/tour_week.md",
        "research/league_blend/tour_losses.md",
        "research/league_blend/tour_breaks.md",
        "research/league_blend/tour_activity.md",
        "research/league_blend/tour_balance.md",
        "research/league_blend/tour_dates.md",
        "research/league_blend/tour_rank.md",
        "research/league_blend/tour_starts.md",
        "research/league_blend/tour_frequency.md",
        "research/league_blend/tour_runs.md",
        "research/league_blend/tour_entries.md",
        "research/league_blend/tour_exits.md",
        "research/league_blend/tour_advancement.md",
        "research/league_blend/tour_spacing.md",
        "research/league_blend/tour_follow.md",
        "research/league_blend/tour_shared.md",
        "research/league_blend/tour_weekends.md",
        "research/league_blend/tour_upsets.md",
        "research/league_blend/tour_wins.md",
        "research/league_blend/tour_debuts.md",
        "research/league_blend/nfl_form.md",
        "research/league_blend/nfl_history.md",
        "research/league_blend/nfl_experience.md",
        "research/league_blend/nfl_breaks.md",
        "research/league_blend/nfl_points.md",
        "research/league_blend/nfl_venue.md",
        "research/league_blend/football_weekday.md",
        "research/league_blend/afl.md",
        "research/league_blend/afl_margins.md",
        "research/league_blend/afl_breaks.md",
        "research/league_blend/soccer_mix.md",
        "research/league_blend/soccer_history.md",
        "research/league_blend/soccer_ratings.md",
        "research/league_blend/soccer_gap.md",
        "research/league_blend/soccer_entry.md",
        "research/league_blend/error_parts.md",
        "research/league_blend/rare_draws.md",
        "research/league_blend/afl_draw_odds.md",
        "research/league_blend/afl_month.md",
        "research/league_blend/afl_favorites.md",
        "research/league_blend/afl_shared.md",
        "research/league_blend/afl_venue.md",
        "research/league_blend/afl_balance.md",
        "research/league_blend/afl_scoring.md",
        "research/league_blend/handball_confidence.md",
        "research/league_blend/handball_margins.md",
        "research/league_blend/handball_schedule.md",
        "research/league_blend/handball_away.md",
        "research/league_blend/handball_goals.md",
        "research/league_blend/handball_expectations.md",
        "research/league_blend/handball_balance.md",
        "research/league_blend/handball_shared.md",
        "research/league_blend/handball_quality.md",
        "research/league_blend/handball_rematches.md",
        "research/league_blend/handball_draws.md",
        "research/league_blend/favorites.md",
        "research/league_blend/density.md",
        "research/league_blend/venues.md",
        "research/league_blend/hockey.md",
        "research/league_blend/hockey_split.md",
        "research/league_blend/hockey_odds.md",
        "research/league_blend/hockey_pace.md",
        "research/league_blend/hockey_close.md",
        "research/league_blend/hockey_parity.md",
        "research/league_blend/hockey_totals.md",
        "research/league_blend/hockey_rates.md",
        "research/league_blend/hockey_conceded.md",
        "research/league_blend/hockey_share.md",
        "research/league_blend/hockey_confidence.md",
        "research/league_blend/hockey_form.md",
        "research/league_blend/hockey_losses.md",
        "research/league_blend/baseball_records.md",
        "research/league_blend/baseball_load.md",
        "research/league_blend/baseball_stage.md",
        "research/league_blend/baseball_cycle.md",
        "research/league_blend/baseball_schedule.md",
        "research/league_blend/baseball_weights.md",
        "research/league_blend/baseball_quick.md",
        "research/league_blend/baseball_runs.md",
        "research/league_blend/baseball_high.md",
        "research/league_blend/baseball_streak.md",
        "research/league_blend/baseball_road.md",
        "research/league_blend/baseball_hosts.md",
        "research/league_blend/baseball_one_run.md",
        "research/league_blend/baseball_prevention.md",
        "research/league_blend/baseball_confidence.md",
        *GUIDES,
    ],
)
def test_links_of_a_document_lead_somewhere(name):
    path = ROOT / name
    text = re.sub(r"^```.*?^```", "", path.read_text("utf-8"), flags=re.S | re.M)
    links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(
        r'(?:src|srcset|href)="([^"]+)"', text
    )
    assert links
    wrong = []
    for link in links:
        if link.startswith(("https://", "http://")):
            continue
        to, _, place = link.partition("#")
        goal = (path.parent / unquote(to)).resolve() if to else path
        if not goal.exists() or place and place not in anchors(goal):
            wrong.append(link)
    assert wrong == []


def test_every_guide_and_study_is_listed():
    guides = (ROOT / "docs/README.md").read_text("utf-8")
    assert [g for g in GUIDES if g != "docs/README.md" and f"]({g[5:]})" not in guides] == []
    studies = (ROOT / "research/README.md").read_text("utf-8")
    kept = sorted(p.parent.name for p in (ROOT / "research").glob("*/README.md"))
    assert kept and [name for name in kept if f"]({name}/README.md)" not in studies] == []


def test_the_readme_loads_no_picture_from_elsewhere():
    text = (ROOT / "README.md").read_text("utf-8")
    pictures = re.findall(r'(?:src|srcset)="([^"]+)"', text) + re.findall(
        r"!\[[^\]]*\]\(([^)]+)\)", text
    )
    assert pictures and all(p.startswith("docs/images/") for p in pictures)
    assert text.count("<details>") == text.count("</details>")


def test_no_workflow_puts_the_site_up():
    for path in (ROOT / ".github/workflows").glob("*.yml"):
        text = path.read_text("utf-8")
        assert "deploy-pages" not in text and "tools.publish" not in text and "schedule:" not in text


def test_the_site_is_put_up_as_one_commit_of_nothing_else(tmp_path, monkeypatch):
    from tools import publish

    def git(*args):
        return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()

    repo, site = tmp_path / "repo", tmp_path / "site"
    (site / "app").mkdir(parents=True)
    repo.mkdir()
    (site / ".nojekyll").touch()
    (site / "app/index.html").write_text("<p>It</p>")
    git("init", "-q")
    git("config", "user.name", "Nobody")
    git("config", "user.email", "nobody@example.org")
    (repo / "secret.txt").write_text("mine")
    (repo / ".gitignore").write_text("app/")
    git("add", ".")
    git("commit", "-qm", "First")
    monkeypatch.setattr(publish, "ROOT", repo)
    head = publish.ready("HEAD")
    made = publish.commit(site, head)
    assert git("ls-tree", "-r", "--name-only", made).split() == [".nojekyll", "app/index.html"]
    assert git("rev-list", "--count", made) == "1" and git("rev-parse", "HEAD") == head
    assert not git("status", "--porcelain")
    (repo / "secret.txt").write_text("changed")
    with pytest.raises(SystemExit, match="Commit"):
        publish.ready("HEAD")
