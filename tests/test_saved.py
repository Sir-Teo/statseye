"""Score the probabilities saved for each fixture, including when history has changed."""

import json

import pytest

pytest.importorskip("numpy")

from statseye import cli
from statseye.gui import answer

GAME = dict(
    date="2025-05-10",
    through="2025-05-03",
    home="Briar",
    away="Eastfen",
    about="Cup",
    win=0.3,
    level=0.1,
    lose=0.6,
)
HEADER = "date,competition,home,away,home_score,away_score\n"
PLAYED = "2025-05-10,Cup,Briar,Eastfen,0,1\n"


def run(tmp_path, rows, games=(GAME,), **changes):
    path, results = tmp_path / "forecast.json", tmp_path / "results.csv"
    data = dict(
        format="statseye-fixtures-v1",
        version="0.1.0",
        saved_at="2025-05-04T23:45:00.123Z",
        games=games,
    )
    path.write_text(json.dumps(data | changes), encoding="utf-8")
    results.write_text(rows, encoding="utf-8")
    return cli.main(["score-saved", str(path), str(results)])


def test_score_without_refitting_is_independent_of_past_results(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(answer, "who", lambda *_: pytest.fail("No model should run"))
    games = [
        GAME,
        GAME | dict(about="League", win=0.6, level=None, lose=0.4),
        GAME | dict(about="Final"),
        GAME | dict(about="Friendly"),
    ]
    rows = (
        "2025-05-10,League,Briar,Eastfen,2,0\n"
        "2025-05-10,Friendly,Eastfen,Briar,0,1\n"
        "2025-05-10,Final,Briar,Eastfen,,\n"
        "2025-05-10T23:10:00-06:00,Cup,Briar,Eastfen,1,1\n"
    )
    for prior in ("", "2025-05-01,Cup,Briar,Eastfen,99,0\n"):
        assert run(tmp_path, HEADER + prior + rows, games) == 0
        out, err = capsys.readouterr()
        assert not err
        assert "0.1.0" in out and "2025-05-04T23:45:00.123Z" in out
        assert "draw · saved chance 10.00% · half Brier 0.630000" in out
        assert "home win · saved chance 60.00% · half Brier 0.160000" in out
        assert "2 scored · 1 unplayed · 1 unmatched" in out
        assert "Mean half Brier score 0.395000" in out


def test_normalized_head_to_head_times_and_no_competition(tmp_path, capsys):
    rows = "date,home,away,home_elapsed,away_elapsed\n2025-05-10,Briar,Eastfen,DNF,7.3\n"
    assert run(tmp_path, rows, [GAME | dict(about="")]) == 0
    out = capsys.readouterr().out
    assert "No scoring rule saved. Using the results CSV · Fastest time wins." in out
    assert "away win · saved chance 60.00% · half Brier 0.130000" in out


@pytest.mark.parametrize("rule", ["score", "low_score", "elapsed"])
def test_saved_result_rule_must_match_the_final_scores(tmp_path, capsys, rule):
    for final in ("score", "low_score", "elapsed"):
        rows = HEADER.replace("_score", "_" + final) + PLAYED.replace(",0,1", ",8,9")
        code = run(tmp_path, rows, result_rule=rule)
        out, err = capsys.readouterr()
        if final == rule:
            winner = "away win" if rule == "score" else "home win"
            assert code == 0 and winner in out and not err
        else:
            assert code == 1 and not out and "same scoring rule" in err


def test_empty_results_have_no_numeric_score(tmp_path, capsys):
    assert run(tmp_path, HEADER + "2025-05-10,Cup,Briar,Eastfen,,\n") == 0
    out = capsys.readouterr().out
    assert "0 scored · 1 unplayed · 0 unmatched" in out
    assert "Mean" not in out


@pytest.mark.parametrize(
    "changes",
    [
        dict(format="different"),
        dict(version=None),
        dict(result_rule=None),
        dict(result_rule=[]),
        dict(result_rule="unknown"),
        dict(saved_at="yesterday"),
        dict(saved_at="2025-05-04T23:45:00+01:00"),
        dict(games=[]),
        dict(games=[GAME, GAME]),
        dict(games=[GAME | dict(through=GAME["date"])]),
        dict(games=[GAME | dict(win=-0.1, level=0.5)]),
        dict(games=[GAME | dict(win=True, level=0, lose=0)]),
        dict(games=[GAME | dict(win=0.5)]),
        dict(games=[GAME | dict(lose=float("nan"))]),
        dict(games=[GAME | dict(home="")]),
        dict(games=[GAME | dict(home=GAME["away"])]),
        dict(games=[GAME | dict(about=None)]),
        dict(games=[GAME | dict(date="2025-13-01")]),
    ],
)
def test_refuse_invalid_forecasts_before_reporting_scores(tmp_path, capsys, changes):
    assert run(tmp_path, HEADER + PLAYED, **changes) == 1
    out, err = capsys.readouterr()
    assert not out and err.startswith("statseye:")


def test_refuse_ambiguous_results_even_with_different_start_times(tmp_path, capsys):
    duplicate = PLAYED.replace("05-10", "05-10T09:00")
    assert run(tmp_path, HEADER + PLAYED + duplicate) == 1
    out, err = capsys.readouterr()
    assert not out and "Ambiguous result" in err


def test_refuse_a_field_of_entrants(tmp_path, capsys):
    assert run(tmp_path, "date,race,name,place\n2025-05-10,Cup,Briar,1\n") == 1
    assert "matches between two sides" in capsys.readouterr().err


def test_score_saved_usage(capsys):
    assert cli.main(["score-saved"]) == 2
    assert cli.main(["score-saved", "--help"]) == 0
    assert "score-saved forecast.json results.csv" in capsys.readouterr().out


def test_legacy_padding_is_reported_and_both_files_remain_unchanged(tmp_path, capsys):
    legacy = GAME | dict(home=" Briar", away="Eastfen ", about=" Cup ")
    for row in (PLAYED, PLAYED.replace("Briar", "Briar ")):
        assert run(tmp_path, HEADER + row, [legacy]) == 0
        out, err = capsys.readouterr()
        assert not err and "Saved game 1" in out and "outer spaces" in out
        assert "away win · saved chance 60.00% · half Brier 0.130000" in out
        assert "1 scored · 0 unplayed · 0 unmatched" in out
        assert json.loads((tmp_path / "forecast.json").read_text("utf-8"))["games"] == [legacy]
        assert (tmp_path / "results.csv").read_text("utf-8") == HEADER + row


@pytest.mark.parametrize(
    "games",
    [
        [GAME, GAME | dict(about=" Cup")],
        [GAME, GAME | dict(away="Eastfen ")],
        [GAME | dict(home=" Eastfen ")],
    ],
)
def test_legacy_padding_cannot_create_ambiguous_or_self_matches(tmp_path, capsys, games):
    assert run(tmp_path, HEADER + PLAYED, games) == 1
    out, err = capsys.readouterr()
    assert not out and "after trimming spaces" in err


def test_distinct_result_ids_cannot_disambiguate_legacy_forecasts(tmp_path, capsys):
    rows = HEADER.rstrip() + ",game_id\n"
    rows += PLAYED.rstrip() + ",g1\n" + PLAYED.replace("Briar", "Briar ").rstrip() + ",g2\n"
    assert run(tmp_path, rows, [GAME | dict(about=" Cup")]) == 1
    out, err = capsys.readouterr()
    assert not out and "Ambiguous result" in err
