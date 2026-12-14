"""Simulated games through the engine: joint questions, Monte Carlo error and fixed seeds."""

import os
import shutil
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")
import numpy as np

from statseye.engine import (
    AWAY,
    BASKETBALL,
    HOME,
    INTERFACE,
    RESULT,
    Block,
    Branch,
    Engine,
    EventKey,
    FinishLive,
    Future,
    NBAPaths,
    NBAPregame,
    OnlineOutcome,
    PathsGame,
    Provenance,
    Unsupported,
    away,
    home,
    margin,
    overtimes,
    player,
    result,
    total,
)
from statseye.engine.adapters import result_block
from statseye.engine.conformance import (
    batch_replay,
    seeded_reproducibility,
    temporal_invariance,
)
from statseye.engine.protocols import (
    ForecastAdapter,
    SimulationAdapter,
    capabilities,
    check,
)
from statseye.engine.simulation import LIMIT, STATS

ROOT = Path(__file__).resolve().parents[1]
T = datetime(2026, 11, 1, 23, tzinfo=UTC)
DAY = timedelta(days=1)
SECOND = timedelta(seconds=1)
PLAY = ((0.9, 0.8, 0.5), (0.9, 0.7, 0.6))
SLOTS = 3 + 5


def games(count=4):
    return [
        PathsGame(
            event=EventKey("basketball", "nba", "2027", f"g{i}"),
            index=i,
            decided=T + i * DAY,
            home=f"H{i}",
            away=f"A{i}",
            rosters=(tuple(f"h{i}{c}" for c in "abc"), tuple(f"a{i}{c}" for c in "abc")),
            play=PLAY,
            environment=(40.0, 2.0),
        )
        for i in range(count)
    ]


def court(index, *, draws, seed, overrides, salt=0):
    """A small stand-in for the W290 sampler, in the same layout.

    Three listed players a side. A tie goes to overtime, where a home
    reserve makes one free throw. Uniform numbers are consumed draw by
    draw, so a longer run begins with the same games.
    """
    u = np.random.default_rng([seed, index, salt]).random((draws, 2, 3, 3))
    play = np.array(PLAY)
    for (side, slot), chance in (overrides or {}).items():
        play[side, slot] = chance
    on = u[..., 0] < play
    makes = (u[..., 1] * 9).astype(int) * on
    line = (u[..., 2] * 5).astype(int) * on
    boxes = np.zeros((draws, 2, SLOTS, 8), np.uint16)
    boxes[:, :, :3, 0] = 16 * on
    boxes[:, :, :3, 1] = 2 * makes + line
    boxes[:, :, :3, 2] = on
    boxes[:, :, :3, 3] = makes // 2
    boxes[:, :, :3, 5] = makes + 2 * on
    boxes[:, :, :3, 6] = makes
    boxes[:, :, :3, 7] = line
    rows = np.zeros((draws, 12), np.uint16)
    rows[:, 2:4] = boxes[..., 1].sum(2)
    tied = rows[:, 2] == rows[:, 3]
    boxes[tied, 0, 3, 0] = 5
    boxes[tied, 0, 3, 1] = boxes[tied, 0, 3, 7] = 1
    rows[:, 0] = tied
    rows[:, 1] = 100
    rows[:, 4:6] = boxes[..., 1].sum(2)
    return rows, boxes


def league(sampler=court, listed=None, before=(), **kwargs):
    adapter = NBAPaths(
        games() if listed is None else listed, sampler, generator="court-v1", **kwargs
    )
    engine = Engine()
    engine.register("nba", BASKETBALL, [*before, adapter])
    return engine


class Coin:
    """An exact pregame forecast of the winner only."""

    name = "coin"
    interface = INTERFACE
    interventions = frozenset()

    def supports(self, checkpoint):
        return checkpoint.pregame

    def events(self):
        return [g.event for g in games()]

    def decision(self, event, at=None):
        return T

    def forecast(self, event, *, checkpoint, known, state, scenario, at):
        game = games()[0]
        provenance = Provenance(
            *game.event, game.home, game.away, T, "pregame", "final", self.name, (("coin", "1"),)
        )
        return Future([Branch(1.0, (result_block({-1: 0.5, 1: 0.5}, "coin"),))], provenance)


def test_one_question_can_span_the_result_the_scores_and_players():
    game = league().event("nba", "g0")
    future = game.simulate(draws=3000, seed=7)
    rows, boxes = court(0, draws=3000, seed=7, overrides=None)
    score = rows[:, 4:6].astype(int)
    points = boxes[..., 1].astype(int)
    won = score[:, 0] > score[:, 1]
    assert future.probability(home.wins()) == pytest.approx(won.mean())
    assert future.probability(home.wins()) == future.probability(margin > 0)
    assert future.probability(away.wins()) == pytest.approx(1 - won.mean())
    question = home.wins() & (player("h0a").points >= 10) & (total >= 40)
    by_hand = (won & (points[:, 0, 0] >= 10) & (score.sum(1) >= 40)).mean()
    assert future.probability(question) == pytest.approx(by_hand)
    assert future.expected(margin) == pytest.approx((score[:, 0] - score[:, 1]).mean())
    assert rows[:, 0].any()
    assert future.probability(overtimes >= 1) == pytest.approx(rows[:, 0].mean())
    assert future.probability(player("a0c").plays()) == pytest.approx(
        (boxes[:, 1, 2, 0] > 0).mean()
    )
    assert future.expected(player("h0b").stat("pra")) == pytest.approx(
        boxes[:, 0, 1, 1:4].sum(1).mean()
    )
    # The reserve's overtime free throw counts for the team and belongs to no listed player.
    listed = sum(future.expected(player(f"h0{c}").points) for c in "abc")
    assert future.expected(home.score) - listed == pytest.approx(rows[:, 0].mean())
    assert future.expected(home.stat("ftm")) == pytest.approx(boxes[:, 0, :, 7].sum(1).mean())
    beaten = future.given(away.wins())
    assert beaten.expected(player("h0a").points) == pytest.approx(points[~won, 0, 0].mean())
    assert set(future.quantities().values()) == {"simulated distribution"}
    assert f"h0a.{STATS[0]}" in future.quantities() and "game.possessions" in future.quantities()


def test_a_simulated_forecast_records_how_it_was_drawn():
    game = league(inputs="archive-1", warnings=["scored below the pregame model"]).event(
        "nba", "g1"
    )
    future = game.simulate(draws=64, seed=11)
    p = future.provenance
    assert p.simulation == {
        "seed": 11,
        "draws": 64,
        "generator": "court-v1",
        "sampling": "independent equal-weight draws from one stream per game and seed",
        "paired": True,
    }
    assert future.explain()["simulation"] == p.simulation
    assert (p.as_of, p.home, p.away, p.adapter) == (T + DAY, "H1", "A1", "nba-paths")
    assert p.references["inputs"] == "archive-1" and not p.counterfactual
    assert p.inputs == {
        f"{side}1{c}.play": PLAY[j][i] for j, side in enumerate("ha") for i, c in enumerate("abc")
    }
    assert p.warnings == ("scored below the pregame model",)
    assert future.explanation == {
        "scoring environment": {"regulation total": 40.0, "home margin": 2.0}
    }
    # The simulator's own defaults apply when the request names none.
    default = league(draws=32, seed=5).event("nba", "g1").simulate()
    assert default.provenance.simulation["draws"] == 32
    assert default.provenance.simulation["seed"] == 5
    assert default.forecast_id == league(draws=32, seed=5).event("nba", "g1").forecast().forecast_id


def test_each_answer_carries_its_own_monte_carlo_error():
    future = league().event("nba", "g0").simulate(draws=4096, seed=3)
    rows, boxes = court(0, draws=4096, seed=3, overrides=None)
    won = rows[:, 4] > rows[:, 5]
    answer = future.estimate_probability(home.wins())
    assert answer.probability == future.probability(home.wins()) == pytest.approx(won.mean())
    assert (answer.draws, answer.successes, answer.exact) == (4096, int(won.sum()), False)
    assert answer.effective_draws == pytest.approx(4096)
    p = answer.probability
    assert answer.standard_error == pytest.approx((p * (1 - p) / 4096) ** 0.5)
    # No probability from this many draws can be less certain than one at 50%.
    assert answer.standard_error <= 0.5 / 4096**0.5 == pytest.approx(0.0078125)
    mean = future.estimate_expected(total)
    scores = rows[:, 4:6].astype(int).sum(1)
    assert mean.value == pytest.approx(scores.mean())
    assert mean.standard_error == pytest.approx(scores.std() / 64)
    # A condition leaves fewer draws, and the answer says so.
    rare = player("h0c").points >= 18
    kept = boxes[:, 0, 2, 1] >= 18
    narrowed = future.given(rare).estimate_probability(home.wins())
    assert narrowed.draws == int(kept.sum()) < 4096 / 4
    assert narrowed.successes == int((won & kept).sum())
    assert narrowed.standard_error > 2 * answer.standard_error
    q = narrowed.probability
    assert narrowed.standard_error == pytest.approx((q * (1 - q) / narrowed.draws) ** 0.5)


def test_enumerated_and_combined_forecasts_report_their_kind_of_error():
    origin = Provenance(
        *games()[0].event, "H", "A", T, "pregame", "final", "test", (("test", "1"),)
    )
    exact = Future([Branch(1.0, (result_block({-1: 0.4, 1: 0.6}, "exact"),))], origin)
    answer = exact.estimate_probability(home.wins())
    assert answer == (0.6, 0.0, None, None, None, True)
    assert exact.estimate_expected(result) == (pytest.approx(0.2), 0.0, None, None, True)
    rng = np.random.default_rng(1)
    first = Block.draws({HOME: rng.integers(90, 120, 50)}, "one")
    second = Block.draws({AWAY: rng.integers(90, 120, 50)}, "two")
    apart = Future([Branch(1.0, (first, second))], origin)
    # Every pair of rows is not a draw. The error of the product is not reported.
    joined = apart.estimate_probability(total >= 210, assume="independent")
    assert joined.standard_error is None and joined.draws == 2500 and not joined.exact
    assert joined.probability == apart.probability(total >= 210, assume="independent")
    assert apart.estimate_expected(home.score).standard_error == pytest.approx(
        first.columns[HOME].std() / 50**0.5
    )


def test_a_scenario_is_compared_draw_by_draw():
    game = league().event("nba", "g2")
    before = game.simulate(draws=4096, seed=9)
    after = game.scenario(unavailable=["h2a"], play_probability={"a2c": 1.0}).simulate(
        draws=4096, seed=9
    )
    assert after.provenance.counterfactual and after.forecast_id != before.forecast_id
    assert after.probability(player("h2a").plays()) == 0
    assert after.probability(player("a2c").plays()) == 1
    assert after.provenance.inputs["h2a.play"] == 0.0
    change = before.compare(after)
    assert change.inputs().keys() == {"h2a.play", "a2c.play"}
    base = court(2, draws=4096, seed=9, overrides=None)[0]
    moved = court(2, draws=4096, seed=9, overrides={(0, 0): 0.0, (1, 2): 1.0})[0]
    gap = (moved[:, 4] > moved[:, 5]).astype(float) - (base[:, 4] > base[:, 5])
    win = change.estimate_probability(home.wins())
    assert win.paired and win.draws == 4096 and not win.exact
    assert win.delta == pytest.approx(gap.mean()) and win.delta < -0.05
    assert win.standard_error == pytest.approx(gap.std() / 64)
    points = change.estimate_expected(total)
    assert points.paired and points.delta == pytest.approx(
        moved[:, 4:6].astype(int).sum(1).mean() - base[:, 4:6].astype(int).sum(1).mean()
    )
    # Unrelated streams cannot be matched. The errors of the two sides add.
    other = game.scenario(unavailable=["h2a"], play_probability={"a2c": 1.0}).simulate(
        draws=4096, seed=10
    )
    loose = before.compare(other).estimate_probability(home.wins())
    one, two = before.estimate_probability(home.wins()), other.estimate_probability(home.wins())
    assert not loose.paired and loose.draws is None
    assert loose.standard_error == pytest.approx(
        (one.standard_error**2 + two.standard_error**2) ** 0.5
    )
    assert win.standard_error < loose.standard_error
    # Conditioning keeps different draws on each side, so the rows no longer line up.
    assert (
        not before.given(home.wins())
        .compare(after.given(home.wins()))
        .estimate_probability(total >= 40)
        .paired
    )
    with pytest.raises(Unsupported, match="nobody not among the players simulated"):
        game.scenario(unavailable=["nobody"]).simulate()
    with pytest.raises(Unsupported, match="cannot represent minutes_limit"):
        game.scenario(minutes_limit={"h2a": 10}).simulate()


def test_the_same_seed_returns_the_same_games_in_any_order():
    engine = league()
    events = [g.event for g in games()]
    seen = seeded_reproducibility(
        engine, "nba", events, draws=128, seed=290, questions=[home.wins(), total], prefix=True
    )
    assert len(seen) == 4 and len({row["forecast_id"] for row in seen.values()}) == 4
    with pytest.raises(ValueError, match="at least one event"):
        seeded_reproducibility(engine, "nba", [], draws=8, seed=1)


def test_the_checks_catch_a_simulator_that_is_not_reproducible():
    events = [g.event for g in games()]
    read = dict(draws=64, seed=290, questions=[home.wins()])
    calls = iter(range(10**6))

    def drifting(index, **request):
        """Hidden state: every request draws from a fresh stream."""
        return court(index, **request, salt=next(calls))

    def deaf(index, *, draws, seed, overrides):
        return court(index, draws=draws, seed=0, overrides=overrides)

    def reshuffled(index, *, draws, seed, overrides):
        """One stream per request size, so more draws start over."""
        return court(index, draws=draws, seed=seed, overrides=overrides, salt=draws)

    with pytest.raises(AssertionError, match="returned different games the second time"):
        seeded_reproducibility(league(drifting), "nba", events, **read)
    with pytest.raises(AssertionError, match="another seed drew the same games"):
        seeded_reproducibility(league(deaf), "nba", events, **read)
    seeded_reproducibility(league(reshuffled), "nba", events, **read)
    with pytest.raises(AssertionError, match="more draws changed the first 64 games"):
        seeded_reproducibility(league(reshuffled), "nba", events, **read, prefix=True)

    class Forgetful(NBAPaths):
        def simulate(self, event, **request):
            future = super().simulate(event, **request)
            kept = {k: v for k, v in future.provenance.references.items() if k != "simulation"}
            return Future(future.branches, replace(future.provenance, references=kept))

    engine = Engine()
    engine.register("nba", BASKETBALL, [Forgetful(games(), court, generator="court-v1")])
    with pytest.raises(AssertionError, match="does not record the seed and draw count"):
        seeded_reproducibility(engine, "nba", events, **read)


def test_later_games_never_change_an_earlier_simulation():
    listed = games(6)
    read = dict(key="nba", questions=[home.wins(), total])

    def build(known, sampler=court):
        return league(sampler, list(known), draws=48)

    for i, game in enumerate(listed):
        for seconds, count in ((-1, i), (0, i + 1), (1, i + 1)):
            seen = temporal_invariance(build, listed, game.decided + seconds * SECOND, **read)
            assert len(seen["pregame"]["forecasts"]) == len(seen["pregame"]["replay"]) == count
    assert batch_replay(build(listed), "nba", T + 9 * DAY, questions=[home.wins()])

    def leaking(known):
        """Draws that depend on how many games the archive holds."""
        size = len(list(known))
        return build(known, lambda index, **request: court(index, **request, salt=size))

    with pytest.raises(AssertionError, match="available after .* changed the reading"):
        temporal_invariance(leaking, listed, listed[2].decided, **read)


def test_simulation_respects_the_moment_asked_about():
    engine = league()
    game = engine.event("nba", "g3")
    decided = T + 3 * DAY
    assert game.simulate(decided, draws=8).provenance.as_of == decided
    assert game.simulate("pregame", draws=8, at=decided).provenance.as_of == decided
    with pytest.raises(Unsupported, match="after that time"):
        game.simulate(decided - SECOND, draws=8)
    with pytest.raises(Unsupported, match="after that time"):
        game.simulate("pregame", draws=8, at=decided - SECOND)
    with pytest.raises(Unsupported, match="no nba model simulates games from halftime"):
        game.simulate("halftime")
    with pytest.raises(Unsupported, match="no stored simulator inputs"):
        engine.event("nba", "missing").simulate()
    for draws in (0, LIMIT + 1, 2.0, True):
        with pytest.raises(ValueError, match="between 1 and 65,536 draws"):
            game.simulate(draws=draws)
    with pytest.raises(ValueError, match="integer seed"):
        game.simulate(seed="290")


def test_the_pregame_model_keeps_forecasting_beside_a_simulator():
    engine = league(before=[Coin()])
    game = engine.event("nba", "g0")
    assert game.forecast("pregame").provenance.adapter == "coin"
    assert game.simulate(draws=16).provenance.adapter == "nba-paths"
    alone = Engine()
    alone.register("nba", BASKETBALL, [Coin()])
    with pytest.raises(Unsupported, match="no nba model simulates games from pregame"):
        alone.event("nba", "g0").simulate()


def test_output_that_is_not_whole_games_is_rejected():
    def broken(change):
        def sampler(index, **request):
            rows, boxes = court(index, **request)
            return change(rows, boxes)

        return league(sampler).event("nba", "g0")

    def miscounted(rows, boxes):
        rows[:, 4] += 1
        return rows, boxes

    def tied(rows, boxes):
        boxes[:, :, 3:] = 0
        rows[:, 4:6] = boxes[..., 1].sum(2)
        return rows, boxes

    def stray(rows, boxes):
        wide = np.zeros((len(rows), 2, SLOTS + 2, 8), np.uint16)
        wide[:, :, :SLOTS] = boxes
        wide[:, 0, SLOTS + 1, 0] = 1
        return rows, wide

    with pytest.raises(ValueError, match="scores disagree with box scores"):
        broken(miscounted).simulate(draws=200)
    with pytest.raises(ValueError, match="scores disagree with box scores"):
        broken(tied).simulate(draws=2000)
    with pytest.raises(ValueError, match="counts outside the rosters"):
        broken(stray).simulate(draws=20)
    with pytest.raises(ValueError, match="unexpected sampler output"):
        broken(lambda rows, boxes: (rows[:-1], boxes)).simulate(draws=20)
    with pytest.raises(ValueError, match="unexpected sampler output"):
        broken(lambda rows, boxes: (rows.astype(float), boxes)).simulate(draws=20)
    # Narrow unsigned counts must not wrap around when the away team is ahead.
    future = league().event("nba", "g0").simulate(draws=500, seed=2)
    assert future.distribution(margin).values.min() < 0
    with pytest.raises(ValueError, match="more than one set of inputs"):
        NBAPaths([*games(), games()[0]], court, generator="court-v1")
    with pytest.raises(ValueError, match="without a repeated player"):
        PathsGame(games()[0].event, 0, T, "H", "A", (("x", "y"), ("x",)), ((1, 1), (1,)))
    with pytest.raises(ValueError, match="one appearance probability per listed player"):
        PathsGame(games()[0].event, 0, T, "H", "A", (("x", "y"), ("z",)), ((1,), (1,)))


def test_adapters_declare_what_they_can_do():
    paths = NBAPaths(games(), court, generator="court-v1")
    assert check(paths) == capabilities(paths) == ("pregame", "simulation")
    assert isinstance(paths, ForecastAdapter) and isinstance(paths, SimulationAdapter)
    assert check(Coin()) == ("pregame",)
    for kind, expected in (
        (NBAPregame, {"pregame"}),
        (OnlineOutcome, {"pregame", "outcomes"}),
        (FinishLive, {"in_play", "learning"}),
        (NBAPaths, {"pregame", "simulation"}),
    ):
        assert kind.interface == INTERFACE
        offered = {"pregame": ("events", "decision"), "in_play": ("checkpoints", "ready")}
        offered |= {"outcomes": ("outcome",), "simulation": ("simulate",), "learning": ("learn",)}
        found = {
            name for name, members in offered.items() if all(hasattr(kind, m) for m in members)
        }
        assert found == expected, kind


def test_an_adapter_outside_the_contract_is_refused_at_registration():
    class Old(Coin):
        interface = INTERFACE + 1

    class Bare:
        name = "bare"

        def forecast(self, event):
            return None

    class Narrow(Coin):
        def forecast(self, event, *, checkpoint, known, state):
            return None

    class Unseeded(Coin):
        def simulate(self, event, *, checkpoint, known, state, scenario, at, draws):
            return None

    class Open(Coin):
        def forecast(self, event, **request):
            return Coin.forecast(self, event, **request)

    engine = Engine()
    with pytest.raises(TypeError, match=f"declares adapter interface {INTERFACE + 1}"):
        engine.register("old", BASKETBALL, [Old()])
    with pytest.raises(TypeError, match="Missing: interface, interventions, supports"):
        engine.register("bare", BASKETBALL, [Bare()])
    with pytest.raises(TypeError, match="coin.forecast must accept scenario, at"):
        engine.register("narrow", BASKETBALL, [Narrow()])
    with pytest.raises(TypeError, match="coin.simulate must accept seed"):
        engine.register("unseeded", BASKETBALL, [Unseeded()])
    engine.register("open", BASKETBALL, [Open()])
    assert engine.event("open", "g0").forecast("pregame").probability(home.wins()) == 0.5


# The W290 sampler itself. Needs the pinned local archives and a C++17 compiler.

PATHS = ROOT / ".data" / "paths"
needs_paths = pytest.mark.skipif(
    not all((PATHS / name).exists() for name in ("pregame.npz", "linked.npz"))
    or not (ROOT / ".data" / "teamplay").is_dir()
    or shutil.which(os.environ.get("CXX", "c++")) is None,
    reason="local W289-290 archives and a C++17 compiler",
)


@pytest.fixture(scope="module")
def w290():
    from research.paths.adapter import load

    # The research archives are addressed from the repository root.
    here = Path.cwd()
    os.chdir(ROOT)
    try:
        adapter = load(draws=256)
        engine = Engine()
        engine.register("nba", BASKETBALL, [adapter])
        yield engine, adapter
    finally:
        os.chdir(here)


@needs_paths
def test_the_engine_reproduces_the_pinned_w290_games(w290):
    from research.paths.engine import ARMS, DRAWS, paths

    engine, adapter = w290
    saved = paths("linked")
    seed = ARMS["linked"][1]
    events = list(adapter.events())
    assert len(events) == len(saved["event"]) == 1553
    sizes = [len(side) for e in events for side in adapter._game(e).rosters]
    starts = np.concatenate(([0], np.cumsum(sizes)))
    assert starts[-1] == len(saved["box"]) == 46596
    compared = 0
    for i in range(0, len(events), 37):
        game = adapter._game(events[i])
        assert game.event.event_id == saved["event"][i]
        future = engine.event("nba", events[i]).simulate(draws=DRAWS, seed=seed)
        columns = future.branches[0].blocks[0].columns
        meta = saved["meta"][i].astype(int)
        assert (columns[HOME] == meta[:, 4]).all() and (columns[AWAY] == meta[:, 5]).all()
        assert (columns[RESULT] == np.sign(meta[:, 4] - meta[:, 5])).all()
        assert (columns["game", "overtimes"] == meta[:, 0]).all()
        assert (columns["game", "possessions"] == meta[:, 1]).all()
        assert (columns["side", "away", "regulation_score"] == meta[:, 3]).all()
        for j, side in enumerate(game.rosters):
            for slot, pid in enumerate(side):
                box = saved["box"][starts[2 * i + j] + slot]
                for k, stat in enumerate(STATS[:6]):
                    assert (columns["player", pid, stat] == box[:, k]).all(), (pid, stat)
                compared += 1
    assert compared > 1200


@needs_paths
def test_w290_games_depend_only_on_the_event_and_the_seed(w290):
    engine, adapter = w290
    events = [adapter.events()[i] for i in (0, 409, 1012, 1500)]
    star = player(adapter._game(events[0]).rosters[0][0])
    seen = seeded_reproducibility(
        engine,
        "nba",
        events,
        draws=1024,
        seed=290,
        questions=[home.wins(), total, star.points],
        prefix=True,
    )
    assert len({row["forecast_id"] for row in seen.values()}) == 4
    future = engine.event("nba", events[0]).simulate(draws=4096, seed=290)
    assert future.probability(home.wins()) == future.probability(margin > 0)
    assert future.probability(home.wins()) + future.probability(away.wins()) == pytest.approx(1)
    assert future.provenance.simulation["generator"] == adapter.generator
    assert "scored slightly worse" in future.provenance.warnings[0]


@needs_paths
def test_w290_later_games_never_change_an_earlier_simulation(w290):
    from research.paths.adapter import ASSUMPTIONS, WARNINGS

    _, adapter = w290
    listed = sorted(
        (adapter._game(e) for e in adapter.events()), key=lambda g: (g.decided, g.event)
    )[:48]

    def build(known):
        engine = Engine()
        engine.register(
            "nba",
            BASKETBALL,
            [
                NBAPaths(
                    known,
                    adapter._sampler,
                    generator=adapter.generator,
                    inputs=adapter.inputs,
                    draws=64,
                    assumptions=ASSUMPTIONS,
                    warnings=WARNINGS,
                )
            ],
        )
        return engine

    for game in (listed[10], listed[30]):
        for seconds in (-1, 0, 1):
            cutoff = game.decided + seconds * SECOND
            seen = temporal_invariance(build, listed, cutoff, key="nba", questions=[home.wins()])
            assert len(seen["pregame"]["forecasts"]) == sum(g.decided <= cutoff for g in listed)


@needs_paths
@pytest.mark.skipif(
    not (ROOT / ".data" / "nba" / "team_seasons-2027.parquet").exists(), reason="NBA labels"
)
def test_the_engine_matches_the_published_scenario_command(w290):
    from research.paths.scenario import inspect

    engine, _ = w290
    event, absent, draws = "0022600112", "1629029", 2048
    told = inspect(event, [(absent, 0.0)], draws=draws, seed=290)
    game = engine.event("nba", event)
    before = game.simulate(draws=draws, seed=290)
    after = game.scenario(unavailable=[absent]).simulate(draws=draws, seed=290)
    assert before.provenance.as_of.isoformat() == told["asof"]
    for future, run in ((before, told["runs"]["baseline"]), (after, told["runs"]["scenario"])):
        assert future.probability(home.wins()) == pytest.approx(run["home_win"])
        assert future.expected(home.score) == pytest.approx(run["score"][0])
        assert future.expected(away.score) == pytest.approx(run["score"][1])
        assert future.probability(overtimes >= 1) == pytest.approx(run["overtime"])
    change = before.compare(after).estimate_probability(home.wins())
    assert change.paired and change.delta == pytest.approx(told["win_delta"])
    # The command divides by one fewer draw when it measures the spread.
    assert change.standard_error == pytest.approx(
        told["simulation_se"] * ((draws - 1) / draws) ** 0.5
    )
