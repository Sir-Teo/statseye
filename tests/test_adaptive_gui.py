"""Adaptive forecasts stay separate from Games to come and use one league at a time."""

from types import SimpleNamespace

import pytest

pytest.importorskip("numpy")

from statseye.gui import history
from statseye.gui.desk import Needed, Opened
from statseye.gui.read import read
from statseye.gui.work import WORK


def now(what, *given):
    return SimpleNamespace(state="done", value=WORK[what](*given))


def test_short_league_can_forecast_without_a_replay_or_a_fixture_fit():
    file = Opened(read(
        b"date,competition,home,away,home_score,away_score\n"
        b"2025-01-01,League,A,B,2,1\n2025-01-02,League,B,A,0,0\n"
        b"2025-01-03,Cup,New,A,9,1\n2025-01-04,League,New,B,,\n"
    ), run=now)  # fmt: skip
    assert file.learn("adaptive", "League") == "adaptive|League"
    (game,) = file.ask("adaptive", {"about": "League"})["games"]
    assert (game["prior"], game["home_games"], game["away_games"]) == (2, 0, 2)
    assert game["win"] + game["level"] + game["lose"] == pytest.approx(1)
    for what in ("coming", "adaptive_history"):
        with pytest.raises(Needed):
            file.ask(what, {"about": "League"})
    with pytest.raises(Needed):
        file.ask("adaptive", {"about": "Cup"})


def test_selected_league_warning_survives_even_without_fixtures():
    match = dict(home="A", away="B", home_score="2", away_score="1", competition="League")
    rows = [match | dict(date=f"2025-01-{i:02d}") for i in range(1, 21)]
    rows.append(rows[0] | dict(competition="Cup", home_score="0"))
    report = WORK["adaptive"](rows, "League")
    assert report["games"] == []
    assert report["prior"] == 20
    assert report["winner_order"] == dict(position="home", wins=20, draws=0)


def test_enabling_promotion_keeps_the_original_forecast():
    raw = "date,season,home,away,home_score,away_score\n"
    raw += "".join(f"2025-01-{i:02d},S1,A,B,{i % 3},1\n" for i in range(1, 21))
    raw += "2025-08-01,S2,New,A,,\n"
    file = Opened(read(raw.encode()), run=now)
    file.learn("adaptive")
    original = file.ask("adaptive", {})
    with pytest.raises(Needed):
        file.ask("adaptive_promotion", {})
    file.learn("adaptive_promotion")
    promoted = file.ask("adaptive_promotion", {})
    assert promoted["games"][0]["win"] < original["games"][0]["win"]
    assert file.ask("adaptive", {}) is original


@pytest.mark.parametrize("promotion", [False, True])
def test_comparison_uses_the_same_games_and_excludes_same_day_appearances(promotion):
    rows = [
        dict(date=f"2025-01-{i:02d}", home="A", away="B", home_score=str(i % 3), away_score="1")
        for i in range(1, 21)
    ]
    rows += [
        rows[0] | dict(date="2026-01-01", home="New"),
        rows[1] | dict(date="2026-01-01", away="New"),
        rows[2] | dict(date="2026-01-02", home="New"),
        rows[3] | dict(date="2026-01-03"),
    ]
    groups = WORK["adaptive_promotion_history" if promotion else "adaptive_history"](rows)
    assert {k: g["n"] for k, g in groups.items()} == {
        "all": 4,
        "early": 4,
        "debut": 2,
        "limited": 1,
        "established": 1,
    }
    for method in ("quick", "adaptive"):
        adaptive = method == "adaptive"
        games = history.replay(rows, adaptive=adaptive, promotion=adaptive and promotion)
        errors = [history._error(g.prediction, g.outcome) for g in games]
        assert groups["all"][method] == pytest.approx(sum(errors) / 4)
        assert groups["debut"][method] == pytest.approx(sum(errors[:2]) / 2)
        assert groups["limited"][method] == pytest.approx(errors[2])
        assert groups["established"][method] == pytest.approx(errors[3])
