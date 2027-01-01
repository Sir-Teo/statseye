"""Daily rounds use final scores only, and never replace or backdate a forecast."""

import csv
from datetime import UTC, datetime

import pytest

from research.freeze import compare, matchday

NOW = datetime(2026, 3, 1, 12, tzinfo=UTC)


def nhl_game(number, state, schedule="OK", kind=2, score=(3, 2)):
    sides = ({"abbrev": "AAA", "score": score[0]}, {"abbrev": "BBB", "score": score[1]})
    return dict(
        id=number,
        season=20252026,
        gameType=kind,
        gameState=state,
        gameScheduleState=schedule,
        neutralSite=False,
        homeTeam=sides[0],
        awayTeam=sides[1],
    )


def test_a_hockey_game_has_a_score_only_once_it_is_final():
    days = [
        dict(date="2026-02-27", games=[nhl_game(1, "OFF"), nhl_game(2, "OFF", kind=1)]),
        dict(date="2026-02-28", games=[nhl_game(3, "FINAL")]),
        dict(date="2026-03-01", games=[nhl_game(4, "LIVE"), nhl_game(5, "FUT", "PPD")]),
    ]
    # The same week twice gives each game once.
    rows = matchday.nhl_games([dict(gameWeek=days)] * 2, 2025)
    assert [(r[0], r[4], r[5]) for r in rows] == [
        ("2026-02-27", 3, 2),
        ("2026-02-28", 3, 2),
        ("2026-03-01", "", ""),
    ]


def german_match(finished, ends):
    return dict(
        matchID=1,
        matchDateTime="2026-02-27T20:30:00",
        matchIsFinished=finished,
        matchResults=[
            dict(resultTypeKind=kind, pointsTeam1=a, pointsTeam2=b) for kind, a, b in ends
        ],
        team1=dict(teamName="Ash"),
        team2=dict(teamName="Birch"),
    )


def test_a_soccer_match_uses_the_full_time_score():
    ends = [("HalfTime", 1, 0), ("After90Minutes", 1, 2)]
    assert matchday.german_games([german_match(True, ends)], 2025) == [
        ("2026-02-27", 2025, "Ash", "Birch", 1, 2, 0)
    ]
    # A score while the match is on is not a result.
    assert matchday.german_games([german_match(False, ends)], 2025)[0][4:6] == ("", "")
    with pytest.raises(ValueError, match="No single final score"):
        matchday.german_games([german_match(True, ends[:1])], 2025)


def test_a_season_is_named_by_the_year_it_starts():
    assert matchday.season_of(datetime(2027, 1, 1).date()) == 2026
    assert matchday.season_of(datetime(2027, 8, 1).date()) == 2027


def test_only_tomorrow_is_saved_and_a_saved_round_is_kept(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(matchday, "DATA", tmp_path)
    monkeypatch.setattr(matchday, "LEAGUES", {"ice": ("ice-hockey", 2025)})
    sides = ["Ash", "Birch", "Cedar", "Dogwood"]
    rows = [
        (f"2026-02-{n + 1:02}", 2025, sides[n % 4], sides[(n + 1) % 4], n % 5 + 1, n % 3, 0)
        for n in range(24)
    ]
    rows += [(f"2026-03-0{n}", 2025, "Ash", "Birch", "", "", 0) for n in (1, 2, 3)]

    def write():
        with (tmp_path / "ice.csv").open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([compare.FIELDS, *rows])

    write()
    folder = tmp_path / "rounds"
    folder.mkdir()
    assert "saved 1 games for 2026-03-02" in matchday._save("ice", folder, NOW)
    (path,) = folder.iterdir()
    before = path.read_text("utf-8")
    record = compare.load(before)
    assert [g["date"] for g in record["games"]] == ["2026-03-02"]
    assert set(record["games"][0]["probabilities"]) == {"quick", "v7", "v56"}
    assert "nothing to save" in matchday._save("ice", folder, NOW)
    assert path.read_text("utf-8") == before

    rows[25] = (*rows[25][:4], 4, 1, 0)
    write()
    matchday.grade([folder])
    said = capsys.readouterr().out
    assert "Interim" in said and "v56 minus quick · 1 games" in said and "waiting 0" in said
