"""The study of ranges and play reads its files and judges as its plan says, on invented games."""

import json

import numpy as np
import pytest

from research.ranges import data, evaluate


def test_the_liga_is_read_under_each_name_of_a_half_and_a_club(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "ROOT", tmp_path)

    def match(a, b, half, name, group="1. Spieltag"):
        told = [{"resultName": name, "pointsTeam1": half[0], "pointsTeam2": half[1]},
                {"resultName": "Endergebnis", "pointsTeam1": 3, "pointsTeam2": 1}]  # fmt: skip
        return {"matchDateTime": "2017-08-01T14:00:00", "matchIsFinished": True, "matchResults": told,
                "team1": {"teamId": a}, "team2": {"teamId": b}, "group": {"groupName": group}}  # fmt: skip

    some = [match(1, 1730, (1, 0), "Halbzeitstand"), match(2, 3, (2, 1), "Halbzeitergebnis"),
            match(4, 5, (0, 0), "Halbzeit", "Relegation, Hinspiel")]  # fmt: skip
    (tmp_path / "bl3-2017.json").write_text(json.dumps(some))
    one, two = data._liga(2017)
    assert (one.home, one.away, one.score, one.half) == ("1", "1718", (3, 1), (1, 0))
    assert two.half == (2, 1)


def test_a_play_off_is_told_from_the_season_by_who_met(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "ROOT", tmp_path)
    clubs, rows = [f"c{i}" for i in range(8)], []
    for a in clubs:
        for b in clubs:
            if a != b:
                rows.append({"date": f"2015-09-{len(rows) % 28 + 1:02}", "team1": a, "team2": b,
                             "score": {"ft": [1, 0], "ht": [0, 0]}})  # fmt: skip
    late = [{"date": "2016-06-01", "team1": a, "team2": b, "score": {"ft": [5, 5]}}
            for a, b in (("c0", "c1"), ("c2", "stranger"))]  # fmt: skip
    (tmp_path / "es.2-2015.json").write_text(json.dumps({"matches": rows + late}))
    got = list(data._open("es.2", 2015))
    assert len(got) == 56 and {g.score for g in got} == {(1, 0)}


def test_the_nhl_and_volleyball_are_read_home_side_first(monkeypatch):
    pd = pytest.importorskip("pandas")
    game = {"Date": "1949-10-12", "Home": "A", "Away": "B", "GF": 4, "GA": 1, "GDH": 3}
    monkeypatch.setattr(data, "_tables", lambda _: {
        "Sch4950": pd.DataFrame([game | {"Playoff": "FALSE"}, game | {"Playoff": "TRUE"}])})  # fmt: skip
    (one,) = data._nhl([1949])
    assert (one.home, one.score, one.season) == ("A", (4, 1), 1949)
    monkeypatch.setattr(data, "_tables", lambda _: {
        "Sch4950": pd.DataFrame([game | {"GDH": -3, "Playoff": "FALSE"}])})  # fmt: skip
    with pytest.raises(ValueError, match="home less away"):
        list(data._nhl([1949]))


def test_a_season_is_counted_only_whole():
    league = data.LEAGUES["Volleyball, men"]
    clubs = "abcdef"
    games = [data.Game(i, 2016, a, b, (3, 0)) for i, (a, b) in enumerate((a, b) for a in clubs for b in clubs if a != b)]
    assert data.whole(league, 2016, games) is None
    assert "games and not" in data.whole(league, 2016, [g for g in games if g.home < g.away])
    assert "twice" in data.whole(league, 2016, [*games, games[0]])
    assert data.whole(league, 2016, [g for g in games if g.home != "a"]).startswith("clubs played")


def test_the_table_at_the_end_goes_by_points_then_margins():
    games = [data.Game(0, 1, "a", "b", (1, 1)), data.Game(1, 1, "b", "a", (0, 2)), data.Game(2, 1, "b", "c", (5, 0))]
    total, first = evaluate.table(games, (3, 1, 0))
    assert total == {"a": 4, "b": 4, "c": 0} and first == {"a": 0.0, "b": 1.0, "c": 0.0}


def _rows(told, right, leagues=6):
    sports = {f"l{i}": ("x", "y", "z")[i % 3] for i in range(leagues)}
    each = lambda held: [(0.8, float(i < held * 10), 1.0) for i in range(10)]  # noqa: E731
    rows = [{"league": k, "season": y, "cut": c, "times": 1.0, "told": each(told), "right": each(right),
             "told title": 1.0, "right title": 1.0} for k in sports for y in range(4) for c in evaluate.CUTS]  # fmt: skip
    return rows, sports


def test_the_ranges_pass_where_nearer_and_only_with_enough_leagues():
    good = evaluate.judge_ranges(*_rows(0.6, 0.8))
    assert good["passes"] and good["nearer"] == pytest.approx(0.2) == pytest.approx(good["interval"][0])
    # Further off on the other side is no nearer.
    assert not evaluate.judge_ranges(*_rows(0.7, 1.0))["passes"]
    assert not evaluate.judge_ranges(*_rows(0.8, 0.6))["passes"]
    few = evaluate.judge_ranges(*_rows(0.6, 0.8, 5))
    assert not few["enough"] and not few["passes"]


def test_play_passes_where_better_and_no_league_is_clearly_worse():
    rng = np.random.default_rng(0)

    def league(name, better):
        return name, [(2000, i // 5, 0.6 - better + rng.normal(0, 0.01), 0.6) for i in range(200)], 0

    assert evaluate.judge_inplay([league("a", 0.02), league("b", 0.02)])["passes"]
    mixed = evaluate.judge_inplay([league("a", 0.2), league("b", -0.02)])
    assert mixed["interval"][1] < 0 and not mixed["passes"]
    assert not evaluate.judge_inplay([league("a", 0.02), ("b", [], 3)])["enough"]


def test_a_score_that_falls_after_halftime_is_left_out():
    games, _ = evaluate.invented(3)["Ligue 2"]
    games = [g for g in games if g.season < 2016]
    slip = games[-1]._replace(score=(1, 0), half=(2, 0))
    _, rows, left = evaluate.inplay(("Ligue 2", [*games[:-1], slip], {2015}))
    assert left == 1 and len(rows) == 379


def test_a_count_of_real_games_needs_the_commit(monkeypatch, tmp_path):
    monkeypatch.setattr(evaluate, "OUT", tmp_path / "none.json")
    for words in ([], ["rehears"], ["abc123"]):
        monkeypatch.setattr("sys.argv", ["evaluate", *words])
        with pytest.raises(SystemExit, match="full commit"):
            evaluate.main()
