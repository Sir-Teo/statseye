"""The compiled loop tells the same as numpy and as the plain filter, or is not used at all."""

import os
import random
import shutil
from dataclasses import replace

import numpy as np
import pytest

from statseye import _fast, doubt, scores
from statseye._rerun import Parts, Rerun, plan
from statseye.adapt import ENDS, Played, _near, _prices, begin, fit, replay, surprise
from statseye.skill import EDGE, Box, Contest, Kind, Skill

DAY = 86400.0


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    if shutil.which(os.environ.get("CC", "cc")) is None:
        pytest.skip("no C compiler")
    folder = tmp_path_factory.mktemp("fast")
    _fast.build(folder)
    return folder


@pytest.fixture(scope="module")
def built(folder):
    return _fast.load(folder)


@pytest.fixture(scope="module")
def parts(folder):
    return _fast.load(folder, "statseye_parts")


def games(sides, count=700, level=True, seed=5, lines=False):
    """Sides that come and go, two seasons and a bit, some games at nobody's home, some boxes missing."""
    rng, out = random.Random(seed), []
    skill = [rng.gauss(0, 5) for _ in range(sides)]
    for i in range(count):
        a, b = rng.sample(range(max(2, sides * i // count // 2), max(4, sides * (i + count) // count // 2)), 2)
        margin = float(round(skill[a] - skill[b] + rng.gauss(0, 6))) or (0.0 if level else 1.0)
        numbers = None if i % 11 == 0 else {"shots": skill[a] - skill[b] + rng.gauss(0, 2), "fouls": rng.gauss(0, 2)}
        at = i * DAY / 3 + 200 * DAY * (i // 300)
        out.append(Played(Contest(f"g{i}", at, str(i // 300), {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, i % 5 == 0,
                                  where="cup" if i % 3 else "league"), margin, at + DAY * rng.choice((0.1, 2, 9)),
                          round(margin / 2 + rng.gauss(0, 2), 1) if lines and i % 7 else None, numbers))
    return out


@pytest.mark.parametrize("lines", [False, True])
@pytest.mark.parametrize("sides", [8, 150])
@pytest.mark.parametrize("level", [True, False])
def test_the_compiled_loop_tells_what_the_filter_tells(built, monkeypatch, sides, level, lines):
    past = games(sides, level=level, lines=lines)
    price = _prices(past, past)
    assert (price is None) != lines
    s = begin(past)
    team = s.kinds["team"]
    s = replace(s, ends=ENDS, kinds={"team": replace(team, new=-team.sd / 3, meet=0.2)},
                box=Box(0.6, {"shots": (0.3, 5.0), "fouls": (-0.1, 2.0)}, s.noise * 1.1))
    for one in (s, replace(s, box=None), replace(s, ends=())):
        told, seen = {}, {}
        for name, kernel in (("numpy", None), ("compiled", built)):
            monkeypatch.setattr(_fast, "kernel", kernel)
            seen[name] = []
            told[name] = plan(past).loss(one, 100), plan(past).loss(one, 0, seen[name]), plan(past, "cup").loss(one, 100), plan(past).loss(one, 100, None, price)
        slow = replay(past, one)[0]
        assert told["compiled"] == pytest.approx(told["numpy"], rel=1e-11)
        assert told["compiled"][0] == pytest.approx(sum(surprise(g, f) for g, f in slow[100:]), rel=1e-11)
        if lines:
            near = [_near(p, f) if p[0] >= 0 else surprise(g, f) for p, (g, f) in zip(price, slow, strict=True)]
            assert told["compiled"][3] == pytest.approx(sum(near[100:]), rel=1e-11)
        assert seen["compiled"] == pytest.approx([f.mean / one.scale for _, f in slow], abs=1e-10)


def test_a_fit_finds_the_same_settings(built, monkeypatch):
    past, found = games(12, 300), []
    for kernel in (None, built):
        monkeypatch.setattr(_fast, "kernel", kernel)
        found.append(fit(past))
    slow, fast = found
    assert slow.settings.box and slow.tries == fast.tries and fast.after == pytest.approx(slow.after, rel=1e-11)
    assert fast.settings.kinds == slow.settings.kinds
    assert fast.settings.box.worth["shots"] == pytest.approx(slow.settings.box.worth["shots"], rel=1e-9)


def several(sides, count=700, level=True, lines=False):
    """The same with leagues, line-ups that some games lack, and what each person did."""
    rng, out = random.Random(9), []
    for g in games(sides, count, level, lines=lines):
        c, people = g.contest, tuple(tuple(f"p{rng.randrange(60)}" for _ in range(4)) for _ in range(2))
        home, away = ({**side, f"league:{int(next(iter(side))[5:]) % 3}": 1.0} for side in (c.home, c.away))
        did = {p: {"points": rng.gauss(9, 4), "saves": rng.gauss(2, 1)} if rng.random() < 0.8 else {"points": 3.0} for side in people for p in side}
        named = rng.random() < 0.9
        out.append(g._replace(measures=None, did=did if named else None,
                              contest=replace(c, home=home, away=away, people=people if named else ((), ()), factors={"rest": rng.choice((-1.0, 0.0, 1.0))})))
    return out


def test_a_name_on_both_sides_is_left_to_the_filter_where_newcomers_go_by_whom_they_meet():
    # A stand-in written "sub" in every pair, now and then on both sides of a game.
    past = [g._replace(measures=None, contest=replace(g.contest, home={**g.contest.home, **({"team:sub": 1.0} if i % 9 < 2 else {})},
                                                      away={**g.contest.away, **({"team:sub": 1.0} if i % 9 in (1, 5) else {})}))
            for i, g in enumerate(games(12, 200))]
    s, quick = begin(past), Parts(past, "")
    team = s.kinds["team"]
    assert not quick.can(replace(s, kinds={"team": replace(team, meet=0.1)}))
    bare = replace(s, kinds={"team": replace(team, meet=0.0)})
    assert quick.can(bare)
    assert np.abs(quick.forecasts(bare) - as_rows(replay(past, bare)[0])).max() < 1e-10


def as_rows(told):
    """Forecasts as ``Parts.forecasts`` has them."""
    return np.array([(f.mean, f.spread, f.close, f.doubt, f.level) for _, f in told]).T


@pytest.mark.parametrize("compiled", [True, False])
@pytest.mark.parametrize("lines", [False, True])
@pytest.mark.parametrize("sides", [8, 150])
@pytest.mark.parametrize("level", [True, False])
def test_the_loop_for_any_parts_tells_what_the_filter_tells(parts, monkeypatch, sides, level, lines, compiled):
    monkeypatch.setattr(_fast, "parts", parts if compiled else None)
    past = several(sides, level=level, lines=lines)
    s = begin(past)
    team = replace(s.kinds["team"], new=-s.kinds["team"].sd / 3, meet=0.2)
    full = replace(s, about="cup", apart=1.4, ends=s.ends or ENDS, factors={EDGE + "*": 0.2, "rest": 0.1}, people=(0.2, 0.2), elsewhere=(0.0, 0.2),
                   did={"points": (9.0, 4.0, 3.0, 0.3), "saves": (2.0, 1.0, 9.0, 0.3)}, kinds={"team": team, "league": Kind(0.5, 0.01, 0.9)})
    quick = Parts(past, "cup")
    for one in (full, replace(full, apart=0.0, sides=(0.1, 0.2), ends=()), replace(full, kinds={"team": team, "league": Kind(0.0)}, factors={}),
                replace(full, people=(), elsewhere=(), did={}), full):
        assert quick.can(one)
        slow = replay(past, one)[0]
        assert quick.told(one).tolist() == pytest.approx([surprise(g, f) for g, f in slow], abs=1e-10)
        assert np.abs(quick.forecasts(one) - as_rows(slow)).max() < 1e-10
        if lines:  # Told by the closing lines, as far as there are any.
            price = _prices(quick.asked, quick.asked)
            near = [_near(p, f) if p[0] >= 0 else surprise(g, f) for p, (g, f) in zip(price, slow, strict=True)]
            assert quick.told(one, price).tolist() == pytest.approx(near, abs=1e-10)
    assert not quick.can(replace(full, about="league")) and not quick.can(replace(full, measures={"shots": (0.1, 1.0)}))
    with pytest.raises(ValueError, match="no filter"):
        quick.told(replace(full, noise=1e-200, kinds={"team": Kind(1e-200), "league": Kind(0.0)}, home_sd=0.0, factors={}, people=(), elsewhere=(), did={}))


@pytest.mark.parametrize("lines", [False, True])
def test_a_fit_from_several_competitions_finds_the_same_settings(parts, monkeypatch, lines):
    past, found = [g._replace(contest=replace(g.contest, factors={})) for g in several(14, 600, lines=lines)], []
    for kernel in (None, parts):
        monkeypatch.setattr(_fast, "parts", kernel)
        found.append(fit(past, about="cup"))
    slow, fast = found
    assert slow.tries == fast.tries and slow.settings == fast.settings and fast.after == pytest.approx(slow.after, rel=1e-11)


@pytest.mark.parametrize("compiled", [True, False])
@pytest.mark.parametrize("many", [12, 150])
def test_the_loop_tells_sides_of_several_people_as_the_filter_does(parts, monkeypatch, many, compiled):
    monkeypatch.setattr(_fast, "parts", parts if compiled else None)
    rng, past = random.Random(4), []
    for g in games(many, 500):
        names = rng.sample(range(many), 5)
        sides = {f"team:{p}": 0.7 for p in names[:2]}, {f"team:{p}": w for p, w in zip(names[2:], (0.5, 0.6, 0.7), strict=True)}
        past.append(g._replace(measures=None, contest=replace(g.contest, home=sides[0], away=sides[1])))
    s = begin(past)
    team = s.kinds["team"]
    s = replace(s, ends=s.ends or ENDS, kinds={"team": replace(team, new=-team.sd / 3, meet=0.4)})
    quick, gaps = Parts(past, ""), []
    assert quick.can(s) and quick.size == len({p for g in past for side in (g.contest.home, g.contest.away) for p in side})
    slow = replay(past, s)[0]
    assert quick.loss(s, 60, gaps) == pytest.approx(sum(surprise(g, f) for g, f in slow[60:]), rel=1e-11)
    assert gaps == pytest.approx([f.mean / s.scale for _, f in slow[60:]], abs=1e-10)


def test_settings_that_no_filter_can_have_are_refused(built, monkeypatch):
    monkeypatch.setattr(_fast, "kernel", built)
    past = games(8, 120)
    monkeypatch.setattr(Rerun, "shown", lambda self, s: (np.zeros(self.games), np.full(self.games, np.nan)))
    with pytest.raises(ValueError, match="no filter"):
        plan(past).loss(begin(past))


def test_nothing_is_built_or_read_unless_asked_for(tmp_path, monkeypatch, built):
    assert _fast.load(tmp_path) is None and not any(tmp_path.iterdir())
    _fast.place(tmp_path).write_bytes(b"not a library")
    assert _fast.load(tmp_path) is None
    monkeypatch.setenv("STATSEYE_PLAIN", "1")
    assert _fast.load(_fast.SOURCE.parent) is None


def test_seasons_that_take_turns_are_told_alike(built, parts, monkeypatch):
    """Two competitions that write one season in two ways, in the filter and in the quick loops."""
    past = [g._replace(contest=replace(g.contest, season=g.contest.season + ("-x" if i % 3 else "")))
            for i, g in enumerate(games(12))]
    s = begin(past)
    slow = [surprise(g, f) for g, f in replay(past, s)[0]]
    for one, other in ((None, None), (built, parts)):
        monkeypatch.setattr(_fast, "kernel", one)
        monkeypatch.setattr(_fast, "parts", other)
        assert plan(past).loss(s, 0) == pytest.approx(sum(slow), rel=1e-11)
        assert Parts(past, "").told(s).tolist() == pytest.approx(slow, abs=1e-10)


def test_how_much_is_scored_and_the_doubt_are_found_the_same_however_games_are_replayed(parts, monkeypatch):
    """With the compiled loop, with numpy and with the filter itself."""
    past = [scores.Scored(g, 160 + g.margin / 3 + i % 17) for i, g in enumerate(games(12, 420))]
    found = {}
    for name, loop in (("compiled", parts), ("numpy", None), ("filter", None)):
        monkeypatch.setattr(_fast, "parts", loop)
        with monkeypatch.context() as m:
            if name == "filter":
                m.setattr(Parts, "can", lambda self, s: False)
            both = scores.fit(past)
            found[name] = both.sport, doubt.learn([g.game for g in past], both.winner.settings)
    (sport, wider), *others = found.values()
    for other, doubted in others:
        assert (other.settings, other.grows, other.strays, other.beyond) == (sport.settings, sport.grows, sport.strays, sport.beyond)
        assert other.shape == pytest.approx(sport.shape, abs=1e-12) and other.echo == pytest.approx(sport.echo, abs=1e-12)
        assert (doubted.times, doubted.unsure, doubted.stops) == pytest.approx((wider.times, wider.unsure, wider.stops), rel=1e-9)
        assert doubted.doubt == pytest.approx(wider.doubt, rel=1e-12)


def test_the_two_chances_of_a_game_nobody_draws_are_those_of_its_forecast():
    model = Skill(replace(begin(games(8, level=False)), ends=ENDS))
    for mean, var, ends in ((0.3, 0.1, (0.0, 0.2)), (-1.0, 0.0, (0.0, -0.4)), (90.0, 0.2, (0.0, 0.0))):
        assert model._two(mean, var, ends) == model._told("", mean, var, {}, ends).chances


def test_a_missing_loop_is_told_only_where_it_can_be_built_and_would_help(monkeypatch, tmp_path):
    cc = tmp_path / "cc"
    cc.write_text("#!/bin/sh\n")
    cc.chmod(0o755)
    monkeypatch.setenv("CC", str(cc))
    monkeypatch.delenv("STATSEYE_PLAIN", raising=False)
    monkeypatch.setattr(_fast.os, "access", lambda *_: True)
    monkeypatch.setattr(_fast, "kernel", None)
    assert "python -m statseye._fast" in _fast.missing(_fast.MANY)
    assert _fast.missing(_fast.MANY - 1) is None
    with monkeypatch.context() as m:
        m.setattr(_fast.os, "access", lambda *_: False)
        assert _fast.missing(5000) is None
    with monkeypatch.context() as m:
        m.setenv("STATSEYE_PLAIN", "1")
        assert _fast.missing(5000) is None
    with monkeypatch.context() as m:
        m.setenv("CC", str(tmp_path / "none"))
        assert _fast.missing(5000) is None
    monkeypatch.setattr(_fast, "kernel", print)
    monkeypatch.setattr(_fast, "parts", print)
    assert _fast.missing(5000) is None
