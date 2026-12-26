"""A season of somebody's own file of scores, in the season application."""

import csv
import inspect
import json
import os
import random
import shutil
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
from statseye.engine.season.refresh import refresh  # noqa: E402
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
    n = next(i for i, r in enumerate(rows)
             if r["season"] == "2024" and date.fromisoformat(r["date"]) >= cutoff.date())  # fmt: skip
    hidden = [{**r, "home_score": "", "away_score": ""} if i == n else {**r, "home_shots": "3"}
              if date.fromisoformat(r["date"]) >= cutoff.date() else r
              for i, r in enumerate(later)]  # fmt: skip
    told = []
    for some in (rows, later, hidden):
        app = Application([own.place(some, points="3-1-0")])
        world = app.world(app.select({"cutoff": cutoff.isoformat(), "draws": 1000}))
        plan = world.future.plan
        told.append([[plan.ends(f.id).wins() for f in plan.games], plan.season.id, world.future.id,
                     world.projection.id,
                     world.future._held["seed"].tolist(), world.future.provider.held.found.settings])  # fmt: skip
    assert told[0] == told[1] == told[2]


def test_a_later_result_cannot_change_the_units_of_ranks_in_an_earlier_forecast():
    rows, rng = league(kind="won"), random.Random(1)
    for i, row in enumerate(rows):
        a, b = rng.sample(range(1, 10), 2)
        if i == 70:
            a = 100  # Only once this game ends are ranks wide enough to take logs.
        row.update(home_known_rank=str(a), away_known_rank=str(b))
        if row["home_score"]:
            row.update(home_score=str(int(a < b)), away_score=str(int(a > b)))
    rows[60]["date"] += "T12:00"  # The event keeps the time, the season fixture only its day.
    known = own.Known(frozenset(range(60)))
    full = own.League(rows)
    then = own.League(full.stands(known))
    replay = full.provider(known)
    original = then.provider(known, replay.held)
    assert "rank" in replay.held.found.settings.factors
    assert replay.coming[full.ids[60]].event == rows[60]["date"] + "-60"
    for i, starts in ((60, None), (60, full.days[60] + timedelta(days=2)), (57, None)):
        id = full.ids[i]
        expected = original.forecast(id, starts=starts)[0].home
        assert replay.forecast(id, starts=starts)[0].home == expected


def with_a_cup(home, away):
    """A long league and a cup of the same sides. One game of the league is played on the last day
    of the cup with a result, and ends so."""
    r, rows = random.Random(0), []
    true = {f"Side {i:02}": r.gauss(0, 9) for i in range(24)}
    for i in range(1500):
        a, b = r.sample(sorted(true), 2)
        gap = round(true[a] - true[b] + 3 + r.gauss(0, 10)) or 1
        rows.append(dict(season=str(i // 700), date=str(date(2023, 1, 1) + timedelta(days=i * 3 // 10)),
                         home=a, away=b, home_score=str(90 + max(0, gap)),
                         away_score=str(90 + max(0, -gap)),
                         competition="League" if i % 10 else "Cup"))  # fmt: skip
    rows = [x | {"season": "all"} for x in rows]
    for x in rows[1010:]:
        x |= {"home_score": "", "away_score": ""}
    assert rows[1000]["competition"] == "Cup" and rows[1001]["date"] == rows[1000]["date"]
    rows[1001] |= {"home_score": home, "away_score": away}
    return rows


def test_a_result_of_another_competition_is_told_apart_from_the_games_of_its_day():
    told = []
    for score in ("60", "120"):
        place = own.place(with_a_cup(score, "90"), competition="Cup", points="3-1-0")
        assert place.chances(place.read(place.end).season).held.found.settings.apart
        app = Application([place])
        world = app.world(app.select({"draws": 4000}))
        told.append(app._since(world, 1)[-1]["steps"])
        assert [x["kind"] for x in told[-1] if x["fixture"]] == ["results"]
        at = place.provider.keeping(world.before.provider)(world.season)
        assert at.known == world.before.provider.known
    one, two = ([x for x in steps if x["kind"] == "results"] for steps in told)
    assert one == two and any(one[0]["by"].values())
    beside = [x for x in told[0] if x["kind"] == "elsewhere"]
    assert beside[0]["fixture"] is None and beside[0]["news"] == {"elsewhere": ["results"]}
    assert beside != [x for x in told[1] if x["kind"] == "elsewhere"]


@pytest.mark.parametrize("kind", ("level", "won"))
def test_what_a_changed_result_teaches_is_what_the_file_with_that_score_teaches(opened, kind):
    rows, place, app = opened(kind)
    mine = place.provider.league
    n = max((i for i in mine.mine if rows[i]["home_score"]), key=lambda i: rows[i]["date"])
    score = ("0", "7") if kind == "level" else (rows[n]["away_score"], rows[n]["home_score"])
    was = place.read(place.end).season
    f, chances = was.fixture(mine.ids[n]), place.chances(was)
    put = {"home": 0, "away": 7} if kind == "level" else {
        "winner": f.home if score[0] == "1" else f.away}  # fmt: skip
    s = {"scenario": {"force": {f.id: put | {"rewrite": True}}}, "draws": 1000}
    made = place.chances(app.world(app.select(s)).future.season)
    file = own.place(changed(rows, n, home_score=score[0], away_score=score[1]),
                     points=FILES[kind][1])  # fmt: skip
    theirs = file.chances(file.read(file.end).season)
    assert made.rating == theirs.rating != chances.rating and made.id != chances.id
    assert [x[0].home for x in made._told.values()] == [x[0].home for x in theirs._told.values()]
    code, told = asked(app, "/api/otherwise", s, learn="1")
    assert code == 200 and told["data"]["learned"]["simulation"]


def test_what_is_kept_of_a_model_and_of_games_played_out_is_what_would_be_made_anew(opened, monkeypatch):
    place = own.place(FILES["points"][0]())  # A league of its own, with nothing kept yet.
    league = place.provider.league
    first, *_, last = sorted({league.ready(i) for i in league.mine if league.games[i].margin is not None})
    known = [league.beside(t) | {i for i in league.mine if league.games[i].margin is not None and league.ready(i) <= t}
             for t in (first, last)]  # fmt: skip
    some, every = (own.Known(frozenset(x), frozenset()) for x in known)
    held = league.learned(every)

    def told(model):
        kept = [model.winner, model.total]
        return [x for m in kept for x in (m._mean, m._cov, m._gain, m._col, m._ends, m.at, m.games)] + [model.echo.held]

    def same(one, two):
        return all(np.array_equal(a, b) if isinstance(a, np.ndarray) else a == b for a, b in zip(told(one), told(two), strict=True))

    def anew(known):
        file = league.read(known)
        games = tuple(own.Scored(g, *t) for g, t in zip(file.past, file.sums, strict=True))
        return own.replace(held.both, games=games).model()

    made, was = [], own.Found.model
    monkeypatch.setattr(own.Found, "model", lambda self: made.append(len(self.games)) or was(self))
    before = league.provider(some, held)
    kept = own.deepcopy(before.model)
    grown = league.provider(every, held)
    assert made == [len(some)]  # The second only learned what was new, and left the first as it was.
    assert same(grown.model, anew(every)) and same(before.model, kept) and not same(before.model, grown.model)
    i = min(league.mine)  # A result that was put right is no more of the same.
    other = own.Known(every.games, frozenset({(i, 200, 100)}))
    made.clear()
    again = league.provider(other, held).model
    assert made == [len(every)] and same(again, anew(other)) and not same(again, grown.model)


def test_margins_that_are_kept_change_no_season(monkeypatch):
    """One scenario after another, with the margins of its games kept or worked out each time."""
    told = {}
    for most in (own.ENDS, 50_000, 0):
        monkeypatch.setattr(own, "ENDS", most)
        place, made, was = own.place(FILES["points"][0]()), [], own.Own._ended
        monkeypatch.setattr(own.Own, "_ended", lambda *a, _was=was, _made=made: _made.append(a) or _was(*a))
        app = Application([place])
        future = app.world(app.select({"draws": 1000})).future
        told[most] = []
        for f in future.plan.games[:3]:
            for side in f.sides:
                after, _ = refresh(future, future.season.scenario(force={f.id: side}), provider=future.provider)
                told[most].append({k: v.tolist() for k, v in after._held.items() if isinstance(v, np.ndarray)})
        monkeypatch.setattr(own.Own, "_ended", was)
        kept = place.provider.league.ends
        assert sum(x.nbytes for x in kept._held.values()) <= most
        assert not any(x.flags.writeable for x in kept._held.values())
        told[most, "made"] = len(made)
    first, few, none = (told[most] for most in (2**27, 50_000, 0))
    assert first == few == none and first[0] != first[1]
    assert told[2**27, "made"] < told[0, "made"]


def test_a_season_that_is_over_opens_on_a_day_with_chances():
    rows = league(years=1, left=0)[:24]
    place = own.place(rows, points="3-1-0")
    app = Application([place])
    assert asked(app, "/api/simulate", team="Ash")[0] == 200
    assert place.opening < place.end


def test_every_simulated_season_is_no_proof_until_the_season_is_over():
    """The page writes 0% and 100% only where the shell says that nothing is left to play."""
    for left, over in ((0.4, None), (0, True)):
        app = Application([own.place(league(left=left), points="3-1-0")])
        last = asked(app, "/api/shell")[1]["data"]["end"]
        code, body = asked(app, "/api/shell", {"cutoff": last})
        assert code == 200 and body["data"].get("over") is over
    page = (Path(server.__file__).parent / "application.html").read_text("utf-8")
    line = next(x for x in page.splitlines() if x.startswith("const likely="))
    if not (node := shutil.which("node")):
        pytest.skip("nothing here runs JavaScript")
    code = ("const pct=p=>p===0?'0%':p===1?'100%':'some';let SHELL={};" + line
            + "const of=()=>[0,1,.5].map(likely);const a=of();SHELL={over:true};"
            "process.stdout.write(JSON.stringify([a,of()]))")  # fmt: skip
    told = subprocess.run([node, "-e", code], capture_output=True, text=True, check=True).stdout
    assert json.loads(told) == [["<0.1%", ">99.9%", "some"], ["0%", "100%", "some"]]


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


def over_new_year(played=99):
    """A league from October to April, in a file with no column for the season."""
    rows = [{k: v for k, v in r.items() if k != "season"} for r in league(years=1, left=0)]
    return [{**r, "date": str(date.fromisoformat(r["date"]) + timedelta(days=70)),
             **({} if i < played else {"home_score": "", "away_score": ""})}
            for i, r in enumerate(rows)]  # fmt: skip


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
        (lambda: league(), {"points": "100000-1-0"}, "no more than 1000 points"),
        (lambda: changed(league(), 5, home_score="nan"), {}, "line 7 has the score nan"),
        (lambda: changed(league(), 5, away_score="inf"), {}, "line 7 has the score inf"),
        (lambda: changed(league(), 101, date="2204-10-01", home_score="1", away_score="0"),
         {}, "line 103 has a score and the date 2204-10-01, which is still to come"),
        (lambda: changed(league(), 101, home="Ash "), {}, "line 103 has 'Ash '"),
        (lambda: league(tuple(s + " / Bo" for s in SIDES)), {}, "write them without the spaces"),
        (over_new_year, {}, "Where a season runs over New Year"),
        (lambda: over_new_year(played=48), {}, "Where a season runs over New Year"),
        (lambda: [], {}, "no games"),
        (lambda: [{"date": "2024-01-01"}], {}, "no column home"),
        (lambda: [{**r, "home_score": "0", "away_score": "0"} for r in league(left=0)], {}, "level"),
    ],
)  # fmt: skip
def test_what_cannot_be_shown_is_refused_with_a_way_out(rows, asks, says):
    with pytest.raises(own.Refused) as why:
        own.place(rows(), **asks)
    assert says in str(why.value)


def test_a_year_of_a_season_over_new_year_is_shown_where_it_is_asked_for():
    place = own.place(over_new_year(), season="2023")
    assert any("year of the date" in x for x in place.told)


def test_games_without_a_season_among_others_are_told_of():
    rows = league()
    rows = [{**r, "season": ""} if r["season"] == "2023" and i % 9 == 0 else r
            for i, r in enumerate(rows)]  # fmt: skip
    place = own.place([{**r, "date": r["date"]} for r in rows], season="2023")
    assert any("have no season, the first on line 2, and were taken to be of 2023" in x
               and "They are in this table" in x for x in place.told)  # fmt: skip
    place = own.place([{**r, "season": r["season"] and r["season"] + "-x"} for r in rows])
    assert any("They are not in this table" in x for x in place.told)


def test_a_lone_result_long_after_the_others_is_asked_about():
    rows = league(left=0)
    n = len(rows) - 1
    place = own.place(changed(rows, n, date="2025-06-01"))
    assert any(f"Line {n + 2} has a score and the date 2025-06-01" in x for x in place.told)
    with pytest.raises(own.Refused, match="the last result, which is of 2025-06-01 on line 93"):
        own.place(changed(league(), 91, date="2025-06-01"))


def test_the_rules_name_margins_only_where_they_part_sides(opened):
    for kind, says in (("won", "points, lot"), ("level", "points, margins, lot")):
        assert opened(kind)[1].records.competition.notes[0].endswith(f": {says}")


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


PLAIN = ("Brighton & Hove Albion", "Shelter = Home", "Up > Down", "Hull", "St. Mary's (2nd XI)", "1",
         "-1", "Łódź and Sons", "ash", "Ash", "and", "Ashford Rovers")  # fmt: skip


@pytest.fixture(scope="module")
def ordinary():
    place = own.place(league(PLAIN), points="3-1-0")
    return place, Application([place])


@pytest.mark.parametrize("name", PLAIN)
def test_ordinary_names_can_be_asked_about(ordinary, name):
    place, app = ordinary
    id = next(k for k, v in place.names.items() if v == name)
    told = json.dumps(name, ensure_ascii=False)
    texts = [f"P({told} wins championship)", f"P({told} finishes last)",
             f"P({told} wins championship | Hull wins its next game)",
             f"P(Hull wins championship | {told} wins its next game)"]  # fmt: skip
    if name not in ("and", "1", "-1"):
        texts += [t.replace(told, name) for t in texts]
    for text in texts:
        code, got = asked(app, "/api/ask", question=text)
        assert code == 200, (text, got)
        assert (name if name != "1" else "") in json.dumps(got, ensure_ascii=False)
    says = f"{told} wins its next game"
    for view, more in (("believe", {"thing": says, "chance": "0.4"}), ("follow", {"given": says})):
        code, got = asked(app, f"/api/{view}", **more)
        assert code in (200, 202), (view, name, got)
    for of in ("path", "matters"):
        code, got = asked(app, "/api/centre", question=of, team=id)
        assert code == 200, (of, got)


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


def test_a_line_is_named_as_it_stands_in_the_file(file, capsys):
    lines = file.read_text(encoding="utf-8-sig").splitlines()
    lines[9] = lines[9].replace("2023-", "someday-", 2).replace("someday-", "2023-", 0)
    file.write_text("\n".join([lines[0], "", "", *lines[1:]]) + "\n", encoding="utf-8")
    assert command.main(["app", "--file", str(file), "--view", "today"]) == 2
    assert "line 12 has the date" in capsys.readouterr().err
    file.write_text("\n".join([*lines[:9], '"' + "x" * 200_000]) + "\n", encoding="utf-8")
    assert command.main(["app", "--file", str(file), "--view", "today"]) == 2
    assert "line 10 cannot be read as CSV: a quote is opened" in capsys.readouterr().err


def test_it_stops_quietly_while_it_learns(file, capsys, monkeypatch):
    def stop(*_, **__):
        raise KeyboardInterrupt

    monkeypatch.setattr(own.League, "learned", stop)
    assert command.main(["app", "--file", str(file)]) == 130
    assert capsys.readouterr().err.endswith("stopped\n")


@pytest.mark.parametrize(
    ("given", "says"),
    [
        (["--points", "3-1-0"], "go with --file"),
        (["--file", "{}", "--sport", "tennis"], "or --file"),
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


# What the page makes of it.


def _run(code, folder):
    """What the application's page makes of ``code``, with its own helpers cut from it."""
    import shutil

    if not shutil.which("node"):
        pytest.skip("nothing here runs JavaScript")
    file = folder / "run.js"
    file.write_text(code, encoding="utf-8")
    done = subprocess.run(["node", str(file)], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


PAGE = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")


def test_a_side_the_page_writes_into_a_question_can_be_read_there(ordinary, tmp_path):
    """The page's own questions, in the words the page writes them, asked of the server."""
    _, app = ordinary
    i = PAGE.index("const LANGUAGE=")
    code = PAGE[i : PAGE.index("\nasync function ask(", i)]
    teams = asked(app, "/api/shell")[1]["data"]["teams"]
    told = _run(f"const T={json.dumps(teams)},name=id=>T[id].name||T[id];{code}\n"
                "console.log(JSON.stringify([...Object.keys(T),'BOS','a.b','top','12']"
                ".map(inAsk)))", tmp_path)  # fmt: skip
    # One plain word stays as it is, so nothing changes in the leagues whose IDs are such words.
    assert told[-4:] == ["BOS", "a.b", '"top"', '"12"']
    assert len(told) == len(PLAIN) + 4
    for one in told[:-4]:
        code, answer = asked(app, "/api/ask", question=f"chance of champion({one})")
        assert code == 200, (one, answer)


def test_no_page_tells_an_hour_the_file_does_not_have(opened):
    rows, _, app = opened("points")
    code, told = asked(app, "/page/chronicle", {"draws": 1000})
    assert code == 200 and '"hours":false' in told.replace(" ", "")
    code, told = asked(app, "/page/night")
    assert code == 422 and "not its hour" in told
    code, told = asked(app, "/api/night")
    assert code == 200 and len(told["data"]["line"]) == 2
    code, told = asked(app, "/api/edition")
    ahead = min(r["date"] for r in rows if not r["home_score"])
    assert code == 200 and told["data"]["for"] == ahead


def test_the_table_has_what_is_won_so_far(opened):
    rows, place, app = opened("level")
    table = asked(app, "/api/explore")[1]["data"]["table"]
    names = {t: v["name"] for t, v in asked(app, "/api/shell")[1]["data"]["teams"].items()}
    last = max(r["season"] for r in rows)
    for row in table:
        side, now = names[row["team"]], row["now"]
        by = [int(r["home_score"]) - int(r["away_score"]) if r["home"] == side
              else int(r["away_score"]) - int(r["home_score"]) for r in rows
              if r["season"] == last and r["home_score"] and side in (r["home"], r["away"])]  # fmt: skip
        won, drew = sum(b > 0 for b in by), sum(b == 0 for b in by)
        assert (now["played"], now["won"], now["drew"]) == (len(by), won, drew)
        assert (now["points"], now["margin"]) == (3 * won + drew, sum(by))
