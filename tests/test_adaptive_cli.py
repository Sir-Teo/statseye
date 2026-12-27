"""The experimental forecast command reads the same score files as sport."""

import re

import pytest

from statseye import cli

pytest.importorskip("numpy")

HEADER = "date,home,away,home_score,away_score\n"
PAST = "2026-01-01,Reds,Blues,2,1\n2026-01-02,Blues,Reds,0,0\n"


def test_adaptive_help_and_arguments(capsys):
    assert cli.main(["adaptive", "--help"]) == 0
    help_text = capsys.readouterr().out
    assert "experimental" in help_text.lower() and "statseye adaptive games.csv" in help_text
    assert cli.main(["adaptive"]) == 2
    assert cli.main(["adaptive", "games.csv", "Reds"]) == 2


def test_adaptive_prints_only_fixtures_and_counts_only_results(tmp_path, capsys):
    path = tmp_path / "games.csv"
    path.write_text(
        HEADER + PAST + "2026-01-03,Reds,New,,\n2026-01-04,New,Blues,,\n", encoding="utf-8"
    )
    assert cli.main(["adaptive", str(path)]) == 0
    first, second = capsys.readouterr().out.splitlines()
    assert first.startswith("2026-01-03 Reds vs New") and "prior games 2 (Reds 2, New 0)" in first
    assert (
        second.startswith("2026-01-04 New vs Blues") and "prior games 2 (New 0, Blues 2)" in second
    )
    for line in (first, second):
        chances = re.findall(r"(home win|draw|away win) (\d+\.\d)%", line)
        assert [label for label, _ in chances] == ["home win", "draw", "away win"]
        assert sum(float(value) for _, value in chances) == pytest.approx(100, abs=0.11)
        assert float(chances[1][1]) > 0


@pytest.mark.parametrize(
    "rows",
    [
        PAST + "2026-01-03,Reds,New,1,\n",
        PAST + "2026-01-02,Reds,New,,\n",
        "2026-01-01,Reds,Blues,2,1\n2026-01-03,Reds,New,,\n",
    ],
)
def test_adaptive_reports_bad_scores_or_history_without_a_forecast(rows, tmp_path, capsys):
    path = tmp_path / "games.csv"
    path.write_text(HEADER + rows, encoding="utf-8")
    assert cli.main(["adaptive", str(path)]) == 1
    out, err = capsys.readouterr()
    assert not out and err.startswith("statseye: ")


def test_promotion_flag_is_explicit_and_validated(tmp_path, capsys):
    path = tmp_path / "games.csv"
    path.write_text(
        HEADER
        + "".join(f"2025-12-{n:02d},A,B,{n % 2},{1 - n % 2}\n" for n in range(1, 21))
        + "2026-01-01,A,C,,\n",
        encoding="utf-8",
    )
    assert cli.main(["adaptive", str(path)]) == 0
    plain = capsys.readouterr().out
    assert cli.main(["adaptive", str(path), "--promotion"]) == 0
    assert capsys.readouterr().out != plain
    assert cli.main(["adaptive", str(path), "--promotion", "--promotion"]) == 2


def test_cli_does_not_create_debutants_from_outer_whitespace(tmp_path, capsys):
    path = tmp_path / "games.csv"
    path.write_text(HEADER + PAST, encoding="utf-8")
    assert cli.main(["adaptive", str(path)]) == 0
    assert "No upcoming games" in capsys.readouterr().out
    path.write_text(HEADER + PAST + "2026-01-03, Reds , Blues,,\n", encoding="utf-8")
    assert cli.main(["adaptive", str(path)]) == 0
    assert "(Reds 2, Blues 2)" in capsys.readouterr().out
