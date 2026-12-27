"""A blank match can use only the results available before its calendar date."""

from datetime import UTC, datetime
from itertools import groupby

import pytest

pytest.importorskip("numpy")

from statseye import any_sport, cli
from statseye.gui import answer
from statseye.gui.samples import season, written


def game(day, result=None, competition="Cup", *, time="", home="A", away="B"):
    h, a = result if result is not None else ("", "")
    return dict(
        date=f"2024-01-{day:02d}{time}",
        competition=competition,
        home=home,
        away=away,
        home_score=h,
        away_score=a,
        neutral="1",
    )


def test_reordering_simultaneous_results_preserves_each_unrounded_forecast():
    rows = list(season())
    shuffled = []
    for _, matches in groupby(rows, key=lambda r: r["date"]):
        day = list(matches)
        shuffled.extend(reversed(day) if day[0]["home_score"] != "" else day)

    first, second = answer.who(rows), answer.who(shuffled)
    assert len(first.ahead) == 40
    assert first.coming() == second.coming()
    assert first.game("Juniper Hill", "Coldwater") == second.game("Juniper Hill", "Coldwater")


def test_training_order_ignores_outcomes_and_preserves_lineups_and_source_rows():
    rows = [
        game(1, (1, 2), home="C", away="D"),
        game(2, home="C", away="A"),
        game(1, (4, 3)),
        game(2, home="B", away="D"),
    ]
    for row in rows:
        row.update(home_players=row["home"] + " captain", away_players=row["away"] + " captain")
    file = any_sport.split(rows)
    assert [any_sport.names(c) for c in file.ahead] == [("C", "A"), ("B", "D")]
    assert [any_sport.row_index(g.contest.event) for g in file.past] == [0, 2]
    assert [any_sport.row_index(c.event) for c in file.ahead] == [1, 3]
    assert [total for total, *_ in file.sums] == [3, 7]
    past, ahead = file.hands
    assert past == [(("C captain",), ("D captain",)), (("A captain",), ("B captain",))]
    assert ahead == [(("C captain",), ("A captain",)), (("B captain",), ("D captain",))]
    for r in rows:
        r["home_score"], r["away_score"] = r["away_score"], r["home_score"]
    assert [g.contest for g in any_sport.split(rows).past] == [g.contest for g in file.past]


def test_windows_keep_input_order_only_earlier_results_and_selected_fixtures():
    # Newest first, with a result and two kick-offs on the same date.
    rows = [
        game(8, competition="League"),
        game(7),
        game(6, (0, 2), "League"),
        game(5, time="T18:00"),
        game(5, (4, 2), time="T08:00"),
        game(5, time="T09:00"),
        game(4, (0, 1), "League"),
        game(4, competition="League"),
        game(3),
        game(2, (0, 1), time="T23:00"),
        game(1, (1, 0)),
    ]
    first, second, latest = any_sport.windows(iter(rows), "Cup")
    assert first == any_sport.Window("2024-01-03", rows[8:], "2024-01-02")
    assert second == any_sport.Window(
        "2024-01-05", [rows[i] for i in (3, 5, 6, 9, 10)], "2024-01-04"
    )
    assert latest == any_sport.Window("", [rows[i] for i in (0, 1, 2, 4, 6, 9, 10)], "2024-01-06")


def test_latest_window_always_exists_and_other_competitions_do_not_trigger_a_fit():
    assert list(any_sport.windows([])) == [any_sport.Window("", [], "")]
    blank = game(1, competition="League")
    assert list(any_sport.windows([blank])) == [any_sport.Window("", [blank], "")]
    scores = [game(2, (2, 0)), game(3, (0, 1))]
    assert list(any_sport.windows([blank, *scores], "Cup")) == [
        any_sport.Window("", scores, "2024-01-03")
    ]


def test_short_and_draw_only_cutoffs_count_results_in_the_requested_competition():
    rows = [
        game(1),
        game(1, (1, 0), "League"),
        game(2, (0, 1), "League"),
        game(2, (1, 1)),
        game(3),
        game(3, (0, 0)),
        game(4),
        game(4, (1, 0)),
        game(5),
        game(5, (0, 1)),
    ]
    empty, short, draws, enough, latest = any_sport.windows(rows, "Cup")
    assert not empty.through and empty.problem
    assert "two" in short.problem and "Cup" in short.problem
    assert "level" in draws.problem
    assert not enough.problem and not latest.problem


def test_raw_outcomes_are_normalized_before_deciding_which_matches_are_pending():
    rows = []
    for day, (a, b) in enumerate([("1:02", "61"), ("60", "DNF"), ("", ""), ("60", "59")], 1):
        rows.append(
            dict(date=f"2024-01-{day:02d}", home="A", away="B", home_elapsed=a, away_elapsed=b)
        )
    early, latest = any_sport.windows(rows)
    assert not early.problem
    assert [any_sport.score(r) for r in early.rows] == [-1, 1, None]
    assert [any_sport.score(r) for r in latest.rows] == [-1, 1, -1]
    assert all("home_elapsed" not in r for r in early.rows)
    assert "home_elapsed" in rows[0]


def run(rows, tmp_path, capsys, *args):
    path = tmp_path / "schedule.csv"
    path.write_bytes(written(rows).encode())
    any_sport.main(path, *args)
    return capsys.readouterr().out


def test_an_unforecastable_match_does_not_fall_back_to_the_latest_results(tmp_path, capsys):
    rows = [game(1, (1, 1)), game(2, (2, 2)), game(3), game(4, (1, 0))]
    path = tmp_path / "all_skipped.csv"
    path.write_bytes(written(rows).encode())
    assert cli.main(["sport", str(path)]) == 1
    out, err = capsys.readouterr()
    assert "2024-01-03 A vs B skipped" in err and "ended level" in err
    assert "A beat B" not in out


def test_historical_cli_matches_truncated_input_before_scaling_or_reading_lineups(tmp_path, capsys):
    ordinary = dict(
        home_known_rank=1,
        away_known_rank=3,
        home_odds=1.5,
        away_odds=3,
        home_players="5",
        away_players="4",
    )
    prior = [game(i, (i % 2, 1 - i % 2)) | ordinary for i in range(1, 21)]
    fixture = game(21, time="T12:00") | ordinary
    expected = run([*prior, fixture], tmp_path, capsys)
    for day, result in [(21, (90, 0)), (22, (0, 90))]:
        # The discarded game would change the rank scale, implied margins, player
        # interpretation and winner. Its time need not be later than the fixture.
        changed = game(day, result, time="T07:00") | ordinary
        changed.update(away_known_rank=100, home_players="X;Y", away_players="U;V")
        rows = [changed, *prior, fixture]
        earlier, _ = any_sport.windows(rows)
        assert any_sport.split(earlier.rows) == any_sport.split([*prior, fixture])
        actual = run(rows, tmp_path, capsys)
        header = "Games on 2024-01-21. Using results through 2024-01-20.\n"
        assert header in actual and actual.replace(header, "") == expected


def test_cli_fits_once_per_cutoff_skips_early_games_and_keeps_named_queries_current(
    tmp_path, capsys, monkeypatch
):
    rows = [
        game(1),
        game(1, home="B", away="A"),
        game(1, (1, 0)),
        game(2, (0, 1)),
        game(3),
        game(3, home="B", away="A"),
        game(3, (1, 0)),
        game(4),
        game(5, (0, 1)),
        game(6),
        game(7),
    ]
    real, fits = any_sport.learned, []

    def record(file, about):
        fits.append([datetime.fromtimestamp(g.contest.at, UTC).day for g in file.past])
        return real(file, about)

    monkeypatch.setattr(any_sport, "learned", record)
    text = run(rows, tmp_path, capsys)
    assert fits == [[1, 2], [1, 2, 3], [1, 2, 3, 5]]
    assert "2024-01-01 A vs B skipped" in text and "2024-01-01 B vs A skipped" in text
    assert "at least two" in text.lower()
    assert text.count("Games on 2024-01-03") == 1
    assert "Games on 2024-01-04. Using results through 2024-01-03." in text
    for day in (6, 7):
        assert f"Games on 2024-01-{day:02d}. Using results through 2024-01-05." in text

    fits.clear()
    current = run(rows, tmp_path, capsys, "A", "B")
    assert fits == [[1, 2, 3, 5]]
    assert "skipped" not in current and "Games on" not in current
    assert current == run([rows[i] for i in (2, 3, 6, 8, 9, 10)], tmp_path, capsys, "A", "B")
