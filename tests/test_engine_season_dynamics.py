"""Strengths that move during a season: what the simulator does with a pace, and how a pace is
chosen and judged without the season it is judged in. Nothing here is fitted to a real season."""

import json
import os
import shutil
from concurrent.futures import ProcessPoolExecutor
from math import sqrt
from pathlib import Path

import pytest

pytest.importorskip("numpy")
import numpy as np
from test_engine_season_reach import ends, four, made, two
from test_engine_season_simulation import (
    BEST_OF_SEVEN,
    DAY,
    TEAMS,
    D,
    columns,
    league,
    same,
    semis,
    toy,
)

from statseye.core import canonical, digest
from statseye.engine.future import Unsupported
from statseye.engine.season import __main__ as command
from statseye.engine.season import dynamics as module
from statseye.engine.season import places, reach, replays, trust, yardstick
from statseye.engine.season.competition import Competition, Team
from statseye.engine.season.dynamics import (
    DOUBT,
    FILTER,
    FROZEN,
    LEARNED,
    MOVING,
    STEPS,
    chosen,
    judged,
    name,
)
from statseye.engine.season.providers import Matchup, Strengths
from statseye.engine.season.simulate import Plan, _Run
from statseye.engine.season.snapshot import Listing, freeze

assert four and two and made and ends
RATING = {"ANT": 4, "BEE": 1, "CAT": -1, "DOG": -4}


def given(pace=None, error=3, **more):
    return Strengths(RATING, home=2, sd=12, error=dict.fromkeys(TEAMS, error), pace=pace, **more)


# The provider.


def test_a_forecast_without_a_pace_is_named_as_it_always_was():
    plain, moving = given().to_dict(), given(1.5).to_dict()
    assert "pace" not in plain and moving == plain | {"pace": 1.5}
    assert given().id == given(None).id != given(1.5).id != given(0.0).id
    assert "stays as it is for the rest of the season" in given().assumptions[0]
    assert "moves by a step of its own" in given(1.5).assumptions[0]
    assert "no result moves it" in given(1.5).assumptions[0]
    for wrong, why in (
        (-0.1, "not below zero"),
        (float("nan"), "finite"),
        (float("inf"), "finite"),
    ):
        with pytest.raises(ValueError, match=why):
            given(wrong)
    with pytest.raises(ValueError, match="Give an error too"):
        Strengths(RATING, home=2, sd=12, pace=1.0)
    # What a game's chance is depends on the games before it, so a pace is not asked for one.
    ask = Matchup("ANT", "BEE", "regular")
    with pytest.raises(Unsupported, match="how many each side plays before it"):
        given(2.0).chance(ask)
    assert given(0.0).chance(ask) == given().chance(ask)  # Nothing moves at a pace of nothing.


# The simulator.


def test_no_pace_and_a_pace_of_nothing_play_the_very_same_seasons():
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    plain = season.simulate(800, seed=9, provider=given())
    assert same(plain, season.simulate(800, seed=9, provider=given(0.0)))
    assert not same(plain, season.simulate(800, seed=9, provider=given(6.0)))


def test_the_same_draw_however_it_is_reached_with_a_pace():
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    whole = season.simulate(1000, seed=9, provider=given(4.0))
    for how in (dict(batch=1), dict(batch=7), dict(batch=333, workers=4), dict(batch=999)):
        assert same(whole, season.simulate(1000, seed=9, provider=given(4.0), **how)), how
    assert same(whole, season.simulate(130, seed=9, provider=given(4.0)), 130)


def test_one_season_with_a_pace_comes_out_the_same_when_it_is_looked_into():
    """Its knockout rounds are played with the strengths the table's last game left."""
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    for pace in (None, 4.0, 12.0):
        future = season.simulate(100, seed=9, provider=given(pace))
        ids = future.competition.ids
        for draw in range(100):
            path = future.path(draw)
            assert path.champion == ids[future._held["winner"][draw, -1]]
            for tie in path.series:
                assert len(tie.games) == tie.length


def test_each_teams_next_game_is_played_as_without_a_pace_and_later_ones_are_not():
    season = league()
    plan = Plan(season, given(), 9)
    fast = Plan(season, given(40.0), 9)
    first = {t: turns[0] for t, turns in fast.turns.items()}
    # A game that is the next one of both its sides. The schedule has one at least.
    both = [f.id for f in fast.games if first[f.home] == f.id == first[f.away]]
    late = [f.id for f in fast.games if first[f.home] != f.id and first[f.away] != f.id]
    assert both and late
    one, other = _Run(plan, 0, 4000, False), _Run(fast, 0, 4000, False)
    for k, f in enumerate(fast.games):
        was, now = one.game(k)[0], other.game(k)[0]
        if f.id in both:
            assert np.array_equal(was, now), f.id
        if f.id in late:
            assert (was != now).mean() > 0.2, f.id


def test_a_game_that_is_next_for_one_side_alone_has_another_chance():
    """ANT plays BEE first and then meets CAT, whose first game that is: ANT has moved by then."""
    pairs = (("ANT", "BEE"), ("CAT", "ANT"), ("BEE", "DOG"), ("CAT", "DOG"), ("ANT", "DOG"),
             ("BEE", "CAT"))  # fmt: skip
    season = freeze(toy(), [Listing(source="m", id=str(i), home=h, away=a, starts=D + (i + 1) * DAY)
                            for i, (h, a) in enumerate(pairs)], D)  # fmt: skip
    still, moving = Plan(season, given(), 9), Plan(season, given(40.0), 9)
    assert moving.turns["CAT"][0] == moving.turns["ANT"][1] == "1"

    def share(plan, id):
        k = next(k for k, f in enumerate(plan.games) if f.id == id)
        return float((_Run(plan, 0, 40_000, False).game(k)[0] > 0).mean())

    assert share(moving, "0") == share(still, "0")  # The next one of both its sides.
    assert share(moving, "1") - share(still, "1") > 0.04
    assert share(still, "1") == pytest.approx(given().chance(Matchup("CAT", "ANT", "regular")),
                                              abs=0.01)  # fmt: skip


def test_a_team_plays_its_games_in_the_order_of_their_times_and_not_of_their_names():
    rules = Competition("basketball", "duel", "1", "1", (Team("A"), Team("B")), games=4)
    order = ("g3", "g1", "g4", "g2")  # By time. By name it would be g1 to g4.
    listings = [Listing(source="m", id=id, home="A", away="B", starts=D + (i + 1) * DAY)
                for i, id in enumerate(order)]  # fmt: skip
    plan = Plan(freeze(rules, listings, D), Strengths(
        {"A": 0, "B": 0}, home=0, sd=12, error={"A": 0, "B": 0}, pace=3.0), 5)  # fmt: skip
    assert plan.turns == {"A": order, "B": order} and plan.pace == 3.0
    run = _Run(plan, 0, 20_000, False)
    path = run.path("A")
    assert path.shape == (20_000, 5) and not path[:, 0].any()
    # A step after each game: so far moved by the k-th game is k steps of the pace.
    for k in range(5):
        assert path[:, k].std() == pytest.approx(3.0 * sqrt(k), rel=0.05)
    assert np.array_equal(run.moved("A", "g3"), path[:, 0])
    assert np.array_equal(run.moved("A", "g2"), path[:, 3])
    # The two sides move apart from each other, each by steps of its own.
    assert abs(np.corrcoef(path[:, 4], run.path("B")[:, 4])[0, 1]) < 0.03
    # A step is named by the team and the game before it, and by nothing else: with a game
    # fewer listed, the others are as they were.
    fewer = Plan(freeze(rules, listings[:3], D), plan.provider, 5, partial=True)
    assert np.array_equal(_Run(fewer, 0, 20_000, False).path("A"), path[:, :4])


def test_the_knockout_rounds_are_played_with_the_strengths_the_table_ended_with():
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    still, moving = Plan(season, given(), 9), Plan(season, given(5.0), 9)
    one, other = _Run(still, 0, 500, False), _Run(moving, 0, 500, False)
    assert one.ended is one.strengths
    last = np.stack([other.path(t)[:, -1] for t in moving.teams], axis=1)
    assert np.allclose(other.ended, other.strengths + last) and np.abs(last).mean() > 1
    assert np.array_equal(one.strengths, other.strengths)  # What is drawn first is the same.


def test_the_knockout_rounds_differ_from_those_played_with_the_strengths_first_drawn(monkeypatch):
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    moving = columns(season.simulate(600, seed=9, provider=given(30.0)))
    monkeypatch.setattr(_Run, "ended", property(lambda self: self.strengths))
    still = columns(season.simulate(600, seed=9, provider=given(30.0)))
    # The table is the same, game for game. Who wins the rounds after it is not.
    assert np.array_equal(moving[7], still[7]) and np.array_equal(moving[0], still[0])
    assert (moving[5] != still[5]).mean() > 0.05


def test_strengths_that_move_spread_a_teams_wins_and_leave_their_middle():
    rules = Competition("basketball", "duel", "1", "1", (Team("A"), Team("B")), games=40)
    listings = [Listing(source="m", id=f"g{i:02}", home="AB"[i % 2], away="BA"[i % 2],
                        starts=D + (i + 1) * DAY) for i in range(40)]  # fmt: skip
    season = freeze(rules, listings, D)

    def wins(pace):
        level = Strengths({"A": 0, "B": 0}, home=0, sd=12, error={"A": 0, "B": 0}, pace=pace)
        future = season.simulate(20_000, seed=3, provider=level)
        told = future.distribution(future.team("A").wins)
        mean = float(np.dot(told.values, told.probabilities))
        return mean, float(np.dot((np.asarray(told.values) - mean) ** 2, told.probabilities))

    (m0, v0), (m1, v1), (m2, v2) = wins(None), wins(1.0), wins(3.0)
    assert v0 == pytest.approx(10.0, rel=0.05)  # Forty even games by themselves.
    assert v0 < v1 < v2 and v2 > 2 * v0
    assert all(abs(m - 20) < 0.25 for m in (m0, m1, m2))


# Choosing a pace, and judging it.


def row(season, scores, came=5, left=30, at="2026-01-01T00:00:00Z", team="x", owed=0):
    """A range of wins with the score each way of forecasting got for it."""
    tried = {k: {"mean": 5.0, "low": 3.0, "high": 7.0, "mass": 0.8, "score": float(v)}
             for k, v in scores.items()}  # fmt: skip
    return {
        "season": season,
        "at": at,
        "team": team,
        "left": left,
        "owed": owed,
        "came": came,
        "said": tried,
    }


def scores(frozen, *by_pace):
    return {FROZEN: frozen} | {name(s): v for s, v in zip(STEPS, by_pace, strict=True)}


def test_the_steps_are_the_plans_and_the_filters_own_pace_is_one_of_them():
    assert STEPS == (0.0, 0.5, 1.0, 1.5, 2.0, 2.5) and module.OWN in STEPS
    assert FILTER == sqrt(0.004)
    assert module.pace(1.0, places.SCALE) == pytest.approx(0.8222, abs=1e-4)
    assert module.FAMILY == (DOUBT, MOVING, LEARNED) and set(module.WAYS) == {
        FROZEN,
        *module.FAMILY,
    }
    made = module.forecast(1.5)
    assert made.__closure__ is not None  # It is made for a season, when one is given.


def test_a_pace_is_chosen_by_the_other_seasons_and_the_one_left_out_has_no_say():
    by = {
        "a": [row("a", scores(3, 2.0, 1.5, 1.0, 1.5, 2.0, 2.5))],
        "b": [row("b", scores(3, 2.0, 1.5, 1.0, 1.5, 2.0, 2.5))],
        # The third is nearest at the fastest pace, by far.
        "c": [row("c", scores(3, 9.0, 8.0, 7.0, 6.0, 5.0, 0.1))],
    }
    assert chosen(by, "c") == 1.0  # Its own best is 2.5, and nobody asked it.
    assert chosen(by, "a") == 2.5 and chosen(by, "b") == 2.5
    # Each season counts once, however many ranges it has.
    by["a"] = by["a"] * 50
    # Taken range by range, the fifty of a would outvote the one of c, and b would get 1.
    assert chosen(by, "c") == 1.0 and chosen(by, "b") == 2.5
    # Of two that are as near, the slower.
    level = {s: [row(s, scores(3, 2, 1, 1, 1, 2, 2))] for s in "ab"}
    assert chosen(level, "a") == 0.5
    with pytest.raises(ValueError, match="there is none"):
        chosen({"a": by["a"]}, "a")


def test_each_way_is_judged_with_every_season_counted_once():
    found = (
        # On its edge: held.
        [row("a", scores(3, 2.0, 1.5, 1.0, 1.5, 2.0, 2.5), came=7, team=t) for t in "uvw"]
        + [row("a", scores(5, 2.0, 1.5, 1.0, 1.5, 2.0, 2.5), came=9)]  # Outside its range.
        + [row("b", scores(1, 2.0, 1.5, 1.0, 1.5, 2.0, 2.5), left=5)]
        + [row("c", scores(3, 9.0, 8.0, 7.0, 6.0, 5.0, 0.1))]
    )
    told = judged(found)
    assert told["status"] == "development" and told["steps"] == list(STEPS)
    assert {s: x["chosen"] for s, x in told["seasons"].items()} == {"a": 2.5, "b": 2.5, "c": 1.0}
    a = told["seasons"]["a"]
    assert a[FROZEN] == {"ranges": 4, "score": 3.5, "said": 0.8, "held": 0.75, "width": 4.0}
    assert a[DOUBT]["score"] == 2.0 and a[MOVING]["score"] == 1.0 and a[LEARNED]["score"] == 2.5
    assert told["seasons"]["c"][LEARNED]["score"] == 7.0  # Judged by the pace the others chose.
    every = told["all"]
    assert (
        every[FROZEN]["score"] == pytest.approx((3.5 + 1 + 3) / 3) and every[FROZEN]["ranges"] == 6
    )
    assert every[MOVING]["score"] == pytest.approx((1 + 1 + 7) / 3)
    assert every[MOVING]["nearer"] == 1 and every[DOUBT]["nearer"] == 1  # In season a alone.
    assert every[FROZEN]["held"] == pytest.approx((0.75 + 1 + 1) / 3)
    assert list(told["by_left"]) == ["21–40", "1–10"]
    with pytest.raises(ValueError, match="it takes two seasons"):
        judged([r for r in found if r["season"] == "a"])
    text = module.words(told)
    assert text.splitlines()[2].startswith("**Development.**") and "no forecast is changed" in text
    assert "| a | learned (pace 2.5, chosen by the others) | 2.500 |" in text
    assert "1 of 3 seasons" in text and "pace 2.5" in text
    json.dumps(told)


# From kept moments of an invented league.


def test_the_ranges_of_a_kept_season_are_set_beside_every_pace(two, made, ends):
    steps, found = (0.0, 1.0, 2.5), []
    for s, place in two.items():
        frozen = module.scored(made[s], place, ends[s])
        assert frozen and {r["aim"] for r in frozen} == {"wins"}
        moments = sorted({r["at"] for r in frozen})
        spreads = {at: module.spreads(place, at, steps, draws=300) for at in moments}
        some = module.ranges(frozen, spreads, steps)
        assert len(some) == len(frozen) and {r["at"] for r in some} == set(moments)
        # A moment or a team that only one of the two has is refused. None is left out.
        late = {at: x for at, x in spreads.items() if at != moments[0]}
        with pytest.raises(ValueError, match=f"only one way of forecasting, .* at {moments[0]}"):
            module.ranges(frozen, late, steps)
        with pytest.raises(ValueError, match="1 ranges are of only one way of forecasting"):
            module.ranges(frozen[1:], spreads, steps)
        with pytest.raises(ValueError, match="there twice"):
            module.ranges([*frozen, frozen[0]], spreads, steps)
        found += some
        for r in some:
            assert set(r["said"]) == {FROZEN, *map(name, steps)}
            for x in r["said"].values():
                assert x["low"] <= x["mean"] <= x["high"] and 0 < x["mass"] <= 1 and x["score"] >= 0
        # The frozen forecast's range is the one the kept moment gave, counted as reach counts it.
        r = some[0]
        line = next(x for x in reach.lines(made[s], place, ends[s]) if x["aim"] == "wins"
                    and x["at"] == r["at"] and x["target"]["team"] == r["team"])  # fmt: skip
        assert r["said"][FROZEN]["score"] == line["said"]["score"] and r["came"] == line["came"]
        # What a pace gives is scored by the same rule.
        chances = spreads[r["at"]][name(1.0)][r["team"]]
        assert r["said"][name(1.0)] == module.said(chances, r["came"])
        assert sum(p for _, p in chances) == pytest.approx(1)
        assert module.said(chances, r["came"])["score"] == replays.ranked(chances, r["came"])
    told = judged(found, steps)
    assert set(told["seasons"]) == set(two) and told["all"][FROZEN]["ranges"] == len(found)
    for s in two:
        assert told["seasons"][s]["chosen"] in steps


def test_the_same_moment_and_seed_give_the_same_spread(two):
    place = two["2027"]
    at = min(at for at, _ in yardstick.moments(place))
    one = module.spreads(place, at, (1.0,), draws=200, seed=7)
    assert one == module.spreads(place, at, (1.0,), draws=200, seed=7)
    assert one != module.spreads(place, at, (1.0,), draws=200, seed=8)


def test_the_command_refuses_without_seasons_or_a_folder(capsys):
    assert command.main(["dynamics"]) == 2
    assert "give seasons with --nba" in capsys.readouterr().err
    assert command.main(["dynamics", "--nba", "2026"]) == 2
    assert "--from" in capsys.readouterr().err


# What it takes in.

LEAGUE, DRAWS = ("invented", "basketball"), 100


@pytest.fixture(scope="module")
def kept(tmp_path_factory):
    """A season as replays keeps one."""
    folder = tmp_path_factory.mktemp("kept")
    assert not replays.run([LEAGUE], folder, draws=DRAWS, workers=4)["failed"]
    return folder


def taken(folder):
    """What each of those who count kept replays makes of a folder."""
    return {
        "dynamics": lambda: module.intake(LEAGUE, folder, draws=DRAWS),
        "reach": lambda: reach.look([LEAGUE], folder, draws=DRAWS),
        "trust": lambda: trust.count([LEAGUE], folder, draws=DRAWS),
        "replays": lambda: replays.run([LEAGUE], folder, draws=DRAWS, workers=1),
    }


def spoiled(change, path):
    body = replays.read(path)
    issued = body["issued"]
    if change == "missing":
        return path.unlink()
    if change == "twice":
        return replays.write(path.with_name("again.json.gz"), body)
    if change == "torn":
        return path.write_bytes(path.read_bytes()[:-20])
    if change == "code":
        body["code"] = "0" * 64
    elif change == "same start":  # As its run is named, and yet of another version than the rest.
        body["code"] = body["code"][:-1] + ("0" if body["code"][-1] != "0" else "1")
    elif change == "files":
        body["inputs"] = body["inputs"][:12] + "0" * 52
    elif change == "season":
        body["edition"] = "1999"
    elif change == "words":
        issued["told"]["record"][0]["chances"]["forecast"][0][1] += 0.1
    else:
        if change == "seed":
            issued["seed"] += 1
        elif change == "draws":
            issued["draws"] += 1
        elif change == "until":
            issued["until"] = issued["at"]
        elif change == "day":
            issued["at"] = issued["at"][:11] + "03:00:00.000000Z"
        elif change == "team":
            issued["told"]["record"].append(issued["told"]["record"][0])
        # Whole by its own name, so that nothing but what was changed gives it away.
        body["id"] = digest(canonical(issued))
    replays.write(path, body)


@pytest.mark.parametrize("change, why", [
    ("missing", "1 of 10 moments are missing"), ("twice", "which is there already"),
    ("torn", "cannot be read as a moment"), ("code", "is of the code 000000000000"),
    ("same start", "2 versions of the code"), ("files", "is of another files"),
    ("season", "is of another season: 1999"), ("words", "does not hold what was issued"),
    ("seed", "is of another seed: 43, and not 42"), ("draws", "is of another draws: 101"),
    ("until", "is until"), ("day", "when nothing is due"), ("team", "says something twice"),
])  # fmt: skip
def test_a_replay_that_is_not_one_whole_run_is_refused_by_all_who_count_it(
    kept, tmp_path, change, why
):
    copy = Path(shutil.copytree(kept, tmp_path / "copy"))
    spoiled(change, sorted(copy.rglob("*.json.gz"))[1])
    for who, take in taken(copy).items():
        if (change, who) == ("missing", "replays"):
            continue  # It is the one that makes what is missing.
        with pytest.raises(ValueError, match=why):
            take()


def test_what_is_kept_is_counted_as_the_forecast_it_was_made_with(kept, tmp_path, monkeypatch):
    """And not as the one that its competition has by now, which for the NBA is another."""
    (exact,), folder = places.invented(tmp_path / "own", ["basketball"]), tmp_path / "copies"
    (doubt,) = places.doubting([exact])
    at, to = yardstick.moments(exact)[0]
    folder.mkdir()
    for place, provider in ((exact, places.learned), (doubt, places.unsure)):
        one = replays.moment(place, at, to, draws=50, seed=42, folder=folder)
        for now in (exact, doubt):
            assert replays.as_kept(now, [one]).provider is provider
    (soccer,) = places.invented(tmp_path / "soccer", ["soccer"])
    assert replays.as_kept(soccer, [one]) is soccer
    # A season kept before its competition was forecast otherwise.
    opened = yardstick.opened
    monkeypatch.setattr(yardstick, "opened", lambda *a: places.doubting([opened(*a)])[0])
    (told,) = trust.count([LEAGUE], kept, draws=DRAWS)["competitions"]
    assert told["forecast"]["made"] == "learned"
    assert module.intake(LEAGUE, kept, draws=DRAWS)[0]
    # And one kept since: it is not the forecast that this sets the others beside.
    copy = Path(shutil.copytree(kept, tmp_path / "copy"))
    for path in copy.rglob("*.json.gz"):
        body = replays.read(path)
        for h in body["issued"]["horizons"]:
            h["rests"] = h["rests"].replace("chances attacks gives", "chances doubted gives")
        body["id"] = digest(canonical(body["issued"]))
        replays.write(path, body | {"scoring_id": replays._scoring_id(body)})
    (told,) = trust.count([LEAGUE], copy, draws=DRAWS)["competitions"]
    assert told["forecast"]["made"] == "unsure"
    with pytest.raises(ValueError, match="is not the frozen forecast"):
        module.intake(LEAGUE, copy, draws=DRAWS)


def test_every_moment_and_every_range_of_a_season_is_accounted_for(kept):
    place = places.league(kept / "again.sqlite")
    frozen, told = module.intake(LEAGUE, kept, draws=DRAWS)
    files = sorted(kept.rglob("*.json.gz"))
    assert told["moments"] == len(files) == len(yardstick.moments(place))
    assert told["ranges"] == len(frozen) and told["unsettled"] == 0 and told["refused"] == []
    assert told["over"] == told["moments"] - len({r["at"] for r in frozen})
    assert told["code"] == replays.read(files[0])["code"] and told["inputs"] == replays.inputs(
        LEAGUE
    )
    assert told["issued"] == digest(canonical([replays.read(p)["id"] for p in files]))
    for at in {r["at"] for r in frozen}:
        now = module.stands(place, at)
        assert now["left"] == sorted(r["target"]["team"] for r in frozen if r["at"] == at)
        assert now["whole"] == place.records.competition.games


def test_games_nobody_had_listed_yet_go_with_the_ranges_and_are_told_apart():
    found = [row(s, scores(a, *[b] * 6), owed=o, team=t)
             for s in "ab" for t, o, a, b in (("u", 0, 3, 2), ("v", 0, 1, 2), ("w", 2, 9, 3))]  # fmt: skip
    told = judged(found)["by_schedule"]
    assert {k: x["ranges"] for k, x in told.items()} == {"whole": 4, "short": 2}
    assert told["whole"]["ways"][FROZEN]["score"] == 2 == told["whole"]["ways"][DOUBT]["score"]
    assert (
        told["whole"]["ways"][DOUBT]["nearer"] == 0 and told["short"]["ways"][DOUBT]["nearer"] == 2
    )
    assert told["short"]["ways"][FROZEN]["score"] == 9
    # The result itself is of all of them, as the plan has it.
    assert judged(found)["all"][FROZEN]["ranges"] == 6
    text = module.words(judged(found))
    assert "| some not listed | doubt | 2 | 3.000 |" in text and "are no result" in text
    whole = judged([r for r in found if not r["owed"]])
    assert whole["by_schedule"]["short"] is None and "some not listed" not in module.words(whole)
    with pytest.raises(ValueError, match="the same range is there twice"):
        judged([*found, found[0]])


def test_a_range_says_what_its_team_was_owed(two, made, ends):
    place = two["2027"]
    frozen = module.scored(made["2027"], place, ends["2027"])
    at = min(r["at"] for r in frozen)
    some = [r | {"owed": 1} for r in frozen if r["at"] == at]
    found = module.ranges(some, {at: module.spreads(place, at, (0.0,), draws=50)}, (0.0,))
    assert found and all(r["owed"] == 1 and r["played"] + r["left"] == place.records.competition.games
                         for r in found)  # fmt: skip


def test_a_try_is_no_count_and_what_is_kept_is_not_written_over(kept, two, tmp_path, monkeypatch):
    seasons = iter(["2026", "2027"] * 4)
    whole = module.season

    def season(recipe, folder, **how):
        found, told = whole(LEAGUE, folder, **how)
        s = next(seasons)
        return [r | {"season": s} for r in found], told | {"season": s}

    monkeypatch.setattr(module, "season", season)
    ask = dict(steps=(0.0, 1.0), draws=DRAWS, workers=1)
    asked = [("invented", "a"), ("invented", "b")]
    tried = module.count(asked, kept, most=1, **ask)
    assert tried["status"] == "partial" and "A try, of only some moments" in module.words(tried)
    assert "**Development.**" not in module.words(tried)
    with pytest.raises(ValueError, match="printed and not kept"):
        module.count(asked, kept, tmp_path / "into", most=1, **ask)
    body = module.count(asked, kept, tmp_path / "into", **ask)
    assert body["status"] == "development" and len(body["from"]) == 2
    assert json.loads((tmp_path / "into" / "report.json").read_text()) == json.loads(
        json.dumps(body)
    )
    assert "## What it was counted from" in (tmp_path / "into" / "report.md").read_text()
    with pytest.raises(ValueError, match="none is written over"):
        module.count(asked, kept, tmp_path / "into", **ask)
    with pytest.raises(ValueError, match="a season is given twice"):
        module.count([asked[0], asked[0]], kept, **ask)


def test_a_season_that_nobody_has_looked_at_is_not_counted(tmp_path, capsys):
    with pytest.raises(ValueError, match="2027 was not looked at before the plan"):
        module.intake(("nba", "2027", "no-folder", []), tmp_path)
    asked = ["dynamics", "--nba", "2027", "2026", "--from", str(tmp_path)]
    assert command.main(asked) == 2
    assert "was not looked at before the plan" in capsys.readouterr().err


@pytest.mark.skipif(not os.environ.get("STATSEYE_NBA_CACHE"), reason="needs the local archive")
def test_the_four_seasons_that_were_counted_are_whole():
    """What was counted for the development was all there, and once. Nothing is played out."""
    root = Path(".archives/replays-v2.51")
    if not root.is_dir():
        pytest.skip("the replays are not here")
    plays = [".data/realtime/plays", ".archives/nba-plays-2025-26"]
    with ProcessPoolExecutor(4) as pool:
        told = [x for _, x in pool.map(
            _whole, [(("nba", y, ".data/nba", plays), root) for y in module.STUDIED])]  # fmt: skip
    assert [(x["moments"], x["over"], x["ranges"], x["short"]) for x in told] == [
        (32, 9, 690, 0), (32, 9, 690, 120), (33, 10, 690, 176), (31, 8, 690, 176)]  # fmt: skip
    assert not any(x["refused"] or x["unsettled"] for x in told)


def _whole(job):
    return module.intake(*job, code="cdc6ebd2038c")


@pytest.mark.parametrize("fault", ["repeat", "next", "checks", "missing digest", "changed put"])
def test_scoring_evidence_has_its_own_integrity_check(kept, tmp_path, fault):
    folder = shutil.copytree(kept, tmp_path / "run")
    path = next(p for p in folder.rglob("*.json.gz") if replays.read(p)["after"]["put"])
    body = replays.read(path)
    after = body["after"]
    if fault in ("repeat", "next"):
        # Legacy files have only the issued digest. Check their answer keys too.
        body["issued"].pop("scoring_format")
        body["id"] = digest(canonical(body["issued"]))
        body.pop("scoring_id")
        replays.write(path, body)
        taken(folder)["trust"]()
        if fault == "repeat":
            after["put"].append(after["put"][0])
        else:
            after.setdefault("next", {})["unknown"] = "a result"
    elif fault == "checks":
        body["checks"]["copy"] = "changed"
    elif fault == "missing digest":
        body.pop("scoring_id")
    else:
        after["put"].pop()
    assert body["id"] == digest(canonical(body["issued"]))
    replays.write(path, body)
    with pytest.raises(ValueError, match="twice|next-action labels|scoring record"):
        taken(folder)["trust"]()


def test_resume_checks_the_time_in_each_filename(kept, tmp_path):
    folder = shutil.copytree(kept, tmp_path / "run")
    a, b = sorted(folder.rglob("*.json.gz"))[:2]
    first, second = a.read_bytes(), b.read_bytes()
    a.write_bytes(second)
    b.write_bytes(first)
    with pytest.raises(ValueError, match="wrong filename"):
        replays.run([LEAGUE], folder, draws=DRAWS, most=1, workers=1)


def test_reach_rejects_the_same_season_twice(kept):
    with pytest.raises(ValueError, match="given twice"):
        reach.look([LEAGUE, LEAGUE], kept, draws=DRAWS)
