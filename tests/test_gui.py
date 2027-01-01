"""The page on this computer: what it reads, what it answers, and who may ask."""

import csv
import http.client
import io
import json
import os
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
from collections import Counter
from datetime import date, timedelta
from math import log
from multiprocessing import Pipe
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import Mock
from urllib.parse import urlencode

import pytest

pytest.importorskip("numpy")

from statseye import any_race, any_season, any_sport, cli
from statseye.gui.desk import Desk, Needed, Opened, key_of
from statseye.gui.read import LARGEST, Refused, read
from statseye.gui.samples import SAMPLES, csv_of
from statseye.gui.server import Server, page_files
from statseye.gui.work import WORK, Job, _run
from tools import record_demo

HOSTILE = "<img src=x onerror=alert(1)>", '"><script>alert(2)</script>', "=1+1"


class Now:
    """Work done at once, in place of a process of its own."""

    def __init__(self, what, *given):
        self.state, self.said, self.value = "done", None, WORK[what](*given)

    def stop(self):
        pass

    def told(self):
        return dict(state=self.state, stage="", seconds=0.0, said=None)


def written(rows):
    out = io.StringIO()
    put = csv.DictWriter(out, list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\n")
    put.writeheader()
    put.writerows(rows)
    return out.getvalue()


def soccer(sides=("Ash", "Birch", "Cedar", "Dogwood", "Elm", "Fir"), years=3, cup=True):
    """Few goals and level games, in a league and a cup, with the end of the last year to come."""
    rng = random.Random(4)
    good = {s: rng.gauss(0, 0.5) for s in sides}
    rows = []
    for year in range(years):
        pairs = [(a, b) for a in sides for b in sides if a != b]
        rng.shuffle(pairs)
        for i, (a, b) in enumerate(pairs):
            ours = sum(rng.random() < 0.15 + 0.05 * (good[a] - good[b]) for _ in range(10))
            theirs = sum(rng.random() < 0.12 + 0.05 * (good[b] - good[a]) for _ in range(10))
            over = year < years - 1 or i < 22
            rows.append(dict(date=str(date(2022 + year, 8, 1) + timedelta(days=4 * i)),
                             season=str(2022 + year),
                             competition="Cup" if cup and i % 5 == 0 else "League",
                             home=a, away=b, home_score=ours if over else "",
                             away_score=theirs if over else ""))  # fmt: skip
    return rows


def races(many=14):
    rng, names = random.Random(6), [f"Rider {c}" for c in "ABCDEFG"]
    for n in range(many + 1):
        order = sorted(names, key=lambda x: names.index(x) + rng.gauss(0, 3))
        for place, name in enumerate(order, 1):
            told = "" if n == many else "DNF" if rng.random() < 0.1 else place
            yield dict(date=str(date(2024, 3, 1) + timedelta(days=7 * n)), race=f"Round {n + 1}",
                       name=name, place=told,
                       team="Red" if name < "Rider D" else "Blue")  # fmt: skip


def opened(rows, name="games.csv"):
    return Opened(read(written(rows).encode(), name), run=Now)


@pytest.fixture(scope="module")
def games(tmp_path_factory):
    rows, path = soccer(), tmp_path_factory.mktemp("gui") / "games.csv"
    path.write_text(written(rows), "utf-8")
    file = opened(rows)
    file.learn("who")
    return file, str(path)


@pytest.fixture(scope="module")
def league(tmp_path_factory):
    """The same with one competition, and nothing said of it."""
    rows = [{k: v for k, v in r.items() if k != "competition"} for r in soccer(cup=False)]
    path = tmp_path_factory.mktemp("gui") / "league.csv"
    path.write_text(written(rows), "utf-8")
    return opened(rows), str(path)


# The same numbers as the commands


def said(capsys, command, *given):
    capsys.readouterr()
    command(*given)
    return capsys.readouterr().out


def test_two_sides_are_told_as_the_command_tells_them(games, capsys):
    file, path = games
    out = said(capsys, any_sport.main, path, "Ash", "Elm")
    told = file.ask("game", {"home": "Ash", "away": "Elm"})
    assert out.endswith(told["text"] + "\n")
    # And the numbers that the page shows are those of that text.
    line, below = told["text"].split("\n")
    assert line == (f"Ash beat Elm: {told['win']:.0%}, level {told['level']:.0%}, "
                    f"by {told['mean']:+.1f} (80%: {told['low']:+.0f} to {told['high']:+.0f})")
    total = told["total"]
    assert below == (f"   together {total['mean']:.1f} "
                     f"(80%: {total['low']:.0f} to {total['high']:.0f}), "
                     f"Ash {total['home']:.1f} and Elm {total['away']:.1f}")  # fmt: skip
    assert told["win"] + told["level"] + told["lose"] == pytest.approx(1)
    assert sum(p["points"] for p in told["parts"]) == pytest.approx(told["mean"], abs=0.35)


def test_one_competition_is_told_as_the_command_tells_it(games, capsys):
    file, path = games
    file.learn("who", "League")
    out = said(capsys, any_sport.main, path, "Ash", "Elm", "League")
    asked = {"home": "Ash", "away": "Elm", "about": "League"}
    assert out.endswith(file.ask("game", asked)["text"] + "\n")


def test_where_nobody_is_at_home_the_page_says_so_and_the_command_cannot(tmp_path, capsys):
    rows, path = [r | {"neutral": "1"} for r in soccer(cup=False)], tmp_path / "n.csv"
    path.write_text(written(rows), "utf-8")
    file = opened(rows)
    file.learn("who")
    assert file.found["neutral"]
    out = said(capsys, any_sport.main, str(path), "Ash", "Elm")
    asked = {"home": "Ash", "away": "Elm"}
    home, neutral = file.ask("game", asked), file.ask("game", asked | {"neutral": "1"})
    assert out.endswith(home["text"] + "\n")
    assert neutral["neutral"] and neutral["win"] < home["win"]


def test_games_to_come_are_told_as_the_command_tells_them_whatever_was_asked_before(games, capsys):
    file, path = games
    file.ask("game", {"home": "Birch", "away": "Ash"})
    out, told = said(capsys, any_sport.main, path), file.ask("coming", {})
    assert len(told["games"]) == file.found["ahead"] == 8
    assert out.endswith(told["text"] + "\n")
    # One of them, asked for alone, is the same.
    for n, game in enumerate(told["games"]):
        one = file.ask("one", {"n": str(n)})
        assert one["text"] in out
        assert (one["win"], one["home"]) == (game["win"], game["home"])


@pytest.mark.parametrize("which, about", [("league", ""), ("games", "League")])
def test_the_rest_of_a_season_is_told_as_the_command_tells_it(request, capsys, which, about):
    file, path = request.getfixturevalue(which)
    file.learn("rest", about)
    out = said(capsys, any_season.main, path, "3-1-0", about)
    told = file.ask("season", {"about": about, "points": "3-1-0"})
    assert out.endswith(told["text"] + "\n")
    lines = {ln.rsplit(maxsplit=8)[0].strip(): ln.split()[-8:] for ln in out.splitlines()[-6:]}
    assert len(told["teams"]) == len(lines) == 6
    for s in told["teams"]:
        assert lines[s["name"]] == [
            f"{s['now']:g}", str(s["left"]), f"{s['mean']:.1f}", f"{s['low']:g}", "to",
            f"{s['high']:g}", f"{s['places'][0]:.1%}", f"{s['places'][-1]:.1%}"]  # fmt: skip
        assert sum(s["places"]) == pytest.approx(1)


def test_a_season_of_two_competitions_asks_which_as_the_command_does(games):
    file, path = games
    file = Opened(file.file, run=Job)
    file.learn("rest")
    job = file.jobs["rest"].wait(60)
    with pytest.raises(SystemExit) as why:
        any_season.main(path, "3-1-0")
    assert job.state == "refused" and job.said.lower().startswith(str(why.value).lower())
    file.close()


def test_other_points_need_no_new_fit(league):
    file, _ = league
    file.learn("rest")
    before = file.jobs["rest"]
    two, three = (file.ask("season", {"points": p}) for p in ("2-1-0", "3-1-0"))
    file.learn("rest")
    assert file.jobs["rest"] is before
    assert two["teams"] != three["teams"]
    with pytest.raises(Refused, match="[Pp]oints|win"):
        file.ask("season", {"points": "three"})


def test_races_are_told_as_the_command_tells_them(tmp_path, capsys):
    rows, path = list(races()), tmp_path / "r.csv"
    path.write_text(written(rows), "utf-8")
    file = opened(rows)
    assert (file.found["kind"], file.found["over"], file.found["ahead"]) == ("races", 14, 1)
    file.learn("race")
    out, (race,) = said(capsys, any_race.main, str(path)), file.ask("races", {})["races"]
    assert out.rstrip().endswith(race["text"].rstrip())
    for who in race["field"]:
        line = next(ln for ln in out.splitlines() if ln.strip().startswith(who["name"]))
        assert line.split()[2:] == [f"{who['win']:.2%}", f"{who['three']:.2%}", f"{who['out']:.2%}",
                                    f"{who['place']:.1f}"]  # fmt: skip
    assert sum(who["win"] for who in race["field"]) == pytest.approx(1.0)
    assert sum(who["dots"] for who in race["field"]) == 100  # Homepage illustration.


def test_the_hundred_ways_are_the_chances(games):
    file, _ = games
    told = file.ask("game", {"home": "Elm", "away": "Ash"})
    dots, edge = told["dots"], told["edge"]
    assert len(dots) == 100 and dots == sorted(dots)
    assert abs(sum(d > edge for d in dots) - 100 * told["win"]) <= 1
    assert abs(sum(d < -edge for d in dots) - 100 * told["lose"]) <= 1


def test_comparisons_keep_the_original_win_order_and_label_kinds():
    rows = [r | {"club": "Blue" if r["team"] == "Red" else "Red"} for r in races()]
    file = opened(rows)
    job = file.jobs[file.learn("race")]
    (_, field), = job.value.batches[0].fields
    shown = file.ask("races", {})["races"][0]["field"]
    names = [x["name"] for x in shown]
    assert tuple(names) != field.names
    asked = dict(n="0", first=str(names.index("Rider A")))
    result = file.ask("rivals", asked)
    assert result is file.ask("rivals", dict(reversed(asked.items())))
    comparisons = field.rivals("Rider A")
    for name, pair in zip(names, result["rivals"], strict=True):
        if name == "Rider A":
            assert pair is None
        else:
            shared = ["club:Blue", "team:Red"] if name < "Rider D" else []
            assert pair == dict(**comparisons[name]._asdict(), shared=shared)


def test_a_label_that_looks_like_a_question_cannot_retrieve_another_competitions_answer():
    rows = list(csv.DictReader(io.StringIO(csv_of("swimming"))))
    for row in rows:
        row["competition"] = "Pool" if row["competition"].endswith("freestyle") else "Pool&first=0&n=0"
    file = opened(rows)
    for label in file.found["competitions"]:
        file.learn("race", label)
    assert file.ask("rivals", dict(about="Pool", first="0", n="0"))["first"] == 0
    with pytest.raises(Refused, match="event"):
        file.ask("rivals", dict(about="Pool&first=0&n=0"))


# Reading


def test_a_whole_file_is_read_to_the_letter():
    rows = soccer(years=1)
    file = read(written(rows).encode(), "games.csv")
    assert file.rows == list(csv.DictReader(io.StringIO(written(rows))))
    assert file.told == []


def test_a_row_that_cannot_be_read_is_told_with_its_line_and_left_out():
    rows = soccer(years=1)
    rows[3]["date"], rows[5]["home"] = "2022-13-41", ""
    file = read(written(rows).encode(), "games.csv")
    assert [t["lines"] for t in file.told] == [[5], [7]]
    assert len(file.rows) == len(rows) - 2
    assert all(t["said"].endswith(".") for t in file.told)


@pytest.mark.parametrize("raw, needs", [
    (b"", "empty"),
    (b"date,home,away,home_score,away_score\n", "nothing below"),
    (b"a,b\n1,2\n", "column"),
    (b"\x00\x01\x02PK\x03\x04", ""),
    (b"date,home,away,home_score,away_score\nx,A,B,1,2\n", "2026-12-22"),
])  # fmt: skip
def test_a_refusal_is_a_sentence(raw, needs):
    with pytest.raises(Refused) as why:
        read(raw, "x.csv")
    said = str(why.value)
    assert needs in said and said[0].isupper() and said.endswith(".")


def test_other_headings_and_dates_are_read_once_they_are_told():
    rows = [dict(Datum=f"{r['date'][8:]}/{r['date'][5:7]}/{r['date'][:4]}", HomeTeam=r["home"],
                 AwayTeam=r["away"], FTHG=r["home_score"], FTAG=r["away_score"])
            for r in soccer(years=1)]  # fmt: skip
    desk, raw = Desk(), written(rows).replace(",", ";").encode()
    with pytest.raises(Refused) as why:
        desk.open(raw, "other.csv")
    asked = why.value.more
    assert asked["near"] == {"date": "Datum", "home": "HomeTeam", "away": "AwayTeam",
                             "home_score": "FTHG", "away_score": "FTAG"}  # fmt: skip
    with pytest.raises(Refused, match="dates cannot be read") as why:
        desk.again(asked["held"], asked["near"], "")
    way = why.value.more["way"]
    file = desk.again(asked["held"], asked["near"], way)
    assert file.file.rows[0]["date"] == "2022-08-01"
    desk.close()


def table(rows, *heads, sep=","):
    """A file with headings of its own, which need not differ."""
    out = io.StringIO()
    put = csv.writer(out, delimiter=sep, lineterminator="\n")
    put.writerows([heads, *rows])
    return out.getvalue().encode()


def few(many=112, **more):
    """The first games of a league, each with whatever else is given."""
    return [r | more for r in soccer(years=4, cup=False)[:many]]


def test_years_of_two_digits_are_those_that_have_been():
    days = [date(1999, 12, 20) + timedelta(days=i) for i in range(20)]
    rows = [(f"{d:%d/%m/%y}", *("AB" if i % 2 else "BA"), i % 3, 1) for i, d in enumerate(days)]
    raw = table(rows, "date", "home", "away", "home_score", "away_score")
    file = read(raw, "old.csv", way="dmy")
    assert [r["date"] for r in file.rows] == [str(d) for d in days]
    assert "Years written with two digits are read as 1999 to 2000." in file.also


@pytest.mark.parametrize("written_as", ["%d %b %Y", "%b %d, %Y", "%d-%B-%Y", "%Y/%m/%d"])
def test_months_as_words_and_the_year_first_need_no_question(written_as):
    rows = few(20)
    dates = [r["date"] for r in rows]
    rows = [r | {"date": date.fromisoformat(r["date"]).strftime(written_as)} for r in rows]
    file = read(written(rows).encode(), "x.csv")
    assert [r["date"] for r in file.rows] == dates and file.told == []


@pytest.mark.parametrize(
    "day,way",
    [("10/01/2025", "dmy"), ("01/10/25", "mdy"), ("2025/1/10", ""), ("Jan 10 2025", "")],
)
def test_normalizing_a_date_preserves_the_kickoff_and_offset(day, way):
    rows = [(day + " 9:25:43.123-04:00", "A", "B", 1, 2), (day + "T18:15Z", "B", "A", 0, 1)]
    raw = table(rows, "date", "home", "away", "home_score", "away_score")
    file = read(raw, "games.csv", way=way)
    assert [r["date"] for r in file.rows] == [
        "2025-01-10 09:25:43.123-04:00", "2025-01-10T18:15Z"
    ]
    assert not file.told


def test_dates_that_nothing_can_read_are_refused_with_what_to_do():
    with pytest.raises(Refused, match="have that column written as 2026-12-22") as why:
        read(written([r | {"date": "week 12"} for r in few(20)]).encode(), "x.csv")
    assert not why.value.more["sure"]


def test_other_headings_and_dates_are_asked_about_at_once():
    rows = [(f"{r['date'][8:]}/{r['date'][5:7]}/{r['date'][:4]}", r["home"], r["away"],
             r["home_score"], r["away_score"]) for r in few(60)]  # fmt: skip
    desk = Desk()
    with pytest.raises(Refused, match="Is this which is which") as why:
        desk.open(table(rows, "Datum", "Home Team", "Away Team", "FTHG", "FTAG"), "x.csv")
    asked = why.value.more
    assert asked["sure"] and asked["way"] == "dmy" and asked["such"]["Home Team"] == rows[0][1]
    file = desk.again(asked["held"], asked["near"], asked["way"])
    assert file.file.rows[0]["date"] == few(1)[0]["date"]
    desk.close()


def test_a_score_in_one_cell_and_columns_of_the_same_name():
    rows, wanted = few(40), [(r["home_score"], r["away_score"]) for r in few(40)]
    one = [(r["date"], r["home"], r["away"], f"{r['home_score']}-{r['away_score']}") for r in rows]
    two = [(r["date"], r["home"], r["home_score"], r["away"], r["away_score"]) for r in rows]
    for raw in (table(one, "Date", "Home Team", "Away Team", "Result"),
                table(two, "Date", "Home", "Score", "Away", "Score")):  # fmt: skip
        with pytest.raises(Refused) as why:
            read(raw, "x.csv")
        assert why.value.more["sure"]
        file = read(raw, "x.csv", why.value.more["near"], why.value.more["way"])
        assert [(int(r["home_score"]), int(r["away_score"])) for r in file.rows] == wanted


def test_a_quotation_mark_that_is_never_closed_does_not_lose_the_rest():
    lines = written(few(60)).splitlines()
    lines[10] = lines[10].replace("League,", '"League,', 1)
    with pytest.raises(Refused, match="begins on line 11 is not closed"):
        read("\n".join(lines).encode(), "x.csv")
    # One that is closed may hold a comma, a line break and a mark of its own.
    rows = few(20)
    rows[3]["home"] = 'The "Old", of\nAsh'
    assert read(written(rows).encode(), "x.csv").rows[3]["home"] == rows[3]["home"]


def test_columns_that_nothing_reads_are_not_said_to_be_read():
    rows = few(40, Referee="Somebody", HTHG="1", home_shots="3", away_shots="4")
    found = opened(rows).found
    assert found["unused"] == ["Referee", "HTHG"]
    assert found["extra"] == ["home_shots", "away_shots"]


def test_the_dates_told_are_those_of_the_scores():
    rows = soccer(cup=False)
    found = opened(rows).found
    over = [r["date"] for r in rows if r["home_score"] != ""]
    assert (found["from"], found["to"], found["until"]) == (over[0], max(over), rows[-1]["date"])
    assert found["until"] > found["to"]


@pytest.mark.parametrize("column", ["line", "total_line", "home_shots"])
def test_one_cell_that_is_no_number_does_not_stop_the_file(column):
    rows = few(40, line="0.5", total_line="3", home_shots="3", away_shots="4")
    rows[7][column] = "nan"
    file = opened(rows)
    assert len(file.file.rows) == 40
    assert [t["lines"] for t in file.file.told] == [[9]] and column in file.file.told[0]["said"]
    file.learn("who")
    assert file.ask("game", {"home": "Ash", "away": "Elm"})["win"] > 0


@pytest.mark.parametrize("step, later, expected", [
    (1, ("1", "100"), -99),  # A later outlier cannot switch differences to log ratios.
    (10, ("0", "5"), None),  # A log ratio is undefined for either nonpositive rank.
    (10, ("5", "-1"), None),
])
def test_later_fixtures_do_not_change_the_scale_of_known_ranks(step, later, expected):
    rows = []
    for i in range(50):
        a, b = 1 + step * (i % 10), 1 + step * (9 - i % 10)
        rows.append(dict(date=str(date(2025, 1, 1) + timedelta(days=i)), home="A", away="B",
                         home_score=int(a < b), away_score=int(a > b),
                         home_known_rank=a, away_known_rank=b))  # fmt: skip
    first = dict(date="2025-02-20", home="A", away="B", home_score="", away_score="",
                 home_known_rank="5", away_known_rank="10")  # fmt: skip
    second = first | dict(date="2025-02-21", home_known_rank=later[0], away_known_rank=later[1])
    before, after = opened([*rows, first]), opened([*rows, first, second])
    for file in (before, after):
        file.learn("who")
    assert before.ask("one", {"n": "0"})["win"] == after.ask("one", {"n": "0"})["win"]
    one, two = any_sport.split(after.file.rows).ahead
    assert one.factors["rank"] == pytest.approx(-5 if step == 1 else log(0.5))
    assert two.factors == ({} if expected is None else {"rank": expected})


# What an answer says of itself


def test_under_twenty_games_every_answer_says_that_it_is_rough():
    few_, many = (opened(few(n)) for n in (12, 20))
    for file, rough in ((few_, 12), (many, None)):
        file.learn("who")
        for what, asked in (("game", {"home": "Ash", "away": "Elm"}), ("sides", {})):
            assert file.ask(what, asked)["rough"] == rough


def test_other_competitions_do_not_hide_a_short_history(tmp_path, capsys):
    rows = few(24)
    for i, r in enumerate(rows[:4]):
        r.update(competition="Cup", home="Ash", away="Elm", home_score=i, away_score=1)
    rows[4].update(home="League only", home_score=1.5)
    fixture = dict(competition="Cup", date="2022-12-01", away="Ash", home_score="", away_score="")
    rows.append(rows[4] | fixture)
    path = tmp_path / "mixed.csv"
    path.write_text(written(rows), "utf-8")
    file = opened(rows)
    assert file.found["over"] == 24
    file.learn("who", "Cup")
    cup = {"about": "Cup"}
    # The counts are of the Cup. A side known only from the League can still play in it.
    game = file.ask("game", cup | {"home": "League only", "away": "Ash"})
    assert game["whole"] and game["margin"]
    out = said(capsys, any_sport.main, path, "League only", "Ash", "Cup")
    assert out.endswith(game["text"] + "\n")
    assert "4 games in Cup, 1 setting tried" in out
    assert file.working()["notes"]["who|Cup"][0] == "4 games in Cup, 1 setting tried."
    sides = file.ask("sides", cup)
    assert {s["name"]: s["games"] for s in sides["sides"]} == {"Ash": 4, "Elm": 4}
    for told in (game, sides, file.ask("coming", cup), file.ask("one", cup | {"n": "0"})):
        assert told["rough"] == 4
        json.dumps(told, allow_nan=False)
    file.learn("who", "League")
    assert file.ask("sides", {"about": "League"})["rough"] is None
    # Only the Cup has games to come, so the season chooses it even without a name.
    file.learn("rest")
    season = file.ask("season", {})
    assert season["past"] == season["rough"] == 4
    assert season["text"].startswith("4 games past, 1 to come")
    assert said(capsys, any_season.main, path).endswith(season["text"] + "\n")


def test_no_step_is_likelier_than_to_win_at_all():
    rng = random.Random(3)
    gaps = [0 if rng.random() < 0.7 else rng.randint(-150, 150) for _ in range(200)]
    rows = [dict(date=str(date(2024, 1, 1) + timedelta(days=i)), home=a, away=b,
                 home_score=300 + gap, away_score=300)
            for i, gap in enumerate(gaps) for a, b in [rng.sample("ABCDEF", 2)]]  # fmt: skip
    file = opened(rows)
    file.learn("who")
    told = file.ask("game", {"home": "A", "away": "B"})
    assert told["level"] > 0.4
    for side, most in (("home", told["win"]), ("away", told["lose"])):
        chances = [s[side] for s in told["steps"]]
        assert chances and chances[0] <= most and chances == sorted(chances, reverse=True)


def test_margins_of_small_numbers_have_their_dots_on_the_right_side():
    rng = random.Random(5)
    rows = [dict(date=str(date(2024, 1, 1) + timedelta(days=i)), home=a, away=b,
                 home_score=round(1 + rng.gauss(0.002, 0.01), 4), away_score=1)
            for i in range(200) for a, b in [rng.sample("ABCDEF", 2)]]  # fmt: skip
    file = opened(rows)
    file.learn("who")
    told = file.ask("game", {"home": "A", "away": "B"})
    dots, edge = told["dots"], told["edge"]
    assert abs(sum(d > edge for d in dots) - 100 * told["win"]) <= 1
    assert abs(sum(d < -edge for d in dots) - 100 * told["lose"]) <= 1
    assert len(set(dots)) > 60 and told["digits"] >= 3


def test_the_latest_league_is_taken_by_date_even_in_a_newest_first_file():
    rows = [
        dict(date="2025-01-02", competition="Cup", home="Birch", away="Ash",
             home_league="First", away_league="First", home_score="1", away_score="0"),
        dict(date="2024-07-01", competition="Cup", home="Ash", away="Elm",
             home_league="Second", away_league="Second", home_score="2", away_score="1"),
    ]  # fmt: skip
    for order in (rows, rows[::-1]):
        file = opened(order)
        file.learn("who", "Cup")
        model = file.jobs["who|Cup"].value
        game = any_sport.ask(model.past, model.found, "Ash", "Elm", "Cup")
        assert game.home == {"team:Ash": 1.0, "league:First": 1.0}
        assert game.away == {"team:Elm": 1.0, "league:Second": 1.0}


def test_leagues_of_the_sides_do_not_stop_a_question_about_no_competition():
    league = {s: "North" if s < "D" else "South" for s in "Ash Birch Cedar Dogwood Elm Fir".split()}
    rows = [r | dict(home_league=league[r["home"]], away_league=league[r["away"]])
            for r in soccer()]  # fmt: skip
    plain, file = opened(soccer()), opened(rows)
    for some in (plain, file):
        some.learn("who")
    asked = {"home": "Ash", "away": "Elm"}
    assert file.ask("game", asked)["text"] == plain.ask("game", asked)["text"]
    assert any("Which league" in n for n in file.jobs["who"].value.notes)


def test_what_is_played_on_is_said_to_make_no_difference_where_it_makes_none():
    rows = list(csv.DictReader(io.StringIO(csv_of("league"))))
    rng = random.Random(1)  # One of those by which it is left out.
    file = opened([r | {"on": rng.choice(["clay", "grass"])} for r in rows])
    file.learn("who")
    asked = {"home": rows[0]["home"], "away": rows[0]["away"]}
    told, plain = file.ask("game", asked | {"on": "clay"}), file.ask("game", asked)
    assert not told["ground"] and told["win"] == plain["win"]
    assert any(n.startswith("What they play on is left out") for n in file.jobs["who"].value.notes)


def test_a_side_with_no_score_yet_is_said_to_be_that():
    rows = soccer(cup=False)
    rows[-1]["away"] = "Newcomer"
    file = opened(rows)
    file.learn("who")
    with pytest.raises(Refused, match="Newcomer has no game with a score yet"):
        file.ask("game", {"home": "Ash", "away": "Newcomer"})
    with pytest.raises(Refused, match="Not in the file: Nobody"):
        file.ask("game", {"home": "Ash", "away": "Nobody"})


def test_games_that_name_no_competition_are_counted():
    rows = [r | {"competition": ""} if i % 4 == 0 else r for i, r in enumerate(soccer(cup=False))]
    found = opened(rows).found
    assert found["unnamed"] == sum(r["home_score"] == r["competition"] == "" for r in rows) > 0


def test_outer_spaces_are_reported_with_the_original_spelling_and_line():
    rows = few(60)
    name = rows[9]["home"]
    rows[9]["home"] += " "
    file = opened(rows)
    (notice,) = [n for n in file.found["also"] if "spaces" in n]
    assert f"'{name} '" in notice and f"'{name}'" in notice and "line 11" in notice
    assert file.file.rows[9]["home"] == name
    assert file.found["sides"] == 6


def test_three_games_on_one_day_are_told_in_words_for_who_made_the_file():
    rows = few(60)
    for r in rows[:6]:
        r["date"] = rows[0]["date"]
    said = " ".join(t["said"] for t in work_of(rows))
    assert "three games or more on one day" in said and "`" not in said


def work_of(rows):
    return opened(rows).jobs["look"].value


@pytest.mark.parametrize("points", ["inf-0-0", "nan-1-0", "1e999-0-0"])
def test_points_that_are_no_numbers_are_refused(league, points):
    file, _ = league
    file.learn("rest")
    with pytest.raises(Refused, match="ordinary numbers"):
        file.ask("season", {"points": points})


def test_a_file_with_nothing_to_learn_from_is_refused_with_what_to_do():
    rows = [r | dict(home_score="", away_score="") for r in soccer(years=1)]
    file = Opened(read(written(rows).encode(), "ahead.csv"), run=Job)
    file.learn("who")
    job = file.jobs["who"].wait(60)
    assert job.state == "refused" and job.said.endswith(".")
    with pytest.raises(Needed):
        file.ask("game", {"home": "Ash", "away": "Elm"})
    file.close()


def test_work_can_be_stopped_and_begun_again():
    file = Opened(read(csv_of("league").encode(), "league.csv"), run=Job)
    file.learn("who")
    file.stop("who")
    job = file.jobs["who"].wait(30)
    assert job.state == "stopped" and not job._process or not job._process.is_alive()
    file.learn("who")
    assert file.jobs["who"] is not job
    file.close()


@pytest.mark.parametrize("when", ["progress", "result", "refusal"])
def test_a_worker_ends_quietly_when_the_page_has_closed(monkeypatch, capsys, when):
    receiver, sender = Pipe(duplex=False)
    receiver.close()
    finished = []

    def work(tell):
        if when == "progress":
            tell("Learning")
        if when == "refusal":
            raise ValueError("No games")
        finished.append(True)
        return 42

    monkeypatch.setitem(WORK, "test", work)
    _run(sender, "test", ())
    assert sender.closed
    assert bool(finished) == (when == "result")
    assert capsys.readouterr().err == ""


def test_a_broken_pipe_inside_the_forecaster_still_reports_a_failure(monkeypatch, capsys):
    def work(tell):
        raise BrokenPipeError("inside the model")

    monkeypatch.setitem(WORK, "test", work)
    receiver, sender = Pipe(duplex=False)
    with receiver:
        _run(sender, "test", ())
        kind, message = receiver.recv()
    assert kind == "refused" and "inside the model" in message
    assert "BrokenPipeError" in capsys.readouterr().err


# Over a real socket


@pytest.fixture(scope="module")
def server():
    with Server(Desk(), 0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield server
        server.shutdown()


def send(server, method, path, body=None, **headers):
    port = server.server_address[1]
    line = http.client.HTTPConnection("127.0.0.1", port, timeout=90)
    headers = {k.replace("_", "-"): v for k, v in headers.items() if v is not None}
    if method == "POST":
        headers = {"X-StatsEye": "1", **headers}
    line.request(method, path, body, headers)
    got = line.getresponse()
    raw = got.read()
    line.close()
    return got, raw


def ask(server, method, path, body=None, **headers):
    got, raw = send(server, method, path, body, **headers)
    return got.status, json.loads(raw)


def learned(server, file, what="who"):
    assert ask(server, "POST", f"/api/learn?file={file}&what={what}")[0] == 200
    server.desk.of(file).jobs[what].wait(90)


def test_practice_uses_the_same_files_as_the_command_line(server):
    examples = Path(__file__).resolve().parents[1] / "examples"
    status, files = ask(server, "GET", "/api/practice?name=ignored")
    assert status == 200
    assert files == {
        "fixtures": (examples / "adaptive.csv").read_text("utf-8"),
        "results": (examples / "adaptive-results.csv").read_text("utf-8"),
    }


def test_it_listens_on_this_computer_alone(server):
    assert server.server_address[0] == "127.0.0.1"


@pytest.mark.parametrize("path", ["/", "/app.js", "/api/start", "/api/practice", "/league.csv"])
def test_only_who_names_this_computer_is_answered(server, path):
    port = server.server_address[1]
    assert send(server, "GET", path)[0].status == 200
    for headers in (
        {"Host": "evil.example"},
        {"Host": f"evil.example:{port}"},
        {"Host": "127.0.0.1"},
        {"Origin": "http://evil.example"},
        {"Origin": "null"},
        {"Origin": f"http://127.0.0.1:{port + 1}"},
    ):
        assert send(server, "GET", path, **headers)[0].status == 403, headers
    if path != "/":
        assert send(server, "GET", path, Sec_Fetch_Site="cross-site")[0].status == 403


def test_nothing_is_begun_by_a_page_from_elsewhere(server):
    before = len(server.desk.files)
    path = "/api/sample?name=league"
    for headers in ({"X-StatsEye": "0"}, {"Origin": "http://evil.example"},
                    {"Sec-Fetch-Site": "cross-site"}, {"Host": "evil.example"}):  # fmt: skip
        assert ask(server, "POST", path, **headers)[0] == 403
    for path in ("/api/explore", "/api/learn", "/api/open"):
        assert ask(server, "POST", path, **{"X-StatsEye": "no"})[0] == 403
    assert len(server.desk.files) == before
    assert server.beside.state == "off"
    # A form of another page can only be read, never sent.
    assert ask(server, "GET", "/api/sample?name=league")[0] == 404


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_duplicate_result_cannot_reach_a_forecast_and_can_be_corrected(server):
    from playwright.sync_api import sync_playwright

    header = "date,home,away,home_score,away_score,game_id\n"
    game = "2025-09-01,Ashwick,Firth,2,1,"
    fixture = "2025-09-06,Ashwick,Laurel,,,\n"
    with sync_playwright() as playwright:
        chrome = shutil.which(os.environ["STATSEYE_BROWSER"])
        browser = playwright.chromium.launch(executable_path=chrome)
        page = browser.new_page(viewport={"width": 320, "height": 760})
        page.goto(server.address)

        def upload(first, second):
            raw = f"{header}{game}{first}\n{game}{second}\n{fixture}"
            page.locator("input[type=file]").set_input_files(
                {"name": "games.csv", "mimeType": "text/csv", "buffer": raw.encode()}
            )

        upload("", "")
        page.locator("main").get_by_text("Duplicate result on lines 2 and 3").wait_for()
        assert "distinct game_id" in page.locator("main").inner_text()
        assert not page.get_by_role("tab").count()
        assert page.evaluate("document.documentElement.scrollWidth") <= 320
        upload("first", "second")
        page.get_by_role("tab", name="Adaptive league").click()
        page.get_by_role("tabpanel").get_by_text("new to these results", exact=True).wait_for()
        assert "2 games with a score" in page.locator(".head").inner_text()
        browser.close()


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_choose_fastest_time_for_two_custom_result_columns(server):
    from playwright.sync_api import sync_playwright

    raw = csv_of("climbing").replace("home_elapsed,away_elapsed", "Lane A,Lane B")
    with sync_playwright() as playwright:
        chrome = shutil.which(os.environ["STATSEYE_BROWSER"])
        assert chrome
        browser = playwright.chromium.launch(executable_path=chrome)
        page = browser.new_page(viewport={"width": 320, "height": 760})
        page.goto(server.address)
        page.locator("input[type=file]").set_input_files(
            {"name": "climbs.csv", "mimeType": "text/csv", "buffer": raw.encode()}
        )
        page.get_by_label("home_score", exact=True).select_option("Lane A")
        page.get_by_label("away_score", exact=True).select_option("Lane B")
        rule = page.get_by_label("How to compare results")
        assert rule.input_value() == ""
        page.get_by_role("button", name="Read it so").press("Enter")
        assert rule.evaluate("e => e === document.activeElement")
        rule.select_option("elapsed")
        page.get_by_role("button", name="Read it so").press("Enter")
        page.get_by_text("Check how a match was scored").press("Enter")
        assert "Emma Rill won" in page.locator(".head").inner_text()
        table = page.get_by_role("table", name="Match results")
        assert "7.852" in table.inner_text() and "8.026" in table.inner_text()
        page.get_by_role("tab", name="Games to come").click()
        panel = page.get_by_role("tabpanel")
        panel.get_by_role("columnheader", name="First side wins").wait_for()
        assert "All matches are on neutral ground" in panel.inner_text()
        with page.expect_download() as action:
            panel.get_by_role("button", name="Download CSV").click()
        with action.value.path().open(encoding="utf-8-sig") as source:
            games = list(csv.DictReader(source))
        assert len(games) == 3 and all(not r["margin to expect"] for r in games)
        assert all(r["neutral"] == "1" for r in games)
        page.get_by_role("tab", name="Check forecasts").click()
        panel.get_by_role("button", name="Run check").press("Enter")
        panel.get_by_text("36 games checked").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth") <= 320
        browser.close()


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_choose_which_way_to_rank_an_unfamiliar_score_column(server):
    from playwright.sync_api import sync_playwright

    # The string "Points" alone cannot tell us if these are goals or penalties.
    data = csv_of("archery").replace("high_score", "Points").encode()
    with sync_playwright() as playwright:
        chrome = shutil.which(os.environ["STATSEYE_BROWSER"])
        assert chrome
        browser = playwright.chromium.launch(executable_path=chrome)
        page = browser.new_page(viewport={"width": 320, "height": 750})
        page.goto(server.address)
        page.locator("input[type=file]").set_input_files(
            {"name": "totals.csv", "mimeType": "text/csv", "buffer": data}
        )
        result = page.get_by_label("Result column")
        rule = page.get_by_label("How to rank results")
        assert result.input_value() == "Points"
        assert rule.input_value() == ""
        submit = page.get_by_role("button", name="Read it so")
        submit.press("Enter")
        assert rule.evaluate("e => e === document.activeElement")
        assert page.evaluate("document.documentElement.scrollWidth") <= 320
        rule.select_option("high_score")
        submit.press("Enter")
        page.get_by_role("heading", name="Round 31").wait_for()
        assert "Highest score wins" in page.locator(".head").inner_text()
        page.get_by_role("tab", name="Events").press("End")
        page.get_by_role("button", name="Run check").press("Enter")
        page.get_by_role("tabpanel").get_by_text("20 events checked").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth") <= 320
        browser.close()


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_changing_the_field_keeps_the_tab_and_does_not_pool_short_histories(server):
    from playwright.sync_api import sync_playwright

    rows = list(csv.DictReader(io.StringIO(csv_of("swimming"))))
    short = [
        dict(r, competition="Medley & relay")
        for r in rows
        if r["competition"] == "100 m freestyle" and r["race"] in ("Meet 1", "Meet 2")
    ]
    data = written(rows + short).encode()
    with sync_playwright() as playwright:
        chrome = shutil.which(os.environ["STATSEYE_BROWSER"])
        assert chrome
        browser = playwright.chromium.launch(executable_path=chrome)
        page = browser.new_page(viewport={"width": 360, "height": 800})
        page.goto(server.address)
        page.locator("input[type=file]").set_input_files(
            {"name": "pool.csv", "mimeType": "text/csv", "buffer": data}
        )
        picker = page.get_by_role("combobox", name="Competition")
        picker.select_option("Medley & relay")
        panel = page.get_by_role("tabpanel")
        panel.get_by_text("Add 8 more completed events in Medley & relay").wait_for()
        page.get_by_role("tab", name="Events").press("End")
        assert "another result on a later date" in panel.inner_text()
        picker.select_option("100 m backstroke")
        run = panel.get_by_role("button", name="Run check")
        run.press("Enter")
        picker.select_option("100 m freestyle")
        run.press("Enter")
        panel.get_by_text("100 m freestyle · 14 events checked").wait_for()
        picker.select_option("100 m backstroke")
        panel.get_by_text("100 m backstroke · 10 events checked").wait_for()
        assert not panel.get_by_text("100 m freestyle").count()
        assert page.evaluate("document.documentElement.scrollWidth") <= 360
        browser.close()


def test_what_is_too_large_is_not_read(server):
    status, told = ask(server, "POST", "/api/open?name=x.csv", b"", Content_Length=str(LARGEST + 1))
    assert status == 413 and "16 MB" in told["refused"]


def test_no_path_from_a_request_is_opened(server):
    for path in ("/../../../etc/passwd", "/%2e%2e/%2e%2e/etc/passwd", "/read.py", "/page/app.js",
                 "/etc/passwd.csv", "/../samples.py", "//etc/passwd"):  # fmt: skip
        status, told = ask(server, "GET", path)
        assert (status, told) == (404, {"refused": "There is nothing here."}), path


def test_the_page_may_load_nothing_from_elsewhere(server):
    got, raw = send(server, "GET", "/")
    policy = got.headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy and "unsafe" not in policy and "http" not in policy
    text = raw.decode()
    assert not re.search(r"<script(?![^>]*\bsrc=)|<style|\son\w+=|\sstyle=", text)
    for name, text in page_files().items():
        links = [x for x in re.findall(r"https?://[^\s\"'`)]+", text) if "www.w3.org" not in x]
        assert not links, name
        assert "innerHTML" not in text and "eval(" not in text, name
        assert not re.search(r"""(src|href)=["']/""", text), name


def test_a_file_is_opened_learned_from_and_asked_of(server, capsys, tmp_path):
    rows = [r | {k: HOSTILE["Ash Elm Fir".split().index(r[k])] for k in ("home", "away")
                 if r[k] in ("Ash", "Elm", "Fir")} for r in soccer(cup=False)]  # fmt: skip
    raw = written(rows).encode()
    status, told = ask(server, "POST", "/api/open?" + urlencode({"name": HOSTILE[0]}), raw)
    assert status == 200 and told["found"]["name"] == HOSTILE[0]
    # Names go to the page as they are, in JSON, and the page puts them in as text alone.
    assert set(HOSTILE) < set(told["names"])
    file = told["file"]
    asked = urlencode(dict(file=file, home=HOSTILE[0], away=HOSTILE[1]))
    status, needs = ask(server, "GET", f"/api/ask/game?{asked}")
    assert status == 202 and needs["needs"] == "who"
    learned(server, file)
    got, answered = send(server, "GET", f"/api/ask/game?{asked}")
    assert got.status == 200 and got.headers["Content-Type"].startswith("application/json")
    assert got.headers["X-Content-Type-Options"] == "nosniff"
    path = tmp_path / "h.csv"
    path.write_bytes(raw)
    out = said(capsys, any_sport.main, str(path), HOSTILE[0], HOSTILE[1])
    assert out.endswith(json.loads(answered)["text"] + "\n")

    for more, needs in (({"home": "Nobody"}, "Nobody"), ({"odd": "1"}, "odd")):
        asked = urlencode(dict(file=file, home=HOSTILE[0], away=HOSTILE[1]) | more)
        status, told = ask(server, "GET", f"/api/ask/game?{asked}")
        assert status == 422 and needs in told["refused"]
    status, told = ask(server, "GET", "/api/file?file=0")
    assert status == 422 and "no longer open" in told["refused"]


def test_a_history_check_is_requested_once_per_competition(server):
    raw = written(soccer(years=5)).encode()
    status, opened = ask(server, "POST", "/api/open?name=scores.csv", raw)
    assert status == 200
    file = opened["file"]
    page = f"/api/ask/history?file={file}"
    start = f"/api/learn?file={file}&what=history&about=League"
    key = "history|League"
    assert ask(server, "GET", page + "&about=League") == (202, {"needs": key, "job": None})
    jobs = server.desk.of(file).jobs
    assert set(jobs) == {"look"}
    assert ask(server, "POST", start) == (200, {"key": key})
    job = jobs[key].wait(90)
    assert job.state == "done", job.said
    status, result = ask(server, "GET", page + "&about=League")
    assert status == 200 and result["kind"] == "history" and result["scored"] > 0
    assert ask(server, "POST", start) == (200, {"key": key})
    assert jobs[key] is job
    assert ask(server, "GET", page + "&about=League") == (200, result)
    assert ask(server, "GET", page + "&about=Cup") == (202, {"needs": "history|Cup", "job": None})
    assert ask(server, "GET", page) == (202, {"needs": "history", "job": None})


def test_a_history_check_scores_the_race_sample(server):
    file = ask(server, "POST", "/api/sample?name=races")[1]["file"]
    page = f"/api/ask/history?file={file}"
    assert ask(server, "GET", page) == (202, {"needs": "history", "job": None})
    learned(server, file, "history")
    status, result = ask(server, "GET", page)
    assert status == 200 and result["kind"] == "race_history"
    assert (result["warmup"], result["scored"], result["entries"]) == (10, 50, 700)
    assert sum(b["n"] for b in result["calibration"]["winner"]) == 700


def test_comparisons_use_the_same_field_job_and_validate_both_indices(server):
    file = ask(server, "POST", "/api/open?name=field.csv", written(list(races())).encode())[1]["file"]
    page = f"/api/ask/rivals?file={file}"
    assert ask(server, "GET", page + "&n=0&first=1") == (202, {"needs": "race", "job": None})
    learned(server, file, "race")
    job = server.desk.of(file).jobs["race"]
    status, result = ask(server, "GET", page + "&n=0&first=1")
    assert status == 200 and result == job.value.rivals(0, 1)
    assert set(server.desk.of(file).jobs) == {"look", "race"}
    for bad in ("", "-1", "7", "1.5", "0" * 100):
        for key in ("n", "first"):
            query = urlencode({"n": "0", "first": "0", key: bad})
            assert ask(server, "GET", page + "&" + query)[0] == 422


def test_field_jobs_require_a_selection_and_cache_only_that_history():
    file = Opened(read(csv_of("swimming").encode()), run=Now)
    for task, question in (("race", "races"), ("history", "history")):
        with pytest.raises(Refused, match="Choose one competition"):
            file.learn(task)
        with pytest.raises(Refused, match="Choose one competition"):
            file.ask(question, {})
        with pytest.raises(Refused, match="no competition"):
            file.learn(task, "Relay")
    assert set(file.jobs) == {"look"}
    back, free = file.found["competitions"]
    for label in (back, free):
        own = [r for r in file.file.rows if r["competition"] == label]
        plain = [{k: v for k, v in r.items() if k != "competition"} for r in own]
        single = Opened(read(written(plain).encode()), run=Now)
        for task, question in (("race", "races"), ("history", "history")):
            single.learn(task)
            key = file.learn(task, label)
            job = file.jobs[key]
            assert file.ask(question, {"about": label}) == single.ask(question, {})
            if question == "races":
                pair = {"n": "0", "first": "2"}
                assert file.ask("rivals", pair | {"about": label}) == single.ask("rivals", pair)
            assert file.jobs[file.learn(task, label)] is job
        assert len(file.working()["notes"][f"race|{label}"]) > 0
    assert file.ask("history", {"about": back})["scored"] == 10
    assert file.ask("history", {"about": free})["scored"] == 14


def test_a_short_competition_cannot_hide_warnings_for_another():
    rows = list(csv.DictReader(io.StringIO(csv_of("swimming"))))
    for r in rows:
        if r["competition"] == "100 m freestyle":
            r["name"] = r["name"].upper()
        elif r["race"] == "Meet 5":
            r["name"] = r["name"].lower()
    rows = [
        r for r in rows if r["competition"] == "100 m backstroke" or r["race"] == "Meet 5"
    ]
    file = Opened(read(written(rows).encode()), run=Now)
    warnings = file.working()["doubts"]
    assert len(warnings) == 8
    assert all(issue["competition"] == "100 m backstroke" for issue in warnings)
    assert {issue["lines"][0] for issue in warnings} == set(range(2, 10))


def explored(server, file, **more):
    """A file's own season, opened in the season application from the page."""
    asked = urlencode({"file": file, **more})
    status, told = ask(server, "POST", f"/api/explore?{asked}")
    until = monotonic() + 90
    while told.get("state") == "starting" and monotonic() < until:
        sleep(0.1)
        status, told = ask(server, "GET", f"/api/explore?file={file}")
    return status, told


def test_a_late_exit_cannot_mark_the_next_season_as_failed(monkeypatch):
    from statseye.gui import beside

    followers = []

    class Delayed(threading.Thread):
        def start(self):
            followers.append(self.run)

    old = Mock(stdout=())
    old.poll.return_value = None

    def launch(*args, **kwargs):
        if not followers:
            return old
        # The old follower handles EOF while the replacement is still being spawned.
        followers.pop()()
        return Mock()

    monkeypatch.setattr(beside, "Thread", Delayed)
    monkeypatch.setattr(beside.subprocess, "Popen", launch)
    app = beside.Beside()
    app.start()
    app.start({"points": "2-1-0"})
    assert app.told() == {"state": "starting", "address": None, "said": ""}


def test_a_file_s_own_season_opens_beside_the_page(server, tmp_path):
    rows = [r | {k: HOSTILE[0] for k in ("home", "away") if r[k] == "Ash"}
            for r in soccer(cup=False)]  # fmt: skip
    file = ask(server, "POST", "/api/open?name=mine.csv", written(rows).encode())[1]["file"]
    status, told = explored(server, file, points="3-1-0")
    assert (status, told["state"]) == (200, "open"), told
    port = int(told["address"].rsplit(":", 1)[1].strip("/"))

    def get(path, **headers):
        line = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        line.request("GET", path, headers=headers)
        got = line.getresponse()
        raw = got.read().decode()
        line.close()
        return got.status, raw

    status, raw = get("/api/explore")
    assert status == 200 and "Birch" in raw and json.dumps(HOSTILE[0])[1:-1] in raw
    assert get("/", Host="evil.example")[0] == 403
    # Its rows went through a pipe: they are in no file, and not among what a process was given.
    process = server.mine._process
    assert process.args[-1] == "own" and not any("Birch" in x for x in process.args)
    if Path(f"/proc/{process.pid}/fd").exists():
        held = [os.readlink(x) for x in Path(f"/proc/{process.pid}/fd").iterdir()
                if int(x.name) > 2]  # fmt: skip
        assert not [x for x in held if "tmp" in x or "etilqs" in x]
    # Asked again it is the same one, and with other points another in its place.
    assert explored(server, file, points="3-1-0")[1]["address"] == told["address"]
    assert server.mine._process is process
    assert explored(server, file, points="2-1-0")[1]["state"] == "open"
    assert process.poll() is not None
    assert ask(server, "GET", "/api/explore?file=another")[1]["state"] == "off"
    assert server.beside.state == "off"
    server.mine.close()


def test_a_file_with_no_season_to_show_says_why_and_nothing_is_begun(server):
    before = server.mine._process
    file = ask(server, "POST", "/api/open?name=few.csv", written(few()).encode())[1]["file"]
    for more, says in (({"points": "none"}, "points"), ({"season": "1901"}, "no season 1901")):
        status, told = explored(server, file, **more)
        assert status == 422 and says in told["refused"].lower(), told
        assert told["refused"][0].isupper() and told["refused"].endswith(".")
    raw = written(list(races())).encode()
    file = ask(server, "POST", "/api/open?name=races.csv", raw)[1]["file"]
    assert "races" in explored(server, file)[1]["refused"]
    assert explored(server, "0")[0] == 422
    path = f"/api/explore?file={file}"
    assert ask(server, "POST", path, Origin="http://evil.example")[0] == 403
    assert server.mine._process is before


def test_a_season_over_new_year_without_a_season_column_is_not_cut_in_two(server):
    rows = [{k: v for k, v in r.items() if k != "season"}
            | {"date": str(date.fromisoformat(r["date"]) + timedelta(days=70))}
            for r in soccer(cup=False)]  # fmt: skip
    file = ask(server, "POST", "/api/open?name=y.csv", written(rows).encode())[1]["file"]
    status, told = explored(server, file, season="")
    assert status == 422 and "no column season" in told["refused"], told
    # The page names no season of its own accord.
    page = page_files()
    assert "season: f.seasons[0] }" not in str(page)


def test_a_season_whose_page_has_gone_ends_without_a_word(monkeypatch, capsys):
    from statseye.gui import beside

    for line in ("", '{"rows": ['):
        monkeypatch.setattr(sys, "stdin", io.StringIO(line))
        assert beside.main(["own"]) == 0
    assert capsys.readouterr() == ("", "")


# A recording, and the command


@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    folder = tmp_path_factory.mktemp("demo") / "in" / "it"
    return folder, record_demo.write(folder), record_demo.load(folder)


def test_game_answers_round_trip_with_their_own_columns_and_precision(tmp_path, monkeypatch):
    game = dict(kind="game", home="Ash", away="Elm", win=1 / 3, level=None, appearances=[0, 7])
    answers = {
        "game?away=Elm&home=Ash": game | dict(edge=0),
        "game?away=Ash&home=Elm": game | dict(home="Elm", away="Ash", win=2 / 3, edge=False),
        "one?n=0": game | dict(n=0, through="2025-04-01", prior=20, edge=0),
        "coming": dict(kind="coming", games=[]),
        "rivals?first=0": dict(
            kind="rivals", first=0,
            rivals=[None, dict(ahead=1/3, shared=[]), dict(shared=["A"], ahead=2/3)],
        ),
        "rivals?first=1": dict(
            kind="rivals", first=1, rivals=[dict(ahead=0), None, dict(behind=0)]
        ),
    }
    data = dict(files={
        "league": dict(answers=answers),
        "singles": dict(answers={"game": game, "one": game | dict(n=1)}),
    })
    monkeypatch.setattr(record_demo, "record", lambda: json.loads(json.dumps(data)))
    record_demo.write(tmp_path)
    restored = record_demo.load(tmp_path)
    assert restored == data
    assert restored["files"]["league"]["answers"]["game?away=Ash&home=Elm"]["edge"] is False


def test_a_recording_holds_an_answer_to_all_that_the_page_can_ask(recorded):
    folder, sizes, told = recorded
    assert sum(sizes.values()) < 1_550_000
    assert {p.name for p in folder.iterdir()} == set(sizes)
    assert set(told["files"]) == set(SAMPLES) == {s["id"] for s in told["start"]["samples"]}
    for name, held in told["files"].items():
        assert held["file"]["file"] == held["file"]["sample"] == name
        found, names, answers = held["file"]["found"], held["file"]["names"], held["answers"]
        assert all(job["state"] == "done" for job in held["work"]["jobs"].values())
        if found["kind"] == "races":
            wanted = set()
            for label in found.get("competitions") or [""]:
                races = key_of("races", {"about": label})
                wanted.update((races, key_of("history", {"about": label})))
                for n, event in enumerate(answers[races]["races"]):
                    for first in range(len(event["field"])):
                        key = key_of("rivals", dict(about=label, n=str(n), first=str(first)))
                        wanted.add(key)
                        assert answers[key]["first"] == first
                        assert answers[key]["rivals"][first] is None
            assert set(answers) == wanted
            continue
        wanted = {"sides", "history"} | {
            key_of("game", dict(home=a, away=b, neutral=n))
            for a in names for b in names if a != b for n in ("", "1")}  # fmt: skip
        if found["ahead"]:
            wanted |= {"coming"} | {f"one?n={n}" for n in range(found["ahead"])}
            wanted |= {f"season?points={p}" for p in record_demo.POINTS}
        assert set(answers) == wanted
        # A sample asks for nothing that a recording does not offer.
        assert not found["competitions"] and not found["on"] and not found["long"]


def test_singles_has_only_winners_on_neutral_ground(recorded):
    folder, _, told = recorded
    sample = told["files"]["singles"]
    players = sample["file"]["names"]
    rows = read((folder / "singles.csv").read_bytes()).rows
    assert len(players) == 8
    assert all(r["neutral"] == "1" and {r["home_score"], r["away_score"]} == {"0", "1"}
               for r in rows)  # fmt: skip
    assert Counter((r["home"], r["away"]) for r in rows) == {
        (a, b): 2 for a in players for b in players if a != b
    }
    assert sample["file"]["found"]["neutral"] and not sample["file"]["found"]["ahead"]
    assert sample["answers"]["history"]["scored"] == len(rows) - 20
    for key, game in sample["answers"].items():
        if key.startswith("game?"):
            assert game["level"] is None and not game["margin"] and game["total"] is None
            assert game["win"] + game["lose"] == pytest.approx(1)


def test_golf_shares_credit_between_tied_picks_and_joint_winners(recorded):
    _, _, told = recorded
    sample = told["files"]["golf"]
    found = sample["file"]["found"]
    assert found["ranked_by"] == "low_score"
    assert (found["sides"], found["over"], found["ahead"]) == (8, 18, 1)
    (next_round,) = sample["answers"]["races"]["races"]
    assert next_round["title"] == "Round 19" and len(next_round["field"]) == 4

    result = sample["answers"]["history"]
    assert (result["warmup"], result["scored"], result["shared_wins"]) == (10, 8, 2)
    first, second = result["events"][:2]
    assert first["picks"] == [0, 1, 2, 3] and first["credit"] == [0.5, 0.5, 0, 0]
    # Eden and Flo are still tied at the top, but only Eden shares the win with Gus.
    assert [second["names"][i] for i in second["picks"]] == ["Eden Gale", "Flo Hart"]
    assert second["credit"] == [0.5, 0, 0.5, 0]
    for event in (first, second):
        credit = sum(event["credit"][i] for i in event["picks"]) / len(event["picks"])
        assert credit == 0.25
    groups = result["pick_groups"]
    assert groups["tied"]["n"] == 2 and groups["tied"]["observed"] == 0.5
    assert groups["single"]["n"] == 6


@pytest.mark.parametrize("name", list(SAMPLES))
def test_a_recording_has_the_same_history_check_as_the_page(recorded, name):
    folder, _, told = recorded
    path = folder / f"{name}.csv"
    file = Opened(read(path.read_bytes(), path.name), run=Now)
    for label in file.found.get("by_competition") or [""]:
        file.learn("history", label)
        asked = {"about": label}
        result = told["files"][name]["answers"][key_of("history", asked)]
        assert result["scored"] > 0
        assert result == record_demo._short(file.ask("history", asked))


def test_a_recording_says_what_the_command_says(recorded, capsys):
    folder, _, told = recorded
    held = told["files"]["season"]
    out = said(capsys, any_season.main, str(folder / "season.csv"), "3-1-0")
    assert out.endswith(held["answers"]["season?points=3-1-0"]["text"] + "\n")
    a, b = held["file"]["names"][:2]
    out = said(capsys, any_sport.main, str(folder / "season.csv"), a, b)
    assert out.endswith(held["answers"][key_of("game", dict(home=a, away=b))]["text"] + "\n")


def test_a_recording_tells_nothing_of_the_computer_it_was_made_on(recorded):
    folder, sizes, _ = recorded
    for name in sizes:
        text = (folder / name).read_text("utf-8")
        assert not re.search(r"/home/|/root|/tmp|/Users/|\\\\Users|Traceback", text), name


def test_a_recording_refuses_in_the_words_of_the_program(league):
    file, _ = league
    file.learn("who")
    page = page_files()["app.js"]
    for asked in ({"home": "Ash", "away": "Ash"}, {"home": "Ash", "away": "Nobody"}):
        with pytest.raises(Refused) as why:
            file.ask("game", asked)
        assert str(why.value).removesuffix("Nobody.") in page


def test_the_command_says_what_to_install(monkeypatch, capsys):
    monkeypatch.setattr(cli, "find_spec", lambda name: None)
    assert cli.main(["gui"]) == 1
    err = capsys.readouterr().err
    assert err == "statseye: gui needs NumPy. Install statseye[fit]\n"


def test_the_command_tells_of_itself_and_of_a_file_that_is_not_there(capsys):
    with pytest.raises(SystemExit) as end:
        cli.main(["gui", "--help"])
    assert end.value.code == 0 and "--no-browser" in capsys.readouterr().out
    assert cli.main(["gui", "--no-browser", "no such file.csv"]) == 1
    assert "no such file.csv" in capsys.readouterr().err


@pytest.mark.skipif(sys.platform == "win32", reason="signals of a terminal")
def test_it_ends_when_told_to_and_takes_the_season_application_with_it():
    quiet = signal.signal(signal.SIGINT, signal.SIG_IGN)  # As in the background of a script.
    try:
        page = subprocess.Popen(
            [sys.executable, "-u", "-m", "statseye", "gui", "--no-browser", "--port", "0"],
            env={**os.environ, "PYTHONPATH": str(Path(cli.__file__).parents[1])},
            stdout=subprocess.PIPE, text=True)  # fmt: skip
    finally:
        signal.signal(signal.SIGINT, quiet)
    try:
        port = int(re.search(r"127\.0\.0\.1:(\d+)/", page.stdout.readline())[1])

        def explore(method):
            line = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            line.request(method, "/api/explore", headers={"X-StatsEye": "1"})
            told = json.loads(line.getresponse().read())
            line.close()
            return told

        told = explore("POST")
        until = monotonic() + 60
        while told["state"] == "starting" and monotonic() < until:
            sleep(0.2)
            told = explore("GET")
        assert told["state"] == "open"
        beside = int(told["address"].rsplit(":", 1)[1].strip("/"))
        socket.create_connection(("127.0.0.1", beside), 10).close()
        page.terminate()
        assert page.wait(7) == 0  # Eight seconds is when it would be ended by force.
        assert page.stdout.read() == "stopped\n"
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", beside), 5)
    finally:
        page.kill()
        page.wait()


@pytest.mark.skipif(sys.platform == "win32", reason="signals of a terminal")
def test_to_be_told_twice_to_end_is_no_mishap():
    page = subprocess.Popen(
        [sys.executable, "-u", "-m", "statseye", "gui", "--no-browser", "--port", "0"],
        env={**os.environ, "PYTHONPATH": str(Path(cli.__file__).parents[1])},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)  # fmt: skip
    try:
        port = int(re.search(r"127\.0\.0\.1:(\d+)/", page.stdout.readline())[1])
        line = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        line.request("POST", "/api/sample?name=league", headers={"X-StatsEye": "1"})
        file = json.loads(line.getresponse().read())["file"]
        line.request("POST", f"/api/learn?file={file}&what=who", headers={"X-StatsEye": "1"})
        line.getresponse().read()
        page.send_signal(signal.SIGTERM)
        assert page.stdout.readline() == "stopped\n"
        page.send_signal(signal.SIGINT)
        page.send_signal(signal.SIGTERM)
        assert page.wait(30) == 0
        assert "Traceback" not in page.stderr.read()
    finally:
        page.kill()
        page.wait()


def test_all_answers_are_plain_json(league):
    file, _ = league
    file.learn("who")
    file.learn("rest")
    for what, asked in (("sides", {}), ("coming", {}), ("game", {"home": "Ash", "away": "Elm"}),
                        ("season", {"points": "1-0-0"})):  # fmt: skip
        json.dumps(file.ask(what, asked), allow_nan=False)


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_unscored_matches_show_prior_results_in_list_detail_and_download(server):
    from playwright.sync_api import sync_playwright

    rows = list(csv.DictReader(io.StringIO(csv_of("climbing"))))
    for index in (0, 13, 14, 35, 55):
        rows[index].update(home_elapsed="", away_elapsed="")
    rows[13]["home"] = "New climber"
    with sync_playwright() as playwright:
        chrome = shutil.which(os.environ["STATSEYE_BROWSER"])
        assert chrome
        browser = playwright.chromium.launch(executable_path=chrome)
        page = browser.new_page(viewport={"width": 320, "height": 850}, reduced_motion="reduce")
        page.goto(server.address)
        page.locator("input[type=file]").set_input_files(
            {"name": "climbs.csv", "mimeType": "text/csv", "buffer": written(rows).encode()}
        )
        page.get_by_role("tab", name="Unscored matches").click()
        panel = page.get_by_role("tabpanel")
        panel.get_by_text("Too few earlier results").wait_for()
        assert "Results through 1 Feb 2025" in panel.inner_text()
        assert page.evaluate("document.documentElement.scrollWidth") <= 320

        def download():
            with page.expect_download() as action:
                panel.get_by_role("button", name="Download CSV").click()
            with action.value.path().open(encoding="utf-8-sig") as source:
                return list(csv.DictReader(source))

        games = download()
        assert len(games) == 8
        assert not games[-1]["home earlier games"] and not games[-1]["away earlier games"]
        assert "No earlier games in these results for New climber." in panel.inner_text()
        for game in games[:-1]:
            for side in ("home", "away"):
                assert int(game[f"{side} earlier games"]) == sum(
                    game[side] in (r["home"], r["away"])
                    for r in rows if r["home_elapsed"] and r["date"] < game["date"]
                )
        assert "two earlier results" in games[-1]["skipped"] and not games[-1]["home wins"]
        assert [int(g["prior results"]) for g in games[:-1]] == [11, 11, 30, 50, 52, 52, 52]
        assert all(g["results through"] < g["date"] for g in games[:-1])
        panel.locator(".meet tbody button").first.click()
        panel.get_by_text("Results through 1 February 2025", exact=False).wait_for()
        assert "rough estimate" in panel.inner_text()
        saved = download()
        assert {row["side"]: row["value"] for row in saved if row["what"] == "earlier games"} == {
            games[0][side]: games[0][f"{side} earlier games"] for side in ("home", "away")
        }
        assert f'{games[0]["home earlier games"]} earlier game' in panel.locator(".three").inner_text()
        detail = {row["what"]: row["value"] for row in saved}
        assert detail["results through"] == games[0]["results through"] == "2025-02-01"
        assert detail["prior results"] == "11"
        page.get_by_role("tab", name="Rest of the season").click()
        panel.get_by_text("put off", exact=False).wait_for()
        assert {row["results through"] for row in download()} == {"2025-05-17"}

        # The very first blank still has a reason to download when it is the only one.
        page.get_by_role("button", name="Open another file").click()
        early = [rows[0], *(r for r in rows if r["home_elapsed"])]
        page.locator("input[type=file]").set_input_files(
            {"name": "early.csv", "mimeType": "text/csv", "buffer": written(early).encode()}
        )
        page.get_by_role("tab", name="Unscored matches").click()
        panel.get_by_text("Too few earlier results").wait_for()
        assert not panel.locator(".meet").count()
        (missing,) = download()
        assert "two earlier results" in missing["skipped"] and not missing["away wins"]
        browser.close()


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_earlier_and_future_ranked_events_report_their_own_dates(server):
    from playwright.sync_api import sync_playwright

    rows = list(csv.DictReader(io.StringIO(csv_of("archery"))))
    for row in rows:
        if row["race"] in ("Round 3", "Round 16"):
            row["high_score"] = ""
    with sync_playwright() as playwright:
        chrome = shutil.which(os.environ["STATSEYE_BROWSER"])
        assert chrome
        browser = playwright.chromium.launch(executable_path=chrome)
        page = browser.new_page(viewport={"width": 320, "height": 850}, reduced_motion="reduce")
        page.goto(server.address)
        page.locator("input[type=file]").set_input_files(
            {"name": "archery.csv", "mimeType": "text/csv", "buffer": written(rows).encode()}
        )
        panel = page.get_by_role("tabpanel")
        panel.get_by_text("Too few earlier results").wait_for()
        assert "Round 3. Found 2 earlier events" in panel.inner_text()
        fields = panel.locator("section.race")
        assert fields.count() == 2
        for i, number in enumerate((16, 31)):
            event = fields.nth(i)
            assert f"Round {number}" in event.inner_text() and "Results through" in event.inner_text()
            through = next(r["date"] for r in rows if r["race"] == f"Round {number - 1}")
            with page.expect_download() as action:
                event.get_by_role("button", name="Download CSV").click()
            with action.value.path().open(encoding="utf-8-sig") as source:
                saved = list(csv.DictReader(source))
            assert {r["results through"] for r in saved} == {through}
            for entrant in saved:
                assert int(entrant["earlier starts"]) == sum(
                    r["name"] == entrant["name"] for r in rows if r["high_score"] and r["date"] <= through
                )
        assert page.evaluate("document.documentElement.scrollWidth") <= 320
        browser.close()


@pytest.mark.parametrize("results", ["0,", ",1", "two,2", "TBD,TBD", "1,NaN", "0,inf", "", "1", "0,2,3"])
def test_only_a_complete_score_or_two_blank_cells_can_enter_a_forecast(results):
    raw = f"date,home,away,home_score,away_score\n2025-05-01,A,B,0,0\n\n2025-05-02,B,A,{results}"
    with pytest.raises(Refused, match="line 4"):
        read(raw.encode())


def test_a_partial_field_requires_its_own_decision_with_the_original_mapping(server):
    text = (
        "Day,Event,Athlete,Mark\n"
        "22/04/2025,High jump,A,2.3\n22/04/2025,High jump,B,\n"
        "23/04/2025,High jump,A,\n23/04/2025,High jump,B,\n"
    )
    status, prompt = ask(server, "POST", "/api/open", text.encode())
    assert status == 422 and "needed" in prompt

    def again(held, **details):
        return ask(server, "POST", "/api/again?" + urlencode(dict(held=held, **details)))

    assert again(prompt["held"], blank_as_dnf=1)[0] == 422
    columns = dict(date="Day", race="Event", name="Athlete", high_score="Mark")
    status, partial = again(prompt["held"], names=json.dumps(columns), way="dmy")
    assert status == 422 and partial["lines"] == [3]
    assert partial["affected"] == [[3, "", "2025-04-22", "High jump", "B"]]
    assert partial["blank_results"] == partial["events"] == 1
    held = partial["held"]
    assert again(held, blank_as_dnf=1, way="mdy")[0] == 422
    assert again(held, blank_as_dnf=1, names='{"name":"Day"}')[0] == 422
    status, opened = again(held, blank_as_dnf=1)
    assert status == 200
    assert [r["place"] for r in server.desk.of(opened["file"]).file.rows] == ["1", "DNF", "", ""]
    assert opened["found"]["until"] == "2025-04-23"
    assert again(held, blank_as_dnf=1)[0] == 422


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_download_every_affected_row_and_confirm_only_this_upload(server):
    from playwright.sync_api import sync_playwright

    rows = list(csv.DictReader(io.StringIO(csv_of("archery"))))
    archer = rows[0]["name"]
    for row in rows:
        if row["name"] == archer:
            row.update(name="=F3", high_score="")
    with sync_playwright() as playwright:
        chrome = shutil.which(os.environ["STATSEYE_BROWSER"])
        assert chrome
        browser = playwright.chromium.launch(executable_path=chrome)
        page = browser.new_page(viewport={"width": 320, "height": 850}, reduced_motion="reduce")
        page.goto(server.address)
        upload = {"name": "partial.csv", "mimeType": "text/csv", "buffer": written(rows).encode()}
        page.locator("input[type=file]").set_input_files(upload)
        confirm = page.get_by_role("button", name="Count these blanks as DNF")
        confirm.wait_for()
        assert "30 blank results in 30 events" in page.locator(".asking").inner_text()
        assert not page.get_by_role("tabpanel").count()
        assert page.evaluate("document.documentElement.scrollWidth") <= 320
        with page.expect_download() as action:
            page.get_by_role("button", name="Download affected rows").press("Enter")
        with action.value.path().open(encoding="utf-8-sig") as source:
            affected = list(csv.DictReader(source))
        assert [int(row["line"]) for row in affected] == list(range(2, 242, 8))
        assert all(row["name"] == "'=F3" for row in affected)
        assert affected[-1]["event"] == "Round 30"
        confirm.press("Enter")
        page.get_by_role("heading", name="Round 31").wait_for()
        assert "Counted 30 blank results as DNF" in page.locator(".head").inner_text()
        page.get_by_role("button", name="Open another file").click()
        page.locator("input[type=file]").set_input_files(upload)
        confirm.wait_for()
        browser.close()


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_adaptive_league_promotion_switch_and_paired_scores(server):
    from playwright.sync_api import sync_playwright

    csv_text = (
        "date,home,away,home_score,away_score,neutral\n"
        + "".join(f"2024-12-{n:02d},A,B,{n % 2},{1 - n % 2},1\n" for n in range(1, 23))
        + "2025-01-01,A,C,,,1\n"
    )
    with sync_playwright() as playwright:
        chrome = shutil.which(os.environ["STATSEYE_BROWSER"])
        assert chrome
        browser = playwright.chromium.launch(executable_path=chrome)
        page = browser.new_page(viewport={"width": 390, "height": 840})
        page.goto(server.address)
        page.locator("input[type=file]").set_input_files(
            {"name": "season.csv", "mimeType": "text/csv", "buffer": csv_text.encode()}
        )
        page.get_by_role("tab", name="Adaptive league").click()
        panel = page.get_by_role("tabpanel")
        panel.get_by_text("new to these results", exact=True).wait_for()
        switch = panel.get_by_label("Promotion and relegation")
        assert not switch.is_checked()
        # The mobile layout stacks cells and adds visible labels above the percentages.
        cells = panel.locator(".meet tbody tr").first.locator("td")
        original = cells.all_text_contents()
        switch.check()
        panel.get_by_text("new to these results", exact=True).wait_for()
        assert original != cells.all_text_contents()
        with page.expect_download() as action:
            panel.get_by_role("button", name="Download CSV").click()
        with action.value.path().open(encoding="utf-8-sig") as f:
            (game,) = csv.DictReader(f)
        assert game["promotion"] == "1" and float(game["home wins"]) > 0.55
        assert game["away earlier games"] == "0" and game["prior results"] == "22"
        assert game["results through"] == "2024-12-22" and game["neutral"] == "1"
        panel.get_by_text("Save forecasts for later scoring").click()
        with page.expect_download() as saved:
            panel.get_by_role("button", name="Save forecasts JSON").click()
        from statseye.saved import _forecasts

        export = json.loads(saved.value.path().read_text())
        assert export["method"] == "adaptive-promotion"
        saved_win = _forecasts(export)["2025-01-01", "", "A", "C"][0]
        assert saved_win == pytest.approx(float(game["home wins"]), abs=0.0001)
        panel.get_by_role("button", name="Compare forecasts").click()
        panel.get_by_text("20–99 earlier league games").wait_for()
        assert "2" in panel.get_by_role("row").filter(has_text="All games").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size({"width": 1200, "height": 850})
        switch.uncheck()
        panel.get_by_text("new to these results", exact=True).wait_for()
        assert original == cells.all_text_contents()
        browser.close()


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_fixture_filters_keep_exports_and_match_details_in_sync(server):
    from playwright.sync_api import sync_playwright

    raw = (
        "date,home,away,home_score,away_score\n"
        "2025-01-01,A,B,2,1\n2025-01-02,B,A,1,1\n2025-01-03,A,B,,\n"
        + "".join(f"2025-01-04,A,Café {i},,\n" for i in range(62))
    )
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=shutil.which(os.environ["STATSEYE_BROWSER"])
        )
        page = browser.new_page(viewport={"width": 340, "height": 800})
        page.goto(server.address)
        page.locator("input[type=file]").set_input_files(
            {"name": "league.csv", "mimeType": "text/csv", "buffer": raw.encode()}
        )
        panel = page.get_by_role("tabpanel")
        for tab in ("Adaptive league", "Games to come"):
            page.get_by_role("tab", name=tab).click()
            rows = panel.locator(".meet tbody tr")
            search = panel.get_by_label("Find a side")
            search.wait_for()
            assert rows.count() == 60
            panel.get_by_role("button", name="Next", exact=True).click()
            assert rows.count() == 3
            panel.get_by_label("Only fixtures with a newcomer").check()
            assert rows.count() == 60
            assert "1–60 of 62 fixtures" in panel.inner_text()
            search.fill("missing")
            assert rows.count() == 0 and "No fixtures match" in panel.inner_text()
            search.fill("CAFE 61")
            panel.get_by_label("Order by").select_option("close")
            assert rows.count() == 1 and "Café 61" in rows.inner_text()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert panel.locator(".meet").evaluate("e => e.scrollWidth <= e.clientWidth")
            assert rows.evaluate("""row => {
                const names = Array.from(row.querySelectorAll(".name"), e => e.getBoundingClientRect());
                const odds = Array.from(row.querySelectorAll(".chance"), e => e.getBoundingClientRect());
                return names.every(n => n.top === names[0].top && n.bottom <= odds[0].top)
                    && odds.every(o => o.top === odds[0].top);
            }""")
            with page.expect_download() as action:
                panel.get_by_role("button", name="Download CSV").click()
            with action.value.path().open(encoding="utf-8-sig") as source:
                games = list(csv.DictReader(source))
            assert len(games) == 63 and games[0]["away"] == "B" and games[-1]["away"] == "Café 61"
        rows.get_by_role("button").click()
        assert "Café 61" in panel.locator(".three").inner_text()
        browser.close()


@pytest.mark.skipif(not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome")
def test_a_picture_of_the_next_week_shows_the_same_chances_as_the_list(server):
    from playwright.sync_api import sync_playwright

    teams = ["A very long name for a side that goes on and on", "Ünion", "Cee", "Dee"]
    lines = ["date,home,away,home_score,away_score"]
    for n in range(24):
        home, away = teams[n % 4], teams[(n + 1 + n // 4 % 3) % 4]
        lines.append(f"2026-09-{n + 1:02},{home},{away},{n * 7 % 5},{n * 3 % 4}")
    # Twelve within seven days of the first, and one on the eighth day.
    for n in range(13):
        day = 1 + n // 2 if n < 12 else 8
        home, away = (teams[0], teams[1]) if n % 2 else (teams[2], teams[3])
        lines.append(f"2026-10-{day:02},{home},{away},,")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which(os.environ["STATSEYE_BROWSER"]))
        page = browser.new_page(viewport={"width": 320, "height": 800})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(server.address)
        page.locator("input[type=file]").set_input_files(
            {"name": "week.csv", "mimeType": "text/csv", "buffer": "\n".join(lines).encode()}
        )
        page.get_by_role("tab", name="Games to come").click()
        page.get_by_text("Make a picture to share").click()
        picture = page.locator(".picture canvas")
        page.get_by_label("Title").fill("Cup")
        told = picture.get_attribute("aria-label")
        assert told.startswith("Cup. 1 Oct 2026, ") and told.count("draw") == 10
        assert "2 more games in these seven days not shown." in told and "8 Oct" not in told
        assert "From 24 earlier results." in told and "rough" not in told
        for said in re.findall(r"(\d+)%, draw (\d+)%, .*? (\d+)%", told):
            assert sum(map(int, said)) == 100
        with page.expect_download() as action:
            page.get_by_role("button", name="Save picture").click()
        assert action.value.suggested_filename == "games-2026-10-01.png"
        raw = action.value.path().read_bytes()
        assert raw.startswith(b"\x89PNG") and int.from_bytes(raw[16:20]) == 1080
        assert page.evaluate("document.documentElement.scrollWidth") <= 320
        assert page.evaluate("StatsEye.whole([1/3, 1/3, 1/3])") == [34, 33, 33]
        assert page.evaluate("StatsEye.told([0.999, 0, 0.001])") == [">99%", "0%", "<1%"]
        assert errors == []
        browser.close()
