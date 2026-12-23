"""What both sides score, in any sport."""

import random
from dataclasses import replace
from math import cosh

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
