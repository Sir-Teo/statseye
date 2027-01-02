"""The rest of a season played out, on invented leagues."""

import random
from dataclasses import replace

import pytest

pytest.importorskip("numpy")

import numpy as np

from statseye import any_season
from statseye.adapt import Played, fit
from statseye.doubt import Wider
from statseye.skill import Contest
from statseye.table import play_out

DAY = 86400.0
TOLD = Wider(1.0, 0.0, 0.0, 0)


def season(*, draws=False, teams=6, years=3, seed=2):
    rng, good, games = random.Random(seed), {}, []
    good = {f"t{i}": 6.0 * (i - teams / 2) / teams for i in range(teams)}
    for y in range(years):
        pairs = [(a, b) for a in good for b in good if a != b] * 2
        rng.shuffle(pairs)
        for n, (a, b) in enumerate(pairs):
            at = (y * 365 + n) * DAY
            margin = float(round(good[a] - good[b] + 1 + rng.gauss(0, 5)))
            contest = Contest(f"{y}-{n:03}", at, str(y), {f"team:{a}": 1.0}, {f"team:{b}": 1.0})
            games.append(Played(contest, margin if draws else margin or 1.0, at + DAY / 4))
    return games


@pytest.fixture(scope="module", params=[False, True])
def played(request):
    games = season(draws=request.param)
    return games[:140], [g.contest for g in games[140:]], fit(games[:140]), request.param


def test_every_season_shares_out_all_places_and_points(played):
    past, coming, found, draws = played
    worth = (3, 1, 0) if draws else (1, 0, 0)
    end = play_out(past, coming, found, points=worth, times=2000)
    assert sorted(end.teams) == list(end.teams) and len(end.teams) == 6
    assert np.array_equal(np.sort(end.places, axis=1), np.tile(np.arange(1, 7), (2000, 1)))
    assert sum(end.first.values()) == pytest.approx(1) == sum(end.last.values())
    assert sum(end.top(4).values()) == pytest.approx(4)
    begun = [g for g in past if g.contest.season == "2"]
    assert sum(end.left.values()) == 2 * len(coming)
    told = {t: 0.0 for t in end.teams}
    for g in begun:
        for side, way in ((g.contest.home, 1), (g.contest.away, -1)):
            won = g.margin * way
            told[next(iter(side))[5:]] += worth[0] if won > 0 else worth[1] if not won else 0
    assert end.now == told
    # Whoever has more points is never behind.
    order = np.argsort(end.places, axis=1)
    assert (np.diff(np.take_along_axis(end.totals, order, axis=1), axis=1) <= 0).all()
    if draws:
        each = end.totals.sum(1) - sum(told.values())
        assert each.min() < 3 * len(coming) and each.max() <= 3 * len(coming)
    else:
        assert (end.totals.sum(1) == len(past) - 120 + len(coming)).all()


def test_who_wins_after_a_level_game_gets_the_extra_point():
    games = season(draws=True)
    past, coming = games[:140], [g.contest for g in games[140:]]
    found, level = fit(past), [g for g in past if g.contest.season == "2" and g.margin == 0]
    assert len(level) > 1
    after = {g.contest.event: -1 if n else 1 for n, g in enumerate(level)}
    plain = play_out(past, coming, found, points=(3, 1, 0), times=2000)
    end = play_out(past, coming, found, points=(3, 1, 0), times=2000, bonus=1.0, after=after)
    more = dict.fromkeys(plain.teams, 0)
    for n, g in enumerate(level):
        more[next(iter(g.contest.away if n else g.contest.home)).removeprefix("team:")] += 1
    assert end.now == {t: plain.now[t] + more[t] for t in plain.teams}
    # Each game shares out three points, so every season has as many.
    begun = sum(g.contest.season == "2" for g in past)
    assert np.allclose(end.totals.sum(1), 3 * (begun + len(coming)))
    assert plain.totals.sum(1).max() <= 3 * (begun + len(coming)) and plain.totals.sum(1).min() < 3 * (begun + len(coming))
    told = play_out(past, coming, found, points=(3, 1, 0), times=2000, chosen={coming[0].event: 0}, bonus=1.0, after=after)
    assert np.allclose(told.totals.sum(1), 3 * (begun + len(coming)))


def test_points_may_tell_of_a_win_after_extra_time():
    assert any_season.worth_after("3-2-1-0") == ([3, 1, 0], 1) and any_season.worth_after("3-1-0") == ([3, 1, 0], 0)
    for wrong in ("3-1-2-0", "3-2-1-x", "3-2", "3-2-1-0-0"):
        with pytest.raises(SystemExit):
            any_season.worth_after(wrong)


def test_the_next_game_goes_as_the_filter_tells(played):
    past, coming, found, draws = played
    one = play_out(past, coming[:1], found, points=(1, 0, 0), wider=TOLD, times=40_000)
    told = found.model().forecast(coming[0])
    home = next(iter(coming[0].home))[5:]
    assert one.points(home)[0] - one.now[home] == pytest.approx(told.home, abs=0.015)


def test_it_ranges_more_widely_by_what_is_not_known(played):
    past, coming, found, _ = played
    narrow, wide = (
        play_out(past, coming, found, wider=w, times=4000) for w in (TOLD, Wider(3.0, 0.1, 0.0, 5))
    )
    assert wide.totals.std(0).mean() > 1.15 * narrow.totals.std(0).mean()
    again = play_out(past, coming, found, wider=TOLD, times=4000)
    assert np.array_equal(again.totals, narrow.totals)


def test_what_is_no_season_is_refused(played):
    past, coming, found, _ = played
    with pytest.raises(ValueError, match="one season"):
        play_out(past, [*coming, replace(coming[0], event="x", season="9")], found)
    with pytest.raises(ValueError, match="one season"):
        play_out(past, [], found)
    with pytest.raises(ValueError, match="win is worth most"):
        play_out(past, coming, found, points=(0, 1, 0))
    with pytest.raises(ValueError, match="both over"):
        play_out(past, [past[-1].contest], found)


def written(path, rows):
    path.write_text(
        "\n".join([",".join(rows[0]), *(",".join(str(v) for v in r.values()) for r in rows)])
    )
    return str(path)


def two_groups(joined=False):
    """Two groups of three that never met so far. ``joined`` has them meet in a game to come."""
    rng, rows = random.Random(8), []
    for n in range(120):
        a, b = rng.sample(["Reds", "Blues", "Golds"], 2)
        for home, away in ((a, b), ("South " + a, "South " + b)):
            home_score, away_score = (90 + rng.randint(-9, 9), 90.5) if n < 100 else ("", "")
            rows.append(
                {
                    "date": f"2025-{1 + n // 28:02}-{1 + n % 28:02}",
                    "home": home,
                    "away": away,
                    "home_score": home_score,
                    "away_score": away_score,
                }
            )
    if joined:
        rows[-1]["home"] = "Reds"
    return rows


def test_the_command_tells_of_groups_that_never_meet_in_the_season(tmp_path, capsys):
    from statseye.any_season import main

    main(written(tmp_path / "apart.csv", two_groups()))
    said = capsys.readouterr().out
    assert "2 groups that never meet this season, of 3 and 3 sides" in said
    assert "One of each: Blues, South Blues" in said
    # They have not met yet, and will.
    main(written(tmp_path / "joined.csv", two_groups(joined=True)))
    assert "Look at" not in capsys.readouterr().out


def test_zero_scores_in_python_and_csv_count_as_results():
    from statseye import any_sport

    row = dict(date="2025-10-21", home="Home", away="Away")
    rows = [
        row | dict(home_score=a, away_score=b)
        for a, b in [(0, 0), (0, 1), (2, 0.0), ("0", "0"), ("", ""), (None, 0)]
    ]
    games = any_sport.split(rows)
    assert [g.margin for g in games.past] == [0, -1, 2, 0]
    assert [total for total, *_ in games.sums] == [0, 1, 2, 0]
    assert len(games.ahead) == 2


@pytest.mark.parametrize(
    "competition, about, message",
    [
        ("Cup", "", "Cup has no game with a score"),
        ("Cup", "Cup", "Cup has no game with a score"),
        ("", "", "Give the games to come a competition name"),
    ],
)
def test_fixtures_must_match_the_competition_of_the_results(competition, about, message):
    from statseye import any_season, any_sport

    pair = dict(home="A", away="B")
    rows = [
        pair | dict(date="2025-01-01", competition="League", home_score="2", away_score="1"),
        pair | dict(date="2025-01-08", competition=competition, home_score="", away_score=""),
    ]
    with pytest.raises(SystemExit, match=message):
        any_season.split(list(any_sport.read(rows)), about)


def test_many_groups_are_told_in_a_line_that_can_be_read(capsys):
    from statseye.any_season import groups, tell_apart
    from statseye.skill import Contest

    def game(a, b):
        return Contest(f"{a}{b}", 0.0, "2025", {f"team:{a}": 1.0}, {f"team:{b}": 1.0})

    # A first round of a cup: every pair is a group until the next draw. A late game joins two.
    pairs = [game(f"a{n:02}", f"b{n:02}") for n in range(32)]
    found = groups([*pairs, game("a30", "b31")])
    assert len(found) == 31 and found[0] == ["a30", "a31", "b30", "b31"]
    tell_apart(found)
    said = capsys.readouterr().out
    assert "31 groups that never meet this season, of 4 and 2 and 2 and 2 and 2 and so on" in said
    assert "One of each: a30, a00, a01, a02, a03 and so on. All" in said and "a04" not in said


def test_the_command_tells_what_looks_wrong_in_the_file(tmp_path, capsys):
    from statseye.any_season import invented, main

    rows = [dict(r) for r in list(invented())[-400:]]
    main(written(tmp_path / "clean.csv", rows))
    assert "Look at" not in capsys.readouterr().out
    rows[100]["home_score"] = 9999
    main(written(tmp_path / "typo.csv", rows))
    said = capsys.readouterr().out
    assert said.count("Look at") == 1 and f"Look at {rows[100]['date']}-100: won by" in said


def test_the_command_reads_a_file(tmp_path, capsys):
    from statseye.any_season import invented
    from statseye.cli import main

    rows = list(invented())[-400:]
    path = tmp_path / "games.csv"
    path.write_text(
        "\n".join([",".join(rows[0]), *(",".join(str(v) for v in r.values()) for r in rows)])
    )
    assert main(["season", str(path), "3-1-0"]) == 0
    said = capsys.readouterr().out
    assert "52 to come" in said and all(n in said for n in ("Reds", "Blues", "Pinks"))
    with pytest.raises(SystemExit, match="3-1-0"):
        main(["season", str(path), "3-1"])
    path.write_text(
        "\n".join([",".join(rows[0]), *(",".join(str(v) for v in r.values()) for r in rows[:300])])
    )
    with pytest.raises(SystemExit, match="no game to come"):
        main(["season", str(path)])
