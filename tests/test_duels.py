"""Lower wins and faster wins in a head-to-head match use the same outcome model."""

import pytest

from statseye import cli, duels
from statseye.gui.samples import written


@pytest.mark.parametrize(
    ("rule", "home", "away", "expected"),
    [
        ("low_score", -2, 0, ("1", "0")),
        ("low_score", "0.000000000000000001", 0, ("0", "1")),
        ("low_score", "-0.50", "-.5", ("0", "0")),
        ("elapsed", "1:00:02.500", "60:02.5", ("0", "0")),
        ("elapsed", "62.500000000000001", "1:02.5", ("0", "1")),
        ("elapsed", "DnF", "0:59.2", ("0", "1")),
        ("low_score", 0, " DNF ", ("1", "0")),
        ("elapsed", None, " ", ("", "")),
    ],
)
def test_exact_results_preserve_side_order_and_other_columns(rule, home, away, expected):
    common = dict(home="A", away="B", home_odds="1.5", away_odds="2.7", neutral="1")
    row = common | {f"home_{rule}": home, f"away_{rule}": away}
    assert duels.as_scores([row]) == [common | dict(home_score=expected[0], away_score=expected[1])]
    assert f"home_{rule}" in row and "home_score" not in row


@pytest.mark.parametrize("columns", [[], ["home_score"], ["home_score", "away_score"]])
def test_ordinary_files_are_left_to_the_existing_reader(columns):
    assert duels.rule(columns) == ""


@pytest.mark.parametrize(
    "columns",
    [
        ["home_elapsed"],
        ["home_elapsed", "away_low_score"],
        ["home_low_score", "away_low_score", "away_score"],
        ["away_elapsed", "home_elapsed", "home_low_score", "away_low_score"],
        ["home_elapsed", "away_elapsed", "home_elapsed"],
    ],
)
def test_result_pair_must_be_complete_and_unique(columns):
    with pytest.raises(ValueError, match="one result pair"):
        duels.rule(columns)


@pytest.mark.parametrize(
    "bad",
    [
        dict(home_elapsed="", away_elapsed="0:55"),
        dict(home_elapsed="DNF", away_elapsed="dnf"),
        dict(home_elapsed="DNF", away_elapsed="0:63"),
        dict(home_elapsed="0", away_elapsed="1.5"),
        dict(home_elapsed="0.1", away_elapsed="0.2", line=0),
        dict(home_elapsed="", away_elapsed="", total_line="45"),
        dict(home_elapsed="3.2"),
    ],
)
def test_invalid_pair_and_incompatible_lines_identify_the_source_row(bad):
    good = dict(home_elapsed="1", away_elapsed="2", line=" ", total_line="")
    with pytest.raises(ValueError, match="line 19"):
        duels.as_scores([good, bad], lines=[3, 19])


def matches():
    """Prepare the reference scores independently of the reader."""
    raw, manual = [], []
    schedule = [("A", "B"), ("B", "C"), ("C", "A"), ("B", "A")]
    results = [
        ("1:01.02", "62", "1", "0"),
        ("65", "1:00", "0", "1"),
        ("63", "1:03", "0", "0"),
        ("DNF", "59", "0", "1"),
        ("61.8", "DNF", "1", "0"),
    ]
    for i in range(25):
        a, b = schedule[i % len(schedule)]
        x, y, h, v = results[i % len(results)] if i < 24 else ("", "", "", "")
        common = dict(date=f"2024-01-{i + 1:02d}", home=a, away=b)
        raw.append(common | dict(home_elapsed=x, away_elapsed=y))
        manual.append(common | dict(home_score=h, away_score=v))
    return raw, manual


def test_winner_learning_history_and_season_match_manually_recorded_results():
    pytest.importorskip("numpy")
    from statseye import any_season, any_sport
    from statseye.engine.season.own import League
    from statseye.gui import history

    raw, manual = matches()
    assert any_sport.score(raw[0]) == 1
    assert any_sport.counted(raw[0]) is None
    assert any_sport.split(raw) == any_sport.split(manual)
    assert any_season.split(list(any_sport.read(raw))) == any_season.split(
        list(any_sport.read(manual))
    )
    assert list(history.replay(raw)) == list(history.replay(manual))
    league = League(raw)
    assert not league.scores and league.rows == manual
    assert league.result(0) == (1, None, None)
    assert league.result(2) == (0, None, None)
    assert league.result(24) == (None, None, None)


def test_betting_odds_and_other_counts_keep_their_original_direction():
    pytest.importorskip("numpy")
    from statseye import any_sport

    row = dict(
        date="2024-02-01",
        home="A",
        away="B",
        home_low_score=3,
        away_low_score=7,
        home_odds="1.5",
        away_odds="3",
        home_hits=5,
        away_hits=1,
    )
    (game,) = any_sport.read([row])
    assert game.margin == 1 and game.line > 0
    assert game.measures == {"hits": 4}


@pytest.mark.parametrize("command", ["sport", "season"])
def test_commands_match_outcome_files_and_explain_the_conversion(command, tmp_path, capsys):
    pytest.importorskip("numpy")
    path = tmp_path / "matches.csv"

    def run(rows):
        path.write_bytes(written(rows).encode("utf-8-sig"))
        assert cli.main([command, str(path)]) == 0
        return capsys.readouterr().out

    raw, manual = matches()
    note, actual = run(raw).split("\n", 1)
    assert "wins, draws and losses" in note
    assert actual == run(manual)
    if command == "sport":
        assert "A beat B" in actual and ", by " not in actual and "together" not in actual


def test_duplicate_csv_result_headers_cannot_be_overwritten(tmp_path, capsys):
    pytest.importorskip("numpy")
    from statseye.engine.season import own

    path = tmp_path / "ambiguous.csv"
    path.write_text(
        "date,home,away,home_elapsed,away_elapsed,home_elapsed\n2024-01-01,A,B,1,2,3\n",
        encoding="utf-8",
    )
    assert cli.main(["sport", str(path)]) == 1
    assert "one result pair" in capsys.readouterr().err
    with pytest.raises(own.Refused, match="one result pair"):
        own.read(path)
