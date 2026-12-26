"""Contests of many at once."""

import random
from copy import deepcopy
from dataclasses import replace
from math import exp, log

import pytest

pytest.importorskip("numpy")
import numpy as np

from statseye import any_race, race
from statseye.race import Race, Ran, fit

DAY = 86400.0


def grid(day, places, values):
    return [
        dict(date=f"2025-01-{day:02d}", race="Sprint", name=name, place=p, known_grid=x)
        for name, p, x in zip("ABC", places, values, strict=True)
    ]


def test_a_numeric_zero_counts_and_nonfinite_places_and_facts_do_not():
    rows = grid(1, (0, "NaN", "inf"), (0, float("-inf"), None))
    rows += grid(2, ("", "DNF", "-inf"), ("0", "4", "nan"))
    (done, places), (future, missing) = any_race.read(rows)
    assert places == {"A": 0} and missing == {}
    assert done.facts["grid"] == {"A": 0}
    assert future.facts["grid"] == {"A": 0, "B": 4}


def test_only_completed_fields_decide_the_scale_of_the_grid():
    rows = grid(1, ("1", "2", "DNF"), (1, 2, 3))
    future = grid(2, ("", "", ""), (1, 2, 100))
    single = grid(3, (1, 2, 3), (100, 2, 3))[:1]
    (done, _), (upcoming, _) = any_race.read(rows + future + single)
    assert done.facts["grid"] == {"A": 1, "B": 2, "C": 3}
    assert upcoming.facts["grid"]["C"] == 100


def test_the_grid_of_a_nonfinisher_counts_when_choosing_log_units():
    rows = grid(1, ("1", "2", "DNF"), (1, 2, 8))
    future = grid(2, ("", "DNF", ""), (0, -1, 4))
    (done, _), (upcoming, _) = any_race.read(rows + future)
    assert done.facts["grid"] == {"A": 0, "B": log(2), "C": log(8)}
    assert upcoming.facts["grid"] == {"C": log(4)}


def season(n=120, many=14, field=10, breaks=0.15, team=0.7, seed=1, wide=1.0):
    """Drivers and cars that are fast, and some that break, which has nothing to do with how fast they are."""
    rng = random.Random(seed)
    fast = {f"d{i}": rng.gauss(0, wide) for i in range(many)}
    cars = {f"team:{i}": rng.gauss(0, team) for i in range(many // 2)}
    weak = {n: rng.gauss(0, 1.2) for n in fast}
    car = {n: f"team:{i // 2}" for i, n in enumerate(fast)}
    out = []
    for i in range(n):
        who = rng.sample(sorted(fast), field)
        run = {n: fast[n] + cars[car[n]] + rng.gauss(0, 1.28) for n in who}
        fine = [n for n in who if rng.random() > 1 / (1 + exp(-log(breaks / (1 - breaks)) - weak[n]))] if breaks else who
        r = Race(f"{i:04}", i * 7 * DAY, str(i // 20), {n: [car[n]] for n in who})
        out.append(Ran(r, {n: 1 + k for k, n in enumerate(sorted(fine, key=run.get, reverse=True))}, i * 7 * DAY + DAY))
    return out, {n: fast[n] + cars[car[n]] for n in fast}, weak, car


def coming(car, who, **more):
    return Race("next", 1e9, "x", {n: [car[n]] for n in who}, **more)


def test_it_learns_who_is_fast_and_who_breaks_apart():
    some, fast, weak, car = season()
    told = fit(some).model().forecast(coming(car, sorted(fast)))
    assert np.corrcoef([told.out[n] for n in fast], list(weak.values()))[0, 1] > 0.6
    assert np.corrcoef(told.mean, [fast[n] for n in told.names])[0, 1] > 0.9


def test_chances_sum_to_what_they_must():
    some, fast, _, car = season(60)
    told = fit(some).model().forecast(coming(car, sorted(fast)))
    assert sum(told.win.values()) == pytest.approx(1)
    assert sum(told.top(3).values()) == pytest.approx(3, abs=0.02)
    for n in fast:
        assert told.win[n] <= told.top(3)[n] + 1e-9 <= told.top(8)[n] + 2e-9 <= 1 - told.out[n] + 1e-3
    a, b = sorted(fast)[:2]
    assert told.ahead(a, b) + told.ahead(b, a) == pytest.approx(1)
    assert sum(told.places.values()) == pytest.approx(len(fast) * (len(fast) + 1) / 2)


def test_chances_are_those_of_many_races_drawn():
    some, fast, _, car = season(60)
    told = fit(some).model().forecast(coming(car, sorted(fast)))
    rng, n = np.random.default_rng(1), 200_000
    doubt = np.sqrt(np.diag(told.cov))
    run = told.mean + doubt * rng.standard_normal((n, len(fast))) + race.LUCK * rng.standard_normal((n, len(fast)))
    run[rng.random(run.shape) < told.drops] = -np.inf
    place = np.argsort(np.argsort(-run, 1), 1)
    assert list(told.win.values()) == pytest.approx((place == 0).mean(0), abs=0.006)
    assert list(told.top(3).values()) == pytest.approx((place < 3).mean(0), abs=0.006)


def test_a_favourite_that_breaks_is_no_slower_for_it():
    some, fast, _, car = season(80, breaks=0)
    best, found, means = max(fast, key=fast.get), fit(some), []
    for last in ({}, {best: 99}):  # It breaks, or it comes last.
        model = found.model()
        before = model.pace.look(coming(car, sorted(fast)))[0]
        for i in range(3):
            rest = sorted((n for n in fast if n != best), key=fast.get, reverse=True)
            model.learn(Ran(Race(f"b{i}", 1e9 + i, "x", {n: [car[n]] for n in fast}), {n: 1 + k for k, n in enumerate(rest)} | last, 1e9 + i + 1))
        after = model.pace.look(coming(car, sorted(fast)))[0]
        means.append((after - after.mean() - before + before.mean())[sorted(fast).index(best)])
    # Whoever shares the car wins these, which speaks for the car.
    assert means[0] > -0.1 and means[1] < means[0] - 0.5


def test_a_newcomer_is_known_by_the_team():
    some, fast, _, car = season(150, team=2.0, wide=0.3)
    cars = {}
    for n, c in car.items():
        cars.setdefault(c, []).append(fast[n])
    good, bad = (f(cars, key=lambda c: sum(cars[c])) for f in (max, min))
    told = fit(some).model().forecast(Race("next", 1e9, "x", {"new one": [good], "new two": [bad], "d0": [car["d0"]]}))
    assert told.ahead("new one", "new two") > 0.7


def test_what_is_known_before_is_used_and_so_is_the_kind_of_race():
    some, fast, _, car = season(120)
    grid = [r._replace(race=Race(r.race.event, r.race.at, r.race.season, r.race.entries, {"grid": {n: float(r.places.get(n, 9)) for n in r.race.entries}})) for r in some]
    who = sorted(fast)[:6]
    told = fit(grid).model().forecast(coming(car, who, facts={"grid": {n: float(i) for i, n in enumerate(who)}}))
    assert told.win[who[0]] > told.win[who[5]]
    # The same people, turned round in every other race.
    turned = []
    for i, r in enumerate(season(160, breaks=0)[0]):
        q = Race(r.race.event, r.race.at, r.race.season, r.race.entries, on="wet" if i % 2 else "dry")
        turned.append(Ran(q, {n: -p if i % 2 else p for n, p in r.places.items()}, r.ready))
    model = fit(turned).model()
    dry, wet = (model.forecast(coming(car, sorted(fast), on=on)) for on in ("dry", "wet"))
    assert np.corrcoef(dry.mean, wet.mean)[0, 1] < -0.5


def test_ties_the_order_given_and_races_told_twice_the_same():
    some, _, _, car = season(40)
    tied = [r._replace(places={n: (p + 1) // 2 for n, p in r.places.items()}) for r in some]
    one, two = fit(tied), fit(reversed(tied))
    assert one.pace == two.pace and one.drop == two.drop
    ask = coming(car, ["d0", "d1", "d2"])
    assert one.model().forecast(ask).win == two.model().forecast(ask).win


def test_to_win_and_to_be_ahead_are_nearly_one_thing_for_two():
    most = 0.0
    for doubt in (0.0, 1.0, 4.0, 16.0):
        for gap in np.linspace(0.1, 12, 60):
            told = race.Field("r", ("a", "b"), np.array([gap, 0.0]), np.eye(2) * doubt / 2, np.zeros(2))
            most = max(most, abs(told.win["a"] - told.ahead("a", "b")))
    assert 0.021 < most < 0.023  # As the docs say.


def test_a_forecast_learns_nothing_and_two_are_enough():
    some, _, _, car = season(30)
    model = fit(some).model()
    ask = coming(car, ["d0", "d1"])
    first = model.forecast(ask).win
    model.forecast(coming(car, ["d2", "d3", "d9"]))
    assert model.forecast(ask).win == pytest.approx(first)
    told = model.forecast(ask)
    assert sum(told.win.values()) == pytest.approx(1)


def test_an_unrelated_forecast_cannot_evict_the_favourites(monkeypatch):
    monkeypatch.setattr(race, "MOST", 5)
    settings = race.Settings({"own": 2.0}, drift=0, keep=1)
    model = race.Races(settings, replace(settings, level=1.0))
    field = Race("Heat", 0, "s", {"A": [], "B": [], "C": []})
    for i in range(10):
        model.learn(Ran(replace(field, at=i), {"A": 1, "B": 2}, i + 1))
    final = replace(field, event="Final", at=10)
    before = model.forecast(final)
    model.forecast(Race("Other", 10, "s", {n: [] for n in "DEFGH"}))
    after = model.forecast(final)
    assert after.win == pytest.approx(before.win)
    assert after.out == pytest.approx(before.out)
    np.testing.assert_allclose(after.cov, before.cov)


def test_a_forecast_does_not_make_old_results_more_recent_when_learning(monkeypatch):
    monkeypatch.setattr(race, "MOST", 5)
    settings = race.Settings({"own": 1.0}, drift=0, keep=1)
    model = race.Races(settings, replace(settings, level=1.0))
    games = [
        Ran(Race(a + b, i, "s", {a: [], b: []}), {a: 1, b: 2}, i + 1)
        for i, (a, b) in enumerate(("AB", "CD", "EF"))
    ]
    for done in games[:2]:
        model.learn(done)
    control = deepcopy(model)
    model.forecast(replace(games[0].race, at=2))
    # Only learning EF should decide whose covariance to release.
    for m in (model, control):
        m.learn(games[2])
    assert model.strengths() == control.strengths()
    assert model.drop.names == control.drop.names
    assert model.drop.away == control.drop.away


def test_returning_and_new_team_members_project_as_if_reinstated(monkeypatch):
    monkeypatch.setattr(race, "MOST", 9)
    pace = race.Settings({"own": 0.7, "team": 1.4}, drift=0.35, keep=0.75,
                         known=0.4, facts={"grid": (0.5, 2.0)})  # fmt: skip
    drop = race.Settings({"own": 0.6, "team": 0.5}, drift=0.2, keep=0.8, level=1.0)
    model = race.Races(pace, drop)
    for day, (a, b, c), team in [(1, "ABC", "Red"), (2, "DEF", "Blue")]:
        field = Race(team, day * DAY, "old", {a: ["team:" + team], b: [], c: ["team:" + c]},
                     {"grid": {a: 1, b: 2, c: 3}})  # fmt: skip
        model.learn(Ran(field, {a: 1, b: 2}, field.at + DAY))

    # Both Red and A have been let go. A newcomer shares Red's strength,
    # D is still held, and neither H nor Green has been seen before.
    final = Race("Final", race.YEAR, "new",
                 {"A": ["team:Red"], "G": ["team:Red"], "D": ["team:Blue"], "H": ["team:Green"]},
                 {"grid": {"A": 2, "G": 4, "D": 1, "H": 3}})  # fmt: skip
    reference = deepcopy(model)
    for held in (reference.pace, reference.drop):
        assert {("own", "A"), ("team", "Red")} <= held.away.keys()
        held.tick(final.at, final.season)
    # Materialize all missing keys on a disposable copy as learning would.
    mean, cov, _ = reference.pace.look(final, learning=True)
    logits, uncertainty, _ = reference.drop.look(final, learning=True)
    center = np.eye(4) - 0.25
    told = model.forecast(final)
    np.testing.assert_allclose(told.mean, mean - mean.mean())
    np.testing.assert_allclose(told.cov, center @ cov @ center)
    np.testing.assert_allclose(told.drops, race._logistic(logits, uncertainty.diagonal()))
    for held in (model.pace, model.drop):
        assert {("own", "A"), ("team", "Red")} <= held.away.keys()
        assert ("team", "Green") not in held.at


def test_fitting_cannot_forget_covariance_while_results_are_pending(monkeypatch):
    monkeypatch.setattr(race, "MOST", 6)

    def heat(day, title, names="ABC"):
        field = Race(title, day, "s", {n: [] for n in names})
        return Ran(field, {n: i + 1 for i, n in enumerate(names) if n != "C"}, day + 1)

    # The two final races are both forecast before either result is available.
    # Changing their alphabetical order cannot change the fitted settings.
    past = [heat(i, "Heat") for i in range(10)]
    first, last = [fit([*past, heat(11, title, "DEFGH"), heat(11, "Main")]) for title in "AZ"]
    assert first.pace.kinds == pytest.approx(last.pace.kinds)
    assert first.drop.kinds == pytest.approx(last.drop.kinds)


def test_strengths_let_go_come_back(monkeypatch):
    some, fast, _, car = season(60, many=40, breaks=0)
    whole = fit(some)
    ask = coming(car, sorted(fast)[:10])
    all_held = whole.model().forecast(ask)
    monkeypatch.setattr(race, "MOST", 25)
    model = whole.model()
    assert len(model.pace.names) <= 25
    few = model.forecast(ask)
    assert np.corrcoef(few.mean, all_held.mean)[0, 1] > 0.95


@pytest.mark.parametrize("learning", [False, True])
def test_away_strengths_age_like_held_ones_across_seasons(monkeypatch, learning):
    def returning(limit):
        monkeypatch.setattr(race, "MOST", limit)
        model = race.Races(race.Settings({"own": 1.5}, drift=0.6, keep=0.7))
        first = Race("Initial", 0, "s1", {"A": [], "B": []})
        model.learn(Ran(first, {"A": 1, "B": 2}, DAY))
        # C and D never face A or B. Drift accumulated in each interval is
        # shrunk by subsequent season changes, but not by a returning label.
        for day, label in [(11, "s1"), (70, "s1"), (123, "s2"), (490, "s3"), (517, "s2")]:
            other = Race(str(day), day * DAY, label, {"C": [], "D": []})
            model.learn(Ran(other, {"C": 1, "D": 2}, other.at + DAY))
        assert (("own", "A") in model.pace.away) == (limit == 2)
        final = replace(first, event="Return", at=810 * DAY, season="s4")
        model.pace.tick(final.at, final.season)
        mean, cov, _ = model.pace.look(final, learning=learning)
        # Eviction discards cross-covariance only. Compare the two marginals.
        return mean, cov.diagonal()

    np.testing.assert_allclose(returning(2), returning(4))


def test_races_nobody_or_one_finished_do_no_harm():
    some, _, _, car = season(30)
    model = fit([*some, some[0]._replace(places={}), some[1]._replace(places={next(iter(some[1].race.entries)): 1})]).model()
    assert all(np.isfinite(v) for v in model.forecast(coming(car, ["d0", "d1", "d2"])).win.values())


def test_what_cannot_be_is_refused():
    some, _, _, _ = season(12)
    with pytest.raises(ValueError, match="at least"):
        fit(some[:5])
    with pytest.raises(ValueError, match="did not take part"):
        fit([*some[1:], some[0]._replace(places={"nobody": 1})])
    with pytest.raises(ValueError, match="two or more"):
        Race("a", 0.0, "s", {"d0": []})
    with pytest.raises(ValueError, match="list of names"):
        Race("a", 0.0, "s", {"d0": "team:1", "d1": "team:2"})
    with pytest.raises(ValueError, match="after its race"):
        fit([*some[1:], some[0]._replace(ready=some[0].race.at)])


def test_what_gives_the_result_away_is_told():
    some, _, _, car = season(40)
    skis = [r._replace(race=Race(r.race.event, r.race.at, r.race.season, {n: [car[n], *(["ski:A"] if r.places.get(n, 99) < 5 else [])] for n in r.race.entries})) for r in some]
    assert race.doubts(some) == []
    (d,) = race.doubts(skis)
    assert d.what == "ski" and d.ahead > 0.9 and d.races == 40
    clean = [race.whole(r) for r in skis]
    assert race.doubts(clean) == [] and dict(clean[0].race.entries) == dict(some[0].race.entries)
    # Left out at random it is no matter.
    rng = random.Random(2)
    assert race.doubts([r._replace(race=Race(r.race.event, r.race.at, r.race.season, r.race.entries, {"grid": {n: 1.0 for n in r.race.entries if rng.random() < 0.7}})) for r in some]) == []


def test_strengths_are_ranked():
    some, fast, _, _ = season(120, team=0.01)
    told = fit(some).model().strengths()
    own = [n for n in told if ":" not in n]
    assert np.corrcoef(range(len(own)), [fast[n] for n in own])[0, 1] < -0.8 and all(doubt > 0 for _, doubt in told.values())


def test_a_season_begins_with_a_new_label_and_not_when_an_old_one_returns():
    """Tours write their seasons in other ways, and may take turns."""
    past = season(40)[0]
    settings, told = replace(fit(past).pace, keep=0.7), []
    for other in (("2025", "2025"), ("2025", "2025-26")):
        model = race.Races(settings)
        for r in past[:20]:
            model.learn(r._replace(race=replace(r.race, season="2025")))
        for i in range(8):
            model.forecast(replace(past[20].race, season=other[i % 2]))
        told.append(max(abs(mean) for mean, _ in model.strengths().values()))
    # Some is forgotten once, for the one label that is new, and not at every turn.
    assert told[1] == pytest.approx(told[0] * 0.7, rel=0.02)


def test_a_fit_tells_each_race_from_those_that_were_out():
    past = season(40)[0]
    # All that matters is what was out in time, and not when before that.
    sooner = [r._replace(ready=r.race.at + 60) for r in past]
    assert fit(sooner).pace == fit(past).pace and fit(sooner).drop == fit(past).drop
    late = [r._replace(ready=r.race.at + 100 * DAY) for r in past]
    assert fit(late).pace != fit(past).pace
    assert race._due(past)[:3] == [[0], [1], [2]] and race._due(past)[-1] == []
    assert race._due(late)[:14] == [[]] * 14 and race._due(late)[14] == [0]
    # Where nothing comes out in time every race is told alike, whatever its results were.
    never = [r._replace(ready=1e12) for r in past]
    assert fit(never).pace.kinds.keys() == fit(past).pace.kinds.keys()
