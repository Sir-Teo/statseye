"""Two competitions may use the same race names, dates and starters."""

import pytest

from statseye import cli, finishes
from statseye.gui.samples import written


def field(label, day, scores, grids=(1, 2, 3)):
    return [
        dict(
            date=f"2025-03-{day:02d}",
            competition=label,
            race="Heat",
            name=n,
            high_score=str(score),
            known_grid=grid,
        )
        for n, score, grid in zip("ABC", scores, grids, strict=True)
    ]


def separate(rows):
    return [{k: v for k, v in row.items() if k != "competition"} for row in rows]


def test_rank_within_each_competition_while_preserving_row_order():
    east = field(" East ", 1, (3, 5, 5))
    east[0]["competition"] = "East"
    west = field("West", 1, (40, 30, 20))
    rows = west + east + field("West", 2, ("", "", ""))
    assert finishes.competitions(rows) == ["East", "West"]
    assert finishes.select(iter(rows), " East") == east
    assert finishes.select(east) == east
    assert finishes.field_key(east[1]) == ("East", "2025-03-01", "Heat")
    places = [r["place"] for r in finishes.as_places(rows)]
    assert places == ["1", "2", "3", "3", "1", "1", "", "", ""]


def test_missing_labels_are_not_a_hidden_competition():
    blank = field("  ", 1, (3, 5, 5)) + separate(field("", 2, ("", "", "")))
    assert finishes.competitions(blank) == []
    assert finishes.select(blank) == blank
    with pytest.raises(ValueError, match="Unknown competition"):
        finishes.select(blank, "East")
    with pytest.raises(ValueError, match="every row"):
        finishes.select(field("East", 1, (2, 3, 1)) + blank, "East")


def test_only_the_selected_results_are_parsed_and_errors_keep_their_source_line():
    rows = field("East", 1, (3, 5, 5)) + field("West", 1, (40, "bad", 10))
    assert len(finishes.selected_places(iter(rows), "East")) == 3
    with pytest.raises(ValueError, match="high_score on line 6"):
        finishes.selected_places(rows, " West ")


def test_a_future_field_is_not_finished_by_another_competitions_scores():
    pytest.importorskip("numpy")
    from statseye import any_race

    east = field("East", 1, (3, 5, 5))
    west = field("West", 1, ("", "", ""))
    assert list(any_race.read(east + west, "West")) == list(any_race.read(separate(west)))
    with pytest.raises(ValueError, match="Choose one competition"):
        list(any_race.read(east + west))
    with pytest.raises(ValueError, match="Unknown competition"):
        list(any_race.read(east, "West"))


def test_completed_races_are_available_for_checks_even_before_fitting_is_possible():
    pytest.importorskip("numpy")
    from statseye import any_race

    rows = field("East", 1, (4, 2, "DNF")) + field("East", 2, ("", "", ""))
    (done,) = any_race.completed(any_race.read(rows))
    assert done.places == {"A": 1, "B": 2}
    assert done.ready == done.race.at + any_race.DAY
    with pytest.raises(SystemExit, match="at least 10 races"):
        any_race.split(any_race.read(rows))


def histories():
    east, west = [], []
    for day in range(1, 13):
        east += field("East", day, (3, 5, 4))
        west += field("West", day, (50, 45, "DNF"), grids=(1, 2, 90))
    east += field("East", 13, ("", "", ""))
    west += field("West", 14, ("", "", ""))
    return east, west


def test_learning_ratings_and_checks_match_an_independent_file():
    pytest.importorskip("numpy")
    from statseye import any_race
    from statseye.gui import race_history

    east, west = histories()
    single = separate(east)
    mixed = west + east
    # West would otherwise change the units of the grid, as well as the winner.
    fields = list(any_race.read(iter(mixed), about="East"))
    assert fields == list(any_race.read(single)) == list(any_race.read(east))
    assert fields[0][0].facts["grid"]["C"] == 3
    assert all(not extras for event, _ in fields for extras in event.entries.values())

    messages = []
    observed = list(race_history.replay(mixed, messages.append, about="East"))
    assert messages and observed == list(race_history.replay(single))
    assert observed[0].winners == {"B"}
    assert race_history.check(mixed, messages.append, about="West") == race_history.check(
        separate(west)
    )
    with pytest.raises(ValueError, match="Choose one competition"):
        race_history.check(mixed)
    with pytest.raises(ValueError, match="Unknown competition"):
        list(race_history.replay(mixed, about="North"))
    with pytest.raises(ValueError, match="Found 1 completed race"):
        race_history.check(west + east[:3], about="East")


def test_cli_asks_for_a_competition_and_only_forecasts_that_one(tmp_path, capsys):
    pytest.importorskip("numpy")
    east, west = histories()
    path = tmp_path / "results.csv"
    path.write_text(written(east + west), encoding="utf-8")
    assert cli.main(["race", str(path)]) == 1
    message = capsys.readouterr().err
    assert "East" in message and "West" in message
    assert cli.main(["race", str(path), "East"]) == 0
    selected = capsys.readouterr().out
    assert "2025-03-13 Heat" in selected and "2025-03-14 Heat" not in selected
    path.write_text(written(separate(east)), encoding="utf-8")
    assert cli.main(["race", str(path)]) == 0
    assert selected == capsys.readouterr().out
