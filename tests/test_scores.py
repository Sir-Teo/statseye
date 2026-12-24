"""What both sides score, in any sport."""

import random
from dataclasses import replace
from math import cosh, exp, log

import pytest

pytest.importorskip("numpy")
from statseye import scores
from statseye.adapt import Played
from statseye.scores import Scored, fit
from statseye.skill import DAY, Contest


def league(n=800, usual=50.0, wide=8.0, sides=12, uneven=0.0, seed=1, lines=False):
    """Sides that are good, and sides that play fast, which have nothing to do with each other."""
    rng = random.Random(seed)
    good, fast = ({i: rng.gauss(0, wide / 2) for i in range(sides)} for _ in range(2))
    out = []
    for i in range(n):
        a, b = rng.sample(range(sides), 2)
        gap, mean = good[a] - good[b], usual + fast[a] + fast[b]
        mean += uneven * wide * (cosh(gap / wide) - 1)
        c = Contest(f"{i:05}", i * DAY / 4, str(i // 400), {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, True)
        out.append(Scored(Played(c, gap + rng.gauss(0, wide), i * DAY / 4 + DAY / 8), max(0.0, mean + rng.gauss(0, wide)),
                          mean - 2 + rng.gauss(0, 1) if lines else None))
    return out, good, fast


def next_game(some, a, b):
    return replace(some[-1].game.contest, event="next", at=some[-1].game.ready + DAY, home={f"team:{a}": 1.0}, away={f"team:{b}": 1.0})


def test_a_sport_learns_its_totals_and_each_side_s_score():
    some, good, fast = league()
    model = fit(some, home=False).model()
    order = sorted(fast, key=fast.get)
    slow, quick = (model.forecast(next_game(some, *x)) for x in (order[:2], order[-2:]))
    assert quick.total.mean - slow.total.mean == pytest.approx(sum(fast[i] for i in order[-2:]) - sum(fast[i] for i in order[:2]), abs=4)
    for told in (slow, quick):
        assert sum(told.score) == pytest.approx(told.total.mean) and told.score[0] - told.score[1] == pytest.approx(told.winner.mean)
        assert sum(told.total.parts.values()) == pytest.approx(told.total.mean) and "uneven" in told.total.parts
        chances = [told.total.above(x) for x in range(0, 140, 2)]
        assert chances == sorted(chances, reverse=True) and chances[0] > 0.99 and chances[-1] < 0.01 and told.total.above(-1) == 1
        low, high = told.total.range(0.8)
        assert told.total.above(low) == pytest.approx(0.9, abs=1e-6) and low < told.total.mean < high and 0 < told.total.crps(50) < 20


def test_the_order_of_the_games_and_the_compiled_loop_change_nothing(monkeypatch):
    some, *_ = league(300, lines=True)
    first = fit(some)
    assert fit(random.Random(3).sample(some, len(some))).sport == first.sport
    monkeypatch.setattr(scores._fast, "parts", None)
    plain = fit(some).sport
    assert plain.settings == first.sport.settings and plain.shape == pytest.approx(first.sport.shape, abs=1e-9)


def test_more_is_scored_where_sides_are_uneven_if_that_was_so():
    for uneven in (0.0, 1.5):
        some, good, fast = league(2500, uneven=uneven, seed=1)
        model, order = fit(some, home=False).model(), sorted(good, key=good.get)
        added = model.forecast(next_game(some, order[-1], order[0])).total.parts["uneven"]
        true = uneven * 8 * (cosh((good[order[-1]] - good[order[0]]) / 8) - 1)
        assert 0.4 * true < added < 1.2 * true if uneven else abs(added) < 3


def typed_wrong(some, at, by):
    """The same games, with the home score of one times this many."""
    g = some[at]
    more = (g.total + g.game.margin) / 2 * (by - 1)
    return [*some[:at], g._replace(game=g.game._replace(margin=g.game.margin + more), total=g.total + more), *some[at + 1:]]


@pytest.mark.parametrize("by, at", [(10, 75), (100, 140)])
def test_one_score_typed_wrong_does_not_spoil_how_much_is_scored(by, at):
    """It once told 271 for 157, or ranges twice as wide."""
    some, *_ = league(151, usual=160.0, wide=11.0)
    past, ask, bad = some[:150], next_game(some, 1, 2), typed_wrong(some[:150], at, by)
    clean, found, right = fit(past), fit(bad), [g.total for i, g in enumerate(past) if i != at]
    assert found.games == tuple(bad) and found.sport.typical == pytest.approx(sum(right) / 149)
    assert found.sport.settings.scale == pytest.approx(scores.np.std(right))
    told, true = (f.model().forecast(ask).total for f in (found, clean))
    assert told.mean == pytest.approx(true.mean, abs=3) and told.spread == pytest.approx(true.spread, rel=0.05)
    # Nor does one that comes later. Who wins still learns from it.
    model = clean.model()
    before, slip = model.forecast(ask), typed_wrong(some, 150, by)[150]
    model.learn(slip)
    assert model.forecast(ask).total.mean == pytest.approx(before.total.mean, abs=0.5)
    twin = clean.model()
    twin.forecast(ask)
    twin.winner.learn(slip.game.contest, slip.game.margin, None, scores._with_share(slip).measures)
    assert model.winner.strengths() == twin.winner.strengths() != clean.model().winner.strengths()
    assert model.total.strengths() == twin.total.strengths() and model.echo.held == twin.echo.held


def sports(rng, n):
    """Clean games of many sorts: goals, points, sets, frames of short and long matches, overs cut short."""
    a = rng.integers(0, 20, n)
    b = (a + rng.integers(1, 20, n)) % 20

    def goals(mean, apart):
        attack, defence = rng.normal(0, apart, (2, 20))
        return rng.poisson(mean * scores.np.exp(attack[a] - defence[b])), rng.poisson(mean * scores.np.exp(attack[b] - defence[a]))

    def points(mean, apart, luck):
        good = rng.normal(0, apart, 20)
        return tuple(scores.np.maximum(0, scores.np.round(mean + good[x] - good[y] / 2 + rng.normal(0, luck, n))) for x, y in ((a, b), (b, a)))

    def sets(need):
        need, won = scores.np.broadcast_to(need, n), scores.np.zeros((2, n), int)
        chance = 1 / (1 + scores.np.exp(rng.normal(0, 0.8, 20)[b]))
        while (on := won.max(0) < need).any():
            first = rng.random(n) < chance
            won += scores.np.array([on & first, on & ~first])
        return won

    cut = scores.np.where(rng.random(n) < 0.1, rng.uniform(0.25, 1, n), 1.0)
    return {"football": goals(1.35, 0.25), "football between nations": goals(1.35, 0.7), "few goals, sides far apart": goals(1.0, 0.8),
            "ice hockey": goals(2.8, 0.15), "handball": goals(28, 0.1), "rugby sevens": tuple(6 * x for x in goals(2.8, 0.6)),
            "basketball": points(112, 4, 11), "college basketball": points(70, 9, 10), "slow and even": points(60, 1, 4),
            "best of three": sets(2), "frames": sets(rng.choice([4, 5, 9, 18], n, p=[0.7, 0.2, 0.08, 0.02])),
            "cricket": tuple(scores.np.round(x * cut) for x in points(160, 8, 25))}


def test_no_clean_game_of_any_sport_is_taken_for_a_slip():
    routs = 0
    for seed in range(12):
        for name, (x, y) in sports(scores.np.random.default_rng(seed), 1500).items():
            total, margin = (x + y).astype(float), (x - y).astype(float)
            for first in (20, 50, 100, 400, 1500):  # What passes for a slip is read off the first games and asked of all.
                beyond = scores._beyond(total[:first], margin[:first])
                assert not scores._slip(total, margin, beyond).any(), (name, seed, first)
            wide = scores.np.abs(margin)
            routs += int((wide > scores.adapt.FREAK * scores.np.median(wide[wide > 0])).sum())
    assert routs > 10  # Their margins alone would have left out some true routs.


def test_a_true_rout_of_a_low_sport_is_no_slip_even_where_the_middle_total_falls_between_two():
    """Half of these have two goals or more and half fewer, so the middle is 1.5 and nearly all are next to it."""
    total = scores.np.array([0, 1, 1, 1, 1, 2, 2, 2, 2, 3] * 40, float)
    beyond = scores._beyond(total, scores.np.where(total % 2, 1.0, 0.0))
    for true in (24.0, 31.0, 36.0):
        assert not scores._slip(true, true, beyond)
    assert scores._slip(101.0, 99.0, beyond)


def test_a_history_without_a_slip_is_fitted_as_if_none_were_looked_for(monkeypatch):
    for some in (league(300, lines=True)[0], goals(300), in_form(0.3, 300)):
        found, ask = fit(some), next_game(some, 1, 2)
        with monkeypatch.context() as m:
            m.setattr(scores, "_beyond", lambda *_: (float("inf"),) * 3)
            plain = fit(some)
        assert replace(found.sport, beyond=plain.sport.beyond) == plain.sport and found.model().forecast(ask) == plain.model().forecast(ask)


@pytest.mark.parametrize("number", ["int16", "int8", "float32"])
def test_scores_may_be_small_numpy_numbers(number):
    kind, some = getattr(scores.np, number), league(60, lines=True)[0]
    some = [g._replace(game=g.game._replace(margin=float(round(g.game.margin)) or 1.0), total=float(min(120, round(g.total)))) for g in some]
    other = [g._replace(game=g.game._replace(margin=kind(g.game.margin)), total=kind(g.total)) for g in some]
    assert fit(other).sport == fit(some).sport
    assert fit(other).model().forecast(next_game(some, 1, 2)) == fit(some).model().forecast(next_game(some, 1, 2))


def test_the_parts_of_a_total_sum_to_it_where_the_floor_is_reached():
    """Few goals, and sides far apart: less than none would be told of some games."""
    rng = scores.np.random.default_rng(0)
    attack, defence = rng.normal(0, 0.8, (2, 20))
    some = []
    for i in range(1000):
        a, b = map(int, rng.choice(20, 2, replace=False))
        x, y = (int(rng.poisson(exp(p))) for p in (attack[a] - defence[b] + 0.1, attack[b] - defence[a] - 0.1))
        c = Contest(f"{i:05}", i * DAY / 8, "1", {f"team:{a}": 1.0}, {f"team:{b}": 1.0})
        some.append(Scored(Played(c, float(x - y), c.at + DAY / 16), float(x + y)))
    found = fit(some[:800])
    model, floors, below = found.model(), 0, 0
    for g in some[800:]:
        told = model.forecast(g.game.contest)
        assert sum(told.total.parts.values()) == pytest.approx(told.total.mean)
        assert sum(told.score) == pytest.approx(told.total.mean) and told.score[0] - told.score[1] == pytest.approx(told.winner.mean)
        if "floor" in told.total.parts:
            assert told.total.parts["floor"] > 0 and told.total.mean < found.sport.typical / 2
            floors += 1
        below += min(told.score) < 0
        model.learn(g)
    assert 0 < floors < 50 and below > floors  # A side told below none is told by the margin, and has little to do with the floor.
    plain, *_ = league(200)
    assert "floor" not in fit(plain).model().forecast(next_game(plain, 1, 2)).total.parts


def test_past_closing_totals_teach_and_what_they_are_off_by_is_put_right():
    some, _, fast = league(150, lines=True, seed=5)
    late, *_ = league(900, lines=True, seed=5)
    bare = [g._replace(line=None) for g in some]
    assert fit(some).sport.over == pytest.approx(2 * 150 / 250, abs=1)
    off = []
    for past in (bare, some):
        model = fit(past, home=False).model()
        off.append(sum((model.forecast(replace(g.game.contest, at=some[-1].game.ready + DAY, season="0")).total.mean - 50 - sum(
            fast[int(p[5:])] for s in (g.game.contest.home, g.game.contest.away) for p in s)) ** 2 for g in late[150:]))
    assert off[1] < off[0]


def test_what_is_no_history_of_scores_is_refused():
    some, *_ = league(30)
    for wrong, why in ((some[:10], "at least"), ([g._replace(total=1.0) for g in some], "not all alike"),
                       ([some[0]._replace(total=float("nan")), *some[1:]], "numbers"), ([some[0]._replace(total=-3.0), *some[1:]], "from nothing up")):
        with pytest.raises(ValueError, match=why):
            fit(wrong)


def grounds(n=900, seed=5):
    """Totals that hang on the place and on who starts."""
    rng = random.Random(seed)
    push = {i: rng.gauss(0, 5) for i in range(10)}
    arm = {f"p{i}": rng.gauss(0, 4) for i in range(40)}
    out = []
    for i in range(n):
        a, b = rng.sample(range(10), 2)
        who = rng.choice([p for p in arm if int(p[1:]) % 10 == a]), rng.choice([p for p in arm if int(p[1:]) % 10 == b])
        c = Contest(f"{i:05}", i * DAY / 4, str(i // 450), {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, people=tuple(frozenset({p}) for p in who))
        total = 60 + push[a] + sum(arm[p] for p in who) + rng.gauss(0, 5)
        out.append(Scored(Played(c, rng.gauss(0, 8), i * DAY / 4 + DAY / 8, did={p: {"runs": arm[p] + rng.gauss(0, 3)} for p in who}),
                          max(0.0, total)))
    return out, push, arm


def test_the_place_and_who_starts_are_learned(monkeypatch):
    some, push, arm = grounds()
    found = fit(some)
    model = found.model()
    assert set(found.sport.settings.did) == {"runs"}

    def told(home, away, one="p0", two="p1"):
        c = next_game(some, home, away)
        return model.forecast(replace(c, neutral=False, people=(frozenset({one}), frozenset({two})))).total

    low, high = min(push, key=push.get), max(push, key=push.get)
    assert told(high, low).mean > told(low, high).mean + 3
    quiet, wild = min(arm, key=arm.get), max(arm, key=arm.get)
    assert told(1, 2, wild, "p5").mean > told(1, 2, quiet, "p5").mean + 2
    assert told(1, 2, "p5", wild).mean == pytest.approx(told(1, 2, wild, "p5").mean, abs=0.1)  # Both sides alike, but for how uneven they are.
    c = replace(next_game(some, 1, 2), neutral=False)
    assert "place:1" in model.forecast(c).total.parts and "place:1" not in model.forecast(replace(c, neutral=True)).total.parts
    assert "place" not in fit(some[:200], home=False).sport.settings.kinds
    monkeypatch.setattr(scores._fast, "parts", None)
    plain = fit(some).sport
    assert plain.settings == found.sport.settings and plain.shape == pytest.approx(found.sport.shape, abs=1e-9)


def lucky(n=900, seed=7, telling=True):
    """How much is scored is partly luck. How many shots there were is not, if they are ``telling``."""
    rng = random.Random(seed)
    fast = {i: rng.gauss(0, 5) for i in range(12)}
    out = []
    for i in range(n):
        a, b = rng.sample(range(12), 2)
        mean = fast[a] + fast[b]
        c = Contest(f"{i:05}", i * DAY / 4, str(i // 450), {f"team:{a}": 1.0}, {f"team:{b}": 1.0})
        shots = 90 + (mean if telling else 0) + rng.gauss(0, 3)
        out.append(Scored(Played(c, rng.gauss(0, 8), i * DAY / 4 + DAY / 8), max(0.0, 60 + mean + rng.gauss(0, 14)), counted={"shots": shots}))
    return out, fast


def test_what_else_was_counted_is_learned_from_where_it_tells(monkeypatch):
    some, fast = lucky()
    with_it, without = fit(some), fit([g._replace(counted=None) for g in some])
    assert set(with_it.sport.usual) == {"shots"} == set(with_it.sport.settings.box.worth) and not without.sport.usual
    pairs = [(a, b) for a in fast for b in fast if a != b]
    off = [sum((f.model().forecast(next_game(some, a, b)).total.mean - 60 - fast[a] - fast[b]) ** 2 for a, b in pairs[::7]) for f in (with_it, without)]
    assert off[0] < 0.8 * off[1]
    model = with_it.model()
    before = model.forecast(next_game(some, 1, 2)).total.mean
    c = next_game(some, 1, 2)
    game = Scored(Played(c, 1.0, c.at + 1), before)
    after = {}
    for shots in (60, 90, 120, None, float("nan")):
        model = with_it.model()
        model.learn(game._replace(counted=None if shots is None else {"shots": shots, "other": 3.0}))
        after[str(shots)] = model.forecast(replace(c, event="then", at=c.at + DAY)).total.mean
    assert after["60"] < after["90"] < after["120"] and after["None"] == after["nan"]
    none, _ = lucky(telling=False)
    assert fit(none).sport == fit([g._replace(counted=None) for g in none]).sport
    monkeypatch.setattr(scores._fast, "parts", None)
    plain = fit(some).sport
    assert replace(plain.settings, box=None) == replace(with_it.sport.settings, box=None)
    assert plain.settings.box.margin == pytest.approx(with_it.sport.settings.box.margin) and plain.shape == pytest.approx(with_it.sport.shape, abs=1e-9)


def test_what_is_steady_in_the_numbers_of_a_side_is_left_out(monkeypatch):
    """Some sides always take more shots than they score by. That tells nothing of how much it will score."""
    some, fast = lucky(n=1500)
    odd = {f"team:{i}": 3.0 if i < 3 else 0.0 for i in fast}
    some = [g._replace(counted={"shots": g.counted["shots"] + sum(odd[k] for k in (*g.game.contest.home, *g.game.contest.away))}) for g in some]
    pairs = [(a, b) for a in fast for b in fast if a != b]

    def off(found):
        model = found.model()
        return sum((model.forecast(next_game(some, a, b)).total.mean - 60 - fast[a] - fast[b]) ** 2 for a, b in pairs)

    left_out = fit(some)
    assert left_out.sport.steady == scores.STEADY and left_out == fit(some[::-1])
    monkeypatch.setattr(scores, "STEADY", None)
    kept = fit(some)
    assert kept.sport.steady is None and off(left_out) < 0.7 * off(kept)


def test_the_steady_part_is_counted_from_the_games_before_and_fades_with_a_season():
    s = scores._settings([log(x) for x in scores.USUAL], 10.0, False)
    s = replace(s, box=scores.Box(0.5, {"shots": (0.4, 5.0)}, s.noise))
    gaps = scores._Gaps(s, (30, 0.5))
    c = Contest("a", 0.0, "1", {"team:x": 1.0}, {"team:y": -1.0})
    first = gaps.take(c, 5.0, {"shots": 10.0})
    assert first == 5.0  # Nothing is known before the first game.
    new = s.shown(5.0, {"shots": 10.0})[0] - 0.5
    assert gaps.held["team:x"][:2] == pytest.approx((1, new / 31))
    assert gaps.take(c, 5.0, None) == 5.0 and gaps.take(c, 5.0, {"shots": float("nan")}) == 5.0
    second = gaps.take(replace(c, season="2"), 5.0, {"shots": 10.0})
    left = 0.5 * (new / 31) * 31 / 30.5
    assert s.shown(second, {"shots": 10.0})[0] == pytest.approx(s.shown(5.0, {"shots": 10.0})[0] - 2 * left, abs=1e-6)


def in_form(share, n=1500, seed=3):
    """Each side has days on which more is scored than usual, and some of that is left the next time."""
    rng = random.Random(seed)
    form, out = [0.0] * 10, []
    for i in range(n):
        a, b = rng.sample(range(10), 2)
        c = Contest(f"{i:05}", i * DAY / 4, str(i // 500), {f"team:{a}": 1.0}, {f"team:{b}": 1.0})
        came = rng.gauss(0, 12)
        out.append(Scored(Played(c, rng.gauss(0, 8) or 1.0, c.at + DAY / 8), max(0.0, 100 + form[a] + form[b] + came)))
        form[a], form[b] = share * came, share * came
    return out


def test_what_was_not_expected_of_the_last_games_comes_back_as_far_as_it_did(monkeypatch):
    some = in_form(0.3)
    found, none = fit(some), fit(in_form(0.0))
    assert found.sport.echo > 0.06 and abs(none.sport.echo) < 0.05 and found == fit(some[::-1])
    model, c = found.model(), next_game(some, 1, 2)
    before = model.forecast(c)
    assert "echo" in before.total.parts and before.total.mean == pytest.approx(sum(before.total.parts.values()))
    model.learn(Scored(Played(replace(c, event="now"), 1.0, c.at + DAY / 8), before.total.mean + 40))
    after = {days: model.forecast(replace(c, event="then", at=c.at + days * DAY)).total.parts["echo"] for days in (1, 5, 60)}
    assert after[1] > after[5] > after[60] and after[1] > before.total.parts["echo"] and after[60] == pytest.approx(0, abs=0.1)
    assert model.forecast(replace(c, event="next year", at=c.at + DAY, season="another")).total.parts["echo"] == 0
    monkeypatch.setattr(scores, "ECHOES", None)
    assert fit(some).sport.echo == 0 and "echo" not in fit(some).model().forecast(c).total.parts


def test_an_echo_in_the_fit_is_what_the_model_says_later():
    some = in_form(0.3, n=60)
    turned = [g.game for g in some]
    z = [(g.total - 100) / 12 for g in some]
    echo, said = scores._Echo(), scores._echoes(turned, z)
    for g, x, y in zip(turned, z, said, strict=True):  # Each result is out before the next game.
        assert echo.of(g.contest) == pytest.approx(y)
        echo.learn(g.contest, x)


def goals(n=1500, seed=4, grows=True):
    """Sides that are open or shut, and goals that come one by one, or a margin that has nothing to do with them."""
    rng = random.Random(seed)
    openness, good = [rng.gauss(0, 0.35) for _ in range(12)], [rng.gauss(0, 0.25) for _ in range(12)]

    def count(mean):
        t, k = rng.expovariate(1), 0
        while t < mean:
            t, k = t + rng.expovariate(1), k + 1
        return k

    out = []
    for i in range(n):
        a, b = rng.sample(range(12), 2)
        c = Contest(f"{i:05}", i * DAY / 4, str(i // 500), {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, True)
        level = exp(1.5 + openness[a] + openness[b])
        x, y = count(level * exp(good[a] - good[b])), count(level * exp(good[b] - good[a]))
        margin = x - y if grows else round(rng.gauss(0, 12 - min(10, 1.2 * level))) or 1
        out.append(Scored(Played(c, float(margin), c.at + DAY / 8), float(x + y)))
    return out


def test_margins_are_wider_where_more_is_expected_unless_past_ones_were_not(monkeypatch):
    monkeypatch.setattr(scores, "STRAYS", None)
    some = goals()
    found = fit(some)
    assert found.sport.grows and not fit(goals(grows=False)).sport.grows
    model, last = found.model(), some[-1].game.contest
    strong = model.total.strengths("team")
    order = sorted(strong, key=lambda k: strong[k][0])

    def ask(a, b):
        return model.forecast(replace(last, event="next", at=last.at + DAY, home={a: 1.0}, away={b: 1.0}))

    much, little = ask(order[-1], order[-2]), ask(order[0], order[1])
    assert much.total.mean > 1.5 * little.total.mean and much.winner.spread > 1.2 * little.winner.spread
    plain = model.winner.forecast(replace(last, event="next", at=last.at + DAY, home={order[-1]: 1.0}, away={order[-2]: 1.0}))
    by = much.winner.spread / plain.spread
    assert much.winner.mean == pytest.approx(by * plain.mean) and by > 1 and much.winner.draw < plain.draw
    assert sum(much.winner.parts.values()) == pytest.approx(much.winner.mean)


def sets(n=900, seed=5):
    """A game is won by sets, and who is better wins them in fewer points."""
    rng, good, out = random.Random(seed), {}, []
    good = {i: rng.gauss(0, 0.45) for i in range(16)}
    for i in range(n):
        a, b = rng.sample(range(16), 2)
        won, points = [0, 0], 0
        while max(won) < 3:
            by = good[a] - good[b] + rng.gauss(0, 0.6)
            won[by < 0] += 1
            points += 25 + max(8.0, 24 - 10 * abs(by))
        c = Contest(f"{i:05}", i * DAY / 4, str(i // 450), {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, True)
        out.append(Scored(Played(c, won[0] - won[1], i * DAY / 4 + DAY / 8), points))
    return out


def test_a_margin_counts_for_more_where_less_was_scored_if_that_told_more(monkeypatch):
    some = sets()
    past, rest = some[:600], some[600:]

    def lost():
        model, out = fit(past, home=False).model(), 0.0
        for g in rest:
            out += scores.adapt.surprise(g.game, model.forecast(g.game.contest).winner)
            model.learn(g)
        return out / len(rest)

    found = fit(past, home=False)
    assert scores.SHARE in found.winner.settings.box.worth
    new = lost()
    monkeypatch.setattr(scores, "RATIO", False)
    assert fit(past, home=False).winner.settings.box is None and new < lost()
    plain, *_ = league(600)  # Here what both sides score says nothing of who is better.
    monkeypatch.setattr(scores, "RATIO", True)
    assert fit(plain, home=False).winner.settings.box is None
    assert scores._with_share(Scored(some[0].game._replace(margin=0.0), 0.0)).measures == {scores.SHARE: 0.0}


def test_margins_come_as_wide_as_past_ones_did_and_who_wins_stays(monkeypatch):
    some, *_ = league(900)
    now, ask = [g._replace(game=g.game._replace(margin=max(-7.0, min(7.0, g.game.margin)))) for g in some], next_game(some, 1, 2)
    found = fit(now, home=False)
    monkeypatch.setattr(scores, "STRAYS", None)
    before = fit(now, home=False)
    old, new = (f.model().forecast(ask).winner for f in (before, found))
    assert before.sport.strays == 1.0 and found.sport.strays > 1.02 and new.chances == old.chances
    assert new.spread == pytest.approx(old.spread * found.sport.strays)
    # The same told of every game, and margins that came tighter than that, as wide, or wider. A few of them say little.
    monkeypatch.setattr(scores, "STRAYS", 0.07)
    rng, told = random.Random(4), [replace(old, mean=0.0, spread=10.0, close=10.0, level=0.0)] * 2000
    for wide in (8.0, 10.0, 12.0):
        margins = scores.np.array([rng.gauss(0, wide) for _ in told])
        assert scores._strays(told, margins) == pytest.approx(wide / 10, abs=0.06)
        assert abs(log(scores._strays(told[:20], margins[:20]))) < 0.1


def test_many_margins_are_told_as_one_is():
    from numpy import array

    model = fit(league(200)[0], home=False).model()
    told = [model.forecast(next_game(league(200)[0], a, b)).winner for a, b in ((0, 1), (2, 3))]
    many = scores._above(3.5, *array([(f.mean, f.spread, f.close, f.level) for f in told]).T)
    assert many.tolist() == pytest.approx([f.above(3.5) for f in told], abs=1e-7)


def test_a_total_goes_by_each_of_a_pair_too():
    rng, past = random.Random(3), []
    much = {f"p{i}": rng.gauss(0, 5) for i in range(16)}
    for i in range(600):
        if i % 50 == 0:
            names = sorted(much)
            rng.shuffle(names)
        k, j = rng.sample(range(0, 16, 2), 2)
        a, b = tuple(sorted(names[k:k + 2])), tuple(sorted(names[j:j + 2]))
        total = max(1.0, round(80 + sum(much[p] for p in (*a, *b)) + rng.gauss(0, 6)))
        game = Contest(f"g{i}", i * DAY / 2, "1", {"team:" + "+".join(a): 1.0}, {"team:" + "+".join(b): 1.0}, True, people=(a, b))
        past.append(Scored(Played(game, float(rng.choice((-2, -1, 1, 2))), i * DAY / 2 + DAY / 4), total))
    model = fit(past).model()
    order = sorted(much, key=much.get)
    high, low = (model.forecast(Contest("new", 300 * DAY, "1", {"team:x": 1.0}, {"team:y": 1.0}, True, people=(tuple(p[:2]), tuple(p[2:])))).total.mean
                 for p in (order[-4:], order[:4]))
    assert high > low + 0.5 * (sum(much[p] for p in order[-4:]) - sum(much[p] for p in order[:4]))
