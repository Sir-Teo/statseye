"""One race result per starter, interpreted the same way from every entry point."""

import pytest

from statseye import cli
from statseye.finishes import as_places
from statseye.gui.samples import written


def field(day, column, values, race="Cup"):
    return [
        {"date": f"2025-01-{day:02d}", "race": race, "name": name, column: value}
        for name, value in zip("ABCDE", values, strict=False)
    ]


@pytest.mark.parametrize(
    ("column", "values", "places"),
    [
        ("high_score", ("1.000000000000000001", "1", 0, "-0.00", "-1"), "1 2 3 3 5"),
        ("low_score", ("+.5", -2, "-2.0", 0, ".50"), "4 1 1 3 4"),
        ("elapsed", ("3600.125", "60:00.1250", "1:00:00.125", "3600.1250000000001"), "1 1 1 4"),
        ("elapsed", (0.00001, "1e-5", "0:00.000012"), "1 1 3"),
    ],
)
def test_exact_ties_and_competition_ranks(column, values, places):
    rows = field(1, column, values)
    assert as_places(rows) == field(1, "place", places.split())
    assert rows == field(1, column, values)  # Leave the caller's raw observations intact.


def test_rank_by_date_and_event_without_reordering_rows():
    one = field(1, "high_score", (2, 3))
    two = field(1, "high_score", (4, 1), "Final")
    later = field(2, "high_score", ("dnf", 0, None))
    future = field(3, "high_score", ("", ""))
    rows = [one[0], two[0], *later, *future, two[1], one[1]]
    assert [r["place"] for r in as_places(rows)] == ["2", "1", "DNF", "1", "", "", "", "2", "1"]


@pytest.mark.parametrize("bad", ["0", "-.1", "0:00.00", "1:2", "1:60", "1:60:00", "NaN", "inf"])
def test_bad_times_identify_the_source_line(bad):
    with pytest.raises(ValueError, match="elapsed.*line 7"):
        as_places(field(1, "elapsed", ["12.3", bad]), lines=[2, 7])


def test_a_dnf_cannot_turn_a_whole_unclassified_event_into_a_future_one():
    with pytest.raises(ValueError, match="DNF"):
        as_places(field(1, "low_score", (1, 2)) + field(2, "low_score", ("", "DNF")))


@pytest.fixture
def page():
    pytest.importorskip("numpy")
    from statseye.gui import read

    return read


def test_bad_elapsed_time_keeps_its_line_number_after_an_empty_row(page):
    raw = b"date,race,name,elapsed\n2025-01-01,Cup,A,1:02\n\n2025-01-01,Cup,B,1:60\n"
    with pytest.raises(page.Refused, match="elapsed.*line 4"):
        page.read(raw)


def test_generic_score_requires_a_direction_and_never_becomes_a_feature(page):
    raw = b"Day,Event,Athlete,Points\n2025-01-01,Cup,A,2\n2025-01-01,Cup,B,8\n"
    with pytest.raises(page.Refused) as ask:
        page.read(raw)
    prompt = ask.value.more
    assert prompt["kind"] == "races" and not prompt["sure"] and not prompt["rule"]
    names = dict(prompt["near"])
    names["high_score"] = names.pop("place")
    file = page.read(raw, names=names)
    assert file.rows == field(1, "place", ("2", "1"))
    assert page.summary(file)["extra"] == []


def test_mapping_another_column_cannot_expose_the_original_result(page):
    raw = b"date,race,name,place,Mark\n2025-01-01,Cup,A,1,6\n2025-01-01,Cup,B,2,3\n"
    with pytest.raises(page.Refused, match="one result"):
        page.read(raw, names={"place": "Mark"})


def test_final_score_is_removed_but_known_score_and_team_survive():
    pytest.importorskip("numpy")
    from statseye import any_race

    rows = field(1, "high_score", (0, -1))
    rows[0].update(known_score=3, team="Red")
    ((event, places),) = any_race.read(rows)
    assert places == {"A": 1, "B": 2}
    assert event.entries == {"A": ["team:Red"], "B": []}
    assert event.facts == {"score": {"A": 3}}


@pytest.mark.parametrize(
    "headers",
    ["place,low_score", "high_score,high_score", "high_score,High Score", "place,score"],
)
def test_a_second_result_cannot_leak_into_the_race_as_an_extra_column(
    headers, page, tmp_path, capsys
):
    from statseye import any_race

    raw = f"date,race,name,{headers}\n2025-01-01,Cup,A,1,6\n2025-01-01,Cup,B,2,3\n"
    with pytest.raises(page.Refused, match="one result"):
        page.read(raw.encode())
    path = tmp_path / "conflict.csv"
    path.write_text(raw, encoding="utf-8")
    assert cli.main(["race", str(path)]) == 1
    assert "one result" in capsys.readouterr().err
    first, second = headers.split(",")
    if first != second:  # A mapping cannot carry two identical keys.
        with pytest.raises(ValueError, match="one result"):
            list(any_race.read([r | {second: "3"} for r in field(1, first, (1, 2))]))


def trial(column, ordinary, final):
    rows = [row for day in range(1, 13) for row in field(day, column, ordinary)]
    return rows + field(13, column, final) + field(14, column, ("", "", ""))


def test_raw_results_and_official_places_give_the_same_forecasts(page, tmp_path, capsys):
    from statseye import any_race
    from statseye.gui import race_history

    # An independent place file includes a shared first and a future field.
    ordinary = ("1:03", "62.8", "dnf")
    times = trial("elapsed", ordinary, ("1:02", "62", "63"))
    places = trial("place", ("2", "1", "DNF"), ("1", "1", "3"))

    assert list(any_race.read(iter(times))) == list(any_race.read(places))
    file = page.read(written(times).encode())
    assert file.rows == places
    found = page.summary(file)
    assert (found["ranked_by"], found["over"], found["ahead"]) == ("elapsed", 13, 1)
    assert found["extra"] == []
    assert found["preview"]["date"] == "2025-01-13"
    assert found["preview"]["leaders"] == [(1, "A", "1:02"), (1, "B", "62"), (3, "C", "63")]
    replay = list(race_history.replay(times))
    assert replay == list(race_history.replay(places))
    assert replay[-1].winners == {"A", "B"}
    # Changing today's finish must not affect today's forecast.
    changed = trial("elapsed", ordinary, (65, 64, 63))
    last = list(race_history.replay(changed))[-1]
    assert last.winners == {"C"}
    assert (last.prediction, last.rating) == (replay[-1].prediction, replay[-1].rating)

    def command(rows):
        path = tmp_path / "races.csv"
        path.write_text(written(rows), encoding="utf-8-sig")
        assert cli.main(["race", str(path)]) == 0
        return capsys.readouterr().out

    result = command(times)
    assert "2025-01-14 Cup" in result
    assert result == command(places)


def test_printed_official_places_keep_the_right_winners_from_file_to_replay(page):
    from statseye import any_race
    from statseye.gui import race_history

    printed = trial("place", ("1st", "2nd", "3rd"), ("T1", "t1", "3rd"))
    raw = written(printed).encode()
    file = page.read(raw)
    official = trial("place", ("1", "2", "3"), ("1", "1", "3"))
    assert file.rows == official
    assert page.summary(file)["over"] == 13
    assert list(any_race.read(printed)) == list(any_race.read(official))
    assert list(race_history.replay(printed))[-1].winners == {"A", "B"}
    also = field(1, "place", ("=1", "1=", "11th", "22nd", "103rd"))
    assert [r["place"] for r in as_places(also)] == ["1", "1", "11", "22", "103"]


@pytest.mark.parametrize("bad", ["1th", "T?", "unknown", "withdrawn", "11st", "12nd", "13rd"])
def test_unrecognized_place_is_never_a_loss(page, bad):
    raw = f"date,race,name,place\n2025-01-01,Cup,A,2\n\n2025-01-01,Cup,B,{bad}\n"
    with pytest.raises(page.Refused, match="place on line 4"):
        page.read(raw.encode())


def test_a_whole_field_of_dnfs_is_never_forecast_as_upcoming(page):
    from statseye import any_race

    rows = field(1, "place", ("DNF", "dnf"))
    with pytest.raises(page.Refused, match="DNF"):
        page.read(written(rows).encode())
    with pytest.raises(ValueError, match="DNF"):
        list(any_race.read(rows))


def test_missing_place_key_is_a_line_error_instead_of_a_missing_result():
    rows = field(1, "place", ("1", "2"))
    del rows[1]["place"]
    with pytest.raises(ValueError, match="Missing place on line 9"):
        as_places(rows, [3, 9])


@pytest.mark.parametrize("when", ["2025-01-01", "2025-01-13T20:00"])
def test_an_earlier_or_same_day_field_cannot_see_later_results(when, tmp_path, capsys, page):
    from statseye.gui import answer

    data = trial("low_score", (1, 2, 3), (2, 1, 3))
    for row in data[-3:]:
        row["date"] = when
        row["race"] = "Unfinished"
    raw = written(data).encode()
    result = answer.race(page.read(raw).rows).told()
    path = tmp_path / "mixed.csv"
    path.write_bytes(raw)
    if when == "2025-01-01":
        assert not result["races"] and not result["again"]
        assert "0 earlier events" in result["skipped"][0]["reason"]
        assert cli.main(["race", str(path)]) == 1
        out, err = capsys.readouterr()
        assert "Unfinished" in err and "chance to win" not in out
    else:
        earlier = written(data[:-6] + data[-3:]).encode()
        assert result == answer.race(page.read(earlier).rows).told()
        assert result["races"][0]["through"] == "2025-01-12"
        assert cli.main(["race", str(path)]) == 0
        out = capsys.readouterr().out
        assert "through 2025-01-12" in out and "Unfinished" in out
