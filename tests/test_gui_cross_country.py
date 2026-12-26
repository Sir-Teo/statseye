"""The running example shows first appearances in the replay and upcoming race."""

import pytest

pytest.importorskip("numpy")

from statseye.gui import answer, race_history
from statseye.gui.read import read, summary
from statseye.gui.samples import csv_of


def test_cross_country_replay_splits_a_win_between_a_regular_and_a_new_runner():
    file = read(csv_of("running").encode(), "running.csv")
    assert file.ranked_by == "elapsed" and not file.told
    result = race_history.check(file.rows, details=True)
    assert (result["warmup"], result["scored"], result["entries"]) == (10, 8, 56)
    events = result["events"]
    assert [e["appearances"].count(0) for e in events] == [1, 0, 1, 0, 1, 0, 1, 0]
    assert result["shared_wins"] == 1
    shared = events[2]
    winners = {
        name: (prior, credit)
        for name, prior, credit in zip(
            shared["names"], shared["appearances"], shared["credit"], strict=True
        )
        if credit
    }
    assert winners == {"Alba Rye": (12, 0.5), "Hugo Reed": (0, 0.5)}
    # Izzy also wins outright on the first visit.
    assert (
        sum(
            credit
            for e in events
            for prior, credit in zip(e["appearances"], e["credit"], strict=True)
            if not prior
        )
        == 1.5
    )


def test_cross_country_next_race_counts_a_nonfinish_as_a_start():
    file = read(csv_of("running").encode(), "running.csv")
    found = summary(file)
    assert (found["sides"], found["over"], found["ahead"]) == (11, 18, 1)
    assert [r["name"] for r in file.rows if r["place"] == "DNF"] == ["Jules Pine"]
    (upcoming,) = answer.race(file.rows).told()["races"]
    assert (upcoming["date"], upcoming["through"]) == ("2025-12-06", "2025-11-29")
    assert {r["name"]: r["appearances"] for r in upcoming["field"]} == {
        "Alba Rye": 18,
        "Bo Lake": 18,
        "Cora Pike": 17,
        "Evie Ash": 17,
        "Gia Beck": 4,
        "Izzy Ford": 4,
        "Jules Pine": 2,
        "Kai Dune": 0,
    }
