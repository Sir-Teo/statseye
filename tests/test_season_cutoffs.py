"""A current season uses its latest results, keeps postponed games and stops at its end."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

pytest.importorskip("numpy")

import numpy as np

from statseye import any_season, any_sport
from statseye.engine.season import own
from statseye.gui import answer
from statseye.gui.samples import written
from statseye.table import play_out


def league():
    games = [
        dict(
            date=f"2024-01-{i:02d}",
            home="A",
            away="B",
            home_score=str(i % 2),
            away_score=str(1 - i % 2),
            neutral="1",
        )
        for i in range(1, 25)
    ]
    pending = dict(home_score="", away_score="")
    return games + [
        games[0] | pending | dict(away="C"),
        games[-1] | pending | dict(away="D", date="2024-01-24T18:00"),
        games[0] | pending | dict(date="2024-02-01"),
    ]


def test_dates_are_limited_before_learning_units_or_recognising_pairs():
    pairs = [
        r | dict(home="A / B", away="C / D", home_known_rank="2", away_known_rank="1")
        for r in league()
    ]
    later = pairs[0] | dict(date="2025-01-01", home="E", away="F", home_known_rank="100")
    kept = any_season.season_rows([later, *pairs])
    assert kept == pairs
    past, coming, _ = any_season.split(list(any_sport.read(kept)))
    for c in [*(g.contest for g in past), *coming]:
        assert c.factors == {"rank": 1}
        assert c.people == (("A", "B"), ("C", "D"))


def test_overlapping_seasons_include_the_whole_last_day_of_the_selected_one():
    played = league()[0] | dict(season="Winter", competition="Cup")
    pending = played | dict(date="2023-12-27", home_score="", away_score="")
    same_day = played | dict(date=played["date"] + "T21:00", season="Spring", competition="League")
    later = same_day | dict(date="2024-01-02")
    rows = [later, same_day, played, pending]
    assert any_season.season_rows(rows) == [same_day, played, pending]
    other = later | dict(home_score="", away_score="")
    assert any_season.season_rows([other, *rows], "Cup") == [same_day, played, pending]
    with pytest.raises(SystemExit, match="name one competition"):
        any_season.season_rows([other, *rows])
    with pytest.raises(SystemExit, match="more than one season"):
        any_season.season_rows([other | dict(competition="Cup"), *rows])
    with pytest.raises(SystemExit, match="no game to come"):
        any_season.season_rows(rows, "League")


def test_command_and_page_keep_pending_games_and_ignore_next_seasons_results(tmp_path, capsys):
    path = tmp_path / "season.csv"
    rows = league()
    later = [r | dict(date=r["date"].replace("2024", "2025"), home_score="9") for r in rows[:20]]

    def tell(games):
        path.write_text(written(games), encoding="utf-8")
        any_season.main(path)
        return capsys.readouterr().out, answer.rest(games).end("1-0-0")

    said, page = tell(rows)
    assert "24 games past, 3 to come" in said
    assert "1 game before 2024-01-24" in said and "1 game on 2024-01-24" in said
    assert "using results through 2024-01-24" in said
    assert page["postponed"] in said and page["through"] == "2024-01-24"
    assert tell(rows + later) == (said, page)


def test_a_postponed_game_does_not_add_drift_for_days_already_played():
    past, coming, _ = any_season.split(list(any_sport.read(league())))
    last = max(g.contest.at for g in past)
    found = any_season.fit(past)
    assert found.settings.kinds["team"].drift > 0
    assert not any_season.postponed(past, coming[-1:])
    now = [replace(coming[0], at=last), *coming[1:]]
    one = play_out(past, reversed(coming), found, times=500)
    two = play_out(past, now, found, times=500)
    assert np.array_equal(one.totals, two.totals)
    assert np.array_equal(one.places, two.places)


def test_explorer_warns_but_releases_each_days_results_together():
    rows = league()
    place = own.place(rows)
    said = " ".join(place.told)
    assert "1 game before 2024-01-24" in said and "1 game on 2024-01-24" in said
    assert "put off" in said and "using results through 2024-01-24" in said
    before = place.read(datetime(2024, 1, 24, 23, 59, tzinfo=UTC)).season
    after = place.read(place.end).season
    assert len(before.settled) == 23 and len(before.remaining) == 4
    assert len(after.settled) == 24 and len(after.remaining) == 3
    assert len(place.chances(before).known) == 23
    assert len(place.chances(after).known) == 24


def test_postponed_opener_does_not_restart_drift_before_the_previous_season_ended():
    played = [r | dict(season="Old") for r in league()[:24]]

    def next_game(opener):
        pending = league()[-1] | dict(season="New")
        rows = played + [pending | dict(date=opener), pending]
        # A deduction took effect after the earlier season ended, before any new score.
        place = own.place(rows, season="New", adjust="A -1 2024-01-25")
        provider = place.chances(place.read(place.end).season)
        assert provider.last.at == datetime(2024, 1, 24, tzinfo=UTC).timestamp()
        assert provider.coming[provider.league.ids[24]].event.startswith(opener)
        return provider.forecast(provider.league.ids[25])[0]

    assert next_game("2024-01-01") == next_game("2024-01-24")
