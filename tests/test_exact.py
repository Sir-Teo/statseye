"""The chance of every score, in any sport."""

import pytest

pytest.importorskip("numpy")
import numpy as np

from statseye import exact, scores
from statseye.adapt import Played
from statseye.scores import Scored, fit
from statseye.skill import DAY, Contest


def season(n=900, seed=3, each=1, mean=1.5, sides=10):
    """Sides of a sport where points come one by one, or ``each`` at a time."""
    rng, power, out = np.random.default_rng(seed), np.linspace(-0.3, 0.3, sides), []
    for i in range(n):
        a, b = rng.choice(sides, 2, replace=False)
        x, y = each * rng.poisson(mean * np.exp(power[a] - power[b] + 0.1)), each * rng.poisson(mean * np.exp(power[b] - power[a]))
        at = i * DAY / 5
        out.append(Scored(Played(Contest(str(i), at, "s", {f"team:{a}": 1.0}, {f"team:{b}": 1.0}), float(x - y), at + DAY / 10), float(x + y)))
    return out


def ask(some, a, b):
    return Contest("next", some[-1].game.ready + DAY, "s", {f"team:{a}": 1.0}, {f"team:{b}": 1.0})


def test_one_table_agrees_with_what_was_told():
    past = season()
    found = fit(past)
    lands, told = exact.learn(found), found.model().forecast(ask(past, 9, 0))
    score = lands.of(told)
    assert score.chances.min() >= 0 and score.chances.sum() == pytest.approx(1)
    assert score.chance(lambda h, a: h > a) == pytest.approx(told.winner.home, abs=1e-6)
    assert score.chance(lambda h, a: h == a) == pytest.approx(told.winner.draw, abs=1e-6)
    assert score.chance(lambda h, a: h + a > 2.5) == pytest.approx(told.total.above(2.5), abs=0.04)
    likely = score.most(3)
    assert [p for _, p in likely] == sorted((p for _, p in likely), reverse=True)
    assert score.of(*likely[0][0]) == likely[0][1]
    assert likely[0][0][0] > likely[0][0][1]  # The better side is at home.


def test_the_table_reads_a_margin_as_the_forecast_does():
    past = season()
    told = fit(past).model().forecast(ask(past, 9, 0)).winner
    at = np.array([-3.5, -1.5, 0.0, told.level, 1.5, 4.5])
    many = exact._above(at, told.mean, told.spread, told.close, told.level)
    np.testing.assert_allclose(many, [told.above(x) for x in at], atol=1e-6)


def test_where_scores_land_is_learned_only_where_they_stray():
    past = season(each=3, mean=5)
    found = fit(past)
    score = exact.learn(found).of(found.model().forecast(ask(past, 4, 5)))
    assert score.chance(lambda h, a: (h % 3 == 0) & (a % 3 == 0)) > 0.85  # Points come three at a time.
    plain = season(mean=30)
    often = exact.learn(fit(plain)).often
    assert np.abs(np.log(often)).max() < 0.7
    assert np.ptp(exact._counted(np.full((500, 4), 0.25, np.float32), np.array([125.0, 124, 126, 125]), ((np.arange(4),),))) == 0


def test_a_later_game_does_not_change_what_was_told_before_it():
    past = season(300)
    assert np.array_equal(exact.learn(fit(past)).often, exact.learn(fit(past[::-1])).often)


def test_points_that_cannot_be_read_off_are_refused():
    past = season(100)
    odd = [g._replace(total=g.total + 1) for g in past]
    with pytest.raises(ValueError, match="same points"):
        exact.learn(fit(odd))


def test_totals_of_counts_lean_to_high_ones(monkeypatch):
    past = season(60)
    leans = fit(past).sport.shape
    monkeypatch.setattr(scores, "LEANS", False)
    normal = fit(past).sport.shape
    far = int(np.argmin(abs(scores.GRID - 3)))
    assert 1 - leans[far] > 1 - normal[far]
    for wide in (0.05, 0.4, 1.0):
        share, middle = np.diff(scores._leaned(wide)), (scores.GRID[1:] + scores.GRID[:-1]) / 2
        mean = (share * middle).sum()
        assert mean == pytest.approx(0, abs=0.01) and (share * (middle - mean) ** 2).sum() == pytest.approx(1, abs=0.02)
        assert (share * (middle - mean) ** 3).sum() == pytest.approx(wide, abs=0.02)


def test_a_tie_needs_an_even_total():
    found = fit(season())
    table = exact.learn(found).table
    told = found.model().forecast(ask(found.games, 4, 5))
    plain = table.plain(np.array([exact._row(told)]))[0]
    for total in (3, 4):  # Within a total the chances rise to one top and fall again, a tie or not.
        some = plain[table.total == total]
        top = int(some.argmax())
        assert (np.diff(some)[:top] > 0).all() and (np.diff(some)[top:] < 0).all()


def test_the_table_is_drawn_to_sides_that_score_by_themselves_only_where_they_do():
    assert exact.learn(fit(season())).alone > 0.5
    assert exact.learn(fit(season(each=3, mean=5))).alone < 0.1  # Points come three at a time.
    rng = np.random.default_rng(1)
    plain, apart = rng.dirichlet(np.ones(6), 400), rng.normal(size=(400, 6))
    for far in (0.25, 0.7):
        chances = exact._drawn(plain, apart, far)
        at = np.array([rng.choice(6, p=p) for p in np.repeat(chances, 50, axis=0)])
        assert exact._far(np.repeat(plain, 50, axis=0), np.repeat(apart, 50, axis=0), at) == pytest.approx(far, abs=0.05)
    assert exact._far(plain, -apart, np.array([p.argmax() for p in apart])) == 0


def test_what_is_usual_is_trusted_as_far_as_past_games_bear_it_out():
    rng, usual = np.random.default_rng(2), scores._leaned(0.3)
    half = np.full(2000, 0.05)
    fits = np.interp(rng.random(2000), usual, scores.GRID)
    humps = np.where(rng.random(2000) < 0.5, -1.0, 1.0) + rng.normal(0, 0.3, 2000)
    assert scores._trusted(fits, half, usual) > 0.6 > 0.1 > scores._trusted(humps, half, usual)
    counts = rng.poisson(2.5, 2000)  # Whole numbers fall unevenly, and are not held against it.
    lean = scores._leaned(1 / np.sqrt(2.5))
    assert scores._trusted((counts - 2.5) / np.sqrt(2.5), np.full(2000, 0.5 / np.sqrt(2.5)), lean) > 0.4
