"""The doubt and the margin, each without the other: every way is held to the simulator or to games
worked out one by one, and the verdict to worlds whose answer is known."""

import json
import os
from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")
pytest.importorskip("scipy")
import numpy as np
from test_engine_season_simulation import TEAMS, league

from statseye.core import Scope
from statseye.engine.season import dynamics, matched, replays
from statseye.engine.season.dynamics import DOUBT, FROZEN
from statseye.engine.season.matched import (
    APART,
    DRAWN,
    EFFECTS,
    HELPED,
    HURT,
    KNOWN,
    LEARNED,
    MARGIN,
    PARTS,
    UNTOLD,
    WAYS,
    Curve,
    effect,
    judged,
    verdict,
)
from statseye.engine.season.providers import Matchup, Strengths, phi
from statseye.engine.season.simulate import Plan, _Run
from statseye.engine.season.story import Attacks
from statseye.online import Forecast, Key, Question, Resolution
from statseye.strength import Rules, Strength

RATING = {"ANT": 6.0, "BEE": 1.0, "CAT": -2.0, "DOG": -5.0}
ERROR = {"ANT": 3.0, "BEE": 5.0, "CAT": 4.0, "DOG": 3.5}
HOME, SD, DRAWS, SEED = 2.0, 13.0, 3000, 9


@pytest.fixture(scope="module")
def curve():
    return Curve.made()


def held(season, seed=SEED, rated=False):
    """The games of a season as arrays, the luck and draws the simulator gives them, and before."""
    plan = Plan(season, Strengths(RATING, home=HOME, sd=SD), seed)
    where = [plan.matchup(f) for f in plan.games]
    games = {
        "home": np.array([plan.at[m.home] for m in where]),
        "away": np.array([plan.at[m.away] for m in where]),
        "edge": np.full(len(where), HOME), "sd": SD,
        "rating": np.array([RATING[t] for t in plan.teams]),
        "error": np.array([ERROR[t] for t in plan.teams]),
    }  # fmt: skip
    if rated:
        exact = Attacks.rated(RATING, home=HOME)
        games["rated"] = np.array([exact.law(m).wins() for m in where])
    run = _Run(plan, 0, DRAWS, False)
    luck = np.stack([run.uniform(f.id, "outcome") for f in plan.games], axis=1)
    own = np.stack([run.normal(f"strength {t}", "strength") for t in plan.teams], axis=1)
    return plan, games, luck, own, plan.base[0].sum(1)


# Each way beside the simulator, and beside games worked out alone.


@pytest.mark.parametrize("done", [(), ("ANT", "DOG")])
def test_three_ways_are_the_simulators_own_to_the_last_draw(curve, done):
    season = league(done)
    plan, games, luck, own, before = held(season, rated=True)
    ways = matched.seasons(games, luck, own, curve)
    assert list(ways) == list(WAYS)
    for way, provider in (
        (FROZEN, Attacks.rated(RATING, home=HOME)),
        (MARGIN, Strengths(RATING, home=HOME, sd=SD)),
        (DOUBT, Strengths(RATING, home=HOME, sd=SD, error=ERROR)),
    ):
        future = season.simulate(DRAWS, seed=SEED, provider=provider)
        wins = matched.totals(ways[way], games, before)
        for i, team in enumerate(plan.teams):
            theirs = replays._amount(future, future.team(team).wins)
            # To the last bit: where a range ends can hang on it.
            assert matched.spread(wins[:, i]) == theirs, (way, team)


def test_a_range_ends_where_the_simulators_does_though_the_chances_tie():
    """Nine tenths exactly. Added up otherwise the last bit differs, and the range is a win longer
    or shorter. It stopped the first run of the count."""
    wins = np.repeat([31, 32, 38, 39, 40], [300, 1200, 1400, 700, 400])
    summed = replays._spread(wins, np.full(4000, 1 / 4000))
    told = matched.spread(wins)
    assert told == [
        [v, n / 4000] for v, n in ((31, 300), (32, 1200), (38, 1400), (39, 700), (40, 400))
    ]
    assert [p for _, p in told] == pytest.approx([p for _, p in summed]) and told != summed


def test_possessions_read_off_the_table_are_as_worked_out(curve):
    rng = np.random.default_rng(2)
    for home, away in rng.normal(0, 9, (40, 2)):
        law = Attacks.rated({"a": home, "b": away}, home=HOME).law(Matchup("a", "b", "regular"))
        told = phi(float(curve(np.array([home + HOME]), np.array([away]))[0]))
        assert told == pytest.approx(law.wins(), abs=2e-4)
    # Past its edge it goes on straight, and there a game is all but settled.
    law = Attacks.rated({"a": 53.0, "b": 5.0}, home=HOME).law(Matchup("a", "b", "regular"))
    assert phi(float(curve(np.array([55.0]), np.array([5.0]))[0])) == pytest.approx(
        law.wins(), abs=5e-4)  # fmt: skip


def test_possessions_with_strengths_drawn_are_the_games_of_each_drawn_season(curve):
    plan, games, luck, own, _ = held(league())
    told = matched.seasons(games, luck, own, curve)[DRAWN]
    rng, apart = np.random.default_rng(3), 0
    for s in rng.choice(DRAWS, 25, replace=False):
        mine = {t: RATING[t] + ERROR[t] * own[s, i] for i, t in enumerate(plan.teams)}
        exact = Attacks.rated(mine, home=HOME)
        for k, f in enumerate(plan.games):
            p = exact.law(plan.matchup(f)).wins()
            if abs(luck[s, k] - (1 - p)) > 2e-4:
                assert told[s, k] == (luck[s, k] >= 1 - p)
            else:
                apart += 1
    assert apart <= 1


def test_without_a_doubt_the_ways_that_have_one_are_those_that_have_none(curve):
    _, games, luck, own, _ = held(league())
    ways = matched.seasons(games | {"error": np.zeros(4)}, luck, own, curve)
    assert np.array_equal(ways[FROZEN], ways[DRAWN])
    assert np.array_equal(ways[MARGIN], ways[DOUBT]) and np.array_equal(ways[MARGIN], ways[APART])
    assert not np.array_equal(ways[FROZEN], ways[MARGIN])


def test_apart_has_the_chance_of_each_game_that_doubt_has_and_not_its_seasons(curve):
    """Every game alone is as likely. A team's games no longer go up and down together."""
    plan, games, luck, own, before = held(league())
    ways = matched.seasons(games, luck, own, curve)
    doubtful = Strengths(RATING, home=HOME, sd=SD, error=ERROR)
    right = np.array([doubtful.chance(plan.matchup(f)) for f in plan.games])
    for way in (DOUBT, APART):
        assert ways[way].mean(0) == pytest.approx(right, abs=4 * 0.5 / DRAWS**0.5)
    wide, narrow = (matched.totals(ways[w], games, before).var(0) for w in (DOUBT, APART))
    assert (wide > narrow).all()


def test_the_wins_of_a_season_add_up(curve):
    _, games, luck, own, before = held(league(("ANT",)))
    for won in matched.seasons(games, luck, own, curve).values():
        assert (matched.totals(won, games, before).sum(1) == 6).all()


# The verdict.


def scores(**ways):
    """Four seasons, each way's score a little apart from one to the next."""
    base = {FROZEN: 2.6, DRAWN: 2.6, MARGIN: 2.6, DOUBT: 2.6, APART: 2.6}
    return {str(s): {w: v + s / 100 for w, v in (base | ways).items()} for s in range(4)}


def test_a_verdict_needs_every_season_whichever_way_the_other_one_stood():
    both = scores(drawn=2.5, margin=2.55, doubt=2.4)
    assert verdict(both) == {"doubt": HELPED, "margin": HELPED}
    assert verdict(scores(drawn=2.5, doubt=2.5)) == {"doubt": HELPED, "margin": UNTOLD}
    assert verdict(scores(drawn=2.7, margin=2.5, doubt=2.6)) == {"doubt": HURT, "margin": HELPED}
    # One season against it, in one of the two comparisons, is enough.
    both["2"][DOUBT] = both["2"][MARGIN] + 1e-6
    assert verdict(both)["doubt"] == UNTOLD
    # As near is not nearer.
    assert verdict(scores()) == {"doubt": UNTOLD, "margin": UNTOLD}


def test_what_a_change_did_is_the_first_less_the_second():
    from scipy import stats

    told = {"a": {"x": 3.0, "y": 2.0}, "b": {"x": 3.0, "y": 2.5}, "c": {"x": 2.0, "y": 2.25}}
    found = effect(told, ("x", "y"))
    gaps = np.array([1.0, 0.5, -0.25])
    right = stats.ttest_1samp(gaps, 0).confidence_interval(0.95)
    assert found["seasons"] == dict(zip("abc", gaps, strict=True)) and found["nearer"] == 2
    assert (found["mean"], found["low"], found["high"]) == pytest.approx(
        (gaps.mean(), right.low, right.high))  # fmt: skip
    assert "low" not in effect({"a": told["a"]}, ("x", "y"))


def rows(told, team="ANT", owed=0):
    return [{
        "season": s, "at": f"{s}-11-01", "team": team, "played": 2, "left": 70 - 40 * bool(owed),
        "owed": owed, "came": 40,
        "said": {w: {"mean": 41.0, "low": 38.0, "high": 45.0, "mass": 0.85, "score": v}
                 for w, v in x.items()},
    } for s, x in told.items()]  # fmt: skip


def test_the_parts_and_the_shares_add_up_to_the_whole():
    told = scores(drawn=2.45, margin=2.65, apart=2.6, doubt=2.4)
    body = judged({42: rows(told), 43: rows(told)})
    total, by = body["total"]["mean"], {k: x["mean"] for k, x in body["effects"].items()}
    assert total == pytest.approx(0.2) and sum(body["shares"].values()) == pytest.approx(total)
    assert by["doubt, by margin"] == pytest.approx(0.25)
    assert by["margin, strengths as rated"] == pytest.approx(-0.05)
    assert sum(body["parts"][k]["mean"] for k in PARTS) == pytest.approx(by["doubt, by margin"])
    assert body["status"] == "development" and body["verdict"]["doubt"] == HELPED
    told = matched.words(body)
    assert told.splitlines()[2].startswith("**Development.**") and "The doubt: **helped**" in told
    for name in (*WAYS, *EFFECTS):
        assert name in told


def test_a_verdict_that_another_draw_of_luck_turns_round_is_none():
    one, other = scores(drawn=2.5, doubt=2.5), scores(drawn=2.5, doubt=2.5)
    other["1"][DRAWN] = 2.9
    assert judged({42: rows(one)})["verdict"]["doubt"] == HELPED
    both = judged({42: rows(one), 43: rows(other)})
    assert both["verdict"]["doubt"] == UNTOLD and both["seeds"][42]["verdict"]["doubt"] == HELPED
    with pytest.raises(ValueError, match="twice"):
        judged({42: rows(one) + rows(one)})


def test_a_range_that_does_not_come_out_again_is_refused():
    row = rows(scores())[0]
    was = dict(row["said"][DOUBT])
    matched.again(row, DOUBT, was)
    for key in was:
        with pytest.raises(ValueError, match="does not come out again for ANT"):
            matched.again(row, DOUBT, was | {key: was[key] + 1e-6})


# Worlds whose answer is known.


def test_the_filter_of_the_worlds_is_the_repositorys_own():
    rng = np.random.default_rng(4)
    model, scope = Strength(Rules(SD, HOME)), Scope("basketball", "x", "2027")
    rating, doubt = np.zeros(6), np.full(6, 0.16)
    names, start = [f"t{i}" for i in range(6)], replays.instant("2026-11-01T00:00:00Z")
    for r in range(12):
        order = rng.permutation(6)
        h, a = order[:3], order[3:]
        gap = rng.integers(1, 30, 3) * rng.choice([-1, 1], 3)
        rating, doubt = matched.filtered(rating, doubt, h, a, gap)
        for i, (x, y, m) in enumerate(zip(h, a, gap.tolist(), strict=True)):
            key, at = Key(scope, f"{r}-{i}", "result"), start + timedelta(days=r)
            q = Question(key, at, model.rules.classes,
                         {"participants": [names[x], names[y]], "neutral": False})  # fmt: skip
            end = Resolution(key, at, "home" if m > 0 else "away", 1, {"margin": m})
            model.learn(Forecast(q, model.predict(q), 0, "", ""), end)
    for i, n in enumerate(names):
        told = model.ratings["basketball", "x", n]
        assert (told.mean * SD, told.variance) == pytest.approx((rating[i], doubt[i]))


def test_the_rule_finds_a_doubt_that_is_there_and_one_that_is_not(curve):
    for strengths, right in ((LEARNED, HELPED), (KNOWN, HURT)):
        rng = np.random.default_rng(5)
        told = {str(s): matched.world(rng, strengths, 13.0, curve, moments=8, draws=300)
                for s in range(4)}  # fmt: skip
        assert verdict(told)["doubt"] == right, strengths


# The seasons that were kept.


def test_the_command_says_what_is_missing_and_opens_no_season_nobody_looked_at(tmp_path, capsys):
    assert matched.main(["--nba", "2026"]) == 2
    assert "--from and --known" in capsys.readouterr().err
    (tmp_path / "rows.json").write_text("[]")
    with pytest.raises(ValueError, match="2027 was not looked at before the plan"):
        matched.season(("nba", "2027", "no-folder", []), tmp_path, {}, np.zeros((2, 2)))
    (tmp_path / "report.json").write_text("{}")
    with pytest.raises(ValueError, match="none is written over"):
        matched.count([], tmp_path, tmp_path, tmp_path)
    with pytest.raises(ValueError, match="printed and not kept"):
        matched.count([], tmp_path, tmp_path, tmp_path / "x", most=1)


@pytest.mark.skipif(not os.environ.get("STATSEYE_NBA_CACHE"), reason="needs the local archive")
def test_what_was_counted_before_comes_out_again_and_a_change_to_it_is_seen(tmp_path):
    """One moment of one season. It checks the two ways counted before, and tells no result."""
    kept, known = Path(".archives/replays-v2.51"), Path(".archives/dynamics-v3.0")
    if not kept.is_dir() or not known.is_dir():
        pytest.skip("the replays are not here")
    recipe = ("nba", "2026", ".data/nba", [".data/realtime/plays", ".archives/nba-plays-2025-26"])
    was = {(r["season"], r["at"], r["team"]): r["said"][dynamics.name(0.0)]
           for r in json.loads((known / "rows.json").read_text())}  # fmt: skip
    how = dict(code="cdc6ebd2038c", workers=1, most=1, seeds=(42,))
    table = Curve.made().table
    found, told = matched.season(recipe, kept, was, table, **how)
    assert told["ranges"] == len(found[42]) == len(TEAMS) * 7 + 2
    where = (found[42][0]["season"], found[42][0]["at"], found[42][0]["team"])
    spoiled = was | {where: was[where] | {"score": was[where]["score"] + 0.001}}
    with pytest.raises(ValueError, match="doubt does not come out again"):
        matched.season(recipe, kept, spoiled, table, **how)
