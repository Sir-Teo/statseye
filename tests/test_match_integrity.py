"""Damaged CSV rows must never be scheduled as extra games."""

import pytest

from statseye import cli, duels


@pytest.mark.parametrize(
    ("home", "away"),
    [(" ", 0), (0, ""), ("TBD", "TBD"), ("DNF", 3), (1, "NaN"), ("-inf", 0), (0, "1e500")],
)
def test_invalid_scores_identify_the_source_line_and_how_to_fix_it(home, away):
    valid = dict(home_score=0, away_score=0)
    bad = dict(home_score=home, away_score=away)
    with pytest.raises(ValueError, match="line 17.*both.*blank"):
        duels.as_scores([valid, bad], lines=[4, 17])


@pytest.mark.parametrize("command", ["sport", "season"])
@pytest.mark.parametrize(
    ("kind", "result", "problem"),
    [
        ("score", ",0,", "both"),
        ("score", ",DNS,0", "DNS"),
        ("score", ",0,inf", "inf"),
        ("low_score", ",DNF,", "both"),
        ("elapsed", ",1:60,59", "seconds"),
        ("score", "", "3 cells"),
        ("low_score", ",", "4 cells"),
        ("elapsed", "", "3 cells"),
        ("score", ",0,1,2", "6 cells"),
        ("score", ',"0,1', "CSV"),
    ],
)
def test_both_commands_reject_corrupt_records_before_fitting(
    command, kind, result, problem, tmp_path, capsys
):
    pytest.importorskip("numpy")
    path = tmp_path / "scores.csv"
    # A quoted newline and an empty line both count toward the physical line.
    text = (
        f"date,home,away,home_{kind},away_{kind}\n"
        '2024-01-01,"A\nB",C,2,1\n\n'
        f"2024-01-02,B,A{result}\n"
    )
    path.write_bytes(text.encode("utf-8-sig"))
    assert cli.main([command, str(path)]) == 1
    out, err = capsys.readouterr()
    assert not out and "line 5" in err and problem in err


@pytest.mark.parametrize(
    ("columns", "problem"),
    [
        ("home_score", "away_score"),
        ("other", "home_score"),
        ("home_score,away_score,home_score", "home_score"),
        ("home_score,away_score,Away Score", "away_score"),
        ("home_elapsed,away_elapsed,HOME-ELAPSED", "home_elapsed"),
        ("home_low_score,away_low_score,Home Score", "one result pair"),
        ("home_score,away_score,neutral,neutral", "neutral"),
    ],
)
def test_incomplete_or_duplicate_headings_are_caught_before_reading_rows(
    columns, problem, tmp_path
):
    pytest.importorskip("numpy")
    from statseye import any_sport

    path = tmp_path / "headers.csv"
    path.write_text(f"\ndate,home,away,{columns}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2") as error:
        any_sport.read_csv(path)
    assert problem in str(error.value)


@pytest.mark.parametrize(
    ("kind", "result", "margin"),
    [
        ("score", "0,0", 0),
        ("score", "-1.5,0", -1.5),
        ("low_score", "0,DNF", 1),
        ("elapsed", "DNF,1:02", -1),
    ],
)
def test_real_results_and_two_explicit_blanks_are_distinct(kind, result, margin, tmp_path):
    pytest.importorskip("numpy")
    from statseye import any_sport

    path = tmp_path / "valid.csv"
    path.write_text(
        f"date,home,away,home_{kind},away_{kind}\n2024-01-01,A,B,{result}\n2024-01-02,B,A, ,\n",
        encoding="utf-8",
    )
    rows, _ = any_sport.read_csv(path)
    assert [game.margin for game in any_sport.read(rows)] == [margin, None]


@pytest.mark.parametrize(
    ("columns", "problem"),
    [
        ("home_score", "away_score"),
        ("home_score,away_score,Home Score", "home_score"),
        ("home_elapsed,away_elapsed,neutral,neutral", "neutral"),
    ],
)
def test_season_application_checks_the_original_header(columns, problem, tmp_path):
    pytest.importorskip("numpy")
    from statseye.engine.season import own

    path = tmp_path / "header.csv"
    path.write_text(f"date,home,away,{columns}\n", encoding="utf-8")
    with pytest.raises(own.Refused, match="line 1") as error:
        own.read(path)
    assert problem in str(error.value)


@pytest.mark.parametrize("kind", ["score", "elapsed", "low_score"])
def test_season_application_cites_the_first_line_and_never_pads_missing_results(kind, tmp_path):
    pytest.importorskip("numpy")
    from statseye import any_sport
    from statseye.engine.season import own

    path = tmp_path / "season.csv"
    text = f'date,home,away,home_{kind},away_{kind}\n2024-01-01,"A\nB",C,2,1\n\n2024-01-02,C,"A\nB"'
    path.write_text(text, encoding="utf-8")
    with pytest.raises(own.Refused, match="line 5.*3 cells"):
        own.read(path)
    with pytest.raises(ValueError, match="line 6.*3 cells"):
        any_sport.read_csv(path)

    path.write_text(text + ",,", encoding="utf-8")
    rows, lines = own.read(path)
    assert lines == [2, 5]
    assert rows[0][f"home_{kind}"] == "2" and rows[1][f"home_{kind}"] == ""
    rows[1][f"home_{kind}"] = "1"
    with pytest.raises(own.Refused, match="line 5.*both"):
        own.League(rows, lines=lines)
