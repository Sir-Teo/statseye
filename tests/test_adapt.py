"""A sport finds its own settings: no result is read early, and freedom grows with the games."""

import random
from dataclasses import replace
from math import log

import numpy as np
import pytest

from statseye import adapt
from statseye._rerun import plan
from statseye.adapt import ENDS, Live, Played, begin, fit, replay, surprise
from statseye.presets import untuned
from statseye.skill import Contest, Settings

DAY = 86400.0


def league(games=240, seed=3):
    rng, out = random.Random(seed), []
    skill = {f"team:{i}": rng.gauss(0, 6) for i in range(8)}
    for i in range(games):
        a, b = rng.sample(sorted(skill), 2)
        at = i * DAY / 4
        margin = float(round(skill[a] - skill[b] + 2 + rng.gauss(0, 10))) or 1.0
        out.append(Played(Contest(f"g{i}", at, str(i // 120), {a: 1.0}, {b: 1.0}), margin, at + DAY / 8))
    return out


START = untuned(12, odds=False)


def test_a_forecast_does_not_change_with_what_came_after():
    games = league()
    whole = replay(games, START)[0]
    part = replay(games[:100], START)[0]
    assert [f.chances for _, f in whole[:100]] == [f.chances for _, f in part]
    turned = [g._replace(margin=-g.margin) if i >= 100 else g for i, g in enumerate(games)]
    assert [f.chances for _, f in replay(turned, START)[0][:101]] == [f.chances for _, f in whole[:101]]


def test_a_result_out_before_its_contest_is_refused():
    g = league(2)
    with pytest.raises(ValueError, match="after its contest"):
        replay([g[0]._replace(ready=g[0].contest.at), g[1]], START)


def test_the_search_is_steady_and_does_not_mind_the_order():
    games = league()
    a, b = fit(games, START, give=1.0, rounds=2), fit(games[::-1], START, give=1.0, rounds=2)
    assert a.settings == b.settings and a.after == b.after
    assert a.after < a.before


def test_leaving_the_start_costs():
    games = league()
    near, far = fit(games, START, give=1e-3, rounds=3), fit(games, START, give=1.0, rounds=3)
    assert near.settings.noise == pytest.approx(START.noise, rel=0.02)
    assert far.after <= near.after


def test_twenty_games_are_enough_to_begin():
    few = fit(league(19))
    assert few.settings == few.start == begin(league(19)) and few.tries == 1
    some = fit(league(20))
    assert some.settings != some.start and some.after < some.before and some.tries < 150


def test_a_start_of_your_own_is_kept_under_a_thousand_games():
    assert fit(league(300), START).settings == START
    assert fit(league(1000), START, rounds=1).settings != START


def test_an_unequal_sport_and_a_close_one_end_apart():
    close = [g._replace(margin=float(random.Random(i).choice((-7, -3, 3, 7))))
             for i, g in enumerate(league(600))]
    apart = [g._replace(margin=10.0 if min(g.contest.home) < min(g.contest.away) else -10.0)
             for g in league(600)]
    # Where the stronger side always wins, less is luck, and the chances found are surer.
    a, b = fit(close), fit(apart)
    assert b.settings.out < a.settings.out
    assert b.after < 0.5 * b.before
    assert a.after == pytest.approx(0.69, abs=0.03)


def test_the_start_is_read_from_the_scores():
    games = league()
    s = begin(games)
    assert s.scale == pytest.approx((sum(g.margin**2 for g in games) / len(games)) ** 0.5)
    assert not s.draws and s.home > 0
    assert begin(games, home=False).home == 0
    level = [g._replace(margin=0.0) if i % 4 == 0 else g for i, g in enumerate(games)]
    told = replay(level[:1], begin(level))[0][0][1]
    assert begin(level).draws and 0.1 < told.draw < 0.35
    with pytest.raises(ValueError, match="level"):
        begin([g._replace(margin=0.0) for g in games])


def test_one_score_typed_wrong_does_not_make_every_margin_wide():
    games = league(400)
    typed = [g._replace(margin=11108.0) if i == 150 else g for i, g in enumerate(games)]
    assert begin(typed).scale == pytest.approx(begin(games).scale, rel=0.01)
    late = [sum(surprise(g, f) for g, f in replay(games, fit(some[:300]).settings)[0][300:]) / 100 for some in (games, typed)]
    assert late[1] == pytest.approx(late[0], abs=0.01)
    # A true rout is no slip, and counts as it did.
    rout = [g._replace(margin=60.0) if i == 150 else g for i, g in enumerate(games)]
    assert begin(rout).scale == pytest.approx((sum(g.margin**2 for g in rout) / len(rout)) ** 0.5)


@pytest.mark.parametrize("number", [int, np.int64, np.int16, np.int8, np.float32, np.float16])
def test_margins_may_be_numbers_of_any_kind(number):
    """The square of a small NumPy integer does not fit in one, and a scale of 12 was once told as 3."""
    games = [g._replace(margin=max(-60.0, min(60.0, 3 * g.margin))) for g in league(60)]
    lines = [g._replace(line=-g.margin) for g in games]  # A margin less its line is larger than either.
    for some in (games, lines):
        given = [g._replace(margin=number(g.margin), line=g.line and number(g.line)) for g in some]
        assert begin(given) == begin(some)
        asked = some[-1].contest
        assert fit(given).settings == fit(some).settings
        assert fit(given).model().forecast(asked).chances == pytest.approx(fit(some).model().forecast(asked).chances, abs=1e-4)


@pytest.mark.parametrize("late, told", [(1.0, False), (0.0, True)])
def test_a_result_counts_from_the_second_it_is_out(late, told):
    def game(event, at, ready, margin):
        return Played(Contest(event, at, "1", {"team:a": 1.0}, {"team:b": 1.0}, neutral=True), margin, ready)

    rows = replay([game("1", 0.0, DAY + late, 30.0), game("2", DAY, 2 * DAY, 1.0)], START)[0]
    assert rows[1][1].mean > 1 if told else rows[1][1].mean == 0


def test_the_model_given_has_learned_every_game():
    games = league()
    found = fit(games)
    model = found.model()
    assert model.games == len(games)
    after = Contest("next", games[-1].ready + DAY, games[-1].contest.season, {"team:1": 1.0}, {"team:2": 1.0})
    assert model.forecast(after).chances == replay(games, found.settings)[1].forecast(after).chances


def test_what_cannot_be_fitted_is_refused():
    games = league(4)
    for bad in (games[:1], [games[0], games[1]._replace(margin=float("nan"))]):
        with pytest.raises(ValueError, match="two finished games"):
            fit(bad)
    with pytest.raises(ValueError, match="above zero"):
        fit(games, START, give=0)
    with pytest.raises(ValueError, match="start of your own"):
        fit(games, give=0.5)


def test_the_loss_counts_a_level_score_half_each_way_where_there_is_no_draw():
    game = league(1)[0]
    told = replay([game], START)[0][0][1]
    level = surprise(game._replace(margin=0.0), told)
    assert level == pytest.approx((surprise(game._replace(margin=1.0), told)
                                   + surprise(game._replace(margin=-1.0), told)) / 2)


def test_a_narrow_win_is_never_counted_as_level_however_wide_a_draw_is():
    wide = replace(untuned(2.5, draws=0.25, odds=False), band=0.9)  # Past two goals.
    game = Played(Contest("g", 0.0, "1", {"team:a": 1.0}, {"team:b": 1.0}), 1.0, DAY)
    told = replay([game], wide)[0][0][1]
    assert told.level > 1
    away, level, home = (-log(c) for c in told.chances)
    assert surprise(game, told) == pytest.approx(home)
    assert surprise(game._replace(margin=-1.0), told) == pytest.approx(away)
    assert surprise(game._replace(margin=0.0), told) == pytest.approx(level)


def goals(games, sides, wide, seed=5, first=0):
    """Scores of a sport where a margin inside ``wide`` ends level."""
    rng, out = random.Random(seed), []
    skill = {f"team:{i}": rng.gauss(0, 0.6) for i in range(sides)}
    for i in range(first, first + games):
        a, b = rng.sample(sorted(skill), 2)
        x = skill[a] - skill[b] + rng.gauss(0, 1.5)
        margin = 0.0 if abs(x) < wide else float(max(1, round(abs(x))) * (1 if x > 0 else -1))
        out.append(Played(Contest(f"g{i}", i * DAY / 4, "1", {a: 1.0}, {b: 1.0}), margin, i * DAY / 4 + DAY / 8))
    return out


def test_a_sport_that_can_end_level_learns_how_wide_a_draw_is():
    games = goals(1200, 12, 0.6)
    s = fit(games[:600]).settings
    assert s.ends
    came = sum(g.margin == 0 for g in games[600:]) / 600
    told, still = ([f.chances[1] for _, f in replay(games, x)[0][600:]] for x in (s, replace(s, ends=())))
    assert abs(sum(told) / 600 - came) < 0.03
    assert abs(sum(told) / 600 - came) < abs(sum(still) / 600 - came)


def test_how_bold_to_be_goes_on_being_learned_where_nothing_ends_level():
    games = league(600)
    s = fit(games[:200]).settings
    assert s.ends == adapt.BOLD and not s.band
    # It was far too careful, and what came since has told it so. No strength is moved by that.
    shy = replace(s, out=3 * s.out, stray=3 * s.stray)
    held = told(games, replace(shy, ends=()), 200)
    learned, model = replay(games, shy)
    assert told(games, shy, 200) < held - 0.01
    assert model.strengths() == replay(games, replace(shy, ends=()))[1].strengths()
    assert not fit(games[:19]).settings.ends  # Too few games to look for anything.


def test_the_width_of_a_draw_follows_a_sport_that_changes_and_leaves_strengths_alone():
    s = fit(goals(600, 12, 0.6)).settings
    games = goals(600, 12, 0.6) + goals(2500, 12, 0.15, first=600)
    (told, model), (_, still) = replay(games, s), replay(games, replace(s, ends=()))
    assert sum(f.chances[1] for _, f in told[-300:]) < 0.6 * sum(f.chances[1] for _, f in told[500:800])
    assert model.level < still.level
    assert model.strengths() == still.strengths()


def test_a_sport_whose_newcomers_are_weak_learns_that_they_are():
    rng, out = random.Random(4), []
    skill = {f"team:{i}": rng.gauss(0, 4) for i in range(12)}
    for i in range(900):
        if i > 200 and i % 25 == 0:
            skill[f"team:new{i}"] = rng.gauss(-12, 3)
        late = [k for k in skill if "new" in k][-3:]
        a = rng.choice(late) if late and i % 3 == 0 else rng.choice(sorted(k for k in skill if "new" not in k))
        b = rng.choice(sorted(k for k in skill if k != a and "new" not in k))
        margin = float(round(skill[a] - skill[b] + rng.gauss(0, 9))) or 1.0
        out.append(Played(Contest(f"g{i}", i * DAY, str(i // 180), {a: 1.0}, {b: 1.0}, True), margin, i * DAY + DAY / 8))
    side = fit(out, home=False).settings.kinds["team"]
    assert side.new < -side.sd / 2
    still = fit(league(games=600)).settings.kinds["team"]  # Nobody joins, and nothing is made up.
    assert still.new == 0


def test_the_quick_replay_gives_the_same_numbers():
    rng = random.Random(11)
    for draws in (False, True):
        for home in (False, True):
            games = []
            for i in range(700):
                a, b = rng.sample(range(8 + i // 40), 2)
                at = (i // 5) * DAY + (i // 230) * 90 * DAY
                margin = float(rng.choice((-7, -3, -1, 0, 1, 2, 5)))
                # Some results come late, after other games were asked of, and some seasons overlap.
                ready = at + rng.choice((0.1, 0.4, 2.5, 9)) * DAY
                season = str((i + rng.choice((0, 0, 0, 6))) // 230)
                contest = Contest(f"g{i}", at, season, {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, not home or i % 9 == 0)
                games.append(Played(contest, margin, ready))
            s = begin(games, home=home) if draws else untuned(4.0, home=home, odds=False)
            k = s.kinds["team"]
            for x in (s, replace(s, ends=ENDS),
                      replace(s, ends=ENDS, kinds={"team": replace(k, sd=1.2, drift=0.04, carry=0.8, new=-0.9)}),
                      replace(s, kinds={"team": replace(k, new=-0.4, meet=0.6)})):
                told, model = replay(games, x)
                for skip in (0, 150):
                    slow = sum(surprise(g, f) for g, f in told[skip:])
                    assert plan(games).loss(x, skip) == pytest.approx(slow, abs=1e-8)


def test_only_names_and_scores_are_replayed_the_quick_way():
    games = league(games=120)
    assert plan(games)
    g = games[5]
    assert plan([g._replace(measures={"x": 1.0}, line=1.0) for g in games])
    for other in (g._replace(ready=g.contest.at),
                  g._replace(contest=replace(g.contest, factors={"rest": 1.0})),
                  g._replace(contest=replace(g.contest, long=True)),
                  g._replace(contest=replace(g.contest, home={**g.contest.home, "player:a": 1.0}))):
        assert plan([*games[:5], other, *games[6:]]) is None


def lined(games, wide=12.0, seed=3):
    """The same with a closing line that is right about each game, but for a little."""
    rng = random.Random(seed)
    return [g._replace(line=round(2 * (0.5 * g.margin + rng.gauss(0, wide / 6))) / 2) for g in games]


def test_past_lines_are_used_where_half_of_the_games_have_one():
    games = lined(league(games=300))
    bare = [g._replace(line=None) for g in games]
    assert adapt._prices(games, games).shape == (300, 3) and adapt._prices(bare, bare) is None
    assert fit(games).start == begin(games, odds=True) and fit(bare).start == begin(games)
    few = [g._replace(line=None) if i % 5 < 3 else g for i, g in enumerate(games)]
    assert adapt._prices(few, few) is None and fit(few).start == begin(games)
    # A line that nobody can have read says nothing of its own game.
    last = max(games, key=lambda g: g.ready)
    past = [g for g in games if g is not last]
    for line in (-40.0, 40.0):
        told, _ = replay([*past, last._replace(line=line)], fit(games).settings)
        assert told[-1][1] == replay([*past, last], fit(games).settings)[0][-1][1]


def test_a_line_becomes_the_chances_it_gave():
    games = [g._replace(margin=float(round(g.margin / 6))) for g in lined(league(games=400))]
    games = [g._replace(line=g.line / 6) if i % 4 else g._replace(line=None) for i, g in enumerate(games)]
    price = adapt._prices(games, games)
    has = np.array([g.line is not None for g in games])
    assert (price[~has] == -1).all() and price[has].sum(1) == pytest.approx(1)
    assert price[has, 1].mean() == pytest.approx(np.mean([g.margin == 0 for g in games]), abs=1e-6)
    order = np.argsort([g.line for g in games if g.line is not None])
    assert (np.diff(price[has][order, 2]) >= 0).all() and (np.diff(price[has][order, 0]) <= 0).all()
    # Where only who won is told, a line is in units of that: 1 is one spread.
    won = [g._replace(margin=1.0 if i % 3 else -1.0, line=1.0) for i, g in enumerate(games)]
    assert adapt._prices(won, won)[0] == pytest.approx([0.158655, 0, 0.841345], abs=1e-5)


def test_fit_with_lines_finds_the_same_settings_the_slow_way(monkeypatch):
    for games in (lined(league(games=200)), [g._replace(margin=float(round(g.margin / 6)), line=g.line / 6) for g in lined(league(games=200))]):
        quick = fit(games)
        with monkeypatch.context() as m:
            m.setattr(adapt, "plan", lambda games, about="": None)
            slow = fit(games)
        assert quick.settings == slow.settings
        assert quick.tries == slow.tries and quick.after == pytest.approx(slow.after)


def test_fit_finds_the_same_settings_the_slow_way(monkeypatch):
    for games in (league(games=300), [g._replace(margin=float(round(g.margin / 6))) for g in league(games=300)]):
        quick = fit(games)
        with monkeypatch.context() as m:
            m.setattr(adapt, "plan", lambda games, about="": None)
            slow = fit(games)
        assert quick.settings == slow.settings and quick.tries == slow.tries
        assert quick.after == pytest.approx(slow.after, abs=1e-10)


def two_competitions(seed, linked=True):
    """A league, and a cup of the same sides. Unlinked, a side is another in the cup."""
    rng, out = random.Random(seed), []
    true = {k: {f"team:{i}": rng.gauss(0, 9) for i in range(24)} for k in ("league", "cup")}
    for i in range(1500):
        where = "cup" if i % 10 == 0 else "league"
        home, away = rng.sample(sorted(true["cup"]), 2)
        of = true["league" if linked else where]
        margin = round(of[home] - of[away] + 3 + rng.gauss(0, 10)) or 1
        c = Contest(f"{i:05}", i * 0.3 * DAY, str(i // 700), {home: 1.0}, {away: 1.0}, where=where)
        out.append(Played(c, margin, c.at + 0.2 * DAY))
    return out, true["league"]


def test_a_cup_is_learned_from_the_league_where_that_helps_and_only_there():
    # Of the first twelve such worlds it takes the league in eleven, and in none where it says nothing.
    past, true = two_competitions(0)
    own = [g for g in past if g.contest.where == "cup"]
    found = fit(past, about="cup")
    assert found.settings.about == "cup" and found.settings.apart >= 1
    assert found.after < found.before
    # Only the cup is forecast, though all is learned from.
    assert {g.contest.where for g, _ in replay(past, found.settings)[0]} == {"cup"}
    assert found.model().games == len(past)
    ask = replace(past[-1].contest, event="next", at=past[-1].contest.at + DAY, where="cup", neutral=True)
    joined, alone = (sum(
        (m.forecast(replace(ask, home={a: 1.0}, away={b: 1.0})).mean - true[a] + true[b]) ** 2
        for a in true for b in true if a < b) for m in (found.model(), fit(own).model()))
    assert joined < 0.5 * alone
    # The order of the games given says nothing.
    assert fit(reversed(past), about="cup").settings == found.settings

    # Where the league says nothing of the cup, the cup is learned from alone.
    past, _ = two_competitions(4, linked=False)
    own = [g for g in past if g.contest.where == "cup"]
    found, alone = fit(past, about="cup"), fit(own)
    assert found.settings.apart == 0
    assert found.model().games == len(own)
    game = replace(past[-1].contest, event="next", at=past[-1].contest.at + DAY, where="cup")
    assert alone.settings.sides and not found.settings.sides  # Sides are not counted beside other competitions.
    same = replay(own, replace(alone.settings, sides=()))[1]
    assert found.model().forecast(game).chances == pytest.approx(same.forecast(game).chances, abs=1e-9)
    assert fit(own, about="cup").settings.sides == alone.settings.sides


def test_leagues_apart_are_told_from_the_few_games_between_them():
    rng, games = random.Random(8), []
    true = {f"team:{x}{i}": rng.gauss(12 if x == "a" else 0, 5) for x in "ab" for i in range(10)}

    def sides(*names):
        return [{n: 1.0, "league:" + n[5]: 1.0} for n in names]

    for i in range(1500):
        cup = i % 8 == 0
        x = rng.choice("ab")
        home, away = (rng.choice([t for t in true if t[5] == y]) for y in (("a", "b") if cup else (x, x)))
        if home == away:
            continue
        if cup and rng.random() < 0.5:
            home, away = away, home
        margin = round(true[home] - true[away] + rng.gauss(0, 9)) or 1
        c = Contest(f"{i:05}", i * 0.3 * DAY, str(i // 700), *sides(home, away), True, where="cup" if cup else x)
        games.append(Played(c, margin, c.at + 0.2 * DAY))
    found = fit(games, about="cup")
    assert found.settings.kinds["league"].sd > 0
    strong = found.model().strengths("league")
    assert strong["league:a"][0] > strong["league:b"][0] + 5


def test_the_competition_asked_about_must_be_there_and_nothing_else_changes():
    games = two_competitions(5)[0][:400]
    plain = [g._replace(contest=replace(g.contest, where="")) for g in games]
    assert fit(games).settings == fit(plain).settings  # A name by itself says nothing.
    with pytest.raises(ValueError):
        fit(games, about="shield")
    with pytest.raises(ValueError):
        fit(games, fit(games).settings, about="cup")
    few = fit(games[:200], about="cup").settings  # Twenty cup games are too few to judge by.
    assert few.apart == 0 and few.about == "cup"
    assert plan(games, "cup").loss(few, 0) < plan(games).loss(few, 0)


def boxes(games=500, seed=4, luck=16, use=True):
    """Margins are mostly luck here, and shots tell far more of who is strong, if they are of use."""
    rng, out = random.Random(seed), []
    skill = {f"team:{i}": rng.gauss(0, 6) for i in range(12)}
    for i in range(games):
        a, b = rng.sample(sorted(skill), 2)
        gap, at = skill[a] - skill[b], i * DAY / 4
        margin = float(round(gap + rng.gauss(0, luck))) or 1.0
        numbers = {"shots": (gap if use else 0) * 2 + rng.gauss(0, 6), "corners": rng.gauss(0, 3)}
        out.append(Played(Contest(f"g{i}", at, str(i // 170), {a: 1.0}, {b: 1.0}, True), margin, at + DAY / 8, None, numbers))
    return out


def told(games, s, n):
    return sum(surprise(g, f) for g, f in replay(games, s)[0][n:]) / (len(games) - n)


def test_the_slow_way_finds_the_same_worth_as_the_quick_one(monkeypatch):
    games = [g._replace(measures=None) if i % 7 == 0 else g for i, g in enumerate(boxes(200))]
    quick = fit(games)
    monkeypatch.setattr(adapt, "plan", lambda *_: None)
    slow = fit(games)
    assert quick.settings.box and slow.settings.box
    assert slow.settings.box.worth["shots"] == pytest.approx(quick.settings.box.worth["shots"], rel=1e-6)


def test_what_else_a_game_counts_is_learned_from_where_it_tells_more_than_the_margin():
    games = boxes(1000)
    with_, without = fit(games[:500]).settings, fit([g._replace(measures=None) for g in games[:500]]).settings
    assert without.box is None and with_.box
    worth = {k: abs(v) for k, (v, _) in with_.box.worth.items()}
    assert worth["shots"] > 5 * worth["corners"]
    assert told(games, with_, 500) < told(games, without, 500)


def test_numbers_that_tell_nothing_change_nothing():
    games = boxes(400, use=False)
    assert fit(games).settings == fit([g._replace(measures=None) for g in games]).settings
    empty = [g._replace(measures={"shots": 0.0, "note": float("nan")}) for g in games]
    assert fit(empty).settings == fit(games).settings


def test_a_game_without_its_numbers_is_learned_from_its_margin_alone():
    s = fit(boxes()).settings
    plain = replace(s, box=None, noise=s.box.alone)
    for missing in (None, {}, {"shots": 3.0}, {"shots": 3.0, "corners": float("nan")}):
        assert s.shown(7.0, missing) == plain.shown(7.0, None)
    assert s.shown(7.0, {"shots": 3.0, "corners": 1.0}) != plain.shown(7.0, None)


def test_the_quick_way_is_the_slow_way_with_other_numbers_too(monkeypatch):
    games = [g._replace(measures=None) if i % 9 == 0 else g for i, g in enumerate(boxes(300))]
    quick = fit(games)
    assert quick.settings.box and type(quick.settings).from_dict(quick.settings.to_dict()) == quick.settings
    plain = replace(quick.settings, sides=())
    slow = sum(surprise(g, f) for g, f in replay(games, plain)[0])
    assert plan(games).loss(plain) == pytest.approx(slow, abs=1e-8)
    with pytest.raises(ValueError, match="counts neither"):
        plan(games).loss(quick.settings)
    with monkeypatch.context() as m:
        m.setattr(adapt, "plan", lambda games, about="": None)
        assert fit(games).settings.box.worth["shots"][0] == pytest.approx(quick.settings.box.worth["shots"][0], abs=1e-9)


def test_settings_without_a_box_are_written_as_before():
    assert "box" not in START.to_dict()


def test_live_finds_its_settings_again_as_results_come():
    games = league(500)
    live = Live(games[:200])
    first = live.settings
    assert first == fit(games[:200]).settings
    for g in games[200:249]:
        live.learn(g)
    assert live.forecast(games[260].contest) == replay(games[:249], first)[1].forecast(games[260].contest)
    assert live.settings is first
    live.learn(games[249])
    assert live.settings is first and live.looked == 200  # Nothing is looked for until it is asked.
    told = live.forecast(games[260].contest)
    assert live.looked == 250 and live.settings == fit(games[:250]).settings
    assert told == replay(games[:250], live.settings)[1].forecast(games[260].contest)


def test_live_tells_of_a_draw_once_there_was_one():
    games = league(150)
    live = Live(games[:120])
    assert len(live.forecast(games[121].contest).chances) == 2
    for g in games[120:]:
        live.learn(g._replace(margin=0.0))
    assert len(live.forecast(replace(games[-1].contest, at=games[-1].ready + DAY)).chances) == 3


def test_first_draw_is_specific_to_the_competition_and_keeps_the_next_regular_fit():
    games = [g._replace(contest=replace(g.contest, where="cup")) for g in league(26)]
    live = Live(games[:20], about="cup")
    league_draw = games[20]._replace(contest=replace(games[20].contest, where="league"), margin=0)
    live.learn(league_draw)
    assert live.forecast(games[21].contest).draw == 0
    assert live.looked == 20
    live.learn(games[21]._replace(margin=0))
    assert live.forecast(games[22].contest).draw > 0
    assert live.looked == 22
    for i in (22, 23, 24):
        live.learn(games[i]._replace(margin=0))
        assert live.forecast(games[i + 1].contest).draw > 0
        assert live.looked == (25 if i == 24 else 22)


def test_a_failed_fit_does_not_consume_the_first_draw(monkeypatch):
    games = league(22)
    live = Live(games[:20])
    live.learn(games[20]._replace(margin=0))

    def fail(*args, **kwargs):
        raise RuntimeError("interrupted fit")

    with monkeypatch.context() as m:
        m.setattr(adapt, "fit", fail)
        with pytest.raises(RuntimeError, match="interrupted fit"):
            live.forecast(games[21].contest)
    assert live.looked == 20
    assert live.forecast(games[21].contest).draw > 0
    assert live.looked == 21


def test_live_learns_nothing_from_a_result_out_too_soon():
    games = league(60)
    live = Live(games[:50])
    with pytest.raises(ValueError):
        live.learn(games[55]._replace(ready=games[55].contest.at))
    assert len(live.games) == 50


def test_live_asks_about_one_competition_and_learns_from_the_others():
    games = [g._replace(contest=replace(g.contest, where="cup" if i % 3 else "league")) for i, g in enumerate(league(400))]
    live = Live(games[:300], about="cup")
    for g in games[300:380]:
        live.learn(g)
    asked = replace(games[390].contest, where="cup")
    assert live.forecast(asked) == fit(games[:380], about="cup").model().forecast(asked)
    assert live.settings.about == "cup" and live.looked == 380


@pytest.mark.parametrize("seed", range(12))
def test_steps_counted_side_by_side_find_the_same(seed):
    rng = random.Random(seed)
    middle, slope = [rng.gauss(0, 2) for _ in range(4)], [rng.uniform(0.1, 3) for _ in range(4)]

    def count(at):
        if at[0] > 1.5 or at[2] < -2:
            raise ValueError("no such place")
        x = [a - m for a, m in zip(at, middle, strict=True)]
        return sum(s * v * v for s, v in zip(slope, x, strict=True)) + x[0] * x[1] / 5, tuple(at)

    alone = adapt._search(count, [0.7] * 4, 0.1, 12)
    for ahead in (2, 4, 9):
        assert adapt._search(count, [0.7] * 4, 0.1, 12, ahead) == alone


def test_a_place_that_cannot_be_begun_from_is_told_side_by_side_too():
    def count(at):
        raise ValueError("no such place")

    with pytest.raises(ValueError, match="no such place"):
        adapt._search(count, [0.7], 0.1, 12, 4)


def test_fit_finds_the_same_side_by_side(monkeypatch):
    from statseye import _fast

    if not _fast.kernel:
        pytest.skip("the compiled loop is not built")
    rng, games = random.Random(8), []
    skill = {f"team:{i}": rng.gauss(0, 6) for i in range(90)}
    for i in range(500):
        a, b = rng.sample(sorted(skill), 2)
        gap = skill[a] - skill[b]
        games.append(Played(Contest(f"g{i}", i * DAY / 4, str(i // 250), {a: 1.0}, {b: 1.0}), float(round(gap + rng.gauss(0, 10))) or 1.0,
                            i * DAY / 4 + DAY / 8, None, {"shots": gap + rng.gauss(0, 4)}))
    began = []
    monkeypatch.setattr(adapt, "ThreadPoolExecutor", lambda n, real=adapt.ThreadPoolExecutor: began.append(n) or real(n))
    beside = fit(games)
    assert began and beside.settings.box
    monkeypatch.setattr(adapt, "AHEAD", 1)
    began.clear()
    alone = fit(games)
    assert not began
    assert (alone.settings, alone.before, alone.after, alone.tries) == (beside.settings, beside.before, beside.after, beside.tries)


def often(games=900, seed=4):
    """A sport where the good are seen more, and a side's people are most of what it is."""
    rng, out = random.Random(seed), []
    skill = {f"team:{i}": rng.gauss(0, 6) for i in range(60)}
    good = {f"p{i}": rng.gauss(0, 6) for i in range(200)}
    for i in range(games):
        a, b = (max(rng.sample(sorted(skill), 3), key=skill.get) for _ in range(2))
        if a == b:
            continue
        people = tuple(tuple(sorted(rng.sample(sorted(good), 12), key=good.get)[-3:]) for _ in range(2))
        gap = skill[a] - skill[b] + sum(good[p] for p in people[0]) - sum(good[p] for p in people[1])
        out.append(Played(Contest(f"g{i}", i * DAY / 4, str(i // 300), {a: 1.0}, {b: 1.0}, True, people=people),
                          float(round(gap + rng.gauss(0, 8))) or 1.0, i * DAY / 4 + DAY / 8))
    return out


def test_those_seen_more_often_are_taken_for_better_where_that_is_so():
    games = often()
    s = fit(games[:300]).settings
    sd = s.kinds["team"].sd
    assert s.sides == s.people == (sd * adapt.SIDES[0], sd * adapt.SIDES[1])
    assert type(s).from_dict(s.to_dict()) == s
    none, sides, both = (told(games, x, 300) for x in (replace(s, sides=(), people=()), replace(s, people=()), s))
    assert both < sides < none
    # Settings that count are a start like any other.
    assert fit(games, s).settings == s
    # Without names nobody is counted, and settings from before there was a count keep their digest.
    bare = [g._replace(contest=replace(g.contest, people=((), ()))) for g in games]
    assert not fit(bare[:300]).settings.people and told(bare, s, 300) == sides
    assert not {"sides", "people"} & begin(games).to_dict().keys()


def test_who_was_seen_is_counted_when_a_result_is_out_and_never_when_asked():
    games = often(60)
    s = fit(games).settings
    s = replace(s, about="cup", apart=0.0, elsewhere=(0.0, s.people[1]))
    assert type(s).from_dict(s.to_dict()) == s and "elsewhere" not in replace(s, elsewhere=()).to_dict()
    model = replay(games[:0], s)[1]
    g = games[0]
    asked, met, else_ = replace(g.contest, where="cup"), "factor:people seen before", "factor:people seen elsewhere"
    first = model.forecast(asked)
    assert met not in first.parts and not model.met[met]  # Nobody was seen, so there is nothing between them.
    model.learn(replace(asked, people=(g.contest.people[0], ())), g.margin)
    assert not model.met[met]
    model.learn(replace(asked, where="league"), g.margin)  # Not learned from, but its people were there.
    everyone = dict.fromkeys({*g.contest.people[0], *g.contest.people[1]}, 1)
    assert model.met[met] == model.met[else_] == everyone
    assert model.met["factor:side seen before"] == dict.fromkeys((*g.contest.home, *g.contest.away), 1)  # In the cup.
    model.learn(asked, g.margin)
    assert model.met[met] == dict.fromkeys(everyone, 2) and model.met[else_] == everyone
    assert model.met["factor:side seen before"] == dict.fromkeys((*g.contest.home, *g.contest.away), 2)
    with pytest.raises(ValueError, match="two lists of names"):
        replace(asked, people=("Smith", "Jones"))


def worked(games=900, seed=6):
    """A sport where those who start decide it, and what they did tells how good they are. One a side throws."""
    rng, out = random.Random(seed), []
    good = {f"p{i}": rng.gauss(0, 4) for i in range(60)} | {f"t{i}": rng.gauss(0, 6) for i in range(20)}
    for i in range(games):
        a, b = rng.sample(range(8), 2)
        people = tuple((*rng.sample([p for p in good if p[0] == "p"], 4), f"t{rng.randrange(20)}") for _ in range(2))
        gap = sum(good[p] for p in people[0]) - sum(good[p] for p in people[1])
        did = {p: {"points": 10 + good[p] + rng.gauss(0, 4), "luck": rng.gauss(0, 1)} if p[0] == "p"
               else {"strikes": 5 + good[p] / 3 + rng.gauss(0, 1)} for side in people for p in side}
        out.append(Played(Contest(f"g{i}", i * DAY / 4, str(i // 300), {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, True, people=people),
                          float(round(gap + rng.gauss(0, 8))) or 1.0, i * DAY / 4 + DAY / 8, did=did))
    return out


def test_what_people_did_before_tells_how_good_they_are():
    games = worked()
    s = fit(games[:400]).settings
    assert set(s.did) == {"points", "luck", "strikes"} and type(s).from_dict(s.to_dict()) == s
    # People are steady in what they are good at, and in luck nobody is.
    assert s.did["points"][2] < 3 and s.did["strikes"][2] < 3 and s.did["luck"][2] > 50
    assert told(games, s, 400) < told(games, replace(s, did={}), 400) - 0.03
    model = replay(games, s)[1]
    worth = {n: model._mean[model.index["factor:people before: " + n]] for n in s.did}
    assert worth["points"] > 0 and worth["strikes"] > 0
    # Without what they did, or without who starts, all is as before.
    assert fit([g._replace(did=None) for g in games[:400]]).settings == replace(s, did={})
    assert not fit([g._replace(contest=replace(g.contest, people=((), ()))) for g in games[:400]]).settings.did
    assert not fit(games[:49]).settings.did
    assert "did" not in replace(s, did={}).to_dict()


def test_what_someone_did_is_known_once_the_game_is_over_and_believed_by_degrees():
    games = worked(300)
    s = replace(fit(games).settings, did={"points": (10.0, 5.0, 3.0, 0.5), "strikes": (5.0, 2.0, 1.0, 0.5)})
    model, g = replay(games[:0], s)[1], games[0]
    (one, *_, arm), _ = g.contest.people
    assert not any("people before" in p for p in model.forecast(g.contest).parts)
    model.learn(g.contest, g.margin, did={one: {"points": 20.0, "strikes": float("nan"), "other": 3.0}, arm: {"strikes": 9.0}})
    # One game of 2 spreads over the usual, where 3 games are half believed: 2 / (1 + 3). Only who throws has strikes.
    assert model.before([one]).tolist() == pytest.approx([0.5, 0.0])
    assert model.before([one, arm, "nobody"]).tolist() == pytest.approx([0.5, 1.0])
    with pytest.raises(ValueError, match="did holds"):
        replace(s, did={"points": (10.0, 0.0, 3.0, 0.5)})


def test_people_are_known_from_other_competitions_where_no_side_plays_in_both():
    cup = [g._replace(contest=replace(g.contest, where="cup")) for g in often(500, 7)]
    rng, good = random.Random(7), {}
    for _ in range(60):
        rng.gauss(0, 6)
    good = {f"p{i}": rng.gauss(0, 6) for i in range(200)}
    # The league is played by other sides, and the good are picked there as well.
    league = [Played(Contest(f"l{i}", (i + 0.3) * DAY / 4, "0", {f"team:x{i % 8}": 1.0}, {f"team:y{i % 7}": 1.0}, True, where="league",
                             people=tuple(tuple(sorted(rng.sample(sorted(good), 12), key=good.get)[-3:]) for _ in range(2))),
                     float(rng.gauss(0, 9)) or 1.0, (i + 0.4) * DAY / 4) for i in range(500)]
    both = fit([*cup[:60], *(g for g in league if g.ready < cup[60].contest.at)], about="cup").settings
    assert both.apart == 0 and both.sides and both.elsewhere == (0.0, both.people[1]) and both.about == "cup"
    past = [g for g in league if g.ready < cup[60].contest.at]
    with_, without = (sum(surprise(g, f) for g, f in replay([*some, *cup[:120]], both)[0][20:]) for some in (past, []))
    assert with_ < without
    model = replay([*past, *cup[:60]], both)[1]
    assert model._mean[model.index["factor:people seen before"]] > 0 and "factor:people seen elsewhere" in model.index
    assert "team:x1" not in model.index
    # Where nobody is named in the others, there is nothing to count.
    bare = [g._replace(contest=replace(g.contest, people=((), ()))) for g in league]
    assert not fit([*cup[:300], *bare], about="cup").settings.elsewhere and not fit(cup[:300], about="cup").settings.elsewhere


def surfaces(n=1500, sides=24, matter=0.6, seed=3, lines=False):
    """Sides that are better or worse by where they play, by ``matter`` of how far apart they are."""
    rng = random.Random(seed)
    good = {i: rng.gauss(0, 6) for i in range(sides)}
    on = {(i, w): rng.gauss(0, 6 * matter) for i in range(sides) for w in ("clay", "grass")}
    out = []
    for i in range(n):
        a, b = rng.sample(range(sides), 2)
        where = rng.choice(("clay", "grass"))
        gap = good[a] - good[b] + on[a, where] - on[b, where]
        at = i * DAY / 2
        out.append(Played(Contest(str(i), at, "1", {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, True, on=(where,)),
                          gap + rng.gauss(0, 10), at + DAY / 8, gap if lines else None))
    return out


@pytest.mark.parametrize("lines", [False, True])
def test_a_side_may_be_better_on_one_ground_than_on_another(lines):
    past = surfaces(lines=lines)
    found = fit(past[:1200], home=False)
    blind = fit([g._replace(contest=replace(g.contest, on=())) for g in past[:1200]], home=False)
    k, sd = found.settings.kinds, blind.settings.kinds["team"].sd
    assert "on" not in blind.settings.kinds and k["on"].sd > 0.25 * sd
    assert k["on"].sd ** 2 + k["team"].sd ** 2 == pytest.approx(sd**2)
    loss = [sum(surprise(g, f) for g, f in replay(past, s)[0][1200:]) for s in (found.settings, blind.settings)]
    assert loss[0] < loss[1]
    bare = replace(found.settings, people=(), sides=(), did={})
    assert found.after == pytest.approx(sum(surprise(g, f) for g, f in replay(past[:1200], bare)[0][240:]) / 960)


def test_the_share_is_the_same_without_the_compiled_loop(monkeypatch):
    past = surfaces(300)
    quick = fit(past, home=False)
    monkeypatch.setattr(adapt.Parts, "can", lambda self, s: False)
    slow = fit(past, home=False)
    assert slow.settings == quick.settings and slow.after == pytest.approx(quick.after, rel=1e-10)


def test_a_ground_that_does_not_matter_is_given_little():
    kinds = fit(surfaces(matter=0.0), home=False).settings.kinds
    assert "on" not in kinds or kinds["on"].sd <= 0.25 * kinds["team"].sd


def test_conditions_go_with_about_and_can_be_kept():
    past = [g._replace(contest=replace(g.contest, where="cup" if i % 3 else "league")) for i, g in enumerate(surfaces(900))]
    s = fit(past, home=False, about="cup").settings
    assert s.kinds["on"].sd > 0 and type(s).from_dict(s.to_dict()) == s


def test_conditions_are_a_list():
    with pytest.raises(ValueError, match="list of conditions"):
        Contest("a", 0, "1", {"team:a": 1.0}, {"team:b": 1.0}, on="clay")


def ranked(n=700, sides=40, seed=5, lines=False):
    """Sides with a rating that tells their strength roughly, and a number that tells nothing."""
    rng = random.Random(seed)
    good = {i: rng.gauss(0, 6) for i in range(sides)}
    said = {i: 100 * (good[i] + rng.gauss(0, 3)) for i in good}
    out = []
    for i in range(n):
        a, b = rng.sample(range(sides), 2)
        at, gap = i * DAY / 2, good[a] - good[b]
        facts = {"rating": said[a] - said[b], "noise": rng.gauss(0, 7)}
        out.append(Played(Contest(str(i), at, "1", {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, True, facts),
                          gap + rng.gauss(0, 10), at + DAY / 8, gap if lines else None))
    return out


@pytest.mark.parametrize("lines", [False, True])
def test_facts_known_beforehand_are_used_where_they_tell(lines):
    past = ranked(sides=150, seed=6, lines=lines)
    found = fit(past[:300], home=False).settings
    blind = fit([g._replace(contest=replace(g.contest, factors={})) for g in past[:300]], home=False).settings
    assert list(found.factors) == ["rating"] and not blind.factors
    assert found.kinds == blind.kinds and found.noise == blind.noise
    loss = [sum(surprise(g, f) for g, f in replay(past, s)[0][300:]) for s in (found, blind)]
    assert loss[0] < loss[1]


def test_facts_and_grounds_go_together_with_about_and_without_the_compiled_loop(monkeypatch):
    past = [g._replace(contest=replace(g.contest, on=(("clay", "grass")[i % 2],), where="cup" if i % 3 else "league")) for i, g in enumerate(ranked(300, sides=150, seed=6))]
    cup = fit(past, home=False, about="cup").settings
    assert "rating" in cup.factors
    quick = fit(past, home=False)
    monkeypatch.setattr(adapt.Parts, "can", lambda self, s: False)
    slow = fit(past, home=False)
    assert "rating" in quick.settings.factors and slow.settings == quick.settings and slow.after == pytest.approx(quick.after, rel=1e-10)


def test_a_longer_contest_favours_the_better():
    rng = random.Random(6)
    good, out = {i: rng.gauss(0, 1) for i in range(20)}, []
    for i in range(2500):
        a, b = rng.sample(range(20), 2)
        long = i % 3 == 0
        won = rng.gauss((good[a] - good[b]) * (1.6 if long else 0.8), 1) > 0
        out.append(Played(Contest(str(i), i * DAY / 4, "1", {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, True, long=long), 1.0 if won else -1.0, i * DAY / 4 + DAY / 8))
    assert fit(out, home=False).settings.long >= 1.35
    assert fit([g._replace(contest=replace(g.contest, long=False)) for g in out], home=False).settings.long == 1


def pairs(games=700, people=24, seed=8, together=60):
    """Two against two. After so many matches everybody plays with somebody else."""
    rng, out = random.Random(seed), []
    good = {f"p{i}": rng.gauss(0, 6) for i in range(people)}
    for i in range(games):
        if i % together == 0:
            names = sorted(good)
            rng.shuffle(names)
            sides = [tuple(sorted(names[k:k + 2])) for k in range(0, people, 2)]
        a, b = rng.sample(sides, 2)
        gap = sum(good[p] for p in a) - sum(good[p] for p in b) + rng.gauss(0, 10)
        out.append(Played(Contest(f"g{i}", i * DAY / 4, "1", {"team:" + "/".join(a): 1.0}, {"team:" + "/".join(b): 1.0}, True, people=(a, b)),
                          float(round(gap)) or 1.0, i * DAY / 4 + DAY / 8))
    return good, out


def test_a_new_pair_of_two_who_are_known_is_known(monkeypatch):
    good, past = pairs()
    found = fit(past[:540])
    assert found.settings.each and Settings.from_dict(found.settings.to_dict()) == found.settings
    model = found.model()
    best, worst = (tuple(sorted(good, key=good.get)[x]) for x in (slice(-2, None), slice(0, 2)))
    at = past[540].contest.at

    def ask(a, b, people=True):
        return model.forecast(Contest("new", at, "1", {"team:" + "/".join(a): 1.0}, {"team:" + "/".join(b): 1.0}, True, people=(a, b) if people else ((), ())))

    assert ask(best, worst).home > 0.8 and ask(worst, best).home < 0.2
    assert ask(best, worst, people=False).home == pytest.approx(0.5, abs=0.02)  # Nobody knows who that is.
    assert set(ask(best, worst).parts) >= {f"team:{p}" for p in (*best, *worst)}
    monkeypatch.setattr(adapt, "EACH", False)
    before = fit(past[:540])
    assert not before.settings.each
    each, whole = (sum(surprise(g, f) for g, f in replay(past, s.settings)[0][540:]) for s in (found, before))
    assert each < whole - 5


def test_a_side_whose_people_change_is_more_than_its_people():
    past = pairs()[1][:300]
    assert fit(past).settings.each
    one = next(g.contest for g in past[1:] if past[0].contest.people[0] in g.contest.people)
    other = [g if g.contest is not one else g._replace(contest=replace(one, people=(("x", "y"), ("z", "w")))) for g in past]
    assert not fit(other).settings.each  # As a club's may.
    assert not fit([g._replace(contest=replace(g.contest, people=((), ()))) if i == 7 else g for i, g in enumerate(past)]).settings.each
    alone = [g._replace(contest=replace(g.contest, people=tuple((p[0],) for p in g.contest.people))) for g in past]
    assert not fit(alone).settings.each  # One alone is a side already.
    assert not fit(past[:20]).settings.each  # Too few were seen again to say.


def test_pairs_are_fitted_the_same_the_slow_way(monkeypatch):
    past = pairs(260)[1]
    quick = fit(past)
    monkeypatch.setattr(adapt._fast, "parts", None)
    slow = fit(past)
    assert quick.settings.each and quick.tries == slow.tries and quick.after == pytest.approx(slow.after, rel=1e-10)
    assert quick.settings.kinds["team"].sd == pytest.approx(slow.settings.kinds["team"].sd, rel=1e-9)
