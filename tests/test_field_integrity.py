"""Files must distinguish an absent result, a non-finisher and a non-starter."""

from copy import deepcopy

import pytest

from statseye import cli, finishes
from statseye.gui.samples import written


def field(column, results, day=1, label="East"):
    return [
        dict(date=f"2025-01-{day:02d}", race="Heat", competition=label, name=n, **{column: x})
        for n, x in zip("ABCDE", results, strict=False)
    ]


@pytest.mark.parametrize("column", finishes.RESULTS)
def test_blank_results_need_confirmation_per_file_and_only_with_finishers(column):
    done = field(column, ("1", "", "DNF", " dns ", "1"))
    next_race = field(column, ("", "  ", "DNS"), 2)
    other = field(column, ("", "3", "2"), label="West")
    rows = other + next_race + done
    original = deepcopy(rows)
    with pytest.raises(finishes.IncompleteResults) as refusal:
        finishes.checked_results(rows)
    assert refusal.value.lines == [2, 9] and refusal.value.events == 2
    with pytest.raises(finishes.IncompleteResults) as refusal:
        finishes.checked_results(iter(rows), about="East")
    assert refusal.value.lines == [9] and refusal.value.events == 1
    checked = finishes.checked_results(rows, about="East", blank_as_dnf=True)
    assert checked.lines == [5, 6, 8, 9, 10, 12]
    assert checked.confirmed == 1 and checked.omitted == 2
    assert [r["place"].strip() for r in checked.places] == ["", "", "1", "DNF", "DNF", "1"]
    assert all(column == "place" or column not in r for r in checked.places)
    assert rows == original


@pytest.mark.parametrize(
    ("places", "reason"),
    [
        (("2", "DNF", "NaN"), "place on line 4"),
        (("1", "1e500"), "place on line 3"),
        (("inf", "DNF"), "place on line 2"),
        (("", "DNF"), "no finishers"),
        (("DNF", "DNF"), "no finishers"),
        (("DNS", "1"), "fewer than two starters"),
        (("DNS", "dns", "dns"), "fewer than two starters"),
        (("1", "WD", "2"), "place on line 3"),
    ],
)
def test_permission_for_missing_cells_never_overrides_an_invalid_result(places, reason):
    for confirmed in (True, False):
        with pytest.raises(ValueError, match=reason) as exc:
            finishes.checked_results(field("place", places), blank_as_dnf=confirmed)
        assert not isinstance(exc.value, finishes.IncompleteResults)


@pytest.mark.parametrize("column", finishes.RESULTS)
def test_a_scratch_never_enters_the_forecast_or_replay(column):
    pytest.importorskip("numpy")
    from statseye.gui import answer, race_history
    from statseye.gui.read import read, summary

    def history(withdrawn):
        rows = []
        for n in range(1, 14):
            entries = ["1", "2", "DNF"] if n < 13 else ["", "", ""]
            if withdrawn:
                entries.append("DNS")
            rows.extend(field(column, entries, n))
        return rows

    raw, control = history(True), history(False)
    file = read(written(raw).encode())
    assert summary(file)["sides"] == 3
    assert file.lines[-1] == 52 and 5 not in file.lines
    assert "13 DNS" in file.also[0]
    assert file.rows == read(written(control).encode()).rows
    assert answer.race(raw).told() == answer.race(control).told()
    assert race_history.check(file.rows) == race_history.check(control)
    if column != "place":
        assert file.preview["finishers"] == 2


def test_post_result_blanks_change_neither_a_winner_nor_a_future_field_without_consent(tmp_path, capsys):
    pytest.importorskip("numpy")
    from statseye import any_race
    from statseye.gui import answer
    from statseye.gui.read import Refused, read, summary

    history = [row for n in range(1, 11) for row in field("high_score", (3, 1, 2), n)]
    pending = field("high_score", ("", "", ""), 12)
    incomplete = history + field("high_score", ("", 2, 1), 11) + pending
    explicit = history + field("high_score", ("DNF", 2, 1), 11) + pending
    with pytest.raises(finishes.IncompleteResults, match="line 32"):
        any_race.forecasts(incomplete)
    raw = written(incomplete).encode()
    with pytest.raises(Refused) as exc:
        read(raw)
    assert exc.value.more["affected"] == [(32, "East", "2025-01-11", "Heat", "A")]
    loaded = read(raw, blank_as_dnf=True)
    assert summary(loaded)["ahead"] == 1
    assert answer.race(loaded.rows).told() == answer.race(explicit).told()
    confirmed = answer.Races(any_race.forecasts(incomplete, blank_as_dnf=True))
    assert confirmed.told() == answer.race(explicit).told()

    path = tmp_path / "field.csv"
    path.write_bytes(raw)
    args = ["race", str(path)]
    assert cli.main(args) == 1
    out, err = capsys.readouterr()
    assert "line 32" in err and "--blank-as-dnf" in err and not out
    assert cli.main([*args, "--blank-as-dnf"]) == 0
    notice, forecasts = capsys.readouterr().out.split("\n", 1)
    assert "1 blank result as DNF" in notice
    path.write_bytes(written(explicit).encode())
    assert cli.main(args) == 0
    assert capsys.readouterr().out == forecasts


def test_command_reports_physical_line_after_selection_newline_and_dns(tmp_path, capsys):
    pytest.importorskip("numpy")
    path = tmp_path / "mixed.csv"
    path.write_bytes(
        b"date,race,name,place,competition\n"
        b"2025-01-01,Cup,A,wrong,West\n\n"
        b'2025-01-01,Cup,"One\nName",DNS,East\n'
        b"2025-01-01,Cup,B,1,East\n2025-01-01,Cup,C,,East\n"
    )
    assert cli.main(["race", str(path), "East"]) == 1
    assert "Missing result on line 7" in capsys.readouterr().err
    assert cli.main(["race", str(path), "West", "--blank-as-dnf"]) == 1
    assert "place on line 2" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [["--blank-as-dnf"], ["x", "--blank-as-dnf", "--blank-as-dnf"], ["x", "East", "extra"]],
)
def test_the_confirmation_flag_is_not_a_new_positional_argument(args, capsys):
    pytest.importorskip("numpy")
    assert cli.main(["race", *args]) == 2
    assert "--blank-as-dnf" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("row", "reason"),
    [
        ("2025-01-01,Cup,A", "3 cells"),
        ("2025-01-01,Cup,A,1,2", "5 cells"),
        ("2025-01-01,Cup,,1", "line 3"),
        ("2025-01-01,,B,1", "line 3"),
        ("2025-01-01,Cup,B,1", "lines 2 and 3"),
    ],
)
def test_invalid_rows_cannot_disappear_from_a_ranked_event(tmp_path, capsys, row, reason):
    pytest.importorskip("numpy")
    from statseye.gui.read import Refused, read

    raw = f"date,race,name,place\n2025-01-01,Cup,B,2\n{row}\n2025-01-01,Cup,C,3\n".encode()
    with pytest.raises(Refused, match=reason):
        read(raw)
    path = tmp_path / "places.csv"
    path.write_bytes(raw)
    assert cli.main(["race", str(path)]) == 1
    assert reason in capsys.readouterr().err


def test_a_file_missing_first_place_warns_before_treating_the_runner_up_as_first():
    checked = finishes.checked_results(field("place", (2, "3rd", "DNF")), lines=[7, 8, 9])
    (message,) = checked.notes()
    assert "line 7" in message and "lowest listed number" in message
    assert not list(finishes.checked_results(field("low_score", (65, 65, 70))).notes())
