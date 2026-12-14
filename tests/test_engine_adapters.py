import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")
import numpy as np
from test_forecasts import END, data, features, season

from statseye import Fact, Scope
from statseye.core import canonical, digest, stamp
from statseye.duel import stream
from statseye.engine import (
    BASKETBALL,
    FOOTBALL,
    RESULT,
    SOCCER,
    TENNIS,
    Ambiguous,
    Engine,
    EventKey,
    FinishLive,
    GameState,
    NBAPregame,
    OnlineOutcome,
    Scorecard,
    Unlinked,
    Unsupported,
    away,
    draw,
    home,
    margin,
    player,
    result,
    total,
)
from statseye.finish import Finish
from statseye.learn import evaluate as nba_metrics
from statseye.online import evaluate
from statseye.predict import compare, distribution, forecast, tails
from statseye.strength import MODELS, Rules, Strength

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def archive(ledger):
    for n in (2024, 2025, 2026):
        ledger.append(season(n))
    return ledger


def test_nba_pregame_matches_the_frozen_model(archive):
    model, blocks = data(archive)
    rows = features(archive)
    engine = Engine()
    engine.register("nba", BASKETBALL, [NBAPregame.from_frames(model, rows)])
    assert engine.events("nba") == [
        EventKey("basketball", "nba", "2026", str(i)) for i in range(16)
    ]
    assert engine.event("nba", "15", season=2026).event == engine.events("nba")[-1]
    with pytest.raises(Unsupported, match="season 2025"):
        engine.event("nba", "15", season="2025")
    for row, future in zip(rows, engine.replay("nba"), strict=True):
        direct = forecast(model, row)
        assert future.provenance.references["upstream_forecast_id"] == direct["forecast_id"]
        assert future.provenance.as_of == datetime.fromisoformat(row["cutoff"])
        assert future.probability(home.wins()) == direct["games"]["prior_prices"]["home_win"]
        assert future.raw == direct
        for name, pick in direct["players"].items():
            p = player(name)
            assert future.probability(p.plays()) == pytest.approx(pick["play"], abs=1e-12)
            assert future.estimate(p.minutes) == pick["expected"]["min"]
            if pick["play"]:
                odds = tails(distribution(model, "pts", pick["if_playing"]["pts"]), 11)
                playing = future.given(p.plays())
                assert playing.probability(p.points > 11) == pytest.approx(odds["over"])
                assert playing.probability(p.points == 11) == pytest.approx(odds["push"])
                assert future.probability(p.plays() & (p.points < 11)) == pytest.approx(
                    pick["play"] * odds["under"]
                )
    game = engine.event("nba", "15")
    assert game.checkpoints() == ["pregame"]
    future = game.forecast("pregame")
    assert future.provenance.checkpoint == "pregame T-30m"
    assert future.explain()["drivers"]["home win log odds"]["intercept"] == pytest.approx(
        forecast(model, rows[-1])["games"]["prior_prices"]["logit_intercept"]
    )
    with pytest.raises(Unsupported, match="winner, not the score"):
        future.distribution(total)
    with pytest.raises(Unlinked):
        future.probability(home.wins() & (player("a1").points >= 11))
    with pytest.raises(Unlinked):
        future.given(home.wins()).probability(player("a1").points >= 11)
    # The engine's Brier score equals the batch evaluation of the same model.
    actual = {str(i): {RESULT: 1 if i % 2 == 0 else -1} for i in range(16)}
    card = engine.score("nba", [home.wins()], outcomes=actual)
    scored = card.track()["home win"]
    reference = nba_metrics(model, blocks[-1])["game_models"]["prior_prices"]
    assert scored["scored"] == 16 and scored["brier"] == pytest.approx(reference["brier"])
    assert scored["log_loss"] == pytest.approx(reference["log_loss"])
    sports = Engine()
    sports.register("nba", BASKETBALL, [NBAPregame.from_frames(model, rows, game_model="sports")])
    assert (
        sports.event("nba", "15").forecast("pregame").probability(home.wins())
        == (forecast(model, rows[-1])["games"]["sports"]["home_win"])
    )
    with pytest.raises(ValueError):
        NBAPregame.from_frames(model, rows, game_model="closing")
    with pytest.raises(ValueError, match="more than one frame"):
        NBAPregame.from_frames(model, [rows[0], dict(rows[0])])


def test_nba_scenarios_match_compare_and_stay_counterfactual(archive):
    model, _ = data(archive)
    row = features(archive)[-1]
    engine = Engine()
    engine.register("nba", BASKETBALL, [NBAPregame.from_frames(model, [row])])
    game = engine.event("nba", "15")
    reference = compare(model, row, "a1", chance=0.25, prop=("a1", "pts", 11))
    baseline = game.forecast("pregame")
    plays = game.scenario(available=["a1"]).forecast("pregame")
    out = game.scenario(unavailable=["a1"]).forecast("pregame")
    mixed = game.scenario(play_probability={"a1": 0.25}).forecast("pregame")
    for name, future in (("baseline", baseline), ("plays", plays), ("out", out)):
        expected = reference[name]["games"]["prior_prices"]["home_win"]
        assert future.probability(home.wins()) == expected
        assert future.raw["players"] == reference[name]["players"]
        assert future.raw["rotation"] == reference[name]["rotation"]
    assert mixed.probability(home.wins()) == pytest.approx(
        reference["mixture"]["home_win"]["prior_prices"]
    )
    a1 = player("a1")
    joint = reference["mixture"]["prop"]["joint_with_playing"]
    assert mixed.probability(a1.plays()) == pytest.approx(0.25)
    assert mixed.probability(a1.plays() & (a1.points > 11)) == pytest.approx(joint["over"])
    assert mixed.expected(a1.minutes) == pytest.approx(reference["mixture"]["players"]["a1"]["min"])
    assert out.probability(a1.plays()) == 0 and out.expected(a1.points) == 0
    assert not baseline.provenance.counterfactual
    assert out.provenance.scenario["unavailable"] == ["a1"] and out.provenance.counterfactual
    assert len({baseline.forecast_id, plays.forecast_id, out.forecast_id, mixed.forecast_id}) == 4
    change = baseline.compare(out)
    assert change.probability(home.wins()).after == out.probability(home.wins())
    assert change.movers(1, kind="min")[0][0] == "a1.min"
    assert "lost_minutes" in change.inputs()
    with pytest.raises(ValueError, match="scenario"):
        Scorecard().add(out, {RESULT: 1}, [home.wins()])
    with pytest.raises(Unsupported, match="minutes_limit"):
        game.scenario(minutes_limit={"a1": 20}).forecast("pregame")
    with pytest.raises(ValueError):
        game.scenario(unavailable=["a1"], available=["a1"])
    with pytest.raises(ValueError):
        game.scenario(unavailable=["a1"]).scenario(available=["a2"])
    with pytest.raises(ValueError):
        game.scenario(unavailable=["nobody"]).forecast("pregame")


def test_nba_time_travel_never_uses_later_information(archive):
    model, _ = data(archive)
    stored = features(archive)
    pinned = NBAPregame.from_ledger(archive, model, until=END, watermark=archive.watermark)
    engine = Engine()
    engine.register("nba", BASKETBALL, [pinned])
    game = engine.event("nba", "12")
    cutoff = datetime.fromisoformat(stored[12]["cutoff"])
    before = game.forecast("pregame")
    assert before.provenance.references["feature_id"] == stored[12]["feature_id"]
    assert game.forecast(cutoff).forecast_id == before.forecast_id
    assert game.forecast(stamp(cutoff + timedelta(days=30))).forecast_id == before.forecast_id
    with pytest.raises(Unsupported, match="after that time"):
        game.forecast(cutoff - timedelta(seconds=1))
    with pytest.raises(Unsupported, match="halftime"):
        game.forecast("halftime")
    # A correction received after earlier decisions leaves those forecasts unchanged.
    event = next(f for f in season(2026) if f.kind == "result")
    revised = event.to_dict()
    revised["value"]["teams"]["a"]["plus_minus"] = 99
    revised.update(received_at="2026-01-12T23:30:00Z", revision=2)
    archive.append([Fact.from_dict(revised)])
    assert game.forecast("pregame").forecast_id == before.forecast_id
    fresh = Engine()
    fresh.register("nba", BASKETBALL, [NBAPregame.from_ledger(archive, model, until=END)])
    # The identifier covers content, so an unrelated later import does not change it.
    assert fresh.event("nba", "11").forecast("pregame").forecast_id == (
        engine.event("nba", "11").forecast("pregame").forecast_id
    )
    assert fresh.event("nba", "11").forecast("pregame").provenance.references["watermark"] == 4
    assert fresh.event("nba", "12").forecast("pregame").forecast_id != before.forecast_id
    with pytest.raises(Unsupported, match="no eligible pregame decision"):
        fresh.event("nba", "missing").forecast("pregame")
    scoped = EventKey("basketball", "nba", "2026", "11")
    assert fresh.event("nba", scoped).forecast("pregame").provenance.event == scoped
    with pytest.raises(Unsupported, match="no eligible pregame decision"):
        fresh.event("nba", scoped._replace(season="2025")).forecast("pregame")


LEAGUE = Scope("soccer", "demo", "2026")
KICKOFF = datetime(2026, 2, 1, 15, tzinfo=UTC)
RULES = Rules(1.65, 0.3, 0.325)
LEAD = timedelta(minutes=30)
FINALS = [(2, 0), (1, 1), (0, 3), (2, 1), (0, 0), (1, 2), (3, 1), (1, 1)]


def soccer_fact(event, kind, at, value, revision=1, **kw):
    return Fact(
        scope=LEAGUE,
        event_id=event,
        source="league",
        kind=kind,
        revision=revision,
        received_at=at,
        value=value,
        **kw,
    )


def fixtures():
    clubs = ["ajax", "boca", "celtic", "derby"]
    for i, (h, a) in enumerate(FINALS):
        tip = KICKOFF + timedelta(days=7 * i)
        sides = [clubs[i % 4], clubs[(i + 1 + i // 4) % 4]]
        event = f"m{i}"
        yield soccer_fact(
            event,
            "schedule",
            tip - timedelta(days=3),
            {"status": "scheduled", "starts_at": stamp(tip), "participants": sides},
        )
        half = (min(h, 1), 0)
        for n, (elapsed, score, minutes) in enumerate(
            [(1200, (0, 0), 21), (2700, half, 47), (3000, half, 67), (3900, (h, a), 82)], 1
        ):
            yield soccer_fact(
                event,
                "game_state",
                tip + timedelta(minutes=minutes),
                {"elapsed": elapsed, "score": dict(zip(sides, score, strict=True))},
                revision=n,
            )
        yield soccer_fact(
            event,
            "result",
            tip + timedelta(hours=2),
            {"points": dict(zip(sides, (h, a), strict=True))},
            effective_at=tip,
        )


@pytest.fixture
def league(ledger):
    ledger.append(fixtures())
    return ledger


def soccer_engine(db, finish=None, until=None):
    view = db.view(LEAGUE)
    until = until or KICKOFF + timedelta(days=80)
    ratings = OnlineOutcome.from_ledger(
        SOCCER, [view], source="league", lead=LEAD, rules=RULES, until=until
    )
    engine = Engine()
    adapters = [ratings] + ([finish] if finish else [])
    engine.register("demo", SOCCER, adapters, view=view, source="league")
    return engine, ratings


def test_soccer_ratings_match_the_shared_replay(league):
    engine, ratings = soccer_engine(league)
    view = league.view(LEAGUE)
    until = KICKOFF + timedelta(days=80)
    direct = evaluate(
        stream(view, "league", until, LEAD, RULES),
        lambda: Strength(RULES),
        models=MODELS,
        version=ratings.version,
    )
    assert len(direct.forecasts) == len(FINALS)
    for issued in direct.forecasts.values():
        future = engine.event("demo", issued.question.key.event).forecast("pregame")
        assert future.provenance.references["upstream_forecast_id"] == issued.forecast_id
        assert future.provenance.as_of == issued.question.at
        away_p, draw_p, home_p = issued.probabilities["scores"]
        assert future.outcome() == {"away": away_p, "draw": draw_p, "home": home_p}
        assert future.provenance.home == issued.question.data["participants"][0]
    card = engine.score("demo", [result, home.wins(), draw()])
    report = direct.report()["scores"]["scores"]
    three = card.track()["result"]
    assert three["scored"] == 8 and card.pending == 0
    assert three["log_loss"] == pytest.approx(report["log_loss"], abs=1e-12)
    assert three["half_brier"] == pytest.approx(report["half_brier"], abs=1e-12)
    assert three["rps"] == pytest.approx(report["rps"], abs=1e-12)
    assert card.track()["draw"]["observed_rate"] == 3 / 8
    future = engine.event("demo", "m7").forecast("pregame")
    for question in (total >= 2, player("x").goals >= 1):
        with pytest.raises(Unsupported):
            future.probability(question)
    with pytest.raises(Unsupported, match="no scenarios"):
        engine.event("demo", "m7").scenario(unavailable=["x"]).forecast("pregame")
    # Results still pending at the pin are not scored, and never reach the model.
    early, _ = soccer_engine(league, until=KICKOFF + timedelta(days=21, hours=1))
    first = early.score("demo", [result])
    assert first.track()["result"]["scored"] == 3 and first.pending == 1
    for event in early.events("demo"):
        assert early.event("demo", event).forecast("pregame").forecast_id == (
            engine.event("demo", event).forecast("pregame").forecast_id
        )
    with pytest.raises(Unsupported):
        early.event("demo", "m7").forecast("pregame")


def test_known_shows_only_what_was_visible(league):
    engine, _ = soccer_engine(league)
    game = engine.event("demo", "m3")
    tip = KICKOFF + timedelta(days=21)
    before = game.known(tip - timedelta(minutes=30))
    assert before.state is None and before.participants == ("derby", "ajax")
    assert [f.kind for f in before.facts()] == ["schedule"]
    live = game.known(tip + timedelta(minutes=50))
    assert (live.state.elapsed, live.state.home, live.state.away) == (2700, 1, 0)
    assert not live.facts("result") and live.snapshot_id != before.snapshot_id
    done = game.known(stamp(tip + timedelta(hours=3)))
    assert done.latest("result") == {"points": {"derby": 2, "ajax": 1}}
    assert done.state.elapsed == 3900
    bare = Engine()
    bare.register("demo", SOCCER, [FinishLive(SOCCER, {"halftime": Finish(6, 2)})])
    with pytest.raises(Unsupported, match="without a ledger view"):
        bare.event("demo", "m3").known()
    with pytest.raises(ValueError):
        bare.register("demo", SOCCER, [FinishLive(SOCCER, {"halftime": Finish(6, 2)})])
    with pytest.raises(ValueError):
        bare.register("other", SOCCER, [], view=None)
    with pytest.raises(KeyError):
        bare.event("nowhere", "m3")


def second_halves(model):
    lead = np.array([min(h, 1) for h, _ in FINALS[:6]])
    first = np.array([h - min(h, 1) for h, _ in FINALS[:6]])
    second = np.array([a for _, a in FINALS[:6]])
    for moment in model.checkpoints():
        model.learn(moment, lead, first, second, released=KICKOFF + timedelta(days=41))
    return lead, first, second


def test_halftime_forecast_reads_the_score_from_the_feed(league):
    finish = FinishLive(SOCCER, {"halftime": Finish(6, 2, reflect=False), "60'": Finish(6, 2)})
    second_halves(finish)
    engine, _ = soccer_engine(league, finish)
    game = engine.event("demo", "m6")
    assert game.checkpoints() == ["pregame", "halftime", "60'"]
    tip = KICKOFF + timedelta(days=42)
    future = game.forecast("halftime")
    assert future.provenance.as_of == tip + timedelta(minutes=47)
    assert future.provenance.horizon == "regulation"
    assert future.provenance.inputs == {"elapsed": 2700.0, "home": 1, "away": 0}
    reference = Finish(6, 2, reflect=False)
    reference.update(*second_halves(FinishLive(SOCCER, {"halftime": Finish(6, 2, reflect=False)})))
    assert future.provenance.references["released_games"] == 6
    assert future.provenance.references["released_through"] == stamp(KICKOFF + timedelta(days=41))
    table = reference.joint([1], conditional=False)[0]
    added_home, added_away = np.indices(table.shape)
    assert future.probability(home.wins()) == pytest.approx(
        table[1 + added_home > added_away].sum()
    )
    assert future.probability(draw()) == pytest.approx(table[1 + added_home == added_away].sum())
    assert future.probability(home.wins() & (total >= 3)) == pytest.approx(
        table[(1 + added_home > added_away) & (1 + added_home + added_away >= 3)].sum()
    )
    assert future.distribution(home.goals).values.min() == 1
    assert future.expected(margin) == pytest.approx((table * (1 + added_home - added_away)).sum())
    # Soccer pools across leads by default. Grouping by lead is an explicit choice.
    grouped = FinishLive(SOCCER, {"halftime": Finish(6, 2, reflect=False)}, conditional=True)
    second_halves(grouped)
    state = GameState(2700.0, 1, 0)
    assert grouped.forecast("m6", checkpoint=SOCCER.checkpoint("HT"), state=state).probability(
        home.wins()
    ) != pytest.approx(future.probability(home.wins()))
    # A timestamp selects the latest moment the feed had confirmed by then.
    assert game.forecast(tip + timedelta(minutes=46)).provenance.checkpoint == "pregame"
    assert game.forecast(tip + timedelta(minutes=47)).forecast_id == future.forecast_id
    assert game.forecast(tip + timedelta(minutes=81)).forecast_id == future.forecast_id
    hour = game.forecast(tip + timedelta(minutes=82))
    assert hour.provenance.checkpoint == "60'"
    assert hour.provenance.inputs == {"elapsed": 3600.0, "home": 1, "away": 0}
    assert hour.provenance.as_of == tip + timedelta(minutes=82)
    with pytest.raises(Unsupported, match="by that time"):
        game.forecast(tip - timedelta(days=2))
    with pytest.raises(Unsupported, match="not shown"):
        engine.event("demo", "m9").forecast("halftime")
    with pytest.raises(ValueError, match="named moment"):
        game.forecast(tip, state=state)
    # Later feed updates cannot change a forecast issued from an earlier moment.
    league.append(
        [
            soccer_fact(
                "m6",
                "game_state",
                tip + timedelta(minutes=95),
                {"elapsed": 2700, "score": {"celtic": 0, "boca": 4}},
                revision=9,
            )
        ]
    )
    later, _ = soccer_engine(league, finish)
    assert later.event("demo", "m6").forecast(tip + timedelta(minutes=50)).forecast_id == (
        future.forecast_id
    )


def test_basketball_finish_needs_an_overtime_rule():
    rng = np.random.default_rng(3)
    lead = rng.integers(-6, 7, 400)
    first, second = rng.poisson(4, 400), rng.poisson(4, 400)
    clock = BASKETBALL.checkpoint("4Q 02:00")
    state = GameState(clock.elapsed, 101, 99)

    def build(**kw):
        model = FinishLive(BASKETBALL, {"4Q 02:00": Finish(20, 6)}, **kw)
        model.learn("4q 02:00", lead, first, second, released=KICKOFF)
        return model

    engine = Engine()
    engine.register("nba", BASKETBALL, [build()])
    game = engine.event("nba", "g1")
    future = game.forecast("4Q 02:00", state=state)
    assert future.provenance.as_of is None
    assert "no timestamp" in future.provenance.assumptions[-1]
    timed = game.forecast("4Q 02:00", state=state, at=KICKOFF)
    assert timed.provenance.as_of == KICKOFF
    assert timed.probability(margin > 0) == future.probability(margin > 0)
    with pytest.raises(Unsupported, match="no released games"):
        game.forecast("4Q 02:00", state=state, at=KICKOFF - timedelta(seconds=1))
    with pytest.raises(ValueError, match="named moment"):
        game.forecast(KICKOFF, at=KICKOFF)
    with pytest.raises(Unsupported, match="overtime"):
        future.probability(home.wins())
    reference = Finish(20, 6)
    reference.update(lead, first, second)
    table = reference.joint([2])[0]
    a, b = np.indices(table.shape)
    ahead, level = table[2 + a > b].sum(), table[2 + a == b].sum()
    assert future.probability(margin > 0) == pytest.approx(ahead)
    assert future.probability(margin == 0) == pytest.approx(level)
    assert future.distribution(total).values.min() >= 200
    decided = build(tie_break=0.5).forecast("g1", checkpoint=clock, state=state)
    assert decided.probability(home.wins()) == pytest.approx(ahead + 0.5 * level)
    assert decided.probability(home.wins() & (margin == 0)) == pytest.approx(0.5 * level)
    assert decided.probability(away.wins()) == pytest.approx(1 - ahead - 0.5 * level)
    pooled = build(conditional=False).forecast("g1", checkpoint=clock, state=state)
    assert pooled.probability(margin > 0) != pytest.approx(ahead)
    with pytest.raises(Unsupported, match="Pass state"):
        game.forecast("4Q 02:00")
    with pytest.raises(Unsupported, match="Supported"):
        game.forecast("4Q 01:00", state=GameState(2820.0, 101, 99))
    with pytest.raises(ValueError, match="requested moment"):
        game.forecast("4Q 02:00", state=GameState(100.0, 101, 99))
    for bad in (dict(tie_break=2), dict(tie_break=-0.1)):
        with pytest.raises(ValueError):
            build(**bad)
    with pytest.raises(ValueError):
        FinishLive(SOCCER, {"halftime": Finish(6, 2)}, tie_break=0.5)
    with pytest.raises(ValueError):
        FinishLive(SOCCER, {"pregame": Finish(6, 2)})
    with pytest.raises(ValueError):
        GameState(-1.0, 0, 0)


MODELS_DIR = ROOT / ".data" / "models"


def release(model, index):
    """Release one finished match to the halftime table when its result arrived."""
    h, a = FINALS[index]
    half = min(h, 1)
    model.learn(
        "halftime", [half], [h - half], [a], released=KICKOFF + timedelta(days=7 * index, hours=2)
    )


def test_later_results_never_change_an_earlier_in_play_forecast(league):
    finish = FinishLive(SOCCER, {"halftime": Finish(6, 2, reflect=False)})
    for i in range(3):
        release(finish, i)
    engine, _ = soccer_engine(league, finish)
    game = engine.event("demo", "m3")
    when = KICKOFF + timedelta(days=21, minutes=50)
    first = game.forecast(when)
    assert first.provenance.checkpoint == "halftime"
    assert first.provenance.references["released_games"] == 3
    # Results arriving in any order, including the match's own, leave the forecast as issued.
    for i in (6, 3, 5, 4):
        release(finish, i)
    again = game.forecast(when)
    assert again.forecast_id == first.forecast_id
    assert again.outcome() == first.outcome()
    assert game.forecast("halftime").forecast_id == first.forecast_id
    reference = Finish(6, 2, reflect=False)
    for h, a in FINALS[:3]:
        reference.update([min(h, 1)], [h - min(h, 1)], [a])
    table = reference.joint([1], conditional=False)[0]
    added_home, added_away = np.indices(table.shape)
    assert first.probability(home.wins()) == pytest.approx(table[1 + added_home > added_away].sum())
    # A later match does see them, and a result released exactly at a cutoff counts.
    later = engine.event("demo", "m7").forecast("halftime")
    assert later.provenance.references["released_games"] == 7
    assert later.provenance.models != first.provenance.models
    edge = FinishLive(SOCCER, {"halftime": Finish(6, 2, reflect=False)})
    cutoff = first.provenance.as_of
    state = GameState(2700.0, 1, 0)
    edge.learn("halftime", [0], [1], [0], released=cutoff)
    edge.learn("halftime", [0], [0], [2], released=cutoff + timedelta(seconds=1))
    moment = SOCCER.checkpoint("halftime")
    seen = edge.forecast("m3", checkpoint=moment, state=state, at=cutoff)
    assert seen.provenance.references["released_games"] == 1
    only = Finish(6, 2, reflect=False)
    only.update([0], [1], [0])
    assert seen.probability(home.wins()) == pytest.approx(
        only.joint([1], conditional=False)[0][1 + added_home > added_away].sum()
    )
    with pytest.raises(Unsupported, match="no released games"):
        edge.forecast("m3", checkpoint=moment, state=state, at=cutoff - timedelta(seconds=1))
    # A rejected release leaves no trace.
    with pytest.raises(ValueError):
        edge.learn("halftime", [0], [99], [0], released=cutoff)
    assert edge.forecast("m3", checkpoint=moment, state=state).provenance.references == {
        "released_games": 2,
        "released_through": stamp(cutoff + timedelta(seconds=1)),
    }
    # The whole season replays walk-forward from the feed with one call.
    for i in (0, 1, 2, 7):
        release(edge, i)
    replayed = Engine()
    replayed.register("demo", SOCCER, [edge], view=league.view(LEAGUE), source="league")
    futures = list(replayed.replay("demo", as_of="halftime"))
    assert [f.provenance.event_id for f in futures] == ["m1", "m2", "m3", "m4", "m5", "m6", "m7"]
    assert [f.provenance.references["released_games"] for f in futures] == [1, 2, 4, 5, 5, 5, 5]
    assert replayed.events("demo", "halftime", until=KICKOFF + timedelta(days=14)) == [
        EventKey("soccer", "demo", "2026", "m1")
    ]
    actual = {f"m{i}": {RESULT: int(np.sign(h - a))} for i, (h, a) in enumerate(FINALS)}
    card = replayed.score("demo", [result], outcomes=actual, as_of="halftime")
    assert card.track()["result"]["scored"] == 7 and card.pending == 0
    for call in (replayed.replay, replayed.events):
        with pytest.raises(Unsupported, match="Supported: \\['halftime'\\]"):
            call("demo")
    bare = Engine()
    bare.register("demo", SOCCER, [edge])
    with pytest.raises(Unsupported, match="no ledger feed"):
        bare.replay("demo", as_of="halftime")


def test_a_reused_event_id_stays_within_its_season(ledger):
    scopes = [Scope("soccer", "demo", season) for season in ("2025", "2026")]
    finals = {"2025": (3, 0), "2026": (0, 3)}
    for n, scope in enumerate(scopes):
        tip = KICKOFF + timedelta(days=365 * n)
        base = dict(scope=scope, event_id="m0", source="league", revision=1)
        points = dict(zip(["ajax", "boca"], finals[scope.season], strict=True))
        ledger.append(
            [
                Fact(
                    **base,
                    kind="schedule",
                    received_at=tip - timedelta(days=3),
                    value={
                        "status": "scheduled",
                        "starts_at": stamp(tip),
                        "participants": ["ajax", "boca"],
                    },
                ),
                Fact(
                    **base,
                    kind="result",
                    received_at=tip + timedelta(hours=2),
                    effective_at=tip,
                    value={"points": points},
                ),
            ]
        )
    views = [ledger.view(scope) for scope in scopes]
    ratings = OnlineOutcome.from_ledger(
        SOCCER, views, source="league", lead=LEAD, rules=RULES, until=KICKOFF + timedelta(days=800)
    )
    engine = Engine()
    engine.register("demo", SOCCER, [ratings], view=views[1], source="league")
    old, new = (EventKey("soccer", "demo", season, "m0") for season in ("2025", "2026"))
    assert engine.events("demo") == [old, new]
    assert engine.events("demo", until=KICKOFF) == [old]
    with pytest.raises(Ambiguous, match="demo 2025 m0, demo 2026 m0"):
        engine.event("demo", "m0").forecast("pregame")
    first = engine.event("demo", "m0", season="2025").forecast("pregame")
    second = engine.event("demo", new).forecast("pregame")
    assert (first.provenance.event, second.provenance.event) == (old, new)
    assert first.forecast_id != second.forecast_id
    # The first season's home win had moved the ratings by the second meeting.
    assert second.probability(home.wins()) > first.probability(home.wins())
    assert ratings.outcome(old) == {RESULT: 1} and ratings.outcome(new) == {RESULT: -1}
    with pytest.raises(Ambiguous):
        ratings.outcome("m0")
    with pytest.raises(ValueError, match="different events"):
        first.compare(second)
    # Each forecast is graded against its own season's result.
    card = engine.score("demo", [home.wins()])
    record = card.track()["home win"]
    assert record["scored"] == 2 and record["observed_rate"] == 0.5
    expected = (
        (1 - first.probability(home.wins())) ** 2 + second.probability(home.wins()) ** 2
    ) / 2
    assert record["brier"] == pytest.approx(expected)
    keyed = engine.score("demo", [home.wins()], outcomes={old: {RESULT: 1}, new: {RESULT: -1}})
    assert keyed.track()["home win"]["brier"] == pytest.approx(expected)
    with pytest.raises(Ambiguous, match="Key its outcomes by EventKey"):
        engine.score("demo", [home.wins()], outcomes={"m0": {RESULT: 1}})
    with pytest.raises(Ambiguous, match="more than once"):
        engine.score("demo", [home.wins()], events=[old, old])
    one = engine.score("demo", [home.wins()], outcomes={"m0": {RESULT: 1}}, events=[old])
    assert one.track()["home win"]["scored"] == 1
    # The ledger view covers one season. The other season's pregame forecast still works.
    assert engine.event("demo", new).known(KICKOFF + timedelta(days=366)).latest("result")
    with pytest.raises(Unsupported, match="covers demo 2026"):
        engine.event("demo", old).known()
    assert engine.event("demo", old).forecast(KICKOFF).forecast_id == first.forecast_id
    with pytest.raises(ValueError, match="disagrees"):
        engine.event("demo", old, season="2026")


def test_a_bounded_scorecard_sees_only_results_released_by_then(league):
    engine, ratings = soccer_engine(league)
    kickoff = KICKOFF + timedelta(days=21)
    # The fourth match kicks off at the bound. Its result arrives two hours later.
    bounded = engine.score("demo", [result], until=kickoff)
    assert bounded.track()["result"]["scored"] == 3 and bounded.pending == 1
    early, _ = soccer_engine(league, until=kickoff)
    assert bounded.summary() == early.score("demo", [result]).summary()
    after = engine.score("demo", [result], until=kickoff + timedelta(hours=2))
    assert after.track()["result"]["scored"] == 4 and after.pending == 0
    # A correction is applied only from the time it arrived.
    first = EventKey("soccer", "demo", "2026", "m0")
    revised = KICKOFF + timedelta(days=30)
    league.append(
        [
            soccer_fact(
                "m0",
                "result",
                revised,
                {"points": {"ajax": 0, "boca": 1}},
                revision=2,
                effective_at=KICKOFF,
            )
        ]
    )
    corrected, ratings = soccer_engine(league)
    assert ratings.outcome(first) == {RESULT: -1}
    assert ratings.outcome(first, revised) == {RESULT: -1}
    assert ratings.outcome(first, revised - timedelta(seconds=1)) == {RESULT: 1}
    assert ratings.outcome(first, KICKOFF + timedelta(hours=1)) is None
    then = corrected.score("demo", [home.wins()], until=kickoff)
    assert then.track()["home win"]["observed_rate"] == 1 / 3
    assert corrected.score("demo", [home.wins()]).track()["home win"]["observed_rate"] == 2 / 8
    # Without the release history, a result corrected after the bound stays pending.
    bare = OnlineOutcome(SOCCER, ratings.run, model="scores", name="x", version=ratings.version)
    assert bare.outcome(first) == {RESULT: -1} and bare.outcome(first, kickoff) is None
    assert bare.outcome("m1", kickoff) == ratings.outcome("m1", kickoff) == {RESULT: 0}


def test_a_rescheduled_game_keeps_its_earlier_decision(league):
    tip = KICKOFF + timedelta(days=56)
    moved = tip + timedelta(days=1)
    sides = ["ajax", "boca"]

    def schedule(at, starts, revision):
        value = {"status": "scheduled", "starts_at": stamp(starts), "participants": sides}
        return soccer_fact("m8", "schedule", at, value, revision=revision)

    league.append(
        [
            schedule(tip - timedelta(days=3), tip, 1),
            # Moved a day, ten minutes before the original start and after its decision.
            schedule(tip - timedelta(minutes=10), moved, 2),
            soccer_fact(
                "m8",
                "result",
                moved + timedelta(hours=2),
                {"points": {"ajax": 1, "boca": 0}},
                effective_at=moved,
            ),
        ]
    )
    engine, ratings = soccer_engine(league)
    event = EventKey("soccer", "demo", "2026", "m8")
    game = engine.event("demo", event)
    original = game.forecast(tip)
    final = game.forecast("pregame")
    assert original.provenance.as_of == tip - LEAD and final.provenance.as_of == moved - LEAD
    assert original.provenance.references["target"].endswith("-r1")
    assert final.provenance.references["target"].endswith("-r2")
    # A replay bounded between the two decisions holds the first one.
    assert engine.events("demo")[-1] == event and engine.events("demo", until=tip)[-1] == event
    assert event not in engine.events("demo", until=tip - LEAD - timedelta(seconds=1))
    replayed = list(engine.replay("demo", until=tip))
    assert len(replayed) == 9 and replayed[-1].forecast_id == original.forecast_id
    assert list(engine.replay("demo"))[-1].forecast_id == final.forecast_id
    # The first decision was for a start that moved, so it is never graded.
    between = engine.score("demo", [result], until=moved - timedelta(hours=1))
    assert between.track()["result"]["scored"] == 8 and between.pending == 1
    assert ratings.outcome(event, moved - timedelta(hours=1)) is None
    # The second decision is graded once its own result arrives.
    assert ratings.outcome(event, moved + timedelta(hours=1)) is None
    assert ratings.outcome(event, moved + timedelta(hours=2)) == {RESULT: 1}
    full = engine.score("demo", [result])
    assert full.track()["result"]["scored"] == 9 and full.pending == 0


def test_a_withdrawn_scoreboard_is_forgotten(league):
    tip = KICKOFF + timedelta(days=70)
    sides = ["ajax", "boca"]

    def state(minutes, value, revision, **kw):
        return soccer_fact(
            "w", "game_state", tip + timedelta(minutes=minutes), value, revision, **kw
        )

    league.append(
        [
            soccer_fact(
                "w",
                "schedule",
                tip - timedelta(days=3),
                {"status": "scheduled", "starts_at": stamp(tip), "participants": sides},
            ),
            state(47, {"elapsed": 2700, "score": {"ajax": 2, "boca": 0}}, 1),
            state(50, None, 2, withdrawn=True),
            state(82, {"elapsed": 3900, "score": {"ajax": 0, "boca": 1}}, 3),
        ]
    )
    finish = FinishLive(SOCCER, {"halftime": Finish(6, 2), "60'": Finish(6, 2)})
    second_halves(finish)
    engine = Engine()
    engine.register("demo", SOCCER, [finish], view=league.view(LEAGUE), source="league")
    game = engine.event("demo", "w")
    # Before the withdrawal the halftime forecast stood on what the feed showed then.
    issued = game.forecast("halftime", at=tip + timedelta(minutes=48))
    assert issued.provenance.inputs == {"elapsed": 2700.0, "home": 2, "away": 0}
    assert issued.provenance.as_of == tip + timedelta(minutes=47)
    # Afterwards the ledger shows no scoreboard and the engine holds none either.
    assert game.known(tip + timedelta(minutes=55)).state is None
    for call in (
        lambda: game.forecast("halftime", at=tip + timedelta(minutes=55)),
        lambda: game.forecast("halftime"),
        lambda: game.forecast("60'"),
    ):
        with pytest.raises(Unsupported, match="not shown"):
            call()
    assert "w" not in [e.event_id for e in engine.events("demo", "halftime")]
    assert "w" in [
        e.event_id for e in engine.events("demo", "halftime", until=tip + timedelta(minutes=48))
    ]
    # A fresh report after the withdrawal starts a new decision from its own scores.
    league.append(
        [
            state(84, None, 4, withdrawn=True),
            state(85, {"elapsed": 2400, "score": {"ajax": 0, "boca": 0}}, 5),
            state(86, {"elapsed": 3900, "score": {"ajax": 0, "boca": 1}}, 6),
        ]
    )
    later = Engine()
    later.register("demo", SOCCER, [finish], view=league.view(LEAGUE), source="league")
    renewed = later.event("demo", "w").forecast("60'")
    assert renewed.provenance.inputs == {"elapsed": 3600.0, "home": 0, "away": 0}
    assert renewed.provenance.as_of == tip + timedelta(minutes=86)
    pinned = later.event("demo", "w").forecast("halftime", at=tip + timedelta(minutes=48))
    assert pinned.forecast_id == issued.forecast_id
    # A withdrawn schedule removes the sides the scores were read against.
    league.append(
        [
            soccer_fact("w", "schedule", tip + timedelta(minutes=90), None, 2, withdrawn=True),
            state(91, {"elapsed": 3900, "score": {"ajax": 0, "boca": 1}}, 7),
        ]
    )
    gone = Engine()
    gone.register("demo", SOCCER, [finish], view=league.view(LEAGUE), source="league")
    with pytest.raises(Unsupported, match="not shown"):
        gone.event("demo", "w").forecast("60'")
    # One malformed update hides that event from a replay and is reported when asked for.
    league.append(
        [
            soccer_fact(
                "bad",
                "schedule",
                tip,
                {"status": "scheduled", "starts_at": stamp(tip), "participants": sides},
            )
        ]
    )
    league.append([soccer_fact("bad", "game_state", tip + timedelta(minutes=5), {"elapsed": 60})])
    broken = Engine()
    broken.register("demo", SOCCER, [finish], view=league.view(LEAGUE), source="league")
    assert "bad" not in [e.event_id for e in broken.events("demo", "halftime")]
    with pytest.raises(ValueError, match="one score per scheduled participant"):
        broken.event("demo", "bad").forecast("halftime")


@pytest.mark.skipif(not (MODELS_DIR / "feature.json").exists(), reason="local NBA artifacts")
def test_saved_nba_example_reproduces_through_the_engine():
    model = json.loads((MODELS_DIR / "nba-2026.json").read_text())
    frame = json.loads((MODELS_DIR / "feature.json").read_text())
    saved = json.loads((MODELS_DIR / "scenario.json").read_text())
    engine = Engine()
    engine.register("nba", BASKETBALL, [NBAPregame.from_frames(model, [frame])])
    game = engine.event("nba", frame["event_id"])
    star = saved["player"]
    cases = {
        "baseline": game.forecast("pregame"),
        "plays": game.scenario(available=[star]).forecast("pregame"),
        "out": game.scenario(unavailable=[star]).forecast("pregame"),
    }
    for name, future in cases.items():
        assert future.raw["feature_id"] == saved[name]["feature_id"]
        assert future.raw["players"] == saved[name]["players"]
        assert future.probability(home.wins()) == saved[name]["games"]["prior_prices"]["home_win"]
    # Documented in docs/forecast.md: Denver 84.1% with Jokic, 76.5% without.
    assert round(cases["plays"].probability(away.wins()), 3) == 0.841
    assert round(cases["out"].probability(away.wins()), 3) == 0.765
    half = game.scenario(play_probability={star: 0.5}).forecast("pregame")
    assert round(half.probability(away.wins()), 3) == 0.803


@pytest.mark.skipif(
    not (ROOT / ".data" / "universal" / "soccer").is_dir() or not (ROOT / ".data" / "nba").is_dir(),
    reason="local cross-sport archives",
)
def test_saved_cross_sport_benchmark_reproduces_through_the_engine():
    from research.universal.data import FIRST, NBA, NFL, load
    from research.universal.data import RULES as PINNED
    from research.universal.data import SOCCER as LEAGUES

    saved = json.loads((ROOT / "research" / "universal" / "bench.json").read_text())
    records = load()
    engine = Engine()
    card = Scorecard()
    sports = {NBA: BASKETBALL, NFL: FOOTBALL, **dict.fromkeys(LEAGUES, SOCCER)}
    for name in (*LEAGUES, NBA, NFL):
        rules = PINNED[name]
        rows = [v for g in records[name] for v in (g.question(), g.result())]
        adapter = OnlineOutcome.replayed(
            sports[name],
            sorted(rows, key=lambda r: r.at),
            lambda rules=rules: Strength(rules),
            models=MODELS,
            version="w20-" + digest(canonical(asdict(rules))),
            model="scores",
            name="strength-v1",
        )
        engine.register(name, adapter.sport, [adapter])
        issued = [
            engine.event(name, f.question.key.event)
            .forecast("pregame")
            .provenance.references["upstream_forecast_id"]
            for f in adapter.run.forecasts.values()
        ]
        assert digest(canonical(issued)) == saved["audit"][name]["forecast_hash"]
        engine.score(
            name,
            [result],
            select=lambda f, first=FIRST[name]: int(f.provenance.season) >= first,
            group="soccer" if name in LEAGUES else name,
            card=card,
        )
    assert engine.event(NFL, "2025_01_ARI_NO").forecast("pregame").provenance.sport == (
        "american-football"
    )
    for group in ("soccer", NBA, NFL):
        mine = card.track(group)["result"]
        theirs = saved["results"][group]["all"]
        assert mine["scored"] == theirs["n"]
        np.testing.assert_allclose(
            [mine["log_loss"], mine["half_brier"], mine["rps"]],
            theirs["scores"]["scores"],
            rtol=0,
            atol=1e-10,
        )


@pytest.mark.skipif(
    not (ROOT / ".data" / "universal" / "atp_matches_2026.csv").exists(),
    reason="local tennis archive",
)
def test_saved_tennis_benchmark_reproduces_through_the_engine():
    from research.universal.tour import RULE, TOURS, read

    saved = json.loads((ROOT / "research" / "universal" / "tennis.json").read_text())
    engine = Engine()
    for tour in TOURS:
        rows = read(tour)
        stream = sorted((v for q, r, *_ in rows for v in (q, r)), key=lambda item: item.at)
        adapter = OnlineOutcome.replayed(
            TENNIS,
            stream,
            lambda: Strength(RULE),
            models=MODELS,
            version="tour-base-" + tour,
            model="scores",
            name="strength-v1",
        )
        engine.register(tour, TENNIS, [adapter])
        card = engine.score(tour, [result], select=lambda f: f.provenance.season == "2026")
        mine, theirs = card.track()["result"], saved["reports"][tour]["all"]
        assert mine["scored"] == theirs["n"]
        # Walkovers have no result, so they stay pending.
        assert card.pending == saved["reports"][tour]["audit"]["walkovers"]
        np.testing.assert_allclose(
            [mine["log_loss"], mine["half_brier"]],
            theirs["scores"]["scores"][:2],
            rtol=0,
            atol=1e-10,
        )
        match = rows[-1][0]
        future = engine.event(tour, match.key.event).forecast("pregame")
        assert future.provenance.sport == "tennis" and future.provenance.competition == tour
        assert future.provenance.home == match.data["participants"][0]
        assert future.probability(draw()) == 0
        with pytest.raises(ValueError, match="tennis has no game clock"):
            engine.event(tour, match.key.event).forecast("halftime")
