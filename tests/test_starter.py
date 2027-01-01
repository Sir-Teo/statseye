"""Chances in leagues with few results, and that everything the app shows goes by them."""

from datetime import date, timedelta

import pytest

from statseye import any_season, any_sport
from statseye.adapt import fit
from statseye.adaptive import Chances
from statseye.gui import answer, history
from statseye.starter import NONE, WHOLE, Early, moved, settler, suits, weight


def league(n, sides="ABCDEF", **more):
    """Invented scores in which the earlier letter is better, with a draw now and then."""
    rows = []
    for i in range(n):
        a, b = sides[i % len(sides)], sides[(i + 1 + i // len(sides) % (len(sides) - 1)) % len(sides)]
        scores = (i * 7 % 4 + (a < b), i * 5 % 3)
        rows.append(dict(date=str(date(2026, 1, 1) + timedelta(days=i // 2)), season="2026",
                         home=a, away=b, home_score=scores[0], away_score=scores[1]) | more)  # fmt: skip
    return rows


def to_come(home="A", away="B", day="2026-12-01", **more):
    return dict(date=day, season="2026", home=home, away=away, home_score="", away_score="") | more


def quick(rows):
    """What the usual model tells of the first game to come."""
    file = any_sport.split(rows)
    both, found = any_sport.learned(file)
    told = (both or found).model().forecast(file.ahead[0])
    return told.winner if both else told


def test_it_counts_alone_at_first_and_is_gone_at_a_hundred():
    assert weight(2) == weight(WHOLE) == 1 and weight(80) == 0.5 and weight(NONE) == weight(500) == 0


@pytest.mark.parametrize("chances", [(0.5, 0.25, 0.25), (0.05, 0.01, 0.94), (0.6, 0.0, 0.4)])
def test_a_moved_margin_gives_exactly_these_chances(chances):
    told = quick([*league(30), to_come()])
    new = moved(told, Chances(*chances))
    assert (new.home, new.draw, new.away) == pytest.approx(chances)
    assert sum(new.parts.values()) == pytest.approx(new.mean)
    assert (new.spread, new.close) == (told.spread, told.close)
    assert bool(new.level) == bool(chances[1])


def test_the_page_tells_the_same_everywhere():
    rows = [*league(30), to_come()]
    who = answer.who(rows)
    (game,), one = who.coming()["games"], who.one(0)
    assert [game[k] for k in ("win", "level", "lose", "mean")] == [one[k] for k in ("win", "level", "lose", "mean")]
    assert game["win"] + game["level"] + game["lose"] == pytest.approx(1)
    assert sum(p["points"] for p in one["parts"]) == pytest.approx(one["mean"])
    assert one["dots"] == sorted(one["dots"])
    assert game["win"] != pytest.approx(quick(rows).home, abs=1e-4)
    # Only the one game is left, so the table of the season goes by its chances alone.
    now = answer.rest(rows).end("1-0-0")["teams"]
    won = {t["name"]: t["mean"] - t["now"] for t in now}
    assert won["A"] == pytest.approx(game["win"], abs=0.03)


def test_the_command_prints_what_the_page_shows(tmp_path, capsys):
    from statseye.gui.samples import written

    rows = [*league(30), to_come()]
    path = tmp_path / "league.csv"
    path.write_text(written([{k: str(v) for k, v in r.items()} for r in rows]), encoding="utf-8")
    any_sport.main(str(path))
    assert answer.who(rows).coming()["text"] in capsys.readouterr().out
    any_season.main(str(path))
    assert answer.rest(rows).end("1-0-0")["text"] in capsys.readouterr().out


def test_the_check_replays_what_was_shown():
    rows = league(120)
    (asked,) = [r for r in history.replay(rows, shown=True) if r.prior == 40][:1]
    earlier = [r for r in rows if r["date"] < asked.date]
    blank = to_come(asked.home, asked.away, asked.date)
    shown = answer.who([*earlier, blank]).coming()["games"][0]
    assert asked.prediction == pytest.approx((shown["win"], shown["level"], shown["lose"]), abs=1e-9)
    plain, helped = (list(history.replay(rows, shown=x)) for x in (False, True))
    for a, b in zip(plain, helped, strict=True):
        assert (a.prediction == b.prediction) == (a.prior >= NONE)


def test_a_draw_is_possible_before_the_first_one_unless_the_file_says_otherwise():
    rows = [r for r in league(30) if r["home_score"] != r["away_score"]]
    (game,) = answer.who([*rows, to_come()]).coming()["games"]
    assert 0 < game["level"] < 0.3
    sure = [r | {"decided": "1"} for r in [*rows, to_come()]]
    (told,) = answer.who(sure).coming()["games"]
    assert told["level"] is None and told["win"] + told["lose"] == pytest.approx(1)
    assert all(r.prediction[1] == 0 for r in history.replay(sure, shown=True))
    # A level result says more than the column does.
    drawn = league(1)[0] | dict(date="2026-11-01", home_score=1, away_score=1, decided="1")
    assert answer.who([*sure, drawn]).coming()["games"][0]["level"] > 0
    assert not any_sport.decided([to_come(decided="1")])


@pytest.mark.parametrize("more", [dict(line="1.5"), dict(on="clay"), dict(long="1"),
                                  dict(home_shots="4", away_shots="2"),
                                  dict(home_known_rank="1", away_known_rank="2")])  # fmt: skip
def test_a_file_that_tells_more_keeps_the_usual_model(more):
    past = any_sport.split(league(30, **more)).past
    assert not suits(past, fit(past)) and settler(past, fit(past)) is None


def test_so_does_a_long_history_or_one_with_other_competitions():
    found = fit(any_sport.split(league(30)).past)
    assert suits(any_sport.split(league(99)).past, found)
    assert not suits(any_sport.split(league(100)).past, found)
    two = [*league(20, competition="Cup"), *league(20, competition="League")]
    assert not suits(any_sport.split(two).past, found)


def test_neither_the_order_of_the_rows_nor_the_time_of_day_matters():
    rows = league(30)
    timed = [r | {"date": r["date"] + "T18:30"} for r in rows]
    found = fit(any_sport.split(rows).past)
    asked = any_sport.split([to_come("C", "New")]).ahead[0]
    told = quick([*rows, to_come()])
    one, two, three = (Early(any_sport.split(x).past, None).settle(asked, told) for x in (rows, rows[::-1], timed))
    assert one.home == pytest.approx(two.home, abs=1e-9) == pytest.approx(three.home, abs=1e-9)
    assert suits(any_sport.split(timed).past, found)
