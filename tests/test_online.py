import json
import math

import pytest
from conftest import MIN, S, T, fact, schedule

from statseye import Deadline, Scope, timeline
from statseye.cli import main
from statseye.core import stamp
from statseye.duel import margin
from statseye.online import Key, Question, Resolution, evaluate
from statseye.strength import MODELS, Rules, Strength


def ask(event, t=0, scope=S):
    return Question(Key(scope, event, "winner"), T + t * MIN, ("A", "B"), {"nested": [1]})


def settle(q, t, y="A", rev=1):
    return Resolution(q.key, T + t * MIN, y, rev)


class Memo:
    def __init__(self):
        self.seen = []

    def predict(self, q):
        assert q.data == {"nested": [1]}
        q.data["nested"].clear()
        p = (1 + self.seen.count("A")) / (2 + len(self.seen))
        return {"one": [p, 1 - p]}

    def learn(self, f, r):
        assert f.question.key == r.key
        self.seen.append(r.outcome)


def run(rows, **kwargs):
    return evaluate(rows, Memo, models=["one"], version="1", **kwargs)


def test_time_groups_replay_corrections_and_retractions():
    a, b, c, d, e, f = (ask(k, i) for i, k in enumerate("abcdef"))
    rows = [
        a,
        b,
        settle(a, 1),
        c,
        settle(b, 2, "B"),
        settle(a, 3, "B", 2),
        d,
        settle(a, 4, None, 3),
        e,
        settle(a, 5, "A", 4),
        f,
    ]
    result = run(rows)
    assert result.rebuilds == 3
    assert [v.trained for v in result.forecasts.values()] == [0, 1, 2, 2, 1, 2]
    assert [v.probabilities["one"][0] for v in result.forecasts.values()] == pytest.approx(
        [0.5, 2 / 3, 0.5, 0.25, 1 / 3, 0.5]
    )
    prefix = run(rows, until=T + 2 * MIN)
    assert prefix.forecasts[b.key] == result.forecasts[b.key]
    assert prefix.report()["pending"] == 1
    assert run(rows, until=T + 4 * MIN).report()["withdrawn"] == 1
    assert run([a, settle(a, 1), b]).forecasts[b.key] == prefix.forecasts[b.key]
    with pytest.raises(TypeError):
        result.forecasts[b.key].probabilities["one"] = ()
    assert result.forecasts[a.key].question.data == {"nested": [1]}


def test_scope_and_same_tick_revisions():
    a = ask("g")
    b = ask("g", scope=Scope("hockey", "demo", "1"))
    c = ask("h", 1)
    low = settle(a, 1)
    high = settle(a, 1, "B", 2)
    left = run([a, b, low, c, high, high])
    right = run([b, a, high, low, c])
    assert left == right and left.rebuilds == 0
    assert left.forecasts[c.key].probabilities["one"][0] == pytest.approx(1 / 3)
    assert run([a, high, settle(a, 2)]).results[a.key] == high
    assert left.forecasts[a.key].forecast_id != left.forecasts[b.key].forecast_id


def test_invalid_streams():
    a, b = ask("a"), ask("b", 2)
    for rows in (
        [a, a],
        [b, a],
        [settle(a, 1)],
        [a, settle(a, 0)],
        [a, settle(a, 1, "oops")],
        [a, settle(a, 1), settle(a, 1, "B")],
        [a, settle(a, 1), settle(a, 2, "B")],
    ):
        with pytest.raises(ValueError):
            run(rows)
    with pytest.raises(ValueError):
        Question(a.key, T, ("a", "a"), {})
    with pytest.raises(ValueError):
        Question(a.key, T, ("a", "b"), {"x": float("nan")})
    assert run([]).report()["scores"]["one"]["log_loss"] is None


@pytest.mark.parametrize(
    "row",
    [
        [0.2, 0.3],
        {0.25, 0.75},
        [True, False],
        ["1", "0"],
        [-1.0, 2.0],
        [math.nan, 0.5],
        [0.3, 0.4, 0.3],
        [],
        None,
    ],
)
def test_probability_contract(row):
    class Bad:
        def predict(self, q):
            return {} if row is None else {"one": row}

    with pytest.raises(ValueError):
        evaluate([ask("x")], Bad, models=["one"], version="1")


def test_score_multiple_targets_ordering_abstention_and_zero():
    class Counts:
        def predict(self, q):
            return dict(
                model=[0.2, 0.5, 0.3], other=None if q.key.subject == "P2" else [1.0, 0.0, 0.0]
            )

        def learn(self, *args):
            pass

    q = Question(Key(S, "g", "rebounds", "P1"), T, ("0", "1", "2+"), {}, True)
    b = Question(Key(S, "g", "rebounds", "P2"), T, q.classes, {}, True)
    run1 = evaluate(
        [q, b, settle(q, 2, "1"), settle(b, 2, "0")], Counts, models=["model", "other"], version="1"
    )
    report = run1.report()
    assert report["paired"] == 1 and report["missing"] == {"model": 0, "other": 1}
    assert report["scores"]["model"]["rps"] == pytest.approx(0.2**2 + 0.3**2)
    assert report["scores"]["model"]["half_brier"] == pytest.approx(0.19)
    assert report["scores"]["other"]["log_loss"] is None
    assert report["scores"]["other"]["zero_probability"] == 1
    assert run1.report(select=lambda q: q.key.subject == "P2")["paired"] == 0


def test_snapshot_content_unchanged_by_future_imports(ledger):
    ledger.append([schedule(), fact(10)])

    def question():
        it = timeline(ledger.view(S), source="official", until=T + 30 * MIN, leads=[30 * MIN])
        return Question.from_deadline(
            next(v for v in it if isinstance(v, Deadline)), "race", ("a", "b", "c")
        )

    first = question()
    result = fact(75, kind="result", value={"winner": "a"})
    ledger.append([result])
    assert first == question()
    assert Resolution.from_result(result, "race", "a").at == T + 75 * MIN
    with pytest.raises(ValueError):
        Resolution.from_result(result, "race", None)
    with pytest.raises(ValueError):
        Question.from_deadline(
            Deadline(ledger.view(S).snapshot("game", T + 80 * MIN), MIN, 1), "race", first.classes
        )


def test_model_unknown_venue_fallback_and_season_reset():
    rules = Rules(10, 2, 0.3)
    model = Strength(rules)

    def game(scope):
        return Question(
            Key(scope, "a", "winner"),
            T,
            rules.classes,
            {"participants": ["h", "v"], "neutral": True},
            True,
        )

    q = game(S)
    result = Resolution(q.key, T + MIN, "home", 1, dict(margin=10))
    evaluate([q, result], lambda: model, models=MODELS, version="test")
    for scope, mean in [
        (S, 0.12),
        (Scope(S.sport, S.competition, "next"), 0.06),
        (Scope("other", "demo", "1"), 0),
    ]:
        p = model.predict(game(scope))
        assert p["history"] == p["scores"] == rules.probabilities(mean)
    with pytest.raises(ValueError):
        Rules(0)
    with pytest.raises(ValueError):
        model.predict(ask("wrong"))


def test_cli_ledger_delays_source_and_ties(ledger, capsys):
    def fixture(event, start):
        return fact(
            0,
            event_id=event,
            kind="schedule",
            value=dict(
                participants=["a", "b"], starts_at=stamp(T + start * MIN), status="scheduled"
            ),
        )

    ledger.append(
        [
            fixture("a", 60),
            fixture("b", 110),
            fixture("c", 120),
            fact(70, event_id="a", kind="result", source="other", value={"winner": "b"}),
            fact(
                90,
                event_id="a",
                kind="result",
                value={"points": {"a": 2, "b": 1}, "expected_margin": -1},
            ),
            fact(
                140,
                event_id="b",
                kind="result",
                value={"teams": {"a": {"pts": 2}, "b": {"pts": 2}}},
            ),
        ]
    )
    args = [
        "--db",
        str(ledger._db.execute("pragma database_list").fetchone()[2]),
        "duel-backtest",
        "--scope",
        S.sport,
        S.competition,
        S.season,
        "--source",
        "official",
        "--until",
        stamp(T + 160 * MIN),
        "--scale",
        "2",
        "--predictions",
    ]
    assert main(args) == 1
    assert "tie" in capsys.readouterr().err
    assert main([*args, "--draw-band", ".3", "--since", stamp(T + 80 * MIN)]) == 0
    b, c, summary = map(json.loads, capsys.readouterr().out.splitlines())
    assert b["trained"] == 0 and c["trained"] == 1
    assert c["probabilities"]["scores"][-1] > 0.5 * (1 - c["probabilities"]["scores"][1])
    assert c["probabilities"]["history"][0] > c["probabilities"]["history"][-1]
    assert summary["paired"] == 1 and summary["pending"] == 1
    assert margin({"winner": "b"}, ["a", "b"]) == -1
    for bad in ({"points": {"a": 1}}, {"winner": "x"}, {"points": {"a": 1, "b": 0}, "winner": "b"}):
        with pytest.raises(ValueError):
            margin(bad, ["a", "b"])


def test_unordered_models_and_schedule_reissue(ledger):
    from statseye.duel import stream

    with pytest.raises(ValueError):
        evaluate([], Memo, models={"one"}, version="test")

    def fixture(at, start, revision):
        return fact(
            at,
            kind="schedule",
            revision=revision,
            value={
                "participants": ["a", "b"],
                "starts_at": stamp(T + start * MIN),
                "status": "scheduled",
            },
        )

    ledger.append(
        [
            fixture(0, 60, 1),
            fixture(35, 120, 2),
            fact(130, kind="result", value={"winner": "a"}),
            fact(150, kind="result", revision=2, value={"winner": "b"}),
        ]
    )
    rules = Rules(1)
    result = evaluate(
        stream(ledger.view(S), "official", T + 160 * MIN, 30 * MIN, rules),
        lambda: Strength(rules),
        models=MODELS,
        version="test",
    )
    first, second = result.forecasts
    assert result.report()["pending"] == result.report()["paired"] == 1
    assert first not in result.results and result.results[second].outcome == "away"
    assert result.rebuilds == 1


def test_explicit_null_winner_is_a_draw():
    from statseye.duel import margin

    sides = ("a", "b")
    assert margin({"winner": None}, sides) == 0
    assert margin({"winner": None, "points": {"a": 2, "b": 2}}, sides) == 0
    with pytest.raises(ValueError):
        margin({"winner": None, "points": {"a": 2, "b": 1}}, sides)
