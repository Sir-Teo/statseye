"""A season of somebody's own file of scores, in the season application."""

import csv
import inspect
import json
import os
import random
import subprocess
import sys
from datetime import date, timedelta
from html.parser import HTMLParser
from math import exp, sqrt
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from statseye import any_season, any_sport  # noqa: E402
from statseye.engine.future import Unsupported  # noqa: E402
from statseye.engine.season import __main__ as command  # noqa: E402
from statseye.engine.season import own, server  # noqa: E402
from statseye.engine.season.application import Application  # noqa: E402
from statseye.engine.season.ranking import Table, rank, rank_many  # noqa: E402
from statseye.table import play_out  # noqa: E402

SIDES = ("Ash", "Birch", "Cedar", "Dogwood", "Elm", "Fir", "Gorse", "Hazel")
HOSTILE = ('<img src=x onerror=alert(1)>', "O'Neil \"United\"", "Çay/İst",
           "</script><script>alert(2)</script>", "a b & c;d", "win(top(3))", "vs. the World",
           "L" * 120)  # fmt: skip
DRAWS = 6000


def league(sides=SIDES, years=2, kind="level", left=0.4, seed=3, **more):
    """An invented league, everybody twice against everybody a year, the last year partly played."""
    r = random.Random(seed)
    good, rows = {s: r.gauss(0, 1) for s in sides}, []

    def goals(mean):
        n, p, stop = 0, r.random(), exp(-mean)
        while p > stop:
            n, p = n + 1, p * r.random()
        return n

    for year in range(years):
        ring, half = list(sides), len(sides) // 2
        rounds = []
        for k in range(len(sides) - 1):
            pairs = [(ring[i], ring[-1 - i]) for i in range(half)]
            rounds.append([p if (k + i) % 2 else p[::-1] for i, p in enumerate(pairs)])
            ring = [ring[0], ring[-1], *ring[1:-1]]
        rounds += [[(b, a) for a, b in x] for x in rounds]
        for k, pairs in enumerate(rounds):
            for i, (a, b) in enumerate(pairs):
                gap = good[a] - good[b]
                if kind == "level":
                    x, y = goals(1.5 * exp(0.3 * gap)), goals(1.1 * exp(-0.3 * gap))
                elif kind == "won":
                    x, y = (1, 0) if r.gauss(gap + 0.2, 1.2) > 0 else (0, 1)
                else:
                    m, t = round(6 * gap + 3 + r.gauss(0, 11)) or 1, round(r.gauss(160, 12))
                    x = (t + m) // 2
                    y = x - m
                if year == years - 1 and k >= len(rounds) * (1 - left):
                    x = y = ""
                day = date(2023 + year, 8, 5) + timedelta(days=7 * k + i % 2)
                rows.append(dict(season=f"{2023 + year}", date=str(day), home=a, away=b,
                                 home_score=str(x), away_score=str(y), **more))  # fmt: skip
    return rows


def singles():
    r = random.Random(8)
    good, rows, day = {s: r.gauss(0, 1) for s in SIDES}, [], date(2025, 1, 3)
    for i in range(130):
        a, b = r.sample(SIDES, 2)
        day += timedelta(days=r.choice((1, 2)))
        won = r.gauss(good[a] - good[b], 1) > 0
        x, y = (2, r.choice((0, 1))) if won else (r.choice((0, 1)), 2)
        rows.append(dict(date=str(day), home=a, away=b, home_score=str(x) if i < 105 else "",
                         away_score=str(y) if i < 105 else "", neutral="1"))  # fmt: skip
    return rows


FILES = {"level": (lambda: league(), "3-1-0"), "points": (lambda: league(kind="points"), "1-0-0"),
         "won": (lambda: league(kind="won"), "1-0-0"), "singles": (singles, "1-0-0")}  # fmt: skip


@pytest.fixture(scope="module")
def opened():
    held = {}

    def one(kind):
        if kind not in held:
            rows, points = FILES[kind][0](), FILES[kind][1]
            place = own.place(rows, points=points, name=f"{kind}.csv")
            held[kind] = rows, place, Application([place])
        return held[kind]

    return one


def asked(app, path, s=None, **more):
    """What a page or a view answers, waiting where it is made in the background."""
    code, _, text = server.respond(app, path, {**more, "s": json.dumps(s or {})})
    return code, json.loads(text) if path.startswith("/api") else text


def as_known(rows, cutoff):
    """The file as somebody had it then: the scores of days that were over."""
    return [r if date.fromisoformat(r["date"]) < cutoff.date()
            else {**r, "home_score": "", "away_score": ""} for r in rows]  # fmt: skip


# The chances are those of the commands.


@pytest.mark.parametrize("kind", FILES)
@pytest.mark.parametrize("back", (0, 9))
def test_each_game_has_the_chance_the_command_gives_it(opened, kind, back):
    rows, place, app = opened(kind)
    cutoff = place.end - timedelta(days=back)
    world = app.world(app.select({"cutoff": cutoff.isoformat(), "draws": DRAWS}))
    file = any_sport.split(as_known(rows, cutoff))
    both, found = any_sport.learned(file)
    model, told = (both or found).model(), {}
    for c in sorted(file.ahead, key=lambda c: c.at):
        t = model.forecast(c)
        told[c.event] = t.winner if both else t
    plan, at = world.future.plan, place.provider.league
    assert len(plan.games) == len(file.ahead) > 5
    for k, f in enumerate(plan.games):
        i = at.index[f.id]
        want, law = told[f"{rows[i]['date']}-{i}"], plan.ends(f.id)
        assert law.wins() == pytest.approx(want.home, abs=1e-12)
        assert law.chance[law.winner == 0].sum() == pytest.approx(want.draw, abs=1e-12)
        # And the seasons played out go that way as often, within what chance leaves open.
        often = (world.future._outcome(k) > 0).mean()
        assert abs(often - want.home) < 4.5 * sqrt(want.home * (1 - want.home) / DRAWS) + 1e-9


def ends(rows, points):
    """The season as ``statseye season`` plays it out, with the settings ``statseye sport`` finds."""
    past, coming, _ = any_season.split(list(any_sport.read(rows)))
    _, found = any_sport.learned(any_sport.split(rows))
    return play_out(past, coming, found, points=[float(p) for p in points.split("-")], times=DRAWS)


@pytest.mark.parametrize("kind", ("level", "points", "singles"))
def test_the_table_ends_as_the_command_has_it(opened, kind):
    rows, place, app = opened(kind)
    future = app.world(app.select({"draws": DRAWS})).future
    told = ends(as_known(rows, place.end), FILES[kind][1])
    seed = future._held["seed"]
    for k, t in enumerate(future.competition.ids):
        name = place.names[t]
        for place_, want in ((1, told.first[name]), (len(place.names), told.last[name])):
            mine = (seed[:, k] == place_).mean()
            assert abs(mine - want) < 4.5 * sqrt((want * (1 - want) + 1e-3) * 2 / DRAWS)


def test_where_only_who_won_is_known_ties_go_by_lot_and_the_points_agree(opened):
    rows, place, app = opened("won")
    future = app.world(app.select({"draws": DRAWS})).future
    assert not place.provider.league.scores
    told = ends(as_known(rows, place.end), "1-0-0")
    # The command's own points, with those who are level parted by lot instead of a made-up margin.
    best = told.totals == told.totals.max(axis=1)[:, None]
    shared = (best / best.sum(axis=1)[:, None]).mean(axis=0)
    seed = future._held["seed"]
    for k, t in enumerate(future.competition.ids):
        want = shared[told.teams.index(place.names[t])]
        assert abs((seed[:, k] == 1).mean() - want) < 4.5 * sqrt((want * (1 - want) + 1e-3) * 2 / DRAWS)


def test_a_lot_stands_as_a_tie_in_a_table_and_is_drawn_in_a_season(opened):
    _, place, _ = opened("won")
    rules = place.records.competition
    assert rules.ranking.two == ("lot",)
    n, many = len(rules.ids), 4000
    wins = np.zeros((n, n), int)
    wins[0, 2:] = wins[1, 2:] = 1  # The first two are level, ahead of all others.
    standing = rank(rules, Table(wins, np.zeros((n, n), int)))
    assert standing.seed(rules.ids[0]) is None
    lot = np.random.default_rng(1).random((many, n))
    seeds = rank_many(rules, np.repeat(wins[None], many, 0), lot=lot).seed
    assert set(seeds[:, 0]) == {1, 2} and (seeds[:, 0] != seeds[:, 1]).all()
    assert abs((seeds[:, 0] == 1).mean() - 0.5) < 0.04


# Nothing that came later has a part in it.


def test_an_earlier_day_does_not_change_with_what_came_after(opened):
    rows, place, _ = opened("level")
    cutoff = place.end - timedelta(days=14)
    later = [r if r["home_score"] == "" or date.fromisoformat(r["date"]) < cutoff.date()
             else {**r, "home_score": "9", "away_score": "0"} for r in rows]  # fmt: skip
    told = []
    for some in (rows, later):
        app = Application([own.place(some, points="3-1-0")])
        world = app.world(app.select({"cutoff": cutoff.isoformat(), "draws": 1000}))
        plan = world.future.plan
        told.append([[plan.ends(f.id).wins() for f in plan.games],
                     world.future._held["seed"].tolist(), world.future.provider.held.found.settings])  # fmt: skip
    assert told[0] == told[1]


def test_a_result_is_known_when_its_day_is_over(opened):
    rows, place, app = opened("level")
    last = max(r["date"] for r in rows if r["home_score"])
    assert place.end.isoformat() == f"{date.fromisoformat(last) + timedelta(days=1)}T00:00:00+00:00"
    at = place.end - timedelta(seconds=1)
    before = place.read(at).season
    game = [f for f in before.fixtures if f"{f.starts:%Y-%m-%d}" == last]
    assert game and all(f.result is None and f.starts > at - timedelta(days=1) for f in game)
    assert all(f.result for f in place.read(place.end).season.fixtures if f.starts <= at)
    assert place.told[0].endswith("shown as UTC")


def test_too_early_there_are_no_chances_and_it_says_why():
    place = own.place(league(years=1))
    app = Application([place])
    code, told = asked(app, "/api/today", {"cutoff": (place.start + timedelta(days=8)).isoformat()})
    assert code == 422 and "20 are needed" in told["refused"] or "20 are needed" in json.dumps(told)
    assert asked(app, "/api/simulate", team="Ash")[0] == 200


# What is refused, and the way out.


def changed(rows, n, **more):
    return [{**r, **more} if i == n else r for i, r in enumerate(rows)]


def two_groups():
    a, b = league(years=1), league(tuple(s + " B" for s in SIDES), years=1)
    return a + b


def withdrawn():
    rows, last = league(), "2024-09-02"
    return [{**r, "home_score": "", "away_score": ""}
            if "Ash" in (r["home"], r["away"]) and r["date"] > last else r for r in rows]  # fmt: skip


@pytest.mark.parametrize(
    ("rows", "asks", "says"),
    [
        (lambda: league()[:12], {}, "20 are needed"),
        (two_groups, {}, "column competition"),
        (lambda: league(left=0) + league(years=1, seed=5)[-40:], {}, "twice on"),
        (lambda: changed(league(years=1), 3, date="next May"), {}, "Write dates as"),
        (lambda: changed(league(years=1), 3, date=""), {}, "left empty"),
        (lambda: changed(league(years=1), 3, home=" "), {}, "line 5 has nobody under home"),
        (lambda: changed(league(years=1), 3, home="Ash", away="Ash"), {}, "on both sides"),
        (lambda: changed(league(), 3, home_score="", away_score=""), {}, "Name one: 2023, 2024"),
        (lambda: league(), {"season": "2031"}, "no season 2031"),
        (lambda: league(), {"competition": "Cup"}, "no competition Cup"),
        (lambda: league(competition="A") + league(seed=9, competition="B"), {}, "Name one: A, B"),
        (withdrawn, {}, "If it has withdrawn"),
        (lambda: league(), {"points": "2-1.5-0"}, "4-3-0 gives the same table"),
        (lambda: league(), {"points": "0-0-1"}, "worth more than a loss"),
        (lambda: league(), {"points": "a win"}, "points"),
        (lambda: [], {}, "no games"),
        (lambda: [{"date": "2024-01-01"}], {}, "no column home"),
        (lambda: [{**r, "home_score": "0", "away_score": "0"} for r in league(left=0)], {}, "level"),
    ],
)  # fmt: skip
def test_what_cannot_be_shown_is_refused_with_a_way_out(rows, asks, says):
    with pytest.raises(own.Refused) as why:
        own.place(rows(), **asks)
    assert says in str(why.value)


def test_one_competition_and_one_season_of_several():
    rows = league(competition="A") + league(tuple(s + " B" for s in SIDES), competition="B")
    place = own.place(rows, competition="B", season="2023")
    assert place.records.competition.key == "B" and place.records.competition.season == "2023"
    assert all(n.endswith(" B") for n in place.names.values())
    assert place.opening < place.end  # A season that is over opens with a part of it to come.


def test_a_game_gone_by_without_a_score_is_still_to_be_played():
    rows = league()
    n = next(i for i, r in enumerate(rows) if r["season"] == "2024")
    place = own.place(changed(rows, n, home_score="", away_score=""))
    assert any("put off" in x for x in place.told)
    app = Application([place])
    season = app.world(app.select({"draws": 1000})).season
    assert any(f.id.endswith(f"-{n}") and f.remaining for f in season.fixtures)


# Every part of the application answers or refuses with a sentence.

@pytest.mark.parametrize("kind", ("level", "won"))
def test_every_view_and_page_answers_or_says_why_not(opened, kind):
    _, place, app = opened(kind)
    team = place.records.competition.ids[0]
    played = [f for f in place.read(place.end).season.fixtures if f.result][-1].id
    given = {"team": team, "id": played, "n": "1", "who": "somebody", "question": "chance of champion("
             "team) for each team", "given": f"{team} wins its next game"}  # fmt: skip
    for v, view in server.VIEWS.items():
        takes = inspect.signature(view).parameters
        code, told = asked(app, f"/api/{v}", **{k: x for k, x in given.items() if k in takes})
        assert code in (200, 202, 422), (v, told)
        assert code != 422 or len(told["refused"].split()) > 3, (v, told)
    for of in ("moved", "why", "games", "together"):
        assert asked(app, "/api/insight", of=of, team=team)[0] in (200, 202, 422)
    for page in server.PAGES:
        assert asked(app, f"/page/{page}")[0] in (200, 202, 422), page


def test_a_what_if_and_an_earlier_day(opened):
    _, place, app = opened("level")
    game = place.read(place.end).season.remaining[0]
    for result in ({"winner": game.home}, {"winner": None}, {"home": 3, "away": 1}):
        s = {"scenario": {"force": {game.id: result}}}
        world = app.world(app.select(s))
        k = world.future._place[game.id]
        want = 0 if result.get("winner", 1) is None else 1
        assert (np.sign(world.future._outcome(k)) == want).all()
    _, _, points = opened("points")
    place = opened("points")[1]
    game = place.read(place.end).season.remaining[0]
    code, told = asked(points, "/api/simulate", {"scenario": {"force": {game.id: {"winner": None}}}},
                       team="Ash")  # fmt: skip
    assert code == 422 and told["refused"]


# Names from a file are only ever text.


class Tags(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.found = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.found.append((tag, dict(attrs)))


def test_names_of_a_file_never_become_part_of_a_page():
    place = own.place(league(HOSTILE), points="3-1-0", name="</title><img src=x>.csv")
    app = Application([place])
    assert max(map(len, place.records.competition.ids)) <= 80
    plain = Application([own.place(league(), points="3-1-0", name="plain.csv")])
    for page in ("", *server.PAGES):
        path = f"/page/{page}" if page else "/"
        code, text = asked(app, path)
        if code != 200:
            assert code in (202, 422) and "<" not in json.loads(text).get("making", "")
            continue
        tags = Tags(text).found
        assert not [a for t, a in tags if "onerror" in a or a.get("src") == "x"], page
        same = sum(t == "script" for t, _ in Tags(asked(plain, path)[1]).found)
        assert sum(t == "script" for t, _ in tags) == same, page


@pytest.mark.parametrize("n", range(len(HOSTILE)))
def test_every_name_can_be_asked_about_in_words(hostile, n):
    place, app = hostile
    name = " ".join(HOSTILE[n].split())
    for text in (f"P({name} wins championship)", f"average points of {name}",
                 f"P({name} finishes last)"):  # fmt: skip
        code, told = asked(app, "/api/ask", question=text)
        assert code == 200, (text, told)


@pytest.fixture(scope="module")
def hostile():
    place = own.place(league(HOSTILE), points="3-1-0")
    return place, Application([place])


# The command, and what is on the disk.


@pytest.fixture
def file(tmp_path):
    path = tmp_path / "league.csv"
    rows = league()
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return path


def test_the_command_opens_a_file(file, capsys):
    given = ["app", "--file", str(file), "--points", "3-1-0", "--view", "simulate"]
    given += ["--with", "team=Ash"]
    assert command.main(given) == 0
    out, err = capsys.readouterr()
    assert "Ash" in out and "finding what this sport is like" in err
    assert str(file.parent) not in out


@pytest.mark.parametrize(
    ("given", "says"),
    [
        (["--points", "3-1-0"], "go with --file"),
        (["--file", "{}", "--sport", "tennis"], "give one of --file"),
        (["--file", "{}", "--exact"], "do not go with --file"),
        (["--file", "{}", "--season", "2031"], "no season 2031"),
    ],
)
def test_the_command_refuses_in_a_sentence(file, capsys, given, says):
    assert command.main(["app", *(g.format(file) for g in given), "--view", "today"]) == 2
    assert says in capsys.readouterr().err


def test_without_numpy_the_command_says_what_to_install(tmp_path):
    (tmp_path / "numpy.py").write_text("raise ModuleNotFoundError('no', name='numpy')\n")
    source = str(Path(own.__file__).parents[3])
    told = subprocess.run([sys.executable, "-m", "statseye.engine.season", "app"], text=True,
                          env={**os.environ, "PYTHONPATH": os.pathsep.join((str(tmp_path), source))},
                          capture_output=True)  # fmt: skip
    assert told.returncode == 1
    assert told.stderr == "statseye: this needs NumPy. Install statseye[fit]\n"


def test_nothing_of_the_file_is_written_to_a_disk(monkeypatch, tmp_path):
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    place = own.place(league())
    app = Application([place])
    app.world(app.select({"draws": 1000}))
    assert not list(tmp_path.iterdir())


def test_what_is_no_chance_is_not_called_for():
    place = own.place(league())
    chances = place.provider(place.read(place.end).season)
    with pytest.raises(Unsupported):
        chances._rated("nobody")
