"""What the engine says each competition can be asked, checked against what it does."""

import json

import pytest

pytest.importorskip("numpy")
from test_engine_grammar import GAME, STEP, T, game
from test_engine_legal import Careless, scores, told
from test_engine_state import MARKS, Shop, facts, key, tables

from statseye.engine import (
    BASKETBALL,
    INTERFACE,
    Engine,
    Future,
    GameState,
    Unsupported,
    home,
    total,
)
from statseye.engine.adapters import _allow as allowed
from statseye.engine.future import Branch
from statseye.engine.rules import BASKETBALL_RULES

OTHER = "end 1Q"
"""A moment no model here forecasts from."""


class Holder(Careless):
    """A pregame model that also draws games, runs scenarios and holds released results."""

    name = "holder"
    interventions = frozenset({"unavailable"})

    def forecast(self, event, *, checkpoint, known, state, scenario, at):
        allowed(self, scenario)
        return self.future

    def outcome(self, event, at=None):
        return {"home_points": 101, "away_points": 99, "result": 1}


def answer(adapter="careless"):
    block = scores([(101, 99, 1.0), (95, 99, 1.0)])
    return Future([Branch(1.0, (block,))], told(GAME, adapter=adapter))


def shapes(shop):
    """Engines registered four ways, each with an event to ask about."""
    first, tonight = game(event=key("a0"), start=T - 40 * STEP), game()
    fed = shop.build(facts(first, tonight))
    bare = Engine()
    bare.register("nba", BASKETBALL, [tables()])
    stub = Engine()
    stub.register("nba", BASKETBALL, [Careless(BASKETBALL, "pregame", answer())])
    full = Engine()
    full.register(
        "nba",
        BASKETBALL,
        [Holder(BASKETBALL, "pregame", answer("holder")), tables()],
        view=shop.ledger().view(tonight[0].fact("feed").scope, mode="recorded"),
        source="feed",
    )
    read = shop.register(shop.ledger(), Careless(BASKETBALL, "pregame", answer()))
    return {"fed": fed, "bare": bare, "stub": stub, "full": full, "read": read}


def refused(call) -> bool:
    try:
        call()
    except Unsupported:
        return True
    return False


def test_the_record_is_plain_data_and_says_what_was_registered():
    with Shop() as shop:
        engines = shapes(shop)
        told_ = {name: engine.capabilities() for name, engine in engines.items()}
        for record in told_.values():
            assert json.loads(json.dumps(record)) == record and record["interface"] == INTERFACE
        fed = told_["fed"]["competitions"]["nba"]
        assert fed["sport"] == "basketball" and fed["format"] == {
            "unit": BASKETBALL.unit,
            "periods": [720, 720, 720, 720],
            "clock": True,
            "draws": False,
            "level": True,
        }
        assert fed["ledger"] == {
            "scope": ["basketball", "nba", "2027"],
            "mode": "recorded",
            "watermark": fed["ledger"]["watermark"],
            "schedule": "feed",
            "actions": "feed",
        }
        assert fed["adapters"] == [
            {
                "name": fed["adapters"][0]["name"],
                "capabilities": ["in_play", "learning", "actions"],
                "moments": list(MARKS),
                "interventions": [],
            }
        ]
        assert fed["moments"] == {
            m: {
                "model": fed["adapters"][0]["name"],
                "simulator": None,
                "listed": True,
                "score": "ledger",
                "scenarios": [],
            }
            for m in MARKS
        }
        assert fed["can"] == {
            "known": True,
            "actions": True,
            "history": True,
            "audit": True,
            "timing": True,
            "learn_from_actions": True,
            "results": ["actions"],
        }
        bare = told_["bare"]["competitions"]["nba"]
        assert bare["ledger"] is None and bare["can"]["results"] == []
        assert {m: row["score"] for m, row in bare["moments"].items()} == dict.fromkeys(
            MARKS, "supplied"
        )
        assert not any(row["listed"] for row in bare["moments"].values())
        stub = told_["stub"]["competitions"]["nba"]
        assert stub["moments"] == {
            "pregame": {
                "model": "careless",
                "simulator": "careless",
                "listed": True,
                "score": None,
                "scenarios": [],
            }
        }
        assert stub["adapters"][0]["capabilities"] == ["pregame", "simulation"]
        full = told_["full"]["competitions"]["nba"]
        assert list(full["moments"]) == ["pregame", *MARKS]
        assert full["moments"]["pregame"]["simulator"] == "holder"
        # Each moment names the changes its own model represents, not another's.
        assert full["moments"]["pregame"]["scenarios"] == ["unavailable"]
        assert full["moments"]["halftime"]["scenarios"] == []
        assert full["moments"]["halftime"]["model"] == full["adapters"][1]["name"]
        # Rules with a model that learns nothing from actions: read, and not taught.
        read = told_["read"]["competitions"]["nba"]["can"]
        assert read["actions"] and not read["learn_from_actions"]
        assert engines["read"].learned("nba") == {"games": 0, "skipped": {}}
        assert full["can"]["results"] == ["adapter"]
        assert not full["can"]["actions"] and full["can"]["known"]
        # One competition by name, every competition without, and an unknown one refused.
        two = Engine()
        two.register("b", BASKETBALL, [tables()])
        two.register("a", BASKETBALL, [tables()])
        assert list(two.capabilities()["competitions"]) == ["a", "b"]
        assert list(two.capabilities("b")["competitions"]) == ["b"]
        with pytest.raises(KeyError, match="unknown competition 'c'"):
            two.capabilities("c")


STATES = {"halftime": GameState(1440.0, 6, 5), "end 3Q": GameState(2160.0, 8, 7)}
END = game()[-1].available_at


def verify(name, engine):
    record = engine.capabilities("nba")["competitions"]["nba"]
    can, moments = record["can"], record["moments"]
    event = engine.event("nba", GAME)
    assert refused(lambda: event.known(as_of=END)) != can["known"], name
    assert refused(lambda: event.actions(as_of=END)) != can["actions"], name
    assert refused(lambda: event.state(as_of=END)) != can["actions"], name
    assert refused(lambda: engine.history("nba")) != can["history"], name
    assert refused(lambda: engine.audit("nba")) != can["audit"], name
    assert refused(lambda: engine.learned("nba")) != can["audit"], name
    assert refused(lambda: event.sighting("halftime", at=END)) != can["timing"], name
    if can["learn_from_actions"]:
        assert engine.learned("nba")["games"] == 2
    # No model forecasts from a moment the record does not list.
    assert OTHER not in moments
    assert refused(lambda: engine.events("nba", OTHER)), name
    assert refused(lambda: event.forecast(OTHER, state=GameState(720.0, 3, 3))), name

    def at_moment(moment, row):
        state = STATES.get(moment)
        at = END if state else None
        assert refused(lambda: engine.events("nba", moment, until=END)) != row["listed"]
        if row["score"] == "supplied":
            # Without a ledger the score has to be passed.
            assert refused(lambda: event.forecast(moment)), (name, moment)
        if row["score"] != "ledger":
            made = event.forecast(moment, state=state, at=at)
            assert made.provenance.adapter == row["model"], (name, moment)
            if moment in STATES or name == "full":
                # A change the model does not represent is refused, not ignored.
                for change in ("unavailable", "available"):
                    asked = event.scenario(**{change: ["p1"]})
                    did = refused(lambda asked=asked: asked.forecast(moment, state=state, at=at))
                    assert did != (change in row["scenarios"]), (name, moment, change)
            drawn = refused(lambda: event.simulate(moment, state=state, at=at, draws=64, seed=1))
            assert drawn != (row["simulator"] is not None), (name, moment)

    for moment, row in moments.items():
        at_moment(moment, row)
    return record


def test_the_engine_does_what_the_record_says_and_refuses_the_rest():
    with Shop() as shop:
        engines = shapes(shop)
        # The tables registered without a ledger are taught one finished game by hand.
        (learner,) = engines["bare"]._leagues["nba"].adapters
        learner.learn_game(BASKETBALL_RULES, game(event=key("a0"), start=T - 40 * STEP))
        records = {name: verify(name, engine) for name, engine in engines.items()}
        assert {name: bool(r["can"]["actions"]) for name, r in records.items()} == {
            "fed": True,
            "bare": False,
            "stub": False,
            "full": False,
            "read": True,
        }
        # From the ledger alone: the score, the forecast and the result to grade it.
        fed = engines["fed"]
        half = game()[8].available_at
        made = fed.event("nba", GAME).forecast("halftime", at=half)
        assert made.provenance.adapter == records["fed"]["moments"]["halftime"]["model"]
        card = fed.score("nba", [total], as_of="halftime", until=END)
        assert card.outcomes == {"released": 1} and card.pending == 0
        # An adapter's own results grade its forecasts, and its scenarios are named.
        full = engines["full"]
        assert full.score("nba", [home.wins()], as_of="pregame").outcomes == {"released": 1}
        # With no result on record, a forecast waits to be graded.
        waiting = engines["stub"].score("nba", [home.wins()], as_of="pregame")
        assert waiting.outcomes == {} and waiting.pending == 1
