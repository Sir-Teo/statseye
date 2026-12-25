"""Somebody's own rules for sides that are level, and points that no game gave."""

import csv
import json
from dataclasses import replace
from datetime import date, datetime, timedelta
from fractions import Fraction
from itertools import product
from pathlib import Path
from time import sleep

import pytest

np = pytest.importorskip("numpy")

from statseye.engine.season import __main__ as command  # noqa: E402
from statseye.engine.season import own, server, workspace  # noqa: E402
from statseye.engine.season.application import Application  # noqa: E402
from statseye.engine.season.change import explain_changes  # noqa: E402
from statseye.engine.season.outlook import SeasonFuture  # noqa: E402
from statseye.engine.season.proof import certain  # noqa: E402
from statseye.engine.season.ranking import Table, rank, rank_many  # noqa: E402
from statseye.engine.season.refresh import refresh  # noqa: E402
from statseye.engine.season.settle import NO, OPEN, YES, came_about, places  # noqa: E402
from statseye.engine.season.snapshot import Given  # noqa: E402
from statseye.engine.season.travel import Clock, clocked, table  # noqa: E402
from statseye.gui import beside  # noqa: E402

SIDES = ("Ash", "Birch", "Cedar", "Dogwood", "Elm", "Fir", "Gorse", "Hazel")


def league(*given, **more):
    from test_engine_season_own import league as made

    return made(*given, **more)


def asked(app, path, s=None, **more):
    """What a view answers, waiting for as long as it is made in the background."""
    while True:
        code, _, text = server.respond(app, path, {**more, "s": json.dumps({"draws": 1000, **(s or {})})})
        if code != 202:
            return code, json.loads(text)
        sleep(0.05)


def small(seed=3, sides=4, years=4, left=0.34, kind="level"):
    """Four sides, with the last rounds of the last year still to come."""
    return league(SIDES[:sides], years=years, seed=seed, left=left, kind=kind)


def played(rows):
    return sorted({r["date"] for r in rows if r["home_score"]})


# With neither rule nothing is different.

BASE = {
    "level": ("0b9ba1827614c1d8", "a901feaa6091c2a8", "fa656108a5c38866"),
    "points": ("c5f66d7773e1e61e", "3ca3978816e12e6b", "4aaf656ec7dfd15f"),
    "won": ("0ba16830223bde9a", "030ad51cd6b4a446", "aac1a3912923adba"),
}
"""What the seasons of three invented files were called before there were such rules, at the end and
9 and 40 days before it. The name is made of every rule, game, side and result."""
FILE = ("The file has the day of a game, no hour and no time zone. A result counts as known at the "
        "midnight that ends its day, on a clock that has the file's own dates and is shown as UTC",
        "At every moment what this sport is like is found again from the results known by then "
        "alone. No later score has a part in it")  # fmt: skip
TOLD = {
    "level": (*FILE, "The table goes by points, then by the sum of the margins, then by lot. Games "
              "between those who are level, points taken away and play-offs are not in it",
              "A win is worth 3, a level game 1, a loss 0"),
    "points": (*FILE, "The table goes by points, then by the sum of the margins, then by lot. Games "
               "between those who are level, points taken away and play-offs are not in it",
               "A win is worth 1, a loss 0"),
    "won": (*FILE, "The table goes by points, then by lot. Games between those who are level, "
            "points taken away and play-offs are not in it", "A win is worth 1, a loss 0",
            "The file tells only who won and not by how much, so no margin is told and none parts "
            "sides that are level on points"),
}  # fmt: skip
CHANCES = {
    "level": {"Ash": 0.0, "Birch": 0.003, "Cedar": 0.0, "Dogwood": 0.799, "Elm": 0.0, "Fir": 0.0, "Gorse": 0.197, "Hazel": 0.001},
    "points": {"Ash": 0.0, "Birch": 0.012, "Cedar": 0.0, "Dogwood": 0.001, "Elm": 0.0, "Fir": 0.0, "Gorse": 0.987, "Hazel": 0.0},
    "won": {"Ash": 0.011, "Birch": 0.053, "Cedar": 0.0, "Dogwood": 0.006, "Elm": 0.0, "Fir": 0.052, "Gorse": 0.878, "Hazel": 0.0},
}  # fmt: skip
"""The chance of each side to end first, from 1,000 seasons, as it was told then."""


@pytest.mark.parametrize("kind", BASE)
@pytest.mark.parametrize("more", ({}, {"level": " ", "adjust": ""}, {"adjust": "\n \n"}))
def test_without_either_rule_everything_is_as_it_was(kind, more):
    points = "3-1-0" if kind == "level" else "1-0-0"
    place = own.place(league(kind=kind), points=points, name=f"{kind}.csv", **more)
    assert place.told == TOLD[kind]
    seasons = [place.read(place.end - timedelta(days=n)).season for n in (0, 9, 40)]
    assert tuple(s.id[:16] for s in seasons) == BASE[kind]
    assert "given" not in seasons[0].to_dict() and not seasons[0].given
    assert all("given" not in row.to_dict() for row in seasons[0].table().values())
    if not more:
        app = Application([place])
        rows = asked(app, "/api/explore")[1]["data"]["table"]
        # A draw or two may fall the other way where another machine rounds another way.
        assert {r["team"]: r["chances"]["champion"] for r in rows} == pytest.approx(
            CHANCES[kind], abs=2.1e-3
        )
        assert all(set(r["now"]) == {"played", "won", "drew", "lost", "points", "margin"}
                   for r in rows)  # fmt: skip


def test_the_rule_there_was_can_be_named_and_gives_the_same_table():
    rows = league()
    one, two = (own.place(rows, points="3-1-0", level=x) for x in ("", "margin"))
    a, b = (p.read(p.end).season for p in (one, two))
    assert a.competition.ranking == b.competition.ranking
    assert a.standings().to_dict() == b.standings().to_dict()
    a, b = (s.simulate(500, seed=1, provider=p.chances(s)) for s, p in ((a, one), (b, two)))
    assert np.array_equal(a._held["seed"], b._held["seed"])


# What parts sides that are level, held to the same rules written another way.


def by_hand(ids, games, given, codes, worth=(3, 1, 0)):
    """The order of a table with every tie nothing breaks, from a list of games and nothing else."""

    def points(t, among):
        got = [m if h == t else -m for h, a, m in games
               if t in (h, a) and h in among and a in among]  # fmt: skip
        return sum(worth[0] if m > 0 else worth[1] if m == 0 else worth[2] for m in got), len(got)

    def figure(code, t, tied):
        if code == "margin":
            return sum(m if h == t else -m if a == t else 0 for h, a, m in games)
        if code == "wins":
            return sum((m > 0 and h == t) or (m < 0 and a == t) for h, a, m in games)
        got, n = points(t, tied)
        return Fraction(got, n) if n else None

    def part(tied):
        for code in codes if len(tied) > 1 else ():
            held = {t: figure(code, t, tied) for t in tied}
            if code == "lot":
                break
            if None in held.values() or len(set(held.values())) == 1:
                continue
            return [x for mark in sorted(set(held.values()), reverse=True)
                    for x in part([t for t in tied if held[t] == mark])]  # fmt: skip
        return [tuple(sorted(tied))]

    total = {t: points(t, ids)[0] + given.get(t, 0) for t in ids}
    return [x for mark in sorted(set(total.values()), reverse=True)
            for x in part([t for t in ids if total[t] == mark])], total  # fmt: skip


ORDERS = ("each other", "each other, margin", "margin, each other", "wins, each other, margin",
          "Head-to-head , Goal difference, lot", "each_other, wins")  # fmt: skip


@pytest.mark.parametrize("level", ORDERS)
def test_many_tables_have_the_order_the_rules_give_by_hand(level):
    """Also where only some of the games between those who are level were played, where nobody met
    anybody yet, and where all of them are level."""
    place = own.place(small(sides=6), points="3-1-0", level=level)
    rules, r = place.records.competition, np.random.default_rng(5)
    codes, ids, n = rules.ranking.two, rules.ids, 6
    assert codes[-1] == "lot" and codes == rules.ranking.many
    split, tables = 0, []
    for _ in range(400):
        games = [(ids[a], ids[b], int(r.integers(-1, 2))) for a in range(n) for b in range(n)
                 if a != b and r.random() < r.choice((0.2, 0.6, 1))]  # fmt: skip
        given = {ids[k]: int(r.integers(-4, 5)) for k in r.choice(n, 2, replace=False)}
        wins, draws, margin = np.zeros((n, n), int), np.zeros((n, n), int), np.zeros(n, int)
        for h, a, m in games:
            i, j = ids.index(h), ids.index(a)
            if m:
                wins[(i, j) if m > 0 else (j, i)] += 1
            else:
                draws[i, j] += 1
                draws[j, i] += 1
            margin[i] += m
            margin[j] -= m
        extra = np.array([given.get(t, 0) for t in ids])
        tables.append((wins, draws, margin, extra))
        order, total = by_hand(ids, games, given, codes)
        made = rank(rules, Table(wins, draws, margin, given=extra))
        assert [tuple(sorted(x)) for x in made.orders[next(iter(made.orders))]] == order
        assert made.points == total
        many = rank_many(rules, wins[None], draws[None], margin[None], given=extra)
        seeds = {t: 1 + sum(len(y) for y in order[:k]) for k, x in enumerate(order) for t in x}
        assert dict(zip(ids, many.seed[0].tolist(), strict=True)) == seeds
        assert many.tied[0].tolist() == [any(t in x and len(x) > 1 for x in order) for t in ids]
        split += sum(len(x) > 1 for x in order)
    assert split  # Some were left to a lot.


# Every way a small season can still go.


def ways(season):
    """Every result of the games left, with the games of the whole season as it would then be."""
    over = [(f.home, f.away, f.result.margin) for f in season.settled]
    for how in product((1, 0, -1), repeat=len(season.remaining)):
        yield [*over, *((f.home, f.away, m) for f, m in zip(season.remaining, how, strict=True))]


@pytest.mark.parametrize("seed", range(6))
def test_what_is_settled_is_what_every_way_the_season_can_go_says(seed):
    rows = small(seed)
    ids = SIDES[:4]
    for adjust in ((), ("Ash -5", "Birch +4"), ("Cedar +9",), tuple(f"{t} -7" for t in ids[:3])):
        place = own.place(rows, points="3-1-0", level="each other", adjust=adjust)
        season = place.read(place.end).season
        assert len(season.remaining) == 4
        given = {}
        for g in season.given:
            given[g.team] = given.get(g.team, 0) + g.points
        assert len(given) == len(adjust)
        best, worst = dict.fromkeys(ids, 9), dict.fromkeys(ids, 0)
        most = dict.fromkeys(ids, -99)
        for games in ways(season):
            total = by_hand(ids, games, given, ())[1]
            for t in ids:
                best[t] = min(best[t], 1 + sum(total[o] > total[t] for o in ids))
                worst[t] = max(worst[t], sum(total[o] >= total[t] for o in ids))
                most[t] = max(most[t], total[t])
        for t in ids:
            # A tie is held against whoever claims something, so a level side is told as open.
            assert places(season, t) == (best[t], worst[t])
            want = YES if worst[t] == 1 else NO if best[t] > 1 else OPEN
            assert came_about(season, t, "champion") == want
            proof = certain(season, t, 1)
            assert proof.best == most[t]
            assert proof.won == season.standings().points[t] == season.table()[t].points((3, 1, 0))


@pytest.mark.parametrize("level", ORDERS[:4])
def test_every_simulated_season_counts_the_points_and_goes_by_the_rules(level):
    rows, ids = small(5), SIDES[:4]
    adjust = ("Ash -4", f"Birch +3 {played(rows)[-1]}", f"Birch -1 {played(rows)[-2]}")
    given = {"Ash": -4, "Birch": 2}
    place = own.place(rows, points="3-1-0", level=level, adjust=adjust)
    season = place.read(place.end).season
    codes = season.competition.ranking.two
    future = season.simulate(250, seed=2, provider=place.chances(season))
    plan, held, seen = future.plan, future._held, set()
    assert set(plan.teams) == set(ids)
    points = {t: future.columns["team", t, "points"] for t in ids}
    for row in range(future.rows):
        path = future.path(row)
        games = [(f.home, f.away, f.result.margin) for f in path.season.settled]
        assert len(games) == len(season.settled) + 4
        order, total = by_hand(ids, games, given, codes)
        assert {t: int(points[t][row]) for t in ids} == total
        at = 1
        for tied in order:
            # A lot parts those nothing else does, so each of them has one of these places.
            seeds = sorted(int(held["seed"][row, plan.at[t]]) for t in tied)
            assert seeds == list(range(at, at + len(tied)))
            at += len(tied)
        seen.add(tuple(order))
        # One season told on its own has the same table.
        told = path.standings
        assert [tuple(sorted(x)) for x in next(iter(told.orders.values()))] == order
        assert told.points == total
    assert not held["tied"].any() and len(seen) > 5
    last = max(date.fromisoformat(r["date"]) for r in rows)
    assert all(np.array_equal(future.columns["team", t, f"points@{last}"], points[t]) for t in ids)
    # Points of the games to come have nothing of it.
    left = future.team("Ash").points_left()
    assert future.mean(future.team("Ash").points).value == pytest.approx(
        season.standings().points["Ash"] + future.mean(left).value
    )


def test_a_what_if_counts_them_too():
    rows = small(5)
    place = own.place(rows, points="3-1-0", adjust="Ash -4")
    app, plain = Application([place]), Application([own.place(rows, points="3-1-0")])
    games = place.read(place.end).season.remaining
    force = {f.id: {"home": 2, "away": 0} for f in games}
    one, two = (a.world(a.select({"draws": 200, "scenario": {"force": force}})) for a in (app, plain))
    for world, given in ((one, -4), (two, 0)):
        total = by_hand(SIDES[:4], [(f.home, f.away, f.result.margin) for f in world.season.settled]
                        + [(f.home, f.away, 2) for f in games], {"Ash": given}, ())[1]  # fmt: skip
        for t in SIDES[:4]:
            assert world.future.mean(world.future.team(t).points).value == pytest.approx(total[t])
    # And a result of the past that went another way.
    game = one.season.settled[-1]
    s = {"draws": 200, "scenario": {"force": {game.id: {"home": 0, "away": 9, "rewrite": True}}}}
    a, b = (x.world(x.select(s)).season.standings().points for x in (app, plain))
    assert {t: a[t] - b[t] for t in a} == {"Ash": -4, "Birch": 0, "Cedar": 0, "Dogwood": 0}


# In time.


def test_a_later_deduction_leaves_every_earlier_day_as_it_was():
    rows = league()
    days = played(rows)
    first, second = days[-6], days[-3]
    plain, one, two, other = (
        own.place(rows, points="3-1-0", adjust=x)
        for x in ("", f"Dogwood -8 {first}", f"Dogwood -8 {first}\nGorse -5 {second}",
                  f"Dogwood -8 {first}\nGorse +7 {second}\nAsh +1 {second}")
    )  # fmt: skip
    ends = [datetime.fromisoformat(f"{d}T00:00+00:00") + timedelta(days=1) for d in (first, second)]
    apps = [Application([p]) for p in (plain, one, two, other)]
    for at, alike in ((ends[0] - timedelta(seconds=1), (0, 1, 2, 3)), (ends[0], (1, 2, 3)),
                      (ends[1] - timedelta(seconds=1), (1, 2, 3)), (ends[1], (2,))):  # fmt: skip
        worlds = [a.world(a.select({"cutoff": at.isoformat(), "draws": 300})) for a in apps]
        ids = [w.season.id for w in worlds]
        assert len({ids[k] for k in alike}) == 1 and ids.count(ids[alike[0]]) == len(alike)
        # Whatever is worked out for such a day has one name too, and so are the answers one.
        assert len({worlds[k].future.id for k in alike}) == 1
        assert len({json.dumps(asked(apps[k], "/api/explore", {"cutoff": at.isoformat(), "draws": 300})
                               [1]["data"]["table"]) for k in alike}) == 1  # fmt: skip
        # They say nothing of who is good.
        assert len({w.future.provider.id for w in worlds}) == 1
    for place, points in ((one, 0), (two, -5), (other, 7)):
        before, after = (place.read(t).season for t in (ends[1] - timedelta(seconds=1), ends[1]))
        assert before.table()["Gorse"].given == 0 and after.table()["Gorse"].given == points
        assert place.records.between(ends[1] - timedelta(seconds=1), ends[1])
    marks = two.records.watermarks()
    told = [k for t, k, _ in two.records.arrived((ends[0], marks), (ends[1], marks)) if t == ends[1]]
    assert told.count("points") == 1
    # A clock that stands earlier does not know it either.
    held = clocked(two, Clock(ends[1] - timedelta(hours=1), "UTC"))
    assert [g.team for g in held.read(held.end).season.given] == ["Dogwood"]


def test_what_moved_a_chance_names_them_and_the_parts_add_up():
    rows = league()
    day = played(rows)[-2]
    place = own.place(rows, points="3-1-0", adjust=f"Dogwood -8 {day}")
    app = Application([place])
    told = asked(app, "/api/trace", team="Dogwood", back="2")[1]["data"]
    (step,) = [x for x in told["steps"] if x["kind"] == "points"]
    assert step["news"] == {"points": [["Dogwood", -8]]} and step["fixture"] is None
    assert step["change"] < -0.3 and step["strength"] == 0
    assert step["told"].startswith(str(date.fromisoformat(day) + timedelta(days=1)))
    change = told["now"]["chance"] - told["opening"]["chance"]
    assert sum(x["change"] for x in told["steps"]) == pytest.approx(change, abs=1e-9)
    why = asked(app, "/api/insight", of="why", team="Dogwood", back="2")[1]["data"]
    kinds = {k["kind"]: k for k in why["kinds"]}
    assert kinds["points"]["by"] < -0.3 and "taken away" in kinds["points"]["words"]
    assert abs(why["left"]) < 1e-9
    assert next(p for p in why["parts"] if p["kind"] == "points")["game"] is None
    # Of a file without any there is no such kind of news.
    plain = Application([own.place(rows, points="3-1-0")])
    why = asked(plain, "/api/insight", of="why", team="Dogwood", back="2")[1]["data"]
    assert "points" not in {k["kind"] for k in why["kinds"]}


def test_a_season_brought_up_to_date_is_the_one_played_afresh():
    rows = small(5)
    place = own.place(rows, points="3-1-0", adjust=f"Ash -4 {played(rows)[-1]}\nCedar +2")
    a, b = (place.read(t).season for t in (place.end - timedelta(days=1), place.end))
    was = a.simulate(300, seed=4, provider=place.chances(a))
    now, reuse = refresh(was, b, provider=place.chances(b))
    fresh = b.simulate(300, seed=4, provider=place.chances(b))
    assert now.id == fresh.id
    assert np.array_equal(now._held["seed"], fresh._held["seed"])
    # Also where nothing else is new, so that every game could have been taken over.
    bare = replace(b, given=()).simulate(300, seed=4, provider=place.chances(b))
    now, reuse = refresh(bare, b, provider=place.chances(b))
    assert now.id == fresh.id != bare.id and reuse.why == "points were taken away or given"
    assert np.array_equal(now._held["seed"], fresh._held["seed"])
    assert not np.array_equal(now._held["seed"], bare._held["seed"])
    what = {t: fresh.team(t).champion for t in SIDES[:4]}
    for x in explain_changes(was, fresh, what).values():
        assert x.news["points"] == 1 and x.residual == pytest.approx(0, abs=1e-12)
    assert isinstance(fresh, SeasonFuture)
    # And one that was kept is read back whole.
    held = json.loads(json.dumps(b.to_dict()))
    assert workspace.restore(held, b.competition).id == b.id
    assert workspace.restore(held, b.competition).given == b.given
    held["given"][0]["points"] += 1
    with pytest.raises(ValueError, match="not the one it was saved as"):
        workspace.restore(held, b.competition)


def test_points_taken_after_the_last_result_are_in_the_last_table():
    rows = league(left=0)
    last = date.fromisoformat(max(r["date"] for r in rows))
    place = own.place(rows, points="3-1-0", adjust=f"Dogwood -40 {last + timedelta(days=20)}")
    assert place.end.date() == last + timedelta(days=21)
    before, after = (place.read(t).season for t in (place.end - timedelta(days=1), place.end))
    assert table(before)[-1]["team"] != "Dogwood" and table(after)[-1]["team"] == "Dogwood"
    assert came_about(after, "Dogwood", "last") == YES
    # While games are to come, those of the days between are to be played yet.
    rows = league()
    last = date.fromisoformat(played(rows)[-1])
    place = own.place(rows, points="3-1-0", adjust=f"Dogwood -3 {last + timedelta(days=10)}")
    app = Application([place])
    world = app.world(app.select({"draws": 300}))
    assert not world.refused and len(world.season.remaining) == sum(not r["home_score"] for r in rows)
    assert any("no score and a date gone by" in x for x in place.told)
    # Before any game a season may have points already.
    rows = [r | ({"home_score": "", "away_score": ""} if r["season"] == "2024" else {}) for r in rows]
    place = own.place(rows, points="3-1-0", adjust=["Ash +6", "Birch -2 2024-02-01"])
    assert place.end == datetime.fromisoformat("2024-02-02T00:00+00:00")
    assert place.read(place.start).season.table()["Birch"].given == 0
    assert {g.team for g in place.read(place.end).season.given} == {"Ash", "Birch"}


# Every place where points are told.


def test_every_view_tells_the_same_points():
    rows = league()
    day = played(rows)[-3]
    place = own.place(rows, points="3-1-0", level="each other, margin",
                      adjust=[f"Dogwood -8 {day}", "Birch +2"])  # fmt: skip
    app = Application([place])
    season = place.read(place.end).season
    want = season.standings().points
    now = {r["team"]: r["now"] for r in asked(app, "/api/explore")[1]["data"]["table"]}
    assert {t: r["points"] for t, r in now.items()} == want
    assert now["Dogwood"]["given"] == -8 and now["Birch"]["given"] == 2 and "given" not in now["Ash"]
    assert {r["team"]: r["points"] for r in table(season)} == want
    assert want["Dogwood"] == 3 * now["Dogwood"]["won"] + now["Dogwood"]["drew"] - 8
    body = asked(app, "/api/ask", question="average points(Dogwood)")[1]["data"]["answers"][0]
    (count,) = body["rows"][0]["counts"]
    assert (count["so_far"], count["given"]) == (want["Dogwood"], -8)
    assert f"{want['Dogwood']} so far, 8 taken away among them, and 5 games left" in body["text"]
    mean = body["rows"][0]["value"]
    assert want["Dogwood"] <= mean <= want["Dogwood"] + 15
    ahead = {r["team"]: r["points"] for r in asked(app, "/api/explore")[1]["data"]["table"]}
    assert ahead["Dogwood"] == pytest.approx(mean)
    (group,) = asked(app, "/api/final")[1]["data"]["table"]["groups"]
    for r in group["teams"]:
        assert r["final"]["mean"] == pytest.approx(ahead[r["team"]])
    # Won and drawn games stay what they were.
    text = asked(app, "/api/ask", question="average wins(Dogwood)")[1]["data"]["answers"][0]["text"]
    assert f"{now['Dogwood']['won']} so far, and" in text
    # Nothing is said to have been counted for it.
    assert "never counted" in place.note


def page(app, name):
    """The data in one of the pages, waiting for as long as it is made in the background."""
    while True:
        code, _, text = server.respond(app, f"/page/{name}", {"s": json.dumps({"draws": 300})})
        if code != 202:
            assert code == 200, text[:500]
            held = text.split('id="data">', 1)[1].split("</script>", 1)[0]
            return json.loads(held)
        sleep(0.05)


@pytest.mark.parametrize("level", ("each other, margin", "wins, each other", "margin"))
@pytest.mark.parametrize("kind", ("level", "points"))
def test_every_table_and_its_steps_can_be_sent_to_a_page(level, kind):
    rows = league(kind=kind)
    day = played(rows)[-3]
    place = own.place(rows, points="3-1-0", level=level, adjust=f"Dogwood -8 {day}")
    season = place.read(place.end).season
    told = season.standings()
    assert json.loads(json.dumps(told.to_dict()))["points"] == told.points
    if level.startswith("each other") and kind == "level":
        # Sides that have met are level at some time, or this would show nothing.
        met = [s for n in range(0, 90, 3)
               for s in place.read(place.end - timedelta(days=n)).season.standings().steps
               if s.criterion == "each_other" and s.values]  # fmt: skip
        assert met and all(json.dumps(s.to_dict()) and str(s) for s in met)
    app = Application([place])
    (look,) = page(app, "season")["looks"]
    (sport,) = page(app, "explorer")["sports"].values()
    (seen,) = sport["season"]["looks"]
    for held in (look, seen):
        assert held["now"]["points"] == told.points
        # The record is not all there is to the points, and the row says so.
        assert {r["team"]: r["given"] for r in held["standings"] if "given" in r} == {"Dogwood": -8}
    (group,) = asked(app, "/api/final")[1]["data"]["table"]["groups"]
    assert {r["team"]: r["now"]["given"] for r in group["teams"] if "given" in r["now"]} == {
        "Dogwood": -8}  # fmt: skip


def test_what_is_certain_is_told_in_points_once_some_were_taken_or_given():
    app = Application([own.place(small(), points="3-1-0", adjust="Birch +2")])
    (look,) = page(app, "season")["looks"]
    held = [c for claims in look["certain"].values() for c in claims]
    assert {c["unit"] for c in held} == {"points"}
    birch = next(r for r in look["standings"] if r["team"] == "Birch")
    claim = look["certain"]["Birch"][0]
    assert claim["won"] == 3 * birch["won"] + birch["drew"] + 2 and birch["given"] == 2
    # Points, for so many games cannot be won.
    assert claim["guarantee"] > birch["won"] + claim["left"]
    text = (Path(server.__file__).parent / "page.html").read_text(encoding="utf-8")
    assert "certain with ${c.guarantee} ${unit}" in text
    assert "const unit=held[0].unit;" in text


def test_what_is_certain_is_told_in_points_where_points_are_counted():
    # 3 points a win: a number of points told as wins would be false.
    (look,) = page(Application([own.place(small(), points="3-1-0")]), "season")["looks"]
    assert {c["unit"] for held in look["certain"].values() for c in held} == {"points"}


def test_a_season_that_is_over_is_listed_by_the_rule_that_was_chosen():
    against = 0
    for seed in range(8, 13):
        rows = league(kind="level", left=0, seed=seed)
        place = own.place(rows, points="3-1-0", level="each other, margin")
        season = place.read(place.end).season
        rows = asked(Application([place]), "/api/explore",
                     {"cutoff": place.end.isoformat()})[1]["data"]["table"]  # fmt: skip
        order = season.standings().orders
        want = [t for tied in next(iter(order.values())) for t in sorted(tied)]
        assert [r["team"] for r in rows] == want
        margin = {r["team"]: (r["now"]["points"], r["now"]["margin"]) for r in rows}
        against += sorted(want, key=lambda t: margin[t], reverse=True) != want
    assert against, "the rule and the margins never disagreed"


def test_a_day_whose_only_news_is_a_deduction_says_so():
    from statseye.engine.season.chronicle import _projection
    from statseye.engine.season.timeline import Projector

    rows = league()
    days = [date.fromisoformat(d) for d in played(rows)]
    quiet = next(a + timedelta(days=2) for a, b in zip(days[-20:], days[-19:], strict=False)
                 if (b - a).days > 3)  # fmt: skip
    found = {}
    for adjust in ("", ["Birch +2", f"Gorse -20 {quiet}"]):
        place = own.place(rows, points="3-1-0", adjust=adjust)
        projector = Projector(place.records, place.provider, draws=100, seed=1)
        night = datetime.fromisoformat(f"{quiet}T00:00:00+00:00")
        found[bool(adjust)] = [projector.at(night + timedelta(days=n)) for n in range(4)]
    assert [p.record["news"] for p in found[False][1:]] == [[]] * 3
    first, after, *later = found[True]
    assert not first.refused and not after.refused
    assert all(x["kind"] != "points" for x in first.record["news"])
    item = {"kind": "points", "fixture": None, "team": "Gorse", "points": -20}
    assert after.record["news"] == [item] and all(p.record["news"] == [] for p in later)
    # It reaches the page, and has words there.
    assert _projection(after, {})["news"] == [{k: v for k, v in item.items() if v is not None}]
    text = (Path(server.__file__).parent / "chronicle.html").read_text(encoding="utf-8")
    assert 'fresh=p.news.filter(x=>x.fixture||x.kind==="points")' in text


# The words for both, and what is refused.


def test_the_page_says_which_rules_are_in_force():
    rows = league()
    place = own.place(rows, points="3-1-0", level="wins, each other",
                      adjust=["Ash -1", "Birch +2 2024-09-01"])  # fmt: skip
    said = "\n".join(place.told)
    assert ("The table goes by points, then by the games won, then by the points a game in the games "
            "between those who are level, then by lot. Play-offs are not in it") in said  # fmt: skip
    assert "1 point is taken from Ash, taken to be known from the start of the season" in said
    assert "2 points are given to Birch, known from the midnight that ends 2024-09-01" in said
    assert "Margins part nobody here" in said
    # The rules of an earlier day do not give away what was decided later.
    assert "Birch" not in "".join(place.records.competition.notes)
    assert place.records.competition.notes == (
        "the rules are as they were given: points, wins, each other, lot",
    )


def test_names_with_spaces_commas_and_numbers():
    names = ("Schalke 04", "Bodø/Glimt", "Club, The", "Side -3", "1. FC 2024-01-01", "Ash  Vale")
    adjust = ["Schalke 04 -8 2024-09-01", "Bodø/Glimt −1", "Club, The +3 2024-09-01", "Side -3 -2",
              "1. FC 2024-01-01 +4 2024-09-02", "Side -3 +7 2024-09-01", "Ash Vale –5"]  # fmt: skip
    place = own.place(league(names), points="3-1-0", adjust="\r\n".join(adjust))
    ids = place.provider.league.names
    assert [(g.team, g.points) for g in place.records.given] == [
        (ids["Ash  Vale"], -5), (ids["Bodø/Glimt"], -1), (ids["Side -3"], -2),
        (ids["Club, The"], 3), (ids["Schalke 04"], -8), (ids["Side -3"], 7),
        (ids["1. FC 2024-01-01"], 4)]  # fmt: skip
    assert place.records.given[3].known_at.isoformat() == "2024-09-02T00:00:00+00:00"


def test_a_comma_after_the_side_or_the_points_does_no_harm():
    names = ("Ash", "Ash,", "Side -3", "Elm")
    lines = ["Ash -8, 2024-02-26", "Ash, -7, 2024-02-26", "Elm, -8, 2024-02-26,", "Elm, +0001"]
    place = own.place(league(names), points="3-1-0", adjust=lines)
    ids = place.provider.league.names
    assert {(g.team, g.points, g.known_at and g.known_at.date().isoformat())
            for g in place.records.given} == {
        (ids["Ash"], -8, "2024-02-27"), (ids["Ash,"], -7, "2024-02-27"),
        (ids["Elm"], -8, "2024-02-27"), (ids["Elm"], 1, None)}  # fmt: skip
    # What stands before the points is the side, also where it looks like points itself.
    with pytest.raises(own.Refused, match=r"Write -8 or \+8"):
        own.place(league(names), points="3-1-0", adjust="Side -3 8")


TOMORROW = date.today() + timedelta(days=3)


@pytest.mark.parametrize(
    ("more", "says"),
    [
        ({"adjust": "Ahs -8"}, "'Ahs' takes no part in the season 2024. Near to it is Ash"),
        ({"adjust": "Everton -8"}, "takes no part in the season 2024. The sides are Ash, Birch"),
        ({"adjust": "Ash 8"}, "does not say whether the points were taken away or given. Write -8"),
        ({"adjust": "Ash 8 2024-09-01"}, "Write -8 or +8"),
        ({"adjust": "Ash -1.5"}, "in whole numbers"),
        ({"adjust": "Ash -1,5 2024-09-01"}, "in whole numbers"),
        ({"adjust": "Ash -0"}, "between 1 and 1000"),
        ({"adjust": "Ash -5000"}, "between 1 and 1000"),
        ({"adjust": "Ash -" + "9" * 5000}, "between 1 and 1000"),
        ({"adjust": "Ash -8 26 Feb 2024"}, "the date 26 Feb 2024, which cannot be read"),
        ({"adjust": "Ash -8, 26 February"}, "the date 26 February, which cannot be read"),
        ({"adjust": "Ash -8 26/02/2024"}, "the date 26/02/2024, which cannot be read"),
        ({"adjust": "Ash -8 2024-02-30"}, "the date 2024-02-30, which cannot be read"),
        ({"adjust": f"Ash -8 {TOMORROW}"}, "a day that is still to come"),
        ({"adjust": "Ash"}, "does not have a side and its points"),
        ({"adjust": "Ash 2024-02-26"}, "does not have a side and its points"),
        ({"adjust": "-8"}, "does not have a side and its points"),
        ({"adjust": "Ash -8\nBirch -1\nAsh -2"}, "Ash has points twice without a day"),
        ({"adjust": ["Ash -8 2024-09-01", "Ash +4 2024-09-01"]}, "twice on 2024-09-01"),
        ({"level": "goals scored"}, "only the margin is played out and not both scores"),
        ({"level": "margin, away goals"}, "away goals cannot part sides"),
        ({"level": "fair play"}, "'fair play' is no rule for sides that are level"),
        ({"level": "margin,,wins"}, "'nothing' is no rule"),
        ({"level": "margin, goal difference"}, "margin is there twice"),
        ({"level": "lot, margin"}, "no rule can come after it"),
    ],
)  # fmt: skip
def test_what_cannot_be_read_is_refused_with_a_way_out(more, says):
    with pytest.raises(own.Refused) as why:
        own.place(league(), points="3-1-0", **more)
    assert says in str(why.value)
    # The page of the browser asks the same.
    with pytest.raises(own.Refused):
        beside.check(dict(rows=league(), points="3-1-0", name="x.csv", **more))


def test_margins_part_nobody_where_the_file_has_none():
    with pytest.raises(own.Refused, match="only who won and not by how much"):
        own.place(league(kind="won"), level="each other, margin")
    place = own.place(league(kind="won"), level="each other", adjust="Ash +1")
    season = place.read(place.end).season
    future = season.simulate(300, seed=1, provider=place.chances(season))
    assert not future._held["tied"].any()


def test_points_are_only_for_who_plays_and_only_once_they_are_known():
    place = own.place(league(), points="3-1-0")
    season = place.read(place.end).season
    with pytest.raises(ValueError, match="not one of the teams"):
        replace(season, given=(Given("Nobody", -3),))
    with pytest.raises(ValueError, match="only after the cutoff"):
        replace(season, given=(Given("Ash", -3, place.end + timedelta(days=1)),))


# The command, and the page.


def test_the_command_takes_both(tmp_path, capsys):
    path, rows = tmp_path / "league.csv", league()
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    given = ["app", "--file", str(path), "--points", "3-1-0", "--level", "each other, margin",
             "--adjust", f"Dogwood -8 {played(rows)[-2]}", "--adjust", "Ash +3"]  # fmt: skip
    assert command.main([*given, "--view", "explore"]) == 0
    body = json.loads(capsys.readouterr().out)
    now = {r["team"]: r["now"] for r in body["data"]["table"]}
    assert (now["Dogwood"]["given"], now["Ash"]["given"]) == (-8, 3)
    assert command.main([*given, "--adjust", "Ash +4", "--view", "explore"]) == 2
    assert "Ash has points twice" in capsys.readouterr().err
    for more in (["--level", "margin"], ["--adjust", "Ash -8"]):
        assert command.main(["app", *more, "--view", "today"]) == 2
        assert "--level and --adjust go with --file" in capsys.readouterr().err


def test_the_page_of_the_browser_hands_both_over_in_memory():
    import threading
    from urllib.parse import urlencode

    from test_gui import ask, written

    from statseye.gui.desk import Desk
    from statseye.gui.server import Server

    rows, wait = league(), sleep
    with Server(Desk(), 0) as page:
        threading.Thread(target=page.serve_forever, daemon=True).start()
        file = ask(page, "POST", "/api/open?name=mine.csv", written(rows).encode())[1]["file"]

        def opened(**more):
            path = f"/api/explore?{urlencode({'file': file, 'points': '3-1-0', **more})}"
            status, told = ask(page, "POST", path)
            while told.get("state") == "starting":
                wait(0.1)
                status, told = ask(page, "GET", f"/api/explore?file={file}")
            return status, told

        for more, says in (({"adjust": "Ahs -3"}, "Near to it is Ash."),
                           ({"level": "goals"}, "not both scores")):  # fmt: skip
            status, told = opened(**more)
            assert status == 422 and says in told["refused"] and page.mine._process is None
        status, told = opened(level="each other, margin",
                              adjust=f"Dogwood -8 {played(rows)[-2]}\nAsh +3")  # fmt: skip
        assert (status, told["state"]) == (200, "open"), told
        process = page.mine._process
        assert process.args[-1] == "own" and "Dogwood" not in " ".join(process.args)
        from urllib.request import urlopen

        with urlopen(f"{told['address']}api/explore", timeout=60) as got:
            now = {r["team"]: r["now"] for r in json.load(got)["data"]["table"]}
        assert (now["Dogwood"]["given"], now["Ash"]["given"]) == (-8, 3)
        with urlopen(f"{told['address']}api/shell", timeout=60) as got:
            assert "8 points are taken from Dogwood" in got.read().decode()
        # The same again leaves it as it is, and another rule opens another.
        assert opened(level="margin")[1]["state"] == "open" and process.poll() is not None
        page.shutdown()


def test_the_pages_have_words_for_them():
    folder = Path(server.__file__).parent
    for name in ("application.html", "chronicle.html"):
        text = (folder / name).read_text(encoding="utf-8")
        assert 'x.kind==="points"' in text and '"taken from":"given to"' in text
    text = (Path(beside.__file__).parent / "page" / "app.js").read_text(encoding="utf-8")
    assert "If level on points" in text and "Points taken or given" in text
    for name in ("application.html", "chronicle.html", "explorer.html", "page.html"):
        assert "takenAway(" in (folder / name).read_text(encoding="utf-8")
