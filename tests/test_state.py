from datetime import timedelta

import pytest
from conftest import MIN, S, T, fact, schedule
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye import Deadline, Scope, Snapshot, timeline
from statseye.state import EventFold, update_rating


def result(game, at, time, rev=1, score=1):
    return fact(
        at,
        event_id=game,
        revision=rev,
        kind="result",
        effective_at=T + time * MIN,
        withdrawn=score is None,
        value={"margin": score} if score is not None else None,
    )


def fold():
    def apply(state, event):
        update_rating(state, ("a", "b"), event.result.data["margin"], rate=0.2, home_bonus=0)

    return EventFold(S, "official", dict, apply, version="tennis-v1", context=["court"])


def test_revision_and_late_metadata():
    f = fold()
    f.accept(result("b", 2, 2))
    _, one = f.read(T + 2 * MIN)
    f.accept(result("a", 3, 1))
    state, two = f.read(T + 3 * MIN)
    assert state["a"] == pytest.approx(0.32)
    assert one != two
    f.accept(result("a", 4, 1, rev=2, score=2))
    corrected, three = f.read(T + 4 * MIN)
    assert corrected["a"] == pytest.approx(0.44)
    f.accept(fact(5, event_id="a", kind="court"))
    same, four = f.read(T + 5 * MIN)
    assert same == corrected and four != three
    f.accept(result("a", 6, 1, rev=3, score=None))
    f.accept(result("a", 7, 1, rev=1))
    assert f.read(T + 7 * MIN)[1] == one


def test_clock_guards():
    f = fold()
    f.accept(result("game", 2, 2))
    with pytest.raises(ValueError, match="conflicting"):
        f.accept(result("game", 2, 2, score=7))
    with pytest.raises(ValueError, match="backwards"):
        f.read(T)
    other = Scope("tennis", "cup", "2026")
    with pytest.raises(ValueError, match="mixed"):
        f.accept(fact(3, scope=other))
    for s, msg in ((S, "own result"), (other, "mixed")):
        deadline = Deadline(Snapshot(s, "game", T + 3 * MIN, "recorded", 1, ()), MIN, 1)
        with pytest.raises(ValueError, match=msg):
            list(f.decisions([deadline]))


def test_error_resets_partial_mutations():
    def change(state, item):
        state.append(item.result.event_id)
        if item.result.data["margin"] < 0:
            raise ValueError("unusable")

    f = EventFold(S, "official", list, change, version="demo")
    f.accept(result("a", 1, 1))
    f.accept(result("b", 2, 2, score=-1))
    with pytest.raises(ValueError, match="unusable"):
        f.read(T + 2 * MIN)
    f.accept(result("b", 3, 2, rev=2, score=3))
    assert f.read(T + 3 * MIN)[0] == ["a", "b"]


def test_warmup_and_scope_filter(ledger):
    ledger.append(
        [schedule(), result("a", 5, 1), fact(6, source="other", event_id="b", kind="result")]
    )
    stream = timeline(ledger.view(S), source="official", until=T + timedelta(days=1), leads=[MIN])
    [(deadline, state, _)] = list(fold().decisions(stream))
    assert deadline.lead == MIN and state == {"a": 0.2, "b": -0.2}


@given(
    st.lists(
        st.tuples(
            st.sampled_from("abcde"), st.integers(0, 5), st.one_of(st.none(), st.integers(-10, 10))
        ),
        min_size=1,
        max_size=50,
    )
)
@settings(max_examples=80, deadline=None)
def test_fold_matches_rebuild_after_every_change(updates):
    live = {}
    f = fold()
    for n, (key, order, margin) in enumerate(updates, 10):
        event = result(key, n, order, rev=n, score=margin)
        live[key] = event
        f.accept(event)
        x = 0
        for current in sorted(live.values(), key=lambda r: (r.effective_at, r.event_id)):
            if not current.withdrawn:
                x += 0.2 * (current.data["margin"] - 2 * x)
        state, _ = f.read(T + n * MIN)
        assert state.get("a", 0) == pytest.approx(x)
        assert state.get("b", 0) == pytest.approx(-x)
