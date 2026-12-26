"""A file's scorecard must see only results from earlier days."""

import json
from datetime import date, timedelta
from statistics import mean

import pytest

pytest.importorskip("numpy")

from statseye.gui.history import check, replay
from statseye.gui.read import read, summary


def games(n=27):
    sides = ("Ash", "Birch", "Elm", "Fir", "Oak")
    scores = (("2", "0"), ("1", "1"), ("0", "3"), ("1", "0"))
    rows = []
    for i in range(n):
        home, away = scores[i % len(scores)]
        rows.append(dict(date=str(date(2025, 1, 1) + timedelta(days=i)),
                         home=sides[i % 5], away=sides[(i + 1) % 5],
                         home_score=home, away_score=away))  # fmt: skip
    return rows


def test_the_last_day_cannot_change_a_forecast_on_or_before_it():
    rows = games()
    rows[-1]["date"] = rows[-2]["date"]
    original = list(replay(rows))
    # Both scores change, well beyond the first fit and at the same time as one another.
    changed = rows[:-2] + [r | dict(home_score="99", away_score="0") for r in rows[-2:]]
    other = list(replay(changed))
    assert len(original) == len(other) == 7
    assert original[:-2] == other[:-2]
    assert [g.outcome for g in original[-2:]] == [1, 2]
    for old, new in zip(original[-2:], other[-2:], strict=True):
        assert new.outcome == 0
        assert old.prediction == new.prediction
        assert old.baseline == new.baseline
        assert old.prior == new.prior == 25


def test_unscored_games_and_optional_columns_cannot_change_the_replay():
    rows = games()
    plain = list(replay(rows))
    extra = [r | dict(home_odds="1.01", away_odds="80", draw_odds="25",
                      home_known_rank=str(10**i), away_known_rank="2",
                      home_shots="40", away_shots="1", home_players="A;B", away_players="C;D")
             for i, r in enumerate(rows)]  # fmt: skip
    extra.extend([rows[0] | dict(home_score="", away_score=""), rows[-1] | {"away_score": ""}])
    assert list(replay(extra[::-1])) == plain
    assert list(replay([r | {"line": "-25"} for r in extra])) == plain


def test_a_future_fixture_cannot_choose_the_competition():
    rows = games()
    fixture = dict(date="2025-02-01", competition="Cup", home="Ash", away="Elm",
                   home_score="", away_score="")  # fmt: skip
    assert check([*rows, fixture]) == check(rows)
    file = read(
        b"date,competition,home,away,home_score,away_score\n"
        b"2025-01-01,,Ash,Elm,2,0\n2025-02-01,Cup,Ash,Elm,,\n"
    )
    found = summary(file)
    assert found["to_come"] == ["Cup"]
    assert found["scored_competitions"] == []
    assert found["unlabelled_results"] == 1


def test_kickoff_times_and_file_order_cannot_split_a_days_results():
    rows = games(30)
    for i, row in enumerate(rows):
        row["date"] = f"2025-01-{1 + i // 5:02}"
    with_times = [r | {"date": f"{r['date']}T{10 + i % 5}:00:00"} for i, r in enumerate(rows)]
    plain = list(replay(rows))
    assert len(plain) == 10
    assert [g.prior for g in plain] == [20] * 5 + [25] * 5
    assert list(replay(with_times[::-1])) == list(replay(rows[::-1])) == plain


def test_the_warmup_and_all_later_results_are_of_one_competition():
    cup = [r | {"competition": "Cup"} for r in games()]
    league = [r | dict(competition="League", home_score="50") for r in games(19)]
    together = league + cup
    with pytest.raises(ValueError):
        check(together)
    with pytest.raises(ValueError):
        check(together, about="League")
    assert list(replay(together, about="Cup")) == list(replay(cup))
    assert check(together, about="Cup") == check(cup)


def test_twenty_earlier_scores_and_a_decisive_game_are_needed():
    with pytest.raises(ValueError):
        check(games(20))
    same_day = games(22)
    for row in same_day[20:]:
        row["date"] = same_day[19]["date"]
    with pytest.raises(ValueError):
        check(same_day)
    draws = [r | {"home_score": r["away_score"]} for r in games(22)]
    with pytest.raises(ValueError):
        check(draws)
    draws[20]["home_score"] = "5"
    assert [g.prior for g in replay(draws)] == [21]


def test_a_first_draw_counts_as_a_draw_even_if_the_model_never_saw_one():
    rows = games(26)
    for r in rows[:20]:
        r.update(home_score="2", away_score="1")
    rows[20].update(home_score="1", away_score="1")
    first, second, *later = replay(rows)
    assert first.outcome == 1
    assert first.prediction[1] == 0
    assert first.baseline == (1, 0, 0)
    assert second.baseline == pytest.approx((20 / 21, 1 / 21, 0))
    assert second.prediction[1] == 0
    assert later[-1].prediction[1] > 0  # First refit includes the draw.
    json.dumps(check(rows), allow_nan=False)


def test_paired_scores_and_home_win_bands_can_be_rebuilt_from_the_games():
    rows = games()
    issued = list(replay(rows[::-1]))
    report = check(rows)
    json.dumps(report, allow_nan=False)
    assert (report["warmup"], report["scored"]) == (20, 7)
    assert (report["first"], report["last"]) == (rows[20]["date"], rows[-1]["date"])
    previous = [10, 5, 5]
    for g, r, y in zip(issued, rows[20:], (0, 1, 2, 0, 0, 1, 2), strict=True):
        assert (g.date, g.home, g.away, g.outcome) == (r["date"], r["home"], r["away"], y)
        assert g.prior == sum(previous)
        assert g.baseline == pytest.approx([x / g.prior for x in previous])
        assert len(g.prediction) == 3 and min(g.prediction) >= 0
        assert sum(g.prediction) == pytest.approx(1)
        previous[y] += 1

    def loss(p, y):
        return sum((v - int(i == y)) ** 2 for i, v in enumerate(p)) / 2

    assert report["brier"] == pytest.approx(mean(loss(g.prediction, g.outcome) for g in issued))
    assert report["baseline"] == pytest.approx(mean(loss(g.baseline, g.outcome) for g in issued))
    assert sum(b["n"] for b in report["bands"]) == len(issued)
    for b in report["bands"]:
        band = [g for g in issued if b["low"] <= g.prediction[0] < b["high"]]
        assert b["n"] == len(band)
        assert b["wins"] == sum(g.outcome == 0 for g in band)
        if band:
            assert b["forecast"] == pytest.approx(mean(g.prediction[0] for g in band))
