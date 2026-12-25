"""Sides level on points parted by what they scored, and the scores that are played out for it."""

import json
import random
from dataclasses import replace
from datetime import date, timedelta
from time import sleep

import pytest

np = pytest.importorskip("numpy")

from test_engine_season_own import SIDES, league  # noqa: E402

from statseye import any_sport, exact  # noqa: E402
from statseye.engine.season import own, scored, server, workspace  # noqa: E402
from statseye.engine.season.application import Application  # noqa: E402
from statseye.engine.season.ranking import Table, rank, rank_many  # noqa: E402
from statseye.engine.season.refresh import refresh  # noqa: E402
from statseye.engine.season.settle import NO, OPEN, YES, came_about, places  # noqa: E402
from statseye.engine.season.simulate import run  # noqa: E402

DRAWS = 1500


def sets(best=3, dead=False, left=0.4, seed=4):
    """A league whose matches are over once a side has won so many sets, or that plays all of them."""
    r, rows = random.Random(seed), []
    for x in league(left=left, seed=seed):
        h = a = 0
        while h + a < 2 * best - 1 and (dead or max(h, a) < best):
            h, a = (h + 1, a) if r.random() < 0.4 + 0.03 * SIDES.index(x["home"]) else (h, a + 1)
        both = {"home_score": str(h), "away_score": str(a)} if x["home_score"] else {}
        rows.append(x | both)
    return rows


def several():
    """Two leagues in one file. In the second three times as much is scored."""
    other = [r | {"home": r["home"] + " B", "away": r["away"] + " B", "competition": "B"} | {
        f"{s}_score": r[f"{s}_score"] and str(int(r[f"{s}_score"]) + 3) for s in ("home", "away")
    } for r in league(seed=9)]  # fmt: skip
    return [r | {"competition": "A"} for r in league()] + other


FILES = {
    "level": (lambda: league(), {"points": "3-1-0"}),
    "points": (lambda: league(kind="points"), {}),
    "sets": (lambda: sets(), {}),
    "all sets": (lambda: sets(2, dead=True), {}),
    "several": (several, {"points": "3-1-0", "competition": "A"}),
}


@pytest.fixture(scope="module")
def opened():
    held = {}

    def one(kind, level):
        if (kind, level) not in held:
            place = own.place(FILES[kind][0](), level=level, **FILES[kind][1])
            season = place.read(place.end).season
            future = season.simulate(DRAWS, seed=6, provider=place.chances(season))
            held[kind, level] = place, season, future
        return held[kind, level]

    return one


def asked(app, path, s=None, **more):
    while True:
        code, _, text = server.respond(app, path, {**more, "s": json.dumps({"draws": 400, **(s or {})})})
        if code != 202:
            return code, json.loads(text)
        sleep(0.05)


def scores(future, start=0, count=None):
    """What both sides scored in each season and game that is played out."""
    held = run(future.plan, start, count or future.draws, detail=True)
    home, gap = held["goals"].astype(int), held["gap"].astype(int)
    return home, home - gap, gap


# The scores go with the margins, and change nothing else.


@pytest.mark.parametrize("kind", FILES)
def test_scores_go_with_the_very_margins_there_were(opened, kind):
    (_, _, plain), (place, season, future) = (opened(kind, x) for x in ("margin", "margin, scored"))
    for name in ("outcome", "margin", "wins"):
        assert np.array_equal(plain._held[name], future._held[name])
    gaps = run(plain.plan, 0, DRAWS, detail=True)["gap"]
    home, away, gap = scores(future)
    assert np.array_equal(gap, gaps) and home.dtype.kind == "i"
    assert min(home.min(), away.min()) >= 0  # And both are whole, so the total has the margin's parity.
    # Nobody's chance to win a game is another, and points are what they were.
    provider = place.chances(season)
    other = opened(kind, "margin")[0].chances(opened(kind, "margin")[1])
    assert [provider._told[id] for id in provider.coming] == [other._told[id] for id in other.coming]
    assert "goals" not in run(plain.plan, 0, 5, detail=True) and not other.goals
    if "sets" not in kind:  # There the total follows from the margin, however that is drawn.
        was = [f.result.home + f.result.away for f in season.settled]
        assert (home + away).mean() == pytest.approx(np.mean(was), rel=0.12)


def test_a_match_that_ends_with_so_many_sets_does_so_here(opened):
    home, away, gap = scores(opened("sets", "scored")[2])
    fine = np.abs(gap) <= 3
    assert (np.maximum(home, away)[fine] == 3).all() and fine.mean() > 0.85  # Margins may go beyond it.
    home, away, gap = scores(opened("all sets", "scored")[2])
    fine = np.abs(gap) <= 3
    # Where the same is scored in every game nothing can be learned of it, and past games are read as they are.
    assert set((home + away)[fine & (gap % 2 != 0)].tolist()) == {3}


def test_of_several_leagues_the_own_one_says_how_much_is_scored(opened):
    place, season, future = opened("several", "margin, scored")
    assert place.chances(season).held.both is None
    home, away, _ = scores(future)
    assert (home + away).mean() < 4  # In the other it is about nine.


def test_scores_are_as_likely_as_the_table_of_every_score_has_them(opened):
    place, season, _ = opened("level", "margin, scored")
    provider = place.chances(season)
    told = next(iter(provider._sums.values()))
    table = exact.learn(provider.held.both).of(told)
    ways, u = provider._lands.ways(told, 0.0), (np.arange(20000) + 0.5) / 20000
    for gap in (-3, -1, 0, 2):
        home = ways.home(np.full(len(u), gap), scored.nodes(np.zeros(len(u))), u)
        by = table.chance(lambda h, a, gap=gap: h - a == gap)
        for h in range(max(gap, 0), 5):
            assert (home == h).mean() == pytest.approx(table.of(h, h - gap) / by, abs=1e-3)
    # A margin that no table has still has a score.
    far = ways.home(np.array([900, -900]), np.array([0, 4]), np.array([0.5, 0.5]))
    assert far[0] >= 900 and 0 <= far[1] < 900


def test_where_scores_are_high_the_shorter_way_says_the_same(monkeypatch):
    rows = league(kind="points")
    found = []
    for wide in (scored.WIDE, 1):
        monkeypatch.setattr(scored, "WIDE", wide)
        place = own.place(rows, level="scored")
        season = place.read(place.end).season
        provider = place.chances(season)
        assert (provider._lands.lands is None) == (wide == 1)
        home, away, gap = scores(season.simulate(4000, seed=2, provider=provider))
        assert min(home.min(), away.min()) >= 0
        found.append(home + away)
    one, two = found
    assert two.mean() == pytest.approx(one.mean(), abs=0.5)
    assert two.std() == pytest.approx(one.std(), rel=0.05)


def test_halving_finds_what_counting_does():
    r = np.random.default_rng(2)
    for size in (1, 2, 7, 8, 82):
        below = np.sort(np.round(r.random((30, size)), 1), axis=1)  # With many that are the same.
        row, u = r.integers(0, 30, 500), np.round(r.random(500), 1)
        counted = (u[:, None] >= below[row]).sum(1)
        assert np.array_equal(scored._reached(below.ravel(), row * size, size, u), counted)


def test_a_side_that_scores_more_than_it_seems_does_so_in_all_its_games(opened):
    place, season, future = opened("level", "scored")
    plan, (home, away, _) = future.plan, scores(future)
    total = home + away
    mine = [[k for k, f in enumerate(plan.games) if t in f.sides] for t in plan.teams]
    # Beside each other the totals of one side's games would vary as much as each alone, summed.
    more = [total[:, ks].sum(1).var() / total[:, ks].var(0).sum() for ks in mine]
    assert np.mean(more) > 1.05
    assert (place.chances(season)._apart > 0).any()


def test_no_batch_and_no_season_alone_is_another(opened):
    place, season, future = opened("level", "margin, scored")
    again = season.simulate(DRAWS, seed=6, provider=place.chances(season), batch=171, workers=2)
    assert again.id == future.id and np.array_equal(again._held["seed"], future._held["seed"])
    home, away, _ = scores(future)
    for draw in (0, 7, DRAWS - 1):
        path = future.path(draw)
        for f, r in path.games:
            k = future._place[f.id]
            assert (r.home, r.away) == (home[draw, k], away[draw, k])


# The rules.


def by_hand(ids, games, given, codes, worth=(3, 1, 0)):
    """The order of a table from its scores and nothing else, with every tie that nothing breaks."""

    def points(t, among):
        got = [(h, a) if x == t else (a, h) for x, y, h, a in games if t in (x, y) and {x, y} <= among]
        return sum(worth[0] if h > a else worth[1] if h == a else worth[2] for h, a in got), len(got)

    def figure(code, t, tied):
        own_ = [(h, a) if x == t else (a, h) for x, y, h, a in games if t in (x, y)]
        if code == "each_other":
            got, n = points(t, set(tied))
            return got / n if n else None
        return {"margin": sum(h - a for h, a in own_), "scored": sum(h for h, _ in own_),
                "wins": sum(h > a for h, a in own_)}[code]  # fmt: skip

    def part(tied):
        for code in codes if len(tied) > 1 else ():
            if code == "lot":
                break
            held = {t: figure(code, t, tied) for t in tied}
            if None not in held.values() and len(set(held.values())) > 1:
                return [x for mark in sorted(set(held.values()), reverse=True)
                        for x in part([t for t in tied if held[t] == mark])]  # fmt: skip
        return [tuple(sorted(tied))]

    total = {t: points(t, set(ids))[0] + given.get(t, 0) for t in ids}
    return [x for mark in sorted(set(total.values()), reverse=True)
            for x in part([t for t in ids if total[t] == mark])]  # fmt: skip


ORDERS = ("margin, scored", "goals for", "Each other, goal difference, Goals scored",
          "scored, each_other, wins", "margin, points scored, each other, lot")  # fmt: skip


@pytest.mark.parametrize("level", ORDERS)
def test_many_tables_have_the_order_the_rules_give_by_hand(level):
    place = own.place(league(SIDES[:6], left=0.3), points="3-1-0", level=level)
    rules, r = place.records.competition, np.random.default_rng(8)
    codes, ids, n = rules.ranking.two, rules.ids, 6
    assert "scored" in codes and codes[-1] == "lot" and codes == rules.ranking.many
    parted = 0
    for _ in range(300):
        games = [(ids[a], ids[b], *map(int, r.integers(0, 3, 2))) for a in range(n) for b in range(n)
                 if a != b and r.random() < r.choice((0.3, 1))]  # fmt: skip
        wins, draws = np.zeros((2, n, n), int)
        margin, goals = np.zeros((2, n), int)
        for x, y, h, a in games:
            i, j = ids.index(x), ids.index(y)
            if h == a:
                draws[i, j] += 1
                draws[j, i] += 1
            else:
                wins[(i, j) if h > a else (j, i)] += 1
            margin += np.eye(n, dtype=int)[i] * (h - a) - np.eye(n, dtype=int)[j] * (h - a)
            goals += np.eye(n, dtype=int)[i] * h + np.eye(n, dtype=int)[j] * a
        order = by_hand(ids, games, {}, codes)
        made = rank(rules, Table(wins, draws, margin, goals))
        assert [tuple(sorted(x)) for x in next(iter(made.orders.values()))] == order
        parted += any(s.criterion == "scored" and s.result == "split" for s in made.steps)
        many = rank_many(rules, wins[None], draws[None], margin[None], goals[None])
        seeds = {t: 1 + sum(len(y) for y in order[:k]) for k, x in enumerate(order) for t in x}
        assert dict(zip(ids, many.seed[0].tolist(), strict=True)) == seeds
    assert parted


@pytest.mark.parametrize("level", ORDERS[:3])
def test_every_simulated_season_goes_by_the_scores_it_has(level):
    rows = league(SIDES[:4], years=4, seed=5, left=0.5)
    place = own.place(rows, points="3-1-0", level=level, adjust="Ash -4")
    season = place.read(place.end).season
    future = season.simulate(300, seed=2, provider=place.chances(season))
    codes, held, plan = season.competition.ranking.two, future._held, future.plan
    before = {(r["date"], r["home"]): (int(r["home_score"]), int(r["away_score"]))
              for r in rows if r["home_score"]}  # fmt: skip
    parted = 0
    for row in range(future.rows):
        path = future.path(row)
        games = [(f.home, f.away, f.result.home, f.result.away) for f in path.season.settled]
        # What was scored already is what the file has.
        for f in season.settled:
            assert (f.result.home, f.result.away) == before[str(season.day(f)), f.home]
        order, at = by_hand(SIDES[:4], games, {"Ash": -4}, codes), 1
        for tied in order:
            assert sorted(int(held["seed"][row, plan.at[t]]) for t in tied) == list(range(at, at + len(tied)))
            at += len(tied)
        told = path.standings
        assert [tuple(sorted(x)) for x in next(iter(told.orders.values()))] == order
        parted += any(s.criterion == "scored" and s.result == "split" for s in told.steps)
    assert not held["tied"].any()
    assert parted or level.startswith("Each")  # Hardly ever comes so far.


def test_a_finished_table_is_parted_by_goals_scored():
    """Two sides level on points and margin, of which one scored more."""
    old = [r | {"season": "2023"} for r in league(SIDES[:4], years=1, left=0, seed=1)]
    old += [r | {"season": "2022", "date": r["date"].replace("2023", "2022")} for r in old]
    games = (("Ash", "Cedar", 1, 0), ("Birch", "Dogwood", 4, 3), ("Cedar", "Birch", 1, 1),
             ("Dogwood", "Ash", 0, 0))  # fmt: skip
    rows = old + [dict(season="2024", date=f"2024-09-0{k + 1}", home=h, away=a, home_score=str(x),
                       away_score=str(y)) for k, (h, a, x, y) in enumerate(games)]  # fmt: skip
    found = {}
    for level in ("", "margin, scored", "margin, each other"):
        place = own.place(rows, points="3-1-0", level=level, season="2024")
        season = place.read(place.end).season
        found[level] = next(iter(season.standings().orders.values()))
        (stood,) = {places(season, "Birch")}
        assert stood == ((1, 1) if "scored" in level else (1, 2))
    # A tie that only a lot could part is left standing.
    assert found[""] == found["margin, each other"]
    assert found[""][0] == ("Ash", "Birch") and found["margin, scored"][:2] == (("Birch",), ("Ash",))


# What is settled.


def test_nothing_is_settled_by_scores_while_games_are_left():
    """Any side can still score any number, so nobody is sure of a place by what it scored."""
    rows, seen = league(SIDES[:4], years=4, seed=3, left=0.34), set()
    adjusts = ("", "Ash -5\nBirch +4", "Cedar +9", "Dogwood +30")
    for adjust in adjusts:
        place = own.place(rows, points="3-1-0", level="margin, scored", adjust=adjust)
        plain = own.place(rows, points="3-1-0", level="each other", adjust=adjust)
        for back in (0, 8):
            season, other = (p.read(p.end - timedelta(days=back)).season for p in (place, plain))
            left = season.remaining
            sure = {t: places(season, t) for t in SIDES[:4]}
            assert sure == {t: places(other, t) for t in SIDES[:4]}
            r = random.Random(1)
            done = [(f.home, f.away, f.result.home, f.result.away) for f in season.settled]
            given = {}
            for g in season.given:
                given[g.team] = given.get(g.team, 0) + g.points
            for _ in range(400):
                # Some games end with hundreds for one or for both.
                size = r.choice((2, 2, 700))
                rest = [(f.home, f.away, r.randint(0, size), r.randint(0, size)) for f in left]
                order = by_hand(SIDES[:4], done + rest, given, ("margin", "scored"))
                at = 1
                for tied in order:
                    for t in tied:
                        assert sure[t][0] <= at and at + len(tied) - 1 <= sure[t][1]
                    at += len(tied)
            seen |= {came_about(season, t, "champion") for t in SIDES[:4]}
    assert seen == {YES, NO, OPEN}


# What if.


def test_a_result_that_is_put_in_has_its_score_or_gets_one(opened):
    place, season, future = opened("level", "margin, scored")
    game, other = season.remaining[0], season.remaining[3]
    provider = place.chances(season)

    def after(**changes):
        made = season.scenario(**changes)
        return made.simulate(DRAWS, seed=6, provider=provider)

    base = scores(future)
    k, j = future._place[game.id], future._place[other.id]
    for winner, way in ((game.home, 1), (None, 0), (game.away, -1)):
        home, away, _ = scores(after(force={game.id: winner}))
        assert (np.sign(home - away)[:, k] == way).all() and min(home.min(), away.min()) >= 0
        assert len(set(home[:, k])) > 2  # By how much, and how much was scored, is still open.
        rest = [x for x in range(home.shape[1]) if x != k]
        assert np.array_equal(home[:, rest], base[0][:, rest])
    from statseye.engine.season.snapshot import Result

    home, away, _ = scores(after(force={game.id: Result.score(4, 2), other.id: Result.score(0, 0)}))
    assert (home[:, k] == 4).all() and (away[:, k] == 2).all() and not home[:, j].any()
    # A game called off gives nobody anything, and one that is moved is still played.
    made = after(cancel=[game.id])
    assert made.plan.goals and game.id not in made._place
    home, away, gap = scores(made)
    order = [future._place[f.id] for f in made.plan.games]
    assert np.array_equal(home, base[0][:, order]) and np.array_equal(gap, base[2][:, order])
    moved = after(move={game.id: game.starts + timedelta(days=90)})
    assert min(x.min() for x in scores(moved)[:2]) >= 0


def test_two_sides_that_meet_again_have_two_scores():
    """Three games of the same two sides, two of them at the same home."""
    rows = league(SIDES[:4], years=3, left=0.6)
    last = max(date.fromisoformat(r["date"]) for r in rows)
    more = [r | {"date": str(last + timedelta(days=5 + n))} for n, r in enumerate(rows[-6:])]
    place = own.place(rows + more, points="3-1-0", level="scored")
    season = place.read(place.end).season
    future = season.simulate(200, seed=1, provider=place.chances(season))
    path = future.path(3)
    total = dict.fromkeys(SIDES[:4], 0)
    for f in path.season.settled:
        total[f.home] += f.result.home
        total[f.away] += f.result.away
    assert future.plan.base[3].sum() + sum(r.home + r.away for _, r in path.games) == sum(total.values())
    order = [t for tied in next(iter(path.standings.orders.values())) for t in tied]
    points = path.standings.points
    assert order == sorted(order, key=lambda t: (-points[t], -total[t]))


@pytest.mark.parametrize("days", (1, 9))
def test_a_season_brought_up_to_date_is_the_one_played_afresh(days):
    place = own.place(league(), points="3-1-0", level="margin, scored")
    a, b = (place.read(t).season for t in (place.end - timedelta(days=days), place.end))
    same = place.chances(b)
    for provider in (same, None):
        was = a.simulate(400, seed=4, provider=provider or place.chances(a))
        now, _ = refresh(was, b, provider=provider or place.chances(b))
        fresh = b.simulate(400, seed=4, provider=provider or place.chances(b))
        assert now.id == fresh.id
        assert all(np.array_equal(now._held[k], fresh._held[k]) for k in ("seed", "margin", "outcome"))
    # Of one provider, with results put in, and a game on another day.
    fresh = b.simulate(400, seed=4, provider=same)
    f, g = b.remaining[0], b.remaining[4]
    for changed in (b.scenario(force={f.id: f.home}), b.scenario(force={f.id: None, g.id: g.away}),
                    b.scenario(move={f.id: f.starts + timedelta(days=60)})):  # fmt: skip
        now, reuse = refresh(fresh, changed, provider=same)
        again = changed.simulate(400, seed=4, provider=same)
        assert now.id == again.id and reuse.seasons < 400
        assert np.array_equal(now._held["seed"], again._held["seed"])


def test_no_later_score_has_a_part_in_an_earlier_day():
    rows = league()
    place = own.place(rows, points="3-1-0", level="scored")
    at = place.end - timedelta(days=15)
    later = [r | {"home_score": "9", "away_score": "7"}
             if r["home_score"] and date.fromisoformat(r["date"]) >= at.date() else r for r in rows]  # fmt: skip
    assert later != rows
    other = own.place(later, points="3-1-0", level="scored")
    made = []
    for p in (place, other):
        season = p.read(at).season
        made.append(season.simulate(300, seed=1, provider=p.chances(season)))
    assert made[0].id == made[1].id
    assert all(np.array_equal(a, b) for a, b in zip(*map(scores, made), strict=True))


# The application.


def test_every_part_answers_or_says_why_not():
    for kind in ("level", "points"):
        rows = league(kind=kind)
        place = own.place(rows, points="3-1-0", level="margin, scored")
        app = Application([place])
        season = place.read(place.end).season
        game, over = season.remaining[0], season.settled[-1]
        table = {r["team"]: r["now"] for r in asked(app, "/api/explore")[1]["data"]["table"]}
        want = {t: row.scored for t, row in season.table().items()}
        assert {t: r["scored"] for t, r in table.items()} == want
        for put in ({"force": {game.id: {"winner": game.home}}},
                    {"force": {game.id: {"home": 5, "away": 2}}},
                    {"force": {over.id: {"home": 0, "away": 6, "rewrite": True}}},
                    {"cancel": [game.id]}):  # fmt: skip
            s = {"scenario": put}
            for view in ("explore", "final", "simulate", "together", "forecast"):
                code, body = asked(app, f"/api/{view}", s)
                assert code == 200 and not body.get("refused"), (view, put, body)
            rows_ = asked(app, "/api/explore", s)[1]["data"]["table"]
            assert sum(r["chances"]["champion"] for r in rows_) == pytest.approx(1)
        # A result that is over, changed to a winner and no score: a tie then stands, and it is said.
        s = {"scenario": {"force": {over.id: {"winner": over.home, "rewrite": True}}}}
        future = app.world(app.select({"draws": 400, **s})).future
        assert not future.plan.goals and not future.plan.scores and future._held["tied"].any()
        code, body = asked(app, "/api/ask", question="chance that Dogwood wins the title")
        assert code == 200 and "refused" not in body["data"]["answers"][0]
        code, body = asked(app, "/api/insight", of="why", team="Dogwood", back="2")
        assert code == 200 and abs(body["data"]["left"]) < 1e-9
        code, _, text = server.respond(app, "/page/chronicle", {"s": json.dumps({"draws": 100})})
        while code == 202:
            sleep(0.05)
            code, _, text = server.respond(app, "/page/chronicle", {"s": json.dumps({"draws": 100})})
        assert code == (422 if kind == "level" else 200), text[:300]


def test_a_season_that_was_kept_is_read_back(tmp_path):
    place = own.place(league(), points="3-1-0", level="margin, scored")
    season = place.read(place.end).season
    held = json.loads(json.dumps(season.to_dict()))
    assert workspace.restore(held, season.competition).id == season.id
    kept = workspace.Workspace.start(tmp_path / "w", season, place.chances(season))
    assert kept.provider.id == place.chances(season).id
    plain = own.place(league(), points="3-1-0")
    with pytest.raises(ValueError, match="not the rules"):
        workspace.restore(held, plain.records.competition)


def test_without_the_word_nothing_is_told_of_it():
    place = own.place(league(), points="3-1-0")
    season = place.read(place.end).season
    provider = place.chances(season)
    assert "scored" not in provider.to_dict() and provider.held.counts is None
    assert not hasattr(provider, "_lands") and len(provider.assumptions) == 4
    row = asked(Application([place]), "/api/explore")[1]["data"]["table"][0]
    assert "scored" not in row["now"]


def test_what_games_may_end_by_is_kept_within_bounds_and_counted_as_it_comes(monkeypatch):
    place = own.place(league(), points="3-1-0", level="scored")
    held, asked_for = place.provider.league, []

    class Some:
        def __init__(self, size):
            self.size = size

        @property
        def below(self):
            asked_for.append(1)
            return np.zeros(self.size, np.uint8)

    monkeypatch.setattr(own, "WAYS", 1000)
    for i in range(400):
        held.keep((i % 150,), Some(5 + i % 7))
        assert held.room <= 1000
    # Each is looked at when it comes and when it goes, and not whenever another one comes.
    assert len(asked_for) <= 800
    assert held.room == sum(w.size for w in held.ways.values()) and (399 % 150,) in held.ways
    held.keep(("large",), Some(5000))
    assert list(held.ways) == [("large",)] and held.room == 5000

    # A season with next to nothing kept is the one with everything kept.
    some = []
    for most in (1, 2**26):
        monkeypatch.setattr(own, "WAYS", most)
        place = own.place(league(), points="3-1-0", level="scored")
        season = place.read(place.end).season
        some.append(scores(season.simulate(300, seed=2, provider=place.chances(season))))
        kept = place.provider.league
        assert kept.room == sum(w.below.nbytes for w in kept.ways.values())
        assert (len(kept.ways) == 1) == (most == 1)
    assert all(np.array_equal(x, y) for x, y in zip(*some, strict=True))


# The words.


def test_what_is_told_of_the_rules():
    place = own.place(league(), points="3-1-0", level="goal difference, goals scored")
    assert any("then by the sum of the margins, then by what each scored in all games, then by lot" in x
               for x in place.told)  # fmt: skip
    assert any("then gets a score that goes with it" in x for x in place.told)
    assert place.records.competition.notes == (
        "the rules are as they were given: points, margin, scored, lot",)  # fmt: skip


@pytest.mark.parametrize("word", ("scored", "margin, goals for"))
def test_a_file_that_tells_only_who_won_has_no_scores(word):
    with pytest.raises(own.Refused, match="only who won and not by how much"):
        own.place(league(kind="won"), level=word)
    half = [r | {"home_score": r["home_score"] and r["home_score"] + ".5"} for r in league()]
    with pytest.raises(own.Refused, match="no whole numbers"):
        own.place(half, level="scored")


@pytest.mark.parametrize("word", ("scored", "margin, scored"))
def test_a_file_whose_wins_are_all_by_one_is_told_so(word):
    rows = [r if not r["home_score"] else r | dict(zip(
        ("home_score", "away_score"), (("3", "2"), ("4", "3"), ("1", "2"))[i % 3], strict=True))
        for i, r in enumerate(league())]  # fmt: skip
    with pytest.raises(own.Refused, match="Every win in the file is by the same margin"):
        own.place(rows, level=word)


@pytest.mark.parametrize(("word", "says"), [
    ("goals", "write margin"), ("points", "or scored"), ("scored, goals for", "scored is there twice"),
    ("lot, scored", "no rule can come after it"), ("away goals", "at home and away: write scored"),
    ("fair play", "each other, margin, scored and wins"),
])  # fmt: skip
def test_words_that_are_refused_say_what_to_write(word, says):
    with pytest.raises(own.Refused) as why:
        own.place(league(), points="3-1-0", level=word)
    assert says.casefold() in str(why.value).casefold()


def test_with_few_results_of_a_league_those_of_all_are_read():
    """A league that has just begun beside one that has not."""
    young = [r | {"competition": "A"} for r in league(years=1, left=0.8)]
    old = [r | {"home": r["home"] + " B", "away": r["away"] + " B", "competition": "B"}
           for r in league(left=0, seed=9)]  # fmt: skip
    place = own.place(old + young, points="3-1-0", level="scored", competition="A")
    season = place.read(place.end).season
    provider = place.chances(season)
    assert isinstance(provider.held.counts, tuple)
    home, away, _ = scores(season.simulate(200, seed=1, provider=provider))
    assert min(home.min(), away.min()) >= 0 and len(set((home + away).ravel())) > 3
    # And what was learned stays what it was where only the sides are learned anew.
    again = own.Own(provider.league, provider.known, replace(provider.held))
    assert again.to_dict() == provider.to_dict()
    assert any_sport.split(place.provider.league.rows).past
