"""Races behind the engine's own questions, replay and scorecard."""

import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("numpy")

import numpy as np

from statseye.engine import Engine, EventKey, Fields, Listing, Unsupported, entrant, field_sport

T = datetime(2025, 1, 1, tzinfo=UTC)
SKI = field_sport("alpine-skiing")
NAMES = [f"d{i}" for i in range(9)]


def season(many=45, seed=4):
    rng = random.Random(seed)
    fast = {n: 0.5 * (4 - i) for i, n in enumerate(NAMES)}
    for i in range(many):
        who = rng.sample(NAMES, 7)
        run = {n: fast[n] + rng.gauss(0, 1.3) for n in who if rng.random() > 0.12}
        places = {n: k + 1 for k, n in enumerate(sorted(run, key=run.get, reverse=True))}
        at = T + timedelta(days=7 * i)
        event = EventKey("alpine-skiing", "cup", "2025", f"r{i}")
        entries = {n: [f"team:{int(n[1:]) % 3}"] for n in who}
        yield Listing(event, at, entries, places, at + timedelta(hours=4))


@pytest.fixture(scope="module")
def cup():
    held = list(season())
    engine = Engine()
    engine.register("cup", SKI, [Fields(SKI, held)])
    return engine, held


def test_a_race_answers_what_the_filter_tells_and_what_takes_in_several(cup):
    engine, held = cup
    future = engine.event("cup", "r40").forecast("pregame")
    told, who = future.raw, list(held[40].entries)
    for n in who:
        assert future.probability(entrant(n).drops_out()) == pytest.approx(told.out[n], abs=0.025)
        # The filter shares out the little chance that nobody finishes.
        assert future.probability(entrant(n).wins()) == pytest.approx(told.win[n], abs=0.025)
        assert future.probability(entrant(n).top(3)) == pytest.approx(told.top(3)[n], abs=0.03)
    one, two = who[:2]
    ahead, behind = entrant(one).ahead_of(two), entrant(two).ahead_of(entrant(one))
    both = told.out[one] * told.out[two]
    assert future.probability(ahead) + future.probability(behind) == pytest.approx(
        1 - both, abs=0.01
    )
    assert future.probability(ahead) == pytest.approx(told.ahead(one, two) * (1 - both), abs=0.03)
    wins = [entrant(n).wins() for n in who]
    either = future.probability(wins[0] | wins[1])
    assert either == pytest.approx(future.probability(wins[0]) + future.probability(wins[1]))
    assert future.probability(wins[0] & wins[1]) == 0
    assert future.probability(entrant(one).wins() & behind) == 0
    assert 0 < future.estimate_probability(wins[0]).standard_error < 0.01
    places = future.distribution(entrant(one).place)
    assert places.values.min() == 1 and places.values.max() <= 8


def test_races_are_replayed_and_graded_like_games(cup):
    engine, held = cup
    assert [e.event_id for e in engine.events("cup")] == [f"r{i}" for i in range(10, 45)]
    questions = [entrant(n).wins() for n in NAMES] + [entrant("d0").ahead_of("d8")]
    card = engine.score("cup", questions)
    (tallies,) = card.summary()["groups"].values()
    assert tallies["win"]["scored"] == 35 * 7 and card.pending == 0
    assert tallies["win"]["observed_rate"] == pytest.approx(1 / 7, abs=0.01)
    assert tallies["win"]["brier"] < 1 / 7 * 6 / 7
    assert engine.event("cup", "r40").forecast("pregame").forecast_id == (
        engine.event("cup", "r40").forecast("pregame").forecast_id
    )


def test_a_late_first_nonfinish_only_enables_dropout_at_release():
    held = [
        replace(r, places={name: i for i, name in enumerate(r.entries, 1)}) for r in season(14)
    ]
    held[10] = replace(held[10], places=dict(list(held[10].places.items())[:-1]), ready=held[12].at)
    model = Fields(SKI, held)
    pre = SKI.checkpoint("pregame")
    waiting = model.forecast("r11", checkpoint=pre)
    released = model.forecast("r12", checkpoint=pre)
    assert waiting.provenance.references["released_results"] == 10
    assert released.provenance.references["released_results"] == 12
    assert all(p == 0 for p in waiting.raw.out.values())
    assert all(p > 0 for p in released.raw.out.values())
    assert waiting.provenance.references["settings"] != released.provenance.references["settings"]


def test_nothing_later_changes_what_was_told():
    held = list(season(30))
    turned = [replace(r, places={n: 9 - p for n, p in r.places.items()}) if i > 20 else r
              for i, r in enumerate(held)]  # fmt: skip
    told = [Fields(SKI, some).forecast("r20", checkpoint=SKI.checkpoint("pregame"))
            for some in (held, turned, held[:21])]  # fmt: skip
    assert len({f.forecast_id for f in told}) == 1
    assert told[0].provenance.references["released_results"] == 20


def test_ties_and_who_drops_out_have_their_places():
    held = list(season(12))
    last = held[-1]
    who = list(last.entries)
    held[-1] = replace(last, places={who[0]: 1, who[1]: 1, who[2]: 3})
    came = Fields(SKI, held).outcome("r11")
    assert [came["entrant", n, "place"] for n in who] == [1, 1, 3, 4, 4, 4, 4]
    assert [came["entrant", n, "out"] for n in who] == [0, 0, 0, 1, 1, 1, 1]


def test_what_cannot_be_told_is_refused(cup):
    engine, held = cup
    with pytest.raises(Unsupported, match="fewer than 10"):
        engine.event("cup", "r3").forecast("pregame")
    future = engine.event("cup", "r40").forecast("pregame")
    absent = next(n for n in NAMES if n not in held[40].entries)
    with pytest.raises(Unsupported, match="no forecast"):
        future.probability(entrant(absent).wins())
    with pytest.raises(ValueError, match="another one"):
        entrant("d1").ahead_of("d1")
    with pytest.raises(ValueError, match="one place or more"):
        entrant("d1").top(0)
    with pytest.raises(ValueError, match="did not take part"):
        replace(held[0], places={"nobody": 1})
    with pytest.raises(ValueError, match="twice"):
        Fields(SKI, [held[0], held[0]])
    ahead = replace(held[-1], places=None, ready=None)
    model = Fields(SKI, [*held[:-1], ahead])
    assert model.outcome("r44") is None and np.isfinite(model.forecast(
        "r44", checkpoint=SKI.checkpoint("pregame")).raw.mean).all()  # fmt: skip
