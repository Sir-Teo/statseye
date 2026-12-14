from datetime import UTC, datetime, timedelta

import pytest

from statseye import Ledger, Scope
from statseye.core import stamp
from statseye.prospective import Update, capture, check_input, decide, grade

S = Scope("football", "league", "2026")
T = datetime(2026, 12, 15, 18, tzinfo=UTC)
MIN = timedelta(minutes=1)
SRC = "official"
MODEL = "three-way"
P = {"home": 0.6, "away": 0.25, "draw": 0.15}


def save(db, at, *items):
    return capture(db, S, SRC, items, received=at, clock=lambda: at)


def schedule(at=T, event="a", status="scheduled"):
    return Update(event, "schedule", {"starts_at": stamp(at), "status": status})


def emit(db, at, *, event="a", predict=None, **kw):
    return decide(
        db,
        S,
        event,
        SRC,
        MODEL,
        predict or (lambda s: {"probabilities": P}),
        clock=lambda: at,
        state_id="one",
        **kw,
    )


def score(db, at=T, **kw):
    return grade(db.view(S), at, source=SRC, model=MODEL, **kw)


def test_atomic_feed_revisions_and_source_clock(ledger):
    db = ledger
    a = Update("a", "lineup", {"starter": "name"}, "team", T)
    b = Update("a", "lineup", None, "team")
    assert save(db, T, b).inserted == 0
    assert save(db, T, a).inserted == 1
    assert save(db, T + MIN, a).inserted == 0
    assert save(db, T + MIN, b).inserted == 1
    assert not list(db.view(S).at(T + MIN))
    assert save(db, T + 2 * MIN, a).inserted == 1
    pin = db.watermark
    with pytest.raises(ValueError, match="duplicate"):
        save(db, T + 3 * MIN, schedule(), a, a)
    with pytest.raises(ValueError, match="reserved"):
        save(db, T, Update("x", "prediction", {}))
    with pytest.raises(ValueError, match="regressing receipt"):
        save(db, T, b)
    with pytest.raises(ValueError, match="regressing publication"):
        save(db, T + 4 * MIN, Update("a", "lineup", {}, "team", T - MIN))
    with pytest.raises(ValueError, match="future publication"):
        save(db, T - MIN, Update("b", "x", {}, published=T))
    with pytest.raises(ValueError, match="receipt ahead"):
        capture(db, S, SRC, [a], received=T, clock=lambda: T - MIN)
    assert db.watermark == pin and db.verify() == 3


def test_timed_scoring_across_restart_and_corrections(tmp_path):
    path = tmp_path / "db"
    at = T - 33 * MIN
    quote = Update(
        "a",
        "price_quote",
        dict(
            market="moneyline",
            odds={"home": 2, "away": 3, "draw": 4},
            expires_at=stamp(T - 29 * MIN),
        ),
        "book",
        at,
    )
    with Ledger(path) as db:
        save(
            db,
            at,
            schedule(),
            quote,
            schedule(event="empty"),
            schedule(event="cancel", status="postponed"),
        )
        assert emit(db, at)
        assert not emit(db, at + MIN)
        save(db, at + MIN, Update("a", "availability", {"players": {}}))
        assert emit(db, at + MIN)
        assert not score(db, at + MIN)["pending"]
    with Ledger(path) as db:
        assert not emit(db, at + 2 * MIN)
        assert emit(db, T - 28 * MIN)
        assert score(db)["pending"] == ["a"]
        save(db, T + MIN, Update("a", "result", {"outcome": "draw"}), schedule(event="late"))
        assert not emit(db, T + MIN)
        view = db.view(S)
        row = score(db, T + MIN)
        assert row["scores"]["n"] == 1
        assert row["graded"][0]["prediction_revision"] == 2
        assert row["missed"] == ["empty"] and row["unknown_at_cutoff"] == ["late"]
        assert row["scores"]["brier"] == pytest.approx((0.6**2 + 0.25**2 + 0.85**2) / 2)
        assert list(row["matched"].values())[0]["model"] == row["scores"]
        save(db, T + 2 * MIN, Update("a", "result", {"outcome": "home"}))
        assert score(db, T + 3 * MIN)["scores"]["accuracy"] == 1
        assert grade(view, T + 3 * MIN, source=SRC, model=MODEL)["scores"]["accuracy"] == 0
        for f in view.changes(T, kind="prediction"):
            assert all(x.kind != "prediction" for x in check_input(db, f).facts)
        save(db, T + 4 * MIN, Update("a", "result", {"outcome": "unknown"}))
        with pytest.raises(ValueError, match="label"):
            score(db, T + 4 * MIN)
        with pytest.raises(ValueError):
            score(db, lead=0)


def test_moved_fixture_and_early_start(ledger):
    db = ledger
    at = T - 31 * MIN
    assert not emit(db, at)
    save(db, at, schedule())
    assert emit(db, at)
    save(db, T - 20 * MIN, schedule(T + 60 * MIN))
    assert score(db, T + 31 * MIN)["missed"] == ["a"]
    save(db, T, schedule(T + 60 * MIN, status="started"))
    save(db, T + MIN, schedule(T + 60 * MIN))
    assert not emit(db, T + 2 * MIN)
    save(db, T + MIN, schedule(T + 60 * MIN, event="b"), Update("b", "result", {"outcome": "draw"}))
    save(db, T + 2 * MIN, Update("b", "result", None))
    assert not emit(db, T + 3 * MIN, event="b")


def test_forecast_race_and_unsafe_outputs(ledger):
    at = T - 30 * MIN
    save(ledger, at, schedule())
    with pytest.raises(ValueError, match="probabilities"):
        emit(ledger, at, predict=lambda _: {"probabilities": {"a": 0.5, "b": 0.6}})

    def infer(_):
        save(ledger, at, Update("a", "lineup", {}))
        return {"probabilities": P}

    with pytest.raises(RuntimeError, match="changed"):
        emit(ledger, at, predict=infer)

    def run(end):
        return decide(
            ledger,
            S,
            "a",
            SRC,
            MODEL,
            lambda s: {"probabilities": P},
            clock=iter([at, end]).__next__,
            state_id="one",
        )

    assert not run(T)
    with pytest.raises(ValueError, match="clock"):
        run(at - MIN)
    assert not list(ledger.view(S).at(T, kind="prediction"))
    assert run(at + MIN)
    with pytest.raises(ValueError, match="regressed"):
        emit(ledger, at)


def test_stale_or_suspended_quote_not_scored(ledger):
    at = T - 35 * MIN
    quote = Update(
        "a",
        "price_quote",
        dict(
            market="moneyline", odds={"home": 2, "away": 3, "draw": 4}, expires_at=stamp(at + MIN)
        ),
        "book",
        at,
    )
    save(ledger, at, schedule(), quote)
    assert emit(ledger, at)
    assert emit(ledger, at + 2 * MIN)
    save(ledger, at + 3 * MIN, Update("a", "price_quote", None, "book"))
    assert emit(ledger, at + 3 * MIN)
    save(ledger, T, Update("a", "result", {"outcome": "home"}))
    assert not score(ledger)["matched"]


def test_renewals_moves_gaps_and_removals(ledger):
    from statseye.prospective import movements

    for i, price in [(0, 2), (1, 2), (2, 2.1), (6, 2.1)]:
        t = T + MIN * i
        save(
            ledger,
            t,
            Update(
                "a",
                "price_quote",
                {
                    "market": "moneyline",
                    "odds": {"home": price, "away": 1.95},
                    "expires_at": stamp(t + MIN * 2),
                },
                "book",
                t,
            ),
        )
    save(ledger, T + 7 * MIN, Update("a", "price_quote", None, "book"))
    latest = list(movements(ledger.view(S), "a", T + 8 * MIN))
    assert [f.revision for f in latest] == [1, 3, 4, 5]
    assert latest[-1].withdrawn
