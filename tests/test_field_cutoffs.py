"""Point-in-time forecasts of blank fields, including shared dates and raw results."""

from math import log

import pytest

pytest.importorskip("numpy")

from statseye import any_race, cli
from statseye.gui.samples import written


def field(day, times=("", "", ""), *, time="", label="East", grid=(1, 2, 3)):
    return [
        dict(
            date=f"2024-02-{day:02d}{time}",
            race="Sprint",
            competition=label,
            name=name,
            elapsed=value,
            known_grid=start,
        )
        for name, value, start in zip("CBA", times, grid, strict=True)
    ]


def history(n=10, label="East"):
    return [
        row for day in range(n, 0, -1) for row in field(day, ("1:01", "62", "DNF"), label=label)
    ]


def test_cut_before_choosing_grid_units_and_match_a_file_without_later_results():
    first = field(11, time="T11:00")
    final = field(11, time="T21:00")
    # The same named race at 08:00 has results, but they are not available yet.
    same_day = field(11, ("DNF", "64", "60"), time="T08:00", grid=(1, 2, 90))
    later = field(12, ("DNF", "63", "59"), grid=(1, 2, 90))
    truncated = final + history() + first
    past, ahead = any_race.split(any_race.read(truncated))
    found = any_race.fit(past)
    model = found.model()

    (early,) = any_race.forecasts(later + same_day + truncated)
    assert early.through == "2024-02-10" and not early.again and not early.skipped
    assert early.notes == list(any_race.notes(past, found))
    assert [race for race, _ in early.fields] == any_race.coming(past, ahead)
    for race, told in early.fields:
        assert race.facts["grid"] == {"C": 1, "B": 2, "A": 3}
        assert told.names == ("C", "B", "A")
        expected = model.forecast(race)
        assert told.win == expected.win
        assert told.out == expected.out
        assert told.top(3) == expected.top(3)

    # A caller with a model already trained on all results must still be stopped.
    all_past, blanks = any_race.split(any_race.read(later + same_day + truncated))
    with pytest.raises(ValueError, match="last day"):
        any_race.coming(all_past, blanks)


def test_once_per_earlier_day_then_one_fit_for_all_later_fields(monkeypatch):
    fit, trained, progress = any_race.fit, [], []

    def record(past):
        trained.append([r.race.event for r in past])
        return fit(past)

    monkeypatch.setattr(any_race, "fit", record)
    # Two events on one day, a later overlapping event, and two future dates.
    rows = field(15) + field(11, time="T20:00") + field(13) + field(14)
    rows += field(11, time="T11:00") + field(11, ("58", "59", "60"), grid=(1, 2, 8))
    rows += history() + field(13, ("61", "62", "63"), time="T06:00")
    batches = any_race.forecasts(iter(rows), tell=progress.append)
    assert progress and [len(x) for x in trained] == [10, 11, 12]
    assert trained[0] == [f"2024-02-{d:02d} Sprint" for d in range(10, 0, -1)]
    assert [b.through for b in batches] == ["2024-02-10", "2024-02-11", "2024-02-13"]
    # A did not finish the first ten events. Two forecasts on the same date
    # see the same ten starts and neither blank fixture counts as a start.
    for batch, count in zip(batches, (10, 11, 12), strict=True):
        for _, prediction in batch.fields:
            assert prediction.appearances == dict.fromkeys("ABC", count)
    assert [[r.event for r, _ in b.fields] for b in batches] == [
        ["2024-02-11T11:00 Sprint", "2024-02-11T20:00 Sprint"],
        ["2024-02-13 Sprint"],
        ["2024-02-14 Sprint", "2024-02-15 Sprint"],
    ]
    assert batches[1].fields[0][0].facts["grid"]["A"] == log(3)


def test_early_fields_are_skipped_without_borrowing_from_another_competition(tmp_path, capsys):
    early = field(5, time="T10:30")
    rows = history(12, "West") + early + history() + field(12)
    skipped, upcoming = any_race.forecasts(rows, "East")
    assert skipped.through == "2024-02-04"
    assert upcoming.fields[0][1].appearances == dict.fromkeys("ABC", 10)
    assert not skipped.fields and not skipped.notes and not skipped.again
    assert len(skipped.skipped) == 1
    report = skipped.skipped[0]
    assert report["event"] == "2024-02-05T10:30 Sprint" and report["date"] == "2024-02-05"
    assert "4 earlier events" in report["reason"] and "10" in report["reason"]
    assert upcoming.through == "2024-02-10" and len(upcoming.fields) == 1
    path = tmp_path / "mixed.csv"
    path.write_bytes(written(rows).encode())
    assert cli.main(["race", str(path), "East"]) == 0
    text = capsys.readouterr().out
    assert report["event"] in text and report["reason"] in text
    assert "through 2024-02-10" in text and "2024-02-12 Sprint" in text


def test_appearances_count_starters_in_the_selected_results_even_for_a_repeat():
    past = history()
    past[0]["elapsed"] = "DNS"  # C missed a start. A started but never finished.
    future = field(12)
    future[1]["name"] = "New"
    (upcoming,) = any_race.forecasts([*past, *future])
    # Keep the original six-value unpacking contract for Python callers.
    _, fields, _, _, _, _ = upcoming
    assert fields[0][1].appearances == {"A": 10, "C": 9, "New": 0}
    (repeat,) = any_race.forecasts(past)
    assert repeat.again and repeat.fields[0][1].appearances == {"A": 10, "B": 10}


def test_no_eligible_field_reports_the_problem_instead_of_predicting_a_rematch(tmp_path, capsys):
    rows = field(1, time="T19:00") + history()
    (batch,) = any_race.forecasts(rows)
    assert not batch.through and not batch.fields and not batch.again
    path = tmp_path / "too_early.csv"
    path.write_bytes(written(rows).encode())
    assert cli.main(["race", str(path)]) == 1
    out, err = capsys.readouterr()
    assert "2024-02-01T19:00 Sprint" in err and "0 earlier events" in err
    assert "chance to win" not in out


def test_latest_rematch_is_used_only_without_blank_fields():
    (batch,) = any_race.forecasts(history())
    assert batch.again and batch.through == "2024-02-10"
    ((race, _),) = batch.fields
    assert race.event == "The same again" and not race.facts


def test_an_extra_start_list_cannot_change_the_other_forecasts():
    # Enough new names to displace everyone in the history if the model
    # mistakes a request for evidence about who has recently competed.
    extra = [
        field(11)[0] | dict(race="Open", name=f"New {i}", known_grid=i + 1)
        for i in range(200)
    ]
    base = history() + field(11) + field(13)
    (alone,) = any_race.forecasts(base)
    (together,) = any_race.forecasts(extra + base)
    assert together.fields[0][0].event.endswith(" Open")
    for (_, expected), (_, actual) in zip(alone.fields, together.fields[1:], strict=True):
        assert actual.win == expected.win
        assert actual.top(2) == expected.top(2)
        assert actual.out == expected.out
        assert actual.places == expected.places


def test_copy_lists_every_starter_and_preserves_both_source_columns():
    from statseye.gui import answer

    when = "2024-02-11 09:00:00+02:00"
    future = [
        dict(date=when, race="12:00 Final", name=f"New {i:03d}", elapsed="", competition="East")
        for i in range(120)
    ]
    batches = any_race.forecasts(history() + future)
    (event,) = answer.Races(batches).told()["races"]
    assert event["date"] == "2024-02-11"
    assert event["when"] == when and event["title"] == "12:00 Final"
    assert event["through"] == "2024-02-10"
    lines = event["text"].splitlines()
    assert len(lines) == 121
    assert {line.split()[1] for line in lines[1:]} == {f"{i:03d}" for i in range(120)}
    assert all(line.split()[2] == "0.83%" for line in lines[1:])
    ((race, field),) = batches[0].fields
    cli_lines = list(any_race.table(field, race))
    assert cli_lines[:-1] == lines[:13]
    assert cli_lines[-1] == "Showing 12 of 120 starters."


def test_repeat_is_dated_without_borrowing_an_event_title_or_start_time():
    from statseye.gui import answer

    result = answer.race(history()).told()
    (event,) = result["races"]
    assert result["again"]
    assert event["when"] == event["date"] == "2024-02-17"
    assert event["title"] == "The same again"
