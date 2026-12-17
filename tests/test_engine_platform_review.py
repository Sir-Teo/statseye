"""The nine cases of the review of 48e24b3, kept as they were given.

Each failed there. All data is synthetic, and no source, connection,
permit or decision is used.
"""

from dataclasses import replace
from datetime import timedelta

import pytest
from test_engine_season_service import NOW, Supply, made
from test_engine_season_timeline import GAME, Night
from test_engine_season_timeline import SCOPE as NIGHT_SCOPE
from test_engine_study import LATER, SCOPE, Clock, entered, gates, whole_case

from statseye import Ledger
from statseye.core import Fact
from statseye.engine import study
from statseye.engine.future import Unsupported
from statseye.engine.grammar import Action
from statseye.engine.intake import Intake
from statseye.engine.season.ask import World, ask, demo
from statseye.engine.season.service import Service, Turned


def test_poll_with_nonzero_duration(tmp_path):
    night = Night(tmp_path, night=False)
    start = night.first.starts
    clock = Turned(start)

    class Local:
        name, asks = "temporary", False

        def poll(self, now):
            if now == start:
                clock.sleep(1)
                rows = [
                    Action(night.event, 1, "period_start", period=1, key="a"),
                    Action(
                        night.event, 2, "score", period=1, clock=700, side="home", points=2, key="b"
                    ),
                ]
                Intake(night.plays, NIGHT_SCOPE, "espn").take(GAME, rows, received=clock())
                return 2
            return 0

    try:
        with Service(
            tmp_path / "run",
            lambda store: night.projector(store=store),
            supply=Local(),
            clock=clock,
        ) as service:
            service.turn()
            clock.sleep(15)
            service.turn()
            assert len(night.records.read(clock()).actions(GAME)[0]) == 2
            assert GAME in service.projector.projections[-1].record["live"]
    finally:
        night.close()


def test_retry_deadline_survives_restart(tmp_path):
    src = Supply(asks=False)
    src.bad = True
    with made(tmp_path, src) as s:
        s.turn()
        assert s.pace.wait == 10
    with made(tmp_path, src, start=NOW + timedelta(seconds=1)) as s:
        s.turn()
    assert src.polls == [NOW]


def test_intervention_cannot_silently_drop_condition():
    future = demo(draws=2000).future
    fixed = future.given(future.wins_fixture("game-07-1", "alder-bay"))
    try:
        result = ask(
            World(future=fixed), "chance of beats(alder-bay, game-07-1) if game-07-2 = corran"
        )
    except (ValueError, Unsupported):
        return
    assert result.value == 1


@pytest.fixture(scope="module")
def games():
    view, units, truth = study.invented()
    data = study.Dataset.build("g", view, units, [study.wins_before(0)])
    yield view, units, truth, data
    view.ledger.close()


def copy_of(view, edit):
    db = Ledger(":memory:")
    db.append(
        [
            edit(f) if f.kind == "result" else Fact.from_dict(f.to_dict())
            for f in view.changes(LATER)
        ],
        provenance={"simulated": True},
    )
    return db.view(SCOPE)


def score(f, transform):
    return Fact(
        scope=SCOPE,
        event_id=f.event_id,
        kind="result",
        revision=1,
        source=f.source,
        value={"score": {k: transform(x) for k, x in f.data["score"].items()}},
        received_at=f.received_at,
    )


def test_pregame_feature_cannot_include_own_result(games, tmp_path):
    v, units, truth, _ = games
    first = units[0]

    def early(f):
        if f.event_id != first.event:
            return Fact.from_dict(f.to_dict())
        return Fact(
            scope=SCOPE,
            event_id=f.event_id,
            kind="result",
            revision=1,
            source=f.source,
            value=f.data,
            received_at=first.cutoff - timedelta(minutes=1),
        )

    bad = copy_of(v, early)
    try:
        data = study.Dataset.build("g", bad, units, [study.wins_before(0, least=1)])
        if data.rows[0][0].value is None or data.late():
            return
        reg = study.Register(tmp_path, clock=Clock())
        entered(reg, data, truth)
        found = reg.open("s", bad)
        safe = first.event not in found.body["outcomes"] or not gates(reg, "s", data)["time"].passed
    except (ValueError, Unsupported):
        return
    finally:
        bad.ledger.close()
    assert safe, data.rows[0][0]


def test_digest_covers_fact_contents_even_if_winners_are_unchanged(games):
    v, units, _, data = games
    scaled = copy_of(v, lambda f: score(f, lambda x: x * 2))
    try:
        other = study.Dataset.build("g", scaled, units, [study.wins_before(0)])
        assert [x[0].value for x in data.rows] == [x[0].value for x in other.rows]
        assert data.id != other.id
    finally:
        scaled.ledger.close()


def test_interrupted_open_is_bound_to_original_evidence(games, tmp_path, monkeypatch):
    view, units, truth, data = games
    other = copy_of(view, lambda f: score(f, lambda x: 200 - x))
    try:
        reg = study.Register(tmp_path, clock=Clock())
        entered(reg, data, truth)

        def interrupted(*args):
            raise KeyboardInterrupt

        with monkeypatch.context() as mp:
            mp.setattr(study, "_worked_out", interrupted)
            with pytest.raises(KeyboardInterrupt):
                reg.open("s", view)
        original = study.Register(tmp_path / "reference", clock=Clock())
        entered(original, data, truth)
        intended = original.open("s", view)
        resumed = study.Register(tmp_path, clock=Clock(LATER + timedelta(days=1)))
        try:
            result = resumed.open("s", other)
        except (ValueError, Unsupported):
            return
        assert result.id == intended.id, (result.verdict, intended.verdict)
    finally:
        other.ledger.close()


@pytest.mark.parametrize("fault", ["unrelated primary", "other intervals", "late forecasts"])
def test_coherence_evidence_belongs_to_study(games, tmp_path, fault):
    v, _, truth, data = games
    reg = study.Register(tmp_path, clock=Clock())
    entered(reg, data, truth)
    found = reg.open("s", v)
    case = whole_case(data, truth, found)
    assert gates(reg, "s", data, case=case)["coherence"].passed
    if fault == "unrelated primary":
        case = replace(
            case,
            rows=tuple(
                r._replace(question="other side wins", chance=1 - r.chance, happened=not r.happened)
                if not r.both
                else r
                for r in case.rows
            ),
        )
    elif fault == "other intervals":
        case = replace(case, spans=tuple(s._replace(unit="other-" + s.unit) for s in case.spans))
    else:
        case = replace(case, rows=tuple(r._replace(issued=r.begins) for r in case.rows))
    check = gates(reg, "s", data, case=case)["coherence"]
    assert not check.passed, check.why
