"""The same match CSV must teach the same games to every forecast command and the app."""

import csv
import io
import json
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from statseye import any_sport, cli, rounds
from statseye.core import canonical
from statseye.gui.league import forecast
from statseye.gui.read import Refused, read, summary

HEADER = "date,home,away,home_score,away_score"
EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "first-match.csv"
PAST = "2025-01-01,A,B,2,1\n2025-01-02,B,A,1,1\n"
FIXTURE = "2025-01-03,A,C,,\n"


def _load(tmp_path, source):
    path = tmp_path / "games.csv"
    path.write_text(source, encoding="utf-8")
    file = read(path.read_bytes())
    rows, _ = any_sport.read_csv(path)
    assert rows == file.rows
    return file


def _refused(tmp_path, source, match):
    path = tmp_path / "games.csv"
    path.write_bytes(source.encode("utf-8-sig"))
    with pytest.raises(Refused, match=match):
        read(path.read_bytes())
    with pytest.raises(ValueError, match=match):
        any_sport.read_csv(path)


@pytest.mark.parametrize("command", ["sport", "season", "adaptive", "save-round"])
def test_copy_cannot_supply_second_result_or_create_a_round(tmp_path, command, capsys):
    header, first, _, upcoming = EXAMPLE.read_text("utf-8").splitlines()
    path = tmp_path / "copy.csv"
    path.write_text("\n".join((header, first, "", first, upcoming)), encoding="utf-8")
    outcome = tmp_path / "round.json"
    with pytest.raises(Refused, match="Duplicate result on lines 2 and 4"):
        read(path.read_bytes())
    cmd = [command, str(path)]
    if command == "save-round":
        cmd += ["--sport", "soccer", "--output", str(outcome), "--practice"]
    assert cli.main(cmd) == 1
    out, err = capsys.readouterr()
    assert not out and not outcome.exists()
    assert "Duplicate result on lines 2 and 4" in err and "game_id" in err


@pytest.mark.parametrize(
    ("rule", "result", "repeat", "error"),
    [
        ("score", "2,1", "2.00,1.0", "Duplicate result"),
        ("score", "2,1", "3,1", "Conflicting results"),
        ("low_score", "2,4", "2,3", "Conflicting results"),
        ("elapsed", "60,DNF", "1:00,dnf", "Duplicate result"),
        ("elapsed", "60,80", "61,80", "Conflicting results"),
        ("score", "2,1", "2,TBD", "line 6.*both scores blank"),
    ],
)
def test_compare_original_measurements_and_physical_line_numbers(
    tmp_path, rule, result, repeat, error
):
    source = (
        HEADER.replace("_score", "_" + rule)
        + f',note\n2025-01-01,A,B,{result},"one\ntwo"\n'
        + f'\n2025-01-01,A,B,{repeat},"different\nnote"\n'
    )
    if "line 6" not in error:
        error += " on lines 3 and 6"
    _refused(tmp_path, source, error)


def test_distinct_ids_keep_both_games_and_the_same_forecast_in_either_order(tmp_path):
    first, second = "2025-01-01,A,B,2,1,1\n", "2025-01-01,A,B,5,0,2\n"
    header = HEADER + ",Game ID\n"
    fixture = "2025-01-02,A,C,,,\n"
    forecasts = []
    for pair in (first + second, second + first):
        file = _load(tmp_path, header + pair + fixture)
        assert "game_id" not in summary(file)["unused"]
        model = forecast(file.rows, sport="soccer")
        forecasts.append(model)
        assert model["prior"] == model["games"][0]["home_games"] == 2
        assert rounds.issue(file, model, sport="soccer", practice=True)["prior"] == 2
    assert forecasts[0] == forecasts[1]
    for other in ("1", " 1 ", ""):
        _refused(tmp_path, header + first + f"2025-01-01,A,B,2,1,{other}\n", "lines 2 and 3")


@pytest.mark.parametrize(
    ("start", "other"),
    [
        ("", "T12:00"),
        ("T12:00", ""),
        ("T12:00", " 12:00:00.0"),
        ("T12:00Z", "T13:00+01:00"),
        ("T12:00Z", "T13:00"),
    ],
)
def test_incomplete_or_equivalent_times_cannot_distinguish_matches(tmp_path, start, other):
    source = HEADER + f"\n2025-01-01{start},A,B,2,1\n2025-01-01{other},A,B,2,1\n"
    _refused(tmp_path, source, "Duplicate result on lines 2 and 3")


@pytest.mark.parametrize("score, reason", [("2,1", "Duplicate"), ("0,0", "Conflicting")])
def test_same_kickoff_in_two_time_zones_cannot_supply_two_results(tmp_path, score, reason):
    source = HEADER + "\n2025-01-01T22:00-03:00,A,B,2,1\n2025-01-02T01:00Z,A,B," + score
    _refused(tmp_path, source, reason + " result.*on lines 2 and 3")
    valid = _load(tmp_path, source.replace("T01:00Z", "T18:00Z"))
    assert [row["date"][:10] for row in valid.rows] == ["2025-01-01", "2025-01-02"]


def test_competition_order_and_explicit_times_distinguish_matches(tmp_path):
    file = _load(
        tmp_path,
        HEADER + ",competition\n"
        "2025-01-01T00:00,A,B,1,0,Cup\n"
        "2025-01-01T01:00,A,B,1,0,Cup\n"
        "2025-01-01,A,B,1,0,League\n"
        "2025-01-01,B,A,1,0,League\n",
    )
    assert summary(file)["over"] == 4


@pytest.mark.parametrize("neutral", ["treu", "2", "-1", "yes", "0.5"])
def test_misspelled_venue_never_becomes_home_advantage(tmp_path, neutral):
    _refused(tmp_path, HEADER + f",Neutral\n2025-01-03,A,C,,,{neutral}", "neutral on line 2")


@pytest.mark.parametrize("field", ["neutral", "competition", "season", "game_id"])
def test_conflicting_optional_headings_cannot_disable_validation(tmp_path, field):
    source = f"\n{HEADER},{field},{field.upper()}\n2025-01-01,A,B,1,0,1,0"
    _refused(tmp_path, source, f"{field}.*twice on line 2")


@pytest.mark.parametrize(
    ("flag", "neutral"),
    [(" 1 ", True), ("tRuE", True), (" 0", False), ("FALSE ", False), ("", False)],
)
def test_flags_and_padded_identities_match_across_app_cli_and_rounds(
    tmp_path, capsys, flag, neutral
):
    source = (
        HEADER + ",competition,season,Neutral\n"
        "2025-01-01,A,B,2,1,Cup,2025,0\n"
        "2025-01-02,B,A ,1,1,Cup,2025,0\n"
        f"2025-01-03, A,C,,, Cup , 2025,{flag}\n"
    )
    path, saved = tmp_path / "games.csv", tmp_path / "round.json"
    file = _load(tmp_path, source)
    assert "line 3" in capsys.readouterr().err
    assert any("line 3" in note for note in summary(file)["also"])
    model = forecast(file.rows, sport="soccer")
    (game,) = model["games"]
    assert game["home_games"] == 2 and game["home"] == "A"
    assert game["neutral"] is neutral
    assert cli.main(["adaptive", str(path), "--blend", "soccer"]) == 0
    out, err = capsys.readouterr()
    assert "line 3" in err and f"home win {game['win']:.1%}" in out
    args = ["save-round", str(path), "--sport", "soccer", "--practice", "--output", str(saved)]
    assert cli.main(args) == 0
    assert "line 3" in capsys.readouterr().err
    record = json.loads(saved.read_text("utf-8"))
    assert record["games"] == model["round_games"]
    results = read(source.replace(" A,C,,,", " A,C,2,1,").encode())
    report = rounds.grade(results, [canonical(record)])
    assert report["scored"] == 1 and any("line 3" in w for w in report["warnings"])
    assert path.read_text("utf-8") == source


def test_aliases_are_flagged_without_merging_and_padding_cannot_bypass_checks(tmp_path, capsys):
    file = _load(tmp_path, HEADER + "\n" + PAST + FIXTURE.replace(",A,", ",a,"))
    assert "different teams" in capsys.readouterr().err
    assert summary(file)["sides"] == 4
    assert "lines 2 and 4" in summary(file)["also"][0]
    _refused(tmp_path, HEADER + "\n" + PAST + "2025-01-01,A , B,2,1", "lines 2 and 4")
    _refused(tmp_path, HEADER + "\n" + PAST + "2025-01-03, A ,A,,", "line 4.*different")


def test_clean_release_example_retains_exact_probabilities_and_original_rows(tmp_path):
    source = EXAMPLE.read_text("utf-8")
    file = _load(tmp_path, source)
    assert file.rows == list(csv.DictReader(io.StringIO(source)))
    assert not file.match_notes
    (game,) = forecast(file.rows, sport="soccer")["games"]
    # Laurel is making its debut. Soccer v15 through v23 agree here.
    assert game["win"] == pytest.approx(0.5109296290807519, abs=1e-13)


def test_bad_timestamp_cannot_silently_shift_kickoff_in_the_commands(tmp_path):
    from statseye.engine.season import own

    path = tmp_path / "matches.csv"
    path.write_text(HEADER + "\n" + PAST + FIXTURE.replace("03,", "03T19:30+01:61,"), "utf-8")
    for load in (any_sport.read_csv, own.read):
        with pytest.raises(ValueError, match="line 4 has the date"):
            load(path)


def test_season_explorer_checks_other_seasons_before_training(tmp_path):
    from statseye.engine.season import own

    path = tmp_path / "matches.csv"
    path.write_text(HEADER + "\n" + PAST + PAST + FIXTURE, "utf-8")
    with pytest.raises(own.Refused, match="Duplicate result on lines 2 and 4"):
        own.read(path)


def test_decimal_scores_keep_the_winner_and_equal_margins_across_readers(tmp_path):
    source = (
        HEADER + "\n2025-01-01,A,B,0.3,0.2\n2025-01-02,B,A,0.1,0.2\n"
        "2025-01-03,A,B,100.000000000000001,100\n2025-01-04,A,B,,\n"
    )
    file = _load(tmp_path, source)
    assert [g.margin for g in any_sport.read(file.rows)] == [0.1, -0.1, 1e-15, None]
    assert not summary(file)["level"]
    options = dict(sport="tennis", draws="never")
    issued = rounds.issue(file, forecast(file.rows, **options), practice=True, **options)
    final = read((HEADER + "\n2025-01-04,A,B,100,100.000000000000001\n").encode())
    result = rounds.grade(final, [canonical(issued)])
    assert result["games"][0]["outcome"] == "away"
    _refused(tmp_path, source + "2025-01-03,A,B,100,100\n", "Conflicting results")


@pytest.mark.parametrize("scores", ["1e308,-1e308", "1e-400,0"])
def test_unrepresentable_margin_is_never_a_draw_or_fixture(tmp_path, scores):
    _refused(tmp_path, HEADER + f"\n2025-01-01,A,B,{scores}\n", "line 2.*difference")
