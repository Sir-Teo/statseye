"""The joint strength filter: exact against the textbook, and safe to ask what-ifs of."""

import json
from copy import deepcopy
from dataclasses import replace
from math import isclose, tanh

import pytest

pytest.importorskip("numpy")
import numpy as np
from hypothesis import example, given
from hypothesis import settings as limits
from hypothesis import strategies as st

from statseye.presets import TUNED, WITHOUT_ODDS, preset, untuned
from statseye.skill import BATCH, DAY, Contest, Forecast, Kind, Settings, Skill

KINDS = {"team": Kind(0.5, 0.02, 0.6, -0.1), "player": Kind(0.3, 0.004, 0.9)}


def rules(**more):
    return Settings(**({"scale": 12, "kinds": KINDS, "factors": {"rest": 0.2, "r_*": 0.5},
                        "measures": {"shots": (0.1, 0.8)}} | more))  # fmt: skip


def game(n, home="a", away="b", *, day=None, season="1", **more):
    at = (n if day is None else day) * DAY
    return Contest(f"g{n}", at, season, {f"team:{home}": 1.0}, {f"team:{away}": 1.0}, **more)


class Plain:
    """The same model written the slow way, over a list of parts known beforehand."""

    def __init__(self, s, names):
        self.s, self.names = s, names
        kinds = [Kind(s.home_sd, s.home_drift) if n == "home:edge" else
                 Kind(s.factor(n[7:])) if n.startswith("factor:") else s.kind(n)
                 for n in names]  # fmt: skip
        self.sd = np.array([k.sd for k in kinds])
        self.drift = np.array([k.drift for k in kinds])
        self.carry = np.array([k.carry for k in kinds])
        self.m = np.array([s.home if n == "home:edge" else 0.0 for n in names])
        self.p = np.diag(self.sd**2)
        self.at = self.season = None
        self.seen = set()  # A part is first known, and starts to drift, when it takes part.

    def move(self, at, season):
        if self.season is not None and season != self.season:
            self.m = self.m * self.carry
            self.p = self.p * np.outer(self.carry, self.carry)
            self.p += np.diag((1 - self.carry**2) * self.sd**2)
        elif self.at is not None:
            there = np.array([n in self.seen or n == "home:edge" for n in self.names])
            self.p = self.p + np.diag(there * self.drift**2) * (at - self.at) / DAY
        self.at, self.season = at, season

    def row(self, g):
        h = np.zeros(len(self.names))
        for side, sign in ((g.home, 1), (g.away, -1)):
            for name, w in side.items():
                h[self.names.index(name)] += sign * w
        if not g.neutral:
            h[self.names.index("home:edge")] = 1
        for name, v in g.factors.items():
            h[self.names.index(f"factor:{name}")] = v
        return h

    def ask(self, g):
        self.move(g.at, g.season)
        h = self.row(g)
        return h @ self.m, h @ self.p @ h

    def learn(self, g, margin, line, shots):
        self.move(g.at, g.season)
        s, h = self.s, self.row(g)
        self.seen |= {*g.home, *g.away}
        seen = [(s.cap * tanh(margin / s.scale / s.cap), s.noise)]
        if line is not None:
            seen.append((line / s.scale, s.line))
        if shots is not None:
            seen.append((s.measures["shots"][0] * shots, s.measures["shots"][1]))
        for z, sd in seen:  # One at a time, where the filter takes them together.
            k = self.p @ h / (h @ self.p @ h + sd**2)
            self.m = self.m + k * (z - h @ self.m)
            self.p = self.p - np.outer(k, h @ self.p)


def test_it_is_the_textbook_filter_whatever_is_held_back():
    s = rules(kinds={k: Kind(v.sd, v.drift, v.carry) for k, v in KINDS.items()})
    rng = np.random.default_rng(3)
    teams, people = list("abcdefgh"), [f"p{i}" for i in range(12)]
    names = ["home:edge", "factor:rest", "factor:r_x", *[f"team:{t}" for t in teams],
             *[f"player:{p}" for p in people]]  # fmt: skip
    model, plain = Skill(s), Plain(s, names)
    for n in range(3 * BATCH + 7):
        h, a = rng.choice(teams, 2, replace=False)
        p, q = rng.choice(people, 2, replace=False)
        g = Contest(f"g{n}", n * DAY / 3, "1" if n < 70 else "2",
                    {f"team:{h}": 1.0, f"player:{p}": 0.7}, {f"team:{a}": 1.0, f"player:{q}": 0.4},
                    neutral=bool(rng.random() < 0.2),
                    factors={"rest": float(rng.integers(-2, 3)), "r_x": float(rng.normal())})  # fmt: skip
        told, (mean, var) = model.forecast(g), plain.ask(g)
        assert told.mean == pytest.approx(mean * 12, abs=1e-9)
        assert told.doubt == pytest.approx(var**0.5 * 12, abs=1e-9)
        line = None if rng.random() < 0.3 else float(rng.normal(0, 6))
        shots = None if rng.random() < 0.5 else float(rng.normal(0, 5))
        margin = float(rng.integers(-30, 31))
        model.learn(g, margin, line, None if shots is None else {"shots": shots})
        plain.learn(g, margin, line, shots)


def test_a_question_leaves_no_trace():
    asked, quiet = Skill(rules()), Skill(rules())
    for n in range(60):
        g = game(n, "abc"[n % 3], "de"[n % 2])
        for other in (game(n, "x", "y"), g.without("team:d", instead={"team:z": 1.0})
                      if n % 2 == 0 else g):  # fmt: skip
            asked.forecast(other)
        asked.learn(g, n % 7 - 3)
        quiet.learn(g, n % 7 - 3)
    assert asked.names == quiet.names
    assert asked.strengths() == quiet.strengths()
    assert asked.home == quiet.home


def test_what_moves_a_forecast_adds_up_and_a_what_if_shifts_the_weight():
    model = Skill(rules())
    for n in range(40):
        star = n % 3 > 0
        g = Contest(f"g{n}", n * DAY, "1",
                    {"team:a": 1.0, "player:star" if star else "player:sub": 1.0},
                    {"team:b": 1.0}, factors={"rest": 1.0})  # fmt: skip
        model.learn(g, 15 if star else -5)
    g = Contest("q", 41 * DAY, "1", {"team:a": 1, "player:star": 0.6, "player:sub": 0.4},
                {"team:b": 1}, factors={"rest": 1.0})  # fmt: skip
    told = model.forecast(g)
    assert sum(told.parts.values()) == pytest.approx(told.mean)
    assert sum(v for _, v in told.why(2)) == pytest.approx(told.mean)
    assert len(told.why(2)) == 3 and told.why(2)[-1][0] == "other"
    gone = g.without("player:star")
    assert gone.home == {"team:a": 1, "player:sub": 1.0} and g.home["player:star"] == 0.6
    assert model.forecast(gone).home < told.home
    assert g.without("player:star", instead={"player:new": 2.0}).home["player:new"] == 0.6
    with pytest.raises(ValueError, match="not in this contest"):
        g.without("player:nobody")
    with pytest.raises(ValueError, match="take the place"):
        gone.without("player:sub")


def test_whole_sides_and_their_shared_doubt():
    model = Skill(rules())
    for n in range(30):
        model.learn(game(n, "ab"[n % 2], "c"), 5 - n % 9)
    a, b = {"team:a": 1.0, "player:new": 0.5}, {"team:b": 1.0}
    mean, cov = model.joint([a, b])
    told = model.forecast(Contest("q", 29 * DAY, "1", a, b, neutral=True))
    assert mean[0] - mean[1] == pytest.approx(told.mean)
    assert cov[0, 0] + cov[1, 1] - 2 * cov[0, 1] == pytest.approx(told.doubt**2)
    assert np.linalg.eigvalsh(cov).min() > 0


@limits(max_examples=300, deadline=None)
@example(mean=21.0, doubt=0.0, out=0.5, ratio=0.75, level=0.0, margins=[0.0, 0.5])
@given(
    mean=st.floats(-150, 150), doubt=st.floats(0, 12), out=st.floats(0.5, 1.2),
    ratio=st.floats(0.75, 1.35), level=st.sampled_from([0.0, 0.5, 4.0]),
    margins=st.lists(st.floats(-90, 90), min_size=2, max_size=9),
)  # fmt: skip
def test_every_chance_comes_from_one_margin(mean, doubt, out, ratio, level, margins):
    close, far = 13 * out, 13 * out * ratio
    told = Forecast("g", mean, (far**2 + doubt**2) ** 0.5, (close**2 + doubt**2) ** 0.5, doubt,
                    level, {})  # fmt: skip
    chances = [told.above(m) for m in sorted(margins)]
    assert all(a >= b - 1e-12 for a, b in zip(chances, chances[1:], strict=False))
    assert told.home + told.draw + told.away == pytest.approx(1)
    assert sum(told.chances) == pytest.approx(1) and min(told.chances) > 0
    assert len(told.chances) == (3 if level else 2)
    low, high = told.range(0.8)
    assert told.above(low) - told.above(high) == pytest.approx(0.8, abs=1e-6)


def test_what_is_not_known_of_the_sides_widens_the_margin_told():
    s = untuned(12, odds=False)
    model = Skill(s)
    new = model.forecast(game(0))
    for n in range(40):
        model.learn(game(n), (5, -4, 9, -7)[n % 4])
    known, half = model.forecast(game(40)), model.forecast(game(40, "a", "new"))
    for told in (new, known, half):
        assert told.spread**2 == pytest.approx((s.stray * s.scale) ** 2 + told.doubt**2)
        assert told.close**2 == pytest.approx((s.out * s.scale) ** 2 + told.doubt**2)
    assert 0 < known.doubt < half.doubt < new.doubt and known.spread < half.spread < new.spread


def test_a_question_of_a_later_season_moves_the_model_on_and_on_a_copy_it_does_not():
    model = Skill(untuned(12, odds=False))
    for n in range(20):
        model.learn(game(n), 12)
    before = model.forecast(game(20))
    assert deepcopy(model).forecast(game(21, season="2")).home < before.home
    assert model.forecast(game(20)) == before
    model.forecast(game(21, season="2"))
    assert model.forecast(game(20)).home < before.home


def test_the_distance_to_what_came_is_the_known_one_for_a_normal():
    told = Forecast("g", 3.0, 10.0, 10.0, 0.0, 0.0, {})
    # A standard normal's own value at its middle is (√2 - 1) / √π.
    assert told.crps(3.0) == pytest.approx(10 * (2**0.5 - 1) / np.pi**0.5, rel=1e-4)
    assert told.crps(30.0) > told.crps(10.0) > told.crps(3.0)


def test_settings_go_there_and_back_and_say_what_is_wrong():
    for s in (rules(), untuned(2, draws=0.25), untuned(2, draws=0.25, odds=False),
              *TUNED.values(), *WITHOUT_ODDS.values()):
        assert Settings.from_dict(json.loads(json.dumps(s.to_dict()))) == s
    assert rules().factor("r_pts") == 0.5 and rules().factor("other") == 0
    for bad in (dict(scale=0), dict(noise=0), dict(line=-1), dict(draws=True), dict(band=0.2),
                dict(stray=3.0), dict(home=float("nan")), dict(measures={"x": (1, 0)}),
                dict(factors={"x": -1})):  # fmt: skip
        with pytest.raises(ValueError):
            rules(**bad)
    with pytest.raises(ValueError):
        Kind(1, carry=1.5)
    model = Skill(rules())
    for bad in ("BOS", "coach:x"):
        with pytest.raises(ValueError, match="kind"):
            model.forecast(Contest("g", 0, "1", {bad: 1}, {"team:b": 1}))
    with pytest.raises(ValueError):
        model.learn(game(1), float("nan"))
    with pytest.raises(ValueError):
        Contest("g", 0, "1", {}, {"team:b": 1})


def test_a_sport_nobody_tuned_starts_from_plain_facts():
    even = Contest("g", 0, "1", {"team:a": 1}, {"team:b": 1}, neutral=True)
    s = untuned(2, draws=0.25)
    # A quarter of level games end level, before the doubt about the sides widens it.
    assert Forecast("g", 0, 2 * s.out, 2 * s.out, 0, s.band * 2, {}).draw == pytest.approx(0.25)
    assert Skill(untuned(5, home=False)).forecast(game(0)).home == pytest.approx(0.5)
    assert Skill(untuned(5)).forecast(even).home == pytest.approx(0.5)
    assert isclose(Skill(Settings(scale=13)).forecast(game(0)).home, 0.56, abs_tol=0.005)
    with pytest.raises(KeyError, match="untuned"):
        preset("curling")
    with pytest.raises(ValueError):
        untuned(5, draws=1)


def test_there_is_a_start_for_whoever_has_no_odds():
    for sport in TUNED:
        assert preset(sport) == TUNED[sport]
        assert (preset(sport, odds=False) != TUNED[sport]) == (sport not in ("mlb", "nhl"))
    s = untuned(2, draws=0.25, odds=False)
    assert Forecast("g", 0, 2 * s.out, 2 * s.out, 0, s.band * 2, {}).draw == pytest.approx(0.25)
    assert untuned(5) == Settings(scale=5) != untuned(5, odds=False)
    assert Skill(untuned(5, home=False, odds=False)).forecast(game(0)).home == pytest.approx(0.5)
    assert untuned(5, home=False, odds=False).home_drift == 0 == untuned(5, home=False).home_drift
    assert untuned(5, odds=False, noise=0.7).noise == 0.7
    with pytest.raises(KeyError, match="untuned"):
        preset("curling", odds=False)


def test_it_finds_who_is_better_and_who_makes_the_difference():
    rng = np.random.default_rng(11)
    truth = {"a": 8, "b": 3, "c": -2, "d": -9}
    model = Skill(untuned(12))
    for n in range(300):
        h, w = rng.choice(list(truth), 2, replace=False)
        model.learn(game(n, h, w), truth[h] - truth[w] + 2 + rng.normal(0, 11))
    found = model.strengths()
    assert [k[5:] for k in found] == list("abcd")
    assert found["team:a"][0] - found["team:d"][0] == pytest.approx(17, abs=5)


def test_setting_aside_the_long_unseen_keeps_them_and_changes_little():
    rng, day = np.random.default_rng(4), 86400.0
    s = Settings(scale=10, kinds={"team": Kind(0.4, 0.01, 0.8)})
    exact, light = Skill(s), Skill(s, forget=60)
    strength = rng.normal(0, 4, 40)
    gaps = []
    for i in range(1500):
        # Ten new sides come and ten old ones go every 375 games. The first ones return at the end.
        base = 0 if i > 1400 else 10 * (i // 375)
        a, b = base % 40 + rng.choice(10, 2, replace=False)
        c = Contest(str(i), i * day, str(i // 700), {f"team:{a}": 1}, {f"team:{b}": 1})
        one, two = exact.forecast(c), light.forecast(c)
        gaps.append(abs(one.mean - two.mean))
        margin = strength[a] - strength[b] + rng.normal(0, 10)
        exact.learn(c, margin)
        light.learn(c, margin)
    assert max(gaps) < 1.0 and np.mean(gaps) < 0.1
    assert len(light.names) < len(exact.names)
    assert light.strengths().keys() == exact.strengths().keys()
    with pytest.raises(ValueError):
        Skill(s, forget=0)


def test_settings_without_ends_are_saved_as_they_were_before_there_were_any():
    for s in TUNED.values():
        assert not s.ends and "ends" not in s.to_dict()
    assert [k for k, s in WITHOUT_ODDS.items() if s.ends] == ["soccer"]
    s = replace(TUNED["soccer"], ends=(0.2, 0.1, 0.004, 0.002))
    assert Settings.from_dict(json.loads(json.dumps(s.to_dict()))) == s
    for bad in ((0.2,), (0.0, 0.1, 0, 0), (0.2, 0.1, -1, 0)):
        with pytest.raises(ValueError, match="ends are"):
            replace(s, ends=bad)


def test_a_new_side_starts_nearer_the_level_of_whom_it_meets():
    plain = Settings(scale=10, kinds={"team": Kind(0.5, 0.02, 0.6)}, home=0.0, home_sd=0.0, home_drift=0.0)
    near = replace(plain, kinds={"team": replace(plain.kinds["team"], meet=0.5)})
    old, new = Skill(plain), Skill(near)
    for i in range(8):
        for m in (old, new):
            m.learn(Contest(f"g{i}", i * DAY, "1", {"team:a": 1.0}, {"team:b": 1.0}, True), 12.0)
    for known in ("team:a", "team:b"):
        ask = Contest("q", 9 * DAY, "1", {"team:x": 1.0}, {known: 1.0}, True)
        level = new.strengths()[known][0]
        told = new.forecast(ask)
        assert isclose(told.mean, old.forecast(ask).mean + level / 2, abs_tol=1e-9)
        assert isclose(sum(told.parts.values()), told.mean, abs_tol=1e-9)
        assert "team:x" not in new.strengths()  # A question leaves no trace.
    both = Contest("q", 9 * DAY, "1", {"team:x": 1.0}, {"team:y": 1.0}, True)
    assert new.forecast(both).mean == 0
    new.learn(Contest("g9", 9 * DAY, "1", {"team:x": 1.0}, {"team:a": 1.0}, True), 0.0)
    assert new.strengths()["team:x"][0] > 0
    assert Settings.from_dict(near.to_dict()) == near
    assert "meet" not in plain.to_dict()["kinds"]["team"]  # Settings from before keep their digest.
    with pytest.raises(ValueError):
        Kind(0.5, meet=1.5)


def test_another_competition_tells_of_sides_but_not_of_how_its_contests_end():
    base = Settings(scale=2, draws=True, band=0.3, ends=(0.2, 0.1, 0.004, 0.002),
                    factors={"home in *": 0.2})
    game = Contest("g", 0.0, "1", {"team:a": 1.0}, {"team:b": 1.0}, where="cup")
    models = {x: Skill(replace(base, about=about, apart=apart)) for x, about, apart in (
        ("alike", "", 1.0), ("same", "cup", 3.0), ("other", "league", 1.0), ("noisy", "league", 3.0), ("never", "league", 0.0))}
    for i in range(6):
        for m in models.values():
            m.learn(replace(game, event=str(i), at=i * DAY), 3.0)
    ask = replace(game, event="q", at=9 * DAY, where="league")
    told = {x: m.forecast(ask) for x, m in models.items()}
    assert told["same"].mean == told["alike"].mean  # It is the competition asked about itself.
    assert told["alike"].mean > told["noisy"].mean > told["never"].mean == base.home * base.scale
    assert models["other"].level == models["never"].level == base.band * base.scale != models["alike"].level
    assert models["never"].games == 0
    # The home edge of the cup is its own, and says less of the league's.
    assert models["other"].forecast(replace(ask, where="cup")).mean > told["other"].mean
    s = replace(base, about="league", apart=3.0)
    assert Settings.from_dict(s.to_dict()) == s
    assert not {"about", "apart"} & base.to_dict().keys()  # Settings from before keep their digest.
    with pytest.raises(ValueError):
        replace(base, apart=0.5)


def test_a_season_begins_with_a_new_label_and_not_when_an_old_one_returns():
    """Competitions write their seasons in other ways, and may take turns."""
    model = Skill(rules())
    for n in range(24):
        cup = n % 2
        model.learn(game(n, *("cd" if cup else "ab"), season="2025-26" if cup else "2025"), 3 if cup else 15)
    assert model.seasons == {"2025", "2025-26"}
    told = model.forecast(game(24, season="2025"))
    for n in range(6):
        model.forecast(game(24, "c", "d", season=("2025-26", "2025")[n % 2]))
    assert model.forecast(game(24, season="2025")) == told and told.home > 0.6
    assert model.forecast(game(24, season="2026")).home < told.home


@pytest.mark.parametrize("draws", [False, True])
@pytest.mark.parametrize("number", [np.float64, np.int64, np.float32])
def test_margins_may_be_numpy_numbers(draws, number):
    s = replace(untuned(12, draws=0.2 if draws else 0.0), ends=(0.3, 0.3, 0.01, 0.01))
    plain, other = Skill(s), Skill(s)
    for n in range(8):
        margin = (7, -3, 12, 1)[n % 4]
        plain.learn(game(n), margin)
        other.learn(game(n), number(margin))
    assert other.forecast(game(9)) == plain.forecast(game(9))
    assert other.luck == pytest.approx(s.out * s.scale, rel=0.6) and other.luck != s.out * s.scale
