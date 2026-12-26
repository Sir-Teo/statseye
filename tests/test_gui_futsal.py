"""An invented tournament illustrates the effect of weighting games or dates equally."""

from collections import Counter, defaultdict
from statistics import mean

import pytest

pytest.importorskip("numpy")

from statseye.gui import history
from statseye.gui.read import read
from statseye.gui.samples import csv_of


def test_futsal_records_only_outcomes_and_each_pair_plays_at_most_once_per_day():
    file = read(csv_of("futsal").encode(), "futsal.csv")
    assert file.kind == "games" and not file.told
    assert len(file.rows) == 44 and all(r["neutral"] == "1" for r in file.rows)
    assert {(r["home_score"], r["away_score"]) for r in file.rows} == {
        ("1", "0"),
        ("0", "0"),
        ("0", "1"),
    }
    pairs = {(r["date"][:10], frozenset((r["home"], r["away"]))) for r in file.rows}
    assert len(pairs) == len(file.rows)
    busy = [r for r in file.rows if r["date"].startswith("2025-04-05")]
    assert len({r["date"] for r in busy}) == 10
    starts = Counter(r[key] for r in busy for key in ("home", "away"))
    assert len(starts) == 5 and set(starts.values()) == {4}


def test_futsal_changes_the_leader_when_each_date_counts_once():
    file = read(csv_of("futsal").encode(), "futsal.csv")
    report = history.check(file.rows, details=True)
    assert (report["warmup"], report["scored"], report["dates"]) == (20, 24, 8)
    days = defaultdict(list)
    for event in report["events"]:
        days[event["date"]].append(event)
    daily = report["by_date"]
    assert (daily["busiest_date"], daily["busiest"], daily["lightest"]) == ("2025-04-05", 10, 2)
    busy = days[daily["busiest_date"]]
    assert {e["prior"] for e in busy} == {24}
    # The afternoon includes Eastfen's first four games, a draw and three wins.
    mixed = [e for e in report["events"] if 0 in e["appearances"]]
    assert len(mixed) == 4 and all(e in busy for e in mixed)
    assert all(e["names"][e["appearances"].index(0)] == "Eastfen" for e in mixed)
    assert sum(e["credit"][e["names"].index("Eastfen")] for e in mixed) == 3
    assert sum(e["credit"][1] for e in mixed) == 1
    for key, error in (
        ("brier", "brier"),
        ("rating", "rating_error"),
        ("baseline", "baseline_error"),
    ):
        assert daily[key] == pytest.approx(
            mean(mean(e[error] for e in day) for day in days.values())
        )
    assert report["rating"] < report["brier"]
    assert daily["brier"] < daily["rating"]
