"""The first-appearance challenger learns from the same prior dates as Blend."""

from dataclasses import replace

import pytest

pytest.importorskip("numpy")

from statseye import any_sport, entrants
from statseye.adapt import Played
from statseye.adaptive import Chances
from statseye.entrants import DebutForecasts, _adjust, _Evidence, _evidence, challenger
from statseye.league_blend import Blend
from statseye.skill import Contest


def game(i, home="A", away="B", season="1", index=0):
    return Contest(
        f"{i}-{index}",
        i * any_sport.DAY,
        season,
        any_sport.side(home),
        any_sport.side(away),
        neutral=True,
    )


def result(i, margin, *args):
    return Played(game(i, *args), margin, (i + 1) * any_sport.DAY)


def sample(n):
    return [result(i, (-1) ** i) for i in range(n)]


def test_debut_against_five_results_is_required():
    for n in (4, 5):
        model = Blend(sample(n))
        for h, a in [("A", "B"), ("Z", "Y"), ("A", "Z"), ("Z", "B")]:
            g = game(n, h, a)
            parts = model.components(g)
            p = challenger(model, g, parts)
            if n < 5 or not ({h, a} & {"Z"}) or a == "Y":
                assert p is parts[-1]
            else:
                assert p != parts[-1]
        model.learn_day([result(n, 2, "Z", "A")])
        seen = game(n + 1, "Z", "B")
        parts = model.components(seen)
        assert challenger(model, seen, parts) is parts[-1]


def test_promotion_is_not_inferred_from_new_names():
    for flag in [False, True]:
        model = Blend(sample(24), promotion=flag)
        for season in ("1", "2"):
            g = game(24, "C", "B", season)
            info = _evidence(model, g, DebutForecasts(model))
            assert info == _Evidence(True, flag and season == "2", 0, 0, 12, 12)
            p = _adjust(Chances(0.4, 0.2, 0.4), info)
            expected = 0.2 + 0.4 * (1 / 3 if info.promoted else 0.5)
            assert p.home == pytest.approx(expected)
            assert p.draw == 0.2


def test_peers_in_other_cohorts_do_not_change_the_estimate():
    model = Blend(sample(24), promotion=True)
    model.learn_day([result(24, -2, "C", "A")])
    model.learn_day([result(25, 1, "D", "A", "2")])
    batch = DebutForecasts(model)
    nxt = _evidence(model, game(26, "E", "B", "2"), batch)
    assert nxt == _Evidence(True, True, 1, 0, 12, 12)
    model.learn_day(
        [
            result(26, 1, "A", "B", "2"),
            result(26, 0, "A", "B", "2", 1),
            result(26, 2, "B", "A", "2", 2),
        ]
    )
    model.learn_day([result(27, -1, "B", "A", "2")])
    ordinary = _evidence(model, game(28, "E", "B", "2"), DebutForecasts(model))
    assert not ordinary.promoted and (ordinary.wins, ordinary.losses) == (0, 1)


def test_peer_window_starts_at_debut_and_draws_use_a_slot():
    history = sample(24) + [result(i, int(i != 25), "C", "A") for i in range(24, 36)]
    model = Blend(history + [result(36, -1, "C", "B")])
    x = _evidence(model, game(37, "D", "B"), DebutForecasts(model))
    assert (x.wins, x.losses) == (11, 0)
    assert (x.opponent_wins, x.opponent_losses) == (13, 12)


def test_never_include_an_opponent_who_became_established_on_that_day():
    history = sample(25)
    # C has four earlier matches when D first competes against it.
    history.extend(result(i, 1, "C", "A") for i in range(25, 29))
    history.extend([result(29, 1, "C", "A"), result(29, 1, "D", "C", "1", 1)])
    model = Blend(history)
    x = _evidence(model, game(30, "E", "B"), DebutForecasts(model))
    assert (x.wins, x.losses) == (5, 0)


def test_opponent_window_preserves_doubleheader_at_boundary():
    history = [result(0, -1), result(0, -1, "A", "B", "1", 1)]
    history += [result(i, 1) for i in range(1, 30)]
    model = Blend(history)
    for j, losses in [(30, 2), (31, 0)]:
        x = _evidence(model, game(j, "Z", "A"), DebutForecasts(model))
        assert (x.opponent_wins, x.opponent_losses) == (j - 1, losses)
        model.learn_day([result(j, 1)])


@pytest.mark.parametrize("draws", ["never", "allowed", "auto"])
def test_neutral_symmetry_draw_contract_and_finite_probabilities(draws):
    model = Blend(sample(60), sport="soccer", draws=draws, promotion=True)
    batch = DebutForecasts(model)
    x = game(60, "A", "D", "2")
    y = game(60, "D", "A", "2")
    xyz = model.components(x)
    p = batch(x, xyz)
    assert p.draw == xyz[2].draw
    assert (p.draw == 0) == (draws == "never")
    assert all(0 <= q <= 1 for q in p)
    assert sum(p) == pytest.approx(1)
    assert p == pytest.approx(batch(y, model.components(y))[::-1])


def test_a_batch_is_lazy_and_cannot_survive_an_update(monkeypatch):
    model = Blend(sample(20))
    original = entrants._summarize
    calls = []

    def traced(m):
        calls.append(m.prior)
        return original(m)

    monkeypatch.setattr(entrants, "_summarize", traced)
    batch = DebutForecasts(model)
    g = game(20)
    batch(g, model.components(g))
    assert not calls
    for i in range(100):
        g = game(20 + i, "A", f"N {i}")
        parts = model.components(g)
        batch(g, parts)
    assert calls == [20]
    model.learn_day([result(20, 1)])
    with pytest.raises(ValueError, match="new batch"):
        batch(g, parts)


def test_queries_do_not_mutate_the_cutoff_or_disturb_learning():
    history = sample(18)
    a = Blend(history, promotion=True)
    b = Blend(history, promotion=True)
    batch = DebutForecasts(a)
    for n in (240, 18, 120, 18):
        g = game(n, "N", "B", str(n))
        assert batch(g, a.components(g)) == challenger(b, g, b.components(g))
    a.learn_day([result(18, 1, "N", "B")])
    b = Blend([*history, result(18, 1, "N", "B")], promotion=True)
    g = game(20, "A", "C")
    assert a.components(g) == b.components(g)
    assert challenger(a, g, a.components(g)) == challenger(b, g, b.components(g))


def test_delayed_results_must_be_available_before_a_debut():
    model = Blend([*sample(10), result(10, 1)._replace(ready=14 * any_sport.DAY)])
    q = game(14, "Z", "A")
    parts = model.components(q)
    with pytest.raises(ValueError, match="after"):
        challenger(model, replace(q, at=13 * any_sport.DAY), parts)


@pytest.mark.parametrize(
    "sport,promotion,season,initial",
    [
        ("soccer", True, "2", 5),
        ("soccer", False, "2", 6),
        ("soccer", True, "1", 6),
        ("handball", True, "2", 4),
        ("other", True, "2", 4),
    ],
)
def test_promotion_discount_is_specific_to_the_sport_and_season(sport, promotion, season, initial):
    model = Blend(sample(24), sport=sport, promotion=promotion)
    debut = game(24, "N", "A", season)
    parts = model.components(debut)
    base = parts[2]
    p = challenger(model, debut, parts)
    # No earlier peer results. The opponent is 12–12.
    assert p.home == pytest.approx((base.home + (1 - base.draw) * initial / 12) / 2)
    assert p.draw == base.draw
    model.learn_day([result(24, 1, "N", "A", season)])
    next_match = game(25, "N", "A", season)
    assert challenger(model, next_match, model.components(next_match)) == model.forecast(next_match)
