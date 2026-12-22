"""A sport finds its own settings: no result is read early, and freedom grows with the games."""

import random
from dataclasses import replace
from math import log

import pytest

from statseye import adapt
from statseye._rerun import plan
from statseye.adapt import ENDS, Played, begin, fit, replay, surprise
from statseye.presets import untuned
from statseye.skill import Contest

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


def test_a_hundred_games_are_enough_to_begin():
    few = fit(league(99))
    assert few.settings == few.start == begin(league(99)) and few.tries == 1
    some = fit(league(100))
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
    assert not fit(league()).settings.ends  # Nothing to learn where nothing ends level.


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
    for other in (g._replace(line=1.0), g._replace(measures={"x": 1.0}), g._replace(ready=g.contest.at),
                  g._replace(contest=replace(g.contest, factors={"rest": 1.0})),
                  g._replace(contest=replace(g.contest, long=True)),
                  g._replace(contest=replace(g.contest, home={**g.contest.home, "player:a": 1.0}))):
        assert plan([*games[:5], other, *games[6:]]) is None


def test_fit_finds_the_same_settings_the_slow_way(monkeypatch):
    for games in (league(games=300), [g._replace(margin=float(round(g.margin / 6))) for g in league(games=300)]):
        quick = fit(games)
        with monkeypatch.context() as m:
            m.setattr(adapt, "plan", lambda games: None)
            slow = fit(games)
        assert quick.settings == slow.settings and quick.tries == slow.tries
        assert quick.after == pytest.approx(slow.after, abs=1e-10)
