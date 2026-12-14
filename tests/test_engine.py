from datetime import UTC, datetime

import pytest

pytest.importorskip("numpy")
import numpy as np

from statseye.engine import (
    AWAY,
    BASKETBALL,
    HOME,
    RESULT,
    SOCCER,
    Block,
    Branch,
    Future,
    Provenance,
    Scorecard,
    Unlinked,
    Unsupported,
    away,
    draw,
    home,
    margin,
    player,
    result,
    simulated,
    total,
)
from statseye.engine.future import LIMIT
from statseye.engine.report import render, save

T = datetime(2026, 3, 1, 18, tzinfo=UTC)
PLAYS, PTS, REB = (("player", "p", k) for k in ("plays", "pts", "reb"))


def origin(**kw):
    base = dict(
        sport="soccer",
        competition="demo",
        season="2026",
        event_id="m1",
        home="a",
        away="b",
        as_of=T,
        checkpoint="pregame",
        horizon="final",
        adapter="test",
        models=(("test", "v1"),),
    )
    return Provenance(**(base | kw))


def scores():
    # Four possible finals: 0-0, 1-0, 1-1 and 0-2.
    h, a = np.array([0, 1, 1, 0]), np.array([0, 0, 1, 2])
    return Block({HOME: h, AWAY: a, RESULT: np.sign(h - a)}, [0.2, 0.4, 0.3, 0.1], "score model")


def play_block(stat, values, chance=0.8):
    n = len(values)
    return Block(
        {PLAYS: [0] + [1] * n, stat: [0, *values]},
        [1 - chance] + [chance / n] * n,
        f"player {stat[-1]}",
    )


def future(*blocks, estimates=None, **kw):
    return Future([Branch(1.0, blocks, estimates or {})], origin(**kw))


def test_questions_about_one_block_share_one_set_of_outcomes():
    f = future(scores())
    assert f.probability(home.wins()) == pytest.approx(0.4)
    assert f.probability(draw()) == pytest.approx(0.5)
    assert f.probability(away.wins()) == pytest.approx(0.1)
    assert f.outcome() == pytest.approx({"away": 0.1, "draw": 0.5, "home": 0.4})
    both = f.probability(home.wins() & (total >= 1))
    either = f.probability(home.wins() | (total >= 2))
    assert both == pytest.approx(0.4) and either == pytest.approx(0.8)
    assert f.probability(~home.wins()) == pytest.approx(0.6)
    assert f.probability(home.goals > away.goals) == f.probability(home.wins())
    assert f.probability((home.score == 1) & (away.score == 1)) == pytest.approx(0.3)
    d = f.distribution(margin)
    assert d.values.tolist() == [-2, 0, 1] and d.probabilities.tolist() == [0.1, 0.5, 0.4]
    assert d.mean == pytest.approx(0.2) and f.expected(margin) == pytest.approx(0.2)
    assert d.at_least(0) == pytest.approx(0.9) and d.over(0) == pytest.approx(0.4)
    assert d.quantile(0.5) == 0 and d.interval(0.5) == (0, 1)
    assert f.expected(2 * total - 1) == pytest.approx(2 * 1.2 - 1)
    table = f.table(home.wins(), total >= 2)
    assert table.sum() == pytest.approx(1) and table[1, 1] == 0
    assert f.to_dict()["outcome"]["home"] == pytest.approx(0.4)


def test_separate_models_are_never_multiplied_silently():
    f = future(scores(), play_block(PTS, [10, 20]))
    points = player("p").points
    assert f.probability(points >= 20) == pytest.approx(0.4)
    question = home.wins() & (points >= 20)
    with pytest.raises(Unlinked, match="assume='independent'"):
        f.probability(question)
    assert f.probability(question, assume="independent") == pytest.approx(0.16)
    with pytest.raises(Unlinked):
        f.table(home.wins(), points >= 20)
    np.testing.assert_allclose(f.table(home.wins(), points >= 20, log_odds=0)[1, 1], 0.16)
    linked = f.table(home.wins(), points >= 20, log_odds=1.0)
    assert linked[1, 1] > 0.16
    np.testing.assert_allclose(linked.sum(1), [0.6, 0.4])
    np.testing.assert_allclose(linked.sum(0), [0.6, 0.4])
    # Expected values of sums are exact without any dependence assumption.
    assert f.expected(points + total) == pytest.approx(0.8 * 15 + 1.2)
    with pytest.raises(Unlinked):
        f.distribution(points + total)
    assert f.distribution(points + total, assume="independent").mean == pytest.approx(13.2)
    with pytest.raises(Unsupported, match="no forecast for p.ast"):
        f.probability(player("p").assists >= 1)
    with pytest.raises(TypeError):
        f.probability(points)
    with pytest.raises(TypeError, match="Combine with"):
        bool(home.wins())


def test_shared_appearance_links_a_players_statistics():
    f = future(play_block(PTS, [10, 20]), play_block(REB, [2, 4, 6]))
    p = player("p")
    assert f.probability(p.plays()) == pytest.approx(0.8)
    # A player cannot score without appearing, so independence holds only given appearance.
    joint = f.probability((p.points >= 20) & (p.rebounds >= 4), assume="independent")
    assert joint == pytest.approx(0.8 * 0.5 * (2 / 3))
    playing = f.given(p.plays())
    assert playing.probability(p.points >= 20) == pytest.approx(0.5)
    assert playing.probability(p.rebounds >= 4) == pytest.approx(2 / 3)
    assert playing.provenance.counterfactual
    # Rebounds are forecast apart from points, so no model says how scoring changes them.
    scored = f.given(p.points >= 20)
    assert scored.probability(p.plays()) == 1 and scored.probability(p.points >= 10) == 1
    with pytest.raises(Unlinked, match="condition p.pts >= 20"):
        scored.probability(p.rebounds >= 4)
    with pytest.raises(Unlinked):
        scored.expected(p.rebounds)
    assert scored.quantities() == {
        "p.plays": "distribution",
        "p.pts": "distribution",
        "p.reb": "not related to the condition",
    }
    assert scored.forecast_id != f.given(p.points >= 20, assume="independent").forecast_id
    scored = f.given(p.points >= 20, assume="independent")
    assert scored.probability(p.plays()) == 1
    assert scored.probability(p.rebounds >= 4) == pytest.approx(2 / 3)
    with pytest.raises(ValueError, match="zero probability"):
        f.given(p.points >= 99)
    clash = future(play_block(PTS, [10]), play_block(REB, [2], chance=0.5))
    with pytest.raises(Unlinked, match="disagree"):
        clash.probability((p.points >= 1) & (p.rebounds >= 1), assume="independent")


def test_narrow_unsigned_draws_do_not_wrap_around():
    # The paths simulator returns unsigned 16-bit counts. Here the home side loses 98-101.
    wide = {HOME: np.array([98, 98]), AWAY: np.array([101, 101])}
    futures = [
        simulated({k: v.astype(kind) for k, v in wide.items()}, origin(), source="paths")
        for kind in (np.uint16, np.uint8, np.int64)
    ]
    for f in futures:
        assert f.expected(margin) == -3 and f.distribution(margin).mean == -3
        assert f.probability(margin > 0) == 0 and f.probability(margin < 0) == 1
        assert f.distribution(total).values.tolist() == [199]
        assert f.branches[0].blocks[0].columns[HOME].dtype == np.int64
    assert len({f.forecast_id for f in futures}) == 1
    flags = Block(
        {PLAYS: np.array([True, False]), PTS: np.array([7, 0], np.uint8)}, [0.5, 0.5], "x"
    )
    assert future(flags).expected(player("p").points - 10 * player("p").stat("plays")) == -1.5
    with pytest.raises(ValueError, match="signed integer range"):
        Block({HOME: np.array([2**63], np.uint64)}, [1.0], "huge")


def test_conditioning_never_assumes_independence_silently():
    winner = Block({RESULT: [-1, 1]}, [0.4, 0.6], "result model")
    f = future(winner, play_block(PTS, [10, 20]), play_block(REB, [2, 4, 6]))
    p = player("p")
    with pytest.raises(Unlinked):
        f.probability(home.wins() & (p.points >= 20))
    won = f.given(home.wins())
    assert won.probability(home.wins()) == 1
    # The same protection as the joint question: no silent product of separate forecasts.
    for ask in (won.probability, won.given):
        with pytest.raises(Unlinked, match="assume='independent'"):
            ask(p.points >= 20)
    for ask in (won.expected, won.distribution):
        with pytest.raises(Unlinked):
            ask(p.points)
    with pytest.raises(Unlinked):
        won.table(home.wins(), p.points >= 20)
    with pytest.raises(Unlinked):
        f.compare(won).expected(p.points)
    assert [name for name, _ in f.compare(won).movers()] == []
    assumed = f.given(home.wins(), assume="independent")
    assert assumed.probability(p.points >= 20) == f.probability(p.points >= 20)
    assert "assumed independent" in assumed.provenance.assumptions[-1]
    assert "assumed independent" not in won.provenance.assumptions[-1]
    # Appearance is part of every statistic's own forecast, so that link stays exact.
    playing = f.given(p.plays())
    assert playing.probability((p.points >= 20) & p.plays()) == pytest.approx(0.5)
    assert playing.probability(p.rebounds >= 4) == pytest.approx(2 / 3)
    with pytest.raises(Unlinked):
        playing.probability(home.wins())
    # A second condition keeps what the first one left unrelated.
    with pytest.raises(Unlinked):
        playing.given(p.points >= 20, assume="independent").probability(home.wins())
    both = f.given(home.wins() & (p.points >= 20), assume="independent")
    assert both.probability(p.rebounds >= 4) == pytest.approx(2 / 3)
    with pytest.raises(ValueError, match="assume accepts"):
        f.given(home.wins(), assume="linked")


def test_conditioning_and_mixtures_stay_consistent():
    f = future(scores())
    led = f.given(total >= 1)
    assert led.probability(home.wins()) == pytest.approx(0.5)
    assert led.probability(draw()) == pytest.approx(0.375)
    optimistic = future(Block({RESULT: [-1, 1]}, [0.2, 0.8], "a"))
    cautious = future(Block({RESULT: [-1, 1]}, [0.6, 0.4], "b"))
    mixed = Future.mix([(0.25, optimistic), (0.75, cautious)], origin())
    assert mixed.probability(home.wins()) == pytest.approx(0.5)
    assert mixed.given(home.wins()).probability(home.wins()) == 1
    assert mixed.distribution(result).probabilities.tolist() == pytest.approx([0.5, 0.5])
    assert len({f.forecast_id, led.forecast_id, mixed.forecast_id, optimistic.forecast_id}) == 4
    assert future(scores()).forecast_id == f.forecast_id


def test_point_estimates_and_missing_quantities_are_explicit():
    minutes = ("player", "p", "min")
    f = Future(
        [Branch(1.0, (scores(),), {minutes: 31.5})],
        origin(),
        absent={("player", "p", "pts"): "This model has no player scoring."},
    )
    p = player("p")
    assert f.expected(p.minutes) == f.estimate(p.minutes) == 31.5
    with pytest.raises(Unsupported, match="only a point estimate"):
        f.distribution(p.minutes)
    with pytest.raises(Unsupported, match="no player scoring"):
        f.probability(p.points >= 10)
    with pytest.raises(Unsupported):
        f.estimate(home.score)
    assert f.quantities()["p.min"] == "point estimate"
    assert f.quantities()["home.score"] == "distribution"
    assert f.reliability(home.wins())["scored"] == 0


def test_simulated_draws_answer_joint_questions_together():
    rng = np.random.default_rng(7)
    h, a = rng.poisson(110, 4000), rng.poisson(108, 4000)
    pts = rng.binomial(h, 0.25)
    f = simulated(
        {HOME: h, AWAY: a, RESULT: np.where(h >= a, 1, -1), PTS: pts},
        origin(sport="basketball"),
        source="simulator",
    )
    question = home.wins() & (player("p").points >= 28)
    assert f.probability(question) == pytest.approx(np.mean((h >= a) & (pts >= 28)))
    assert not f.distribution(total).exact
    assert f.quantities()["p.pts"] == "simulated distribution"
    big = Block.draws({PTS: np.arange(3000)}, "x"), Block.draws({REB: np.arange(3000)}, "y")
    assert 3000 * 3000 > LIMIT
    with pytest.raises(Unsupported, match="outcomes"):
        future(*big).distribution(player("p").points + player("p").rebounds, assume="independent")


def test_comparison_reports_what_moved():
    before = Future(
        [Branch(1.0, (scores(),), {("player", "p", "min"): 30.0, ("player", "q", "min"): 12.0})],
        origin(inputs={"lost_minutes": 0}),
    )
    shifted = Block(scores().columns, [0.3, 0.2, 0.3, 0.2], "score model")
    after = Future(
        [Branch(1.0, (shifted,), {("player", "p", "min"): 0.0, ("player", "q", "min"): 19.0})],
        origin(inputs={"lost_minutes": 30}, scenario={"unavailable": ["p"]}),
    )
    change = before.compare(after)
    assert change.probability(home.wins()).delta == pytest.approx(-0.2)
    assert change.expected(total).after == pytest.approx(0.2 + 0.6 + 0.4)
    assert [name for name, _ in change.movers(2, kind="min")] == ["p.min", "q.min"]
    assert change.inputs() == {"lost_minutes": (0, 30)}
    assert change.summary()["outcome"]["home"][2] == pytest.approx(-0.2)
    with pytest.raises(ValueError, match="different events"):
        before.compare(future(scores(), event_id="other"))


def test_invalid_blocks_and_branches():
    for weights in ([0.5, 0.6], [1.5, -0.5], [float("nan"), 1]):
        with pytest.raises(ValueError):
            Block({RESULT: [-1, 1]}, weights, "bad")
    with pytest.raises(ValueError):
        Block({RESULT: [1]}, [0.5, 0.5], "bad")
    with pytest.raises(ValueError):
        Block({}, [1.0], "bad")
    with pytest.raises(ValueError):
        Future([Branch(0.4, (scores(),))], origin())


def test_moments_are_parsed_per_sport():
    assert BASKETBALL.checkpoint("pregame").pregame
    assert BASKETBALL.checkpoint("4Q 02:00").elapsed == 48 * 60 - 120
    assert BASKETBALL.checkpoint("Q4 2:00") == BASKETBALL.checkpoint("4Q 02:00")
    assert BASKETBALL.checkpoint("4q 00:30").label == "4Q 00:30"
    assert BASKETBALL.checkpoint("halftime") == BASKETBALL.checkpoint("end 2Q")
    assert BASKETBALL.checkpoint("end of 3Q").label == "end 3Q"
    assert SOCCER.checkpoint("HT") == SOCCER.checkpoint("45'")
    assert SOCCER.checkpoint("60'").elapsed == 3600 and SOCCER.checkpoint("60'").label == "60'"
    assert SOCCER.draws and not BASKETBALL.draws
    assert SOCCER.concepts["opportunity"] == "attack"
    for sport, text in [(BASKETBALL, "5Q 01:00"), (BASKETBALL, "4Q 13:00"), (SOCCER, "120'")]:
        with pytest.raises(ValueError):
            sport.checkpoint(text)
    with pytest.raises(ValueError, match="unrecognized"):
        SOCCER.checkpoint("stoppage time")


def test_scorecard_matches_hand_calculation():
    card = Scorecard(bins=2)
    f = future(scores())
    card.add(f, {HOME: 1, AWAY: 0, RESULT: 1}, [home.wins(), draw(), result, total])
    card.add(f, {HOME: 1, AWAY: 1, RESULT: 0}, [home.wins(), draw(), result, total])
    card.add(f, {RESULT: 1}, [total])
    record = card.summary()["groups"]["soccer demo · test · pregame"]
    win = record["home win"]
    assert win["scored"] == 2 and win["brier"] == pytest.approx((0.36 + 0.16) / 2)
    assert win["log_loss"] == pytest.approx(-(np.log(0.4) + np.log(0.6)) / 2)
    assert win["calibration"] == [
        {"low": 0.0, "high": 0.5, "n": 2, "forecast": pytest.approx(0.4), "observed": 0.5}
    ]
    three = record["result"]
    # Classes away, draw, home with probabilities .1, .5, .4.
    assert three["half_brier"] == pytest.approx(
        (0.5 * (0.01 + 0.25 + 0.36) + 0.5 * (0.01 + 0.25 + 0.16)) / 2
    )
    assert three["rps"] == pytest.approx(((0.01 + 0.36) + (0.01 + 0.16)) / 2)
    assert card.unscored == 1 and card.track()["draw"]["scored"] == 2
    surprise = Scorecard()
    surprise.add(f, {HOME: 3, AWAY: 3, RESULT: 0}, [total])
    assert surprise.summary()["groups"]["soccer demo · test · pregame"]["total"] == {
        "kind": "quantity",
        "scored": 1,
        "log_loss": None,
        "zero_probability": 1,
        "outcomes": {"supplied": 1},
        "half_brier": pytest.approx(0.5 * (0.04 + 0.16 + 0.16 + 1)),
        "rps": pytest.approx(0.04 + 0.36 + 1),
    }
    # Outcomes are counted by origin, so caller-supplied grading stays distinguishable.
    assert card.summary()["outcomes"] == {"supplied": 3} and win["outcomes"] == {"supplied": 2}
    surprise.add(f, {HOME: 1, AWAY: 0, RESULT: 1}, [total], origin="released")
    assert surprise.summary()["outcomes"] == {"released": 1, "supplied": 1}
    assert surprise.track()["total"]["outcomes"] == {"released": 1, "supplied": 1}
    with pytest.raises(ValueError, match="released"):
        card.add(f, {RESULT: 1}, [home.wins()], origin="guessed")
    with pytest.raises(ValueError, match="scenario"):
        card.add(f.given(home.wins()), {RESULT: 1}, [home.wins()])


def test_report_is_self_contained_and_never_overwrites(tmp_path):
    card = Scorecard(bins=4)
    f = future(scores())
    card.add(f, {HOME: 1, AWAY: 0, RESULT: 1}, [home.wins(), result], group="<demo> & co")
    card.add(f, {HOME: 0, AWAY: 2, RESULT: -1}, [home.wins(), result], group="<demo> & co")
    page = render(card, title="Check <b>", note="two games")
    assert "&lt;demo&gt; &amp; co" in page and "<demo>" not in page and "Check &lt;b&gt;" in page
    assert page.count("<svg") == 1 and 'data-n="2"' in page and 'data-observed="50.0%"' in page
    assert "http" not in page
    assert "2 graded on outcomes supplied by the caller" in page and "released by" not in page
    path = save(card.summary(), tmp_path / "report.html", title="Check")
    assert path.read_text(encoding="utf-8").startswith("<!doctype html>")
    with pytest.raises(FileExistsError):
        save(card, path, title="Check")
