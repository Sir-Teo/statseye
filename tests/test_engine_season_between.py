"""Two people's chances of one thing: what each is shown to hold is the view they were shown, with the
numbers they took and of the question they answered, both are weighed over the same seasons, and
nothing of it is anybody's who did not say so."""

import json
import re
from math import sqrt
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from test_engine_season_current import night
from test_engine_season_edition import _script
from test_engine_season_predictions import (
    SOCCER,
    STUBS,
    TABLE,
    A,
    B,
    C,
    D,
    app,
    figures,
    pick,
    watched,
)

from statseye.engine.future import Unsupported
from statseye.engine.season import beliefs
from statseye.engine.season import between as module
from statseye.engine.season.__main__ import main
from statseye.engine.season.ask import World, event
from statseye.engine.season.beliefs import (
    DESPITE,
    LEAST,
    ONCE,
    SOON,
    YOURS,
    _as_is,
    _Cells,
    _reaches,
    _stands,
    _took,
    _View,
    _weighed,
    believe,
)
from statseye.engine.season.between import between, said
from statseye.engine.season.predictions import _Asker
from statseye.engine.season.server import respond

__all__ = ["app", "night", "watched"]  # Used by name, as fixtures.

TITLE = f"champion({C})"
LEAGUE = f"finishes({B}, champion)"


def view(d, key):
    return next(v for v in d["views"] if v["key"] == key)


# The two, and what each holds.


def test_the_same_chance_for_different_reasons_is_told_from_the_same_one(app):
    """Both say 45%. One has the run likelier, the other the title without it."""
    s = pick(app, SOCCER, draws=4000)
    d = between(
        app, s, LEAGUE, {"chance": "45%", "holds": SOON}, {"chance": "45%", "holds": DESPITE}
    )
    assert d["apart"] == "reasons" and d["chances"]["overlap"] and d["chances"]["by"] == 0
    alone = believe(app, s, LEAGUE, "45%")
    for who, key in (("one", SOON), ("two", DESPITE)):
        p = d["people"][who]
        assert p["view"] == view(alone, key) and p["seasons"] == alone["seasons"]
        assert p["reason"] == alone["built_on"] and (p["taken"], p["sure"]) == (0.45, None)
        assert p["from"] == {"chance": "you", "reason": "suggested", "view": "suggested"}
    rows = {r["event"]: r for r in d["tests"]["rows"]}
    for r in alone["tests"]["rows"]:  # The same two views, so the same is said of every result.
        got = rows[r["event"]]
        assert got["views"] == {"one": r["views"][SOON], "two": r["views"][DESPITE]}
        assert (got["gap"], got["gap_error"], got["tells"]) == (
            r["gap"],
            r["gap_error"],
            r["tells"],
        )
        for w in ("yes", "no"):
            for mine, theirs in (("engine", "engine"), ("one", SOON), ("two", DESPITE)):
                assert got["then"][w][mine] == pytest.approx(r["then"][w][theirs])
    assert d["tests"]["first"] == alone["tests"]["first"]
    assert d["widest"] == max(rows, key=lambda k: abs(rows[k]["gap"]))
    assert d["thing"] == alone["thing"] and d["now"] == alone["now"]


def test_two_who_hold_the_same_agree(app):
    s = pick(app, SOCCER, draws=4000)
    for one, two in (({"chance": "45%", "holds": SOON}, {"chance": "0.45", "holds": SOON}),
                     ({"chance": "45%"}, {"chance": "40% to 45%", "holds": LEAST}),
                     ({"chance": "22%"}, {"chance": "22%"})):  # fmt: skip
        if two["chance"].startswith("40"):
            one = {"chance": "40%"}
        d = between(app, s, LEAGUE, one, two)
        assert d["apart"] == "same" and d["chances"]["overlap"] and d["widest"] is None
        assert d["tests"]["first"] is None and not d["tests"]["any"]
        assert all(r["gap"] == 0 and not r["clear"] for r in d["tests"]["rows"])
        assert all(not r["clear"] for r in d["also"]["own"] + d["also"]["others"])


def test_two_chances_apart_may_have_no_result_to_show_it(app):
    """Nothing said of why moves every result to come a little: far too little to tell 24% from 23%,
    though the difference is clear of sampling error."""
    s = pick(app, SOCCER, draws=4000)
    d = between(app, s, LEAGUE, {"chance": "24%"}, {"chance": "23%"})
    assert not d["chances"]["overlap"] and d["chances"]["by"] == pytest.approx(0.01)
    assert d["tests"]["any"] and d["widest"] is None and d["apart"] == "chances"
    # Nor is the same chance for much the same reason two reasons.
    one = {"chance": "45%", "holds": YOURS, "because": f"beats({B}, next)", "sure": "70%"}
    d = between(app, s, LEAGUE, one, one | {"sure": "72%"})
    assert d["apart"] == "same" and d["tests"]["any"] and d["tests"]["first"] is None
    d = between(app, s, LEAGUE, one, one | {"sure": "80%"})
    assert (
        d["apart"] == "reasons" and d["widest"] == f"beats({B}, next)" and not d["tests"]["first"]
    )
    # Where there is no result to look at, none is said to show anything.
    for two, apart in (("20%", "chances"), ("60%", "same")):
        d = between(app, s, f"beats({B}, next)", {"chance": "60%"}, {"chance": two})
        assert d["tests"]["why"] and d["apart"] == apart and d["widest"] is None
    d = between(app, s, LEAGUE, {"chance": "60%", "holds": SOON}, {"chance": "10%"})
    assert d["apart"] == "both" and d["tests"]["first"]


@pytest.mark.parametrize(("one", "two", "at"), [
    ("30% to 45%", "40% to 60%", (0.40, 0.40)), ("30% to 40%", "40%", (0.40, 0.40)),
    ("at least 30%", "under 40%", (0.30, 0.30)), ("at least 10%", "45%", (0.45, 0.45)),
    ("5% to 15%", "under 12%", (0.12, 0.12)), ("30% to 40%", "45% to 60%", (0.40, 0.45)),
    ("under 10%", "at least 30%", (0.10, 0.30)), ("3% to 8%", "10% to 15%", (0.08, 0.10)),
])  # fmt: skip
def test_two_are_compared_where_their_chances_are_nearest(app, one, two, at):
    """Whoever allows what the other says is not told apart from them by which of their chances was
    worked with: nothing is said of why, so where they can say the same they do."""
    s, together = pick(app, SOCCER, draws=4000), at[0] == at[1]
    for a, b, (x, y) in ((one, two, at), (two, one, at[::-1])):
        d = between(app, s, LEAGUE, {"chance": a}, {"chance": b})
        c = d["chances"]
        assert (c["overlap"], c["why"]) == (together, None), (a, b)
        assert c["at"] == pytest.approx({"one": x, "two": y}) and c["by"] == pytest.approx(x - y)
        assert d["apart"] == "same" if together else d["apart"] in ("chances", "both")
        if together:
            assert all(r["gap"] == 0 for r in d["tests"]["rows"])
        for who in ("one", "two"):  # What each was shown is told as it was.
            p = d["people"][who]
            low, high = p["low"], p["high"]
            assert p["taken"] == min(max(d["thing"]["value"], low), high)


RUN = f"wins({B}, next(5)) >= 4"


def row_of(d, event):
    return next(r for r in d["tests"]["rows"] if r["event"] == event)


def test_what_somebody_took_stays_at_the_chance_they_took_it_for(app):
    """Four wins of five at 42% was taken with 30%. With 45% it would have to be 79%, and that is
    nobody's until they say so, though 45% is among the chances they gave."""
    s = pick(app, SOCCER, draws=4000)
    one = {"chance": "45%", "holds": SOON, "because": RUN}
    two = {"chance": "30% to 45%", "holds": SOON, "because": RUN}
    d = between(app, s, LEAGUE, one, two)
    took = d["people"]["two"]["view"]
    assert took["reason"]["value"] == pytest.approx(0.42, abs=0.001)
    row = row_of(d, RUN)
    assert row["views"]["two"]["value"] == took["reason"]["value"]
    assert row["took"] == {"one": True, "two": True}
    c = d["chances"]
    assert d["apart"] == "unsettled" and c["overlap"] and c["why"] is None
    assert c["at"] == {"one": 0.45, "two": 0.30} and c["by"] == pytest.approx(0.15)
    # What would have to be taken anew is told beside it: the very view they would be shown.
    assert c["together"]["at"] == 0.45 and list(c["together"]["asks"]) == ["two"]
    there = believe(app, s, LEAGUE, two["chance"], because=RUN, near="45%")
    assert (there["taken"], there["low"], there["high"]) == (0.45, 0.30, 0.45)
    assert c["together"]["asks"]["two"] == view(there, SOON)
    assert view(there, SOON)["reason"]["value"] == pytest.approx(0.79, abs=0.001)
    # And once it is, the two hold the same.
    d = between(app, s, LEAGUE, one, two | {"near": "45%"})
    assert d["apart"] == "same" and d["chances"]["at"] == {"one": 0.45, "two": 0.45}
    assert d["chances"]["together"] is None and d["people"]["two"]["low"] == 0.30
    d = between(app, s, LEAGUE, one, two | {"near": "45%", "holds": DESPITE})
    same = between(app, s, LEAGUE, one, {"chance": "45%", "holds": DESPITE, "because": RUN})
    assert d["apart"] == "reasons" and d["tests"] == same["tests"]


TOOK = [
    (SOCCER, LEAGUE, {"chance": "45%", "holds": SOON}, {"chance": "30% to 45%", "holds": DESPITE}),
    (SOCCER, LEAGUE, {"chance": "at least 30%", "holds": DESPITE, "because": RUN}, {"chance": "60%"}),
    (SOCCER, LEAGUE, {"chance": "10% to 60%", "holds": YOURS, "because": RUN, "sure": "85%"},
     {"chance": "5% to 12%", "holds": SOON}),
    (TABLE, TITLE, {"chance": "25% to 60%", "holds": SOON}, {"chance": "30% to 40%", "holds": ONCE}),
    # Here ties leave other seasons open for the one than for the other.
    (TABLE, f"first({A})", {"chance": "10% to 20%", "holds": SOON, "because": f"seed({D}) >= 2"},
     {"chance": "15%", "holds": YOURS, "because": f"seed({C}) <= 3", "sure": "30%"}),
    (TABLE, f"first({A})", {"chance": "70% to 80%", "holds": DESPITE, "because": f"seed({C}) >= 3"},
     {"chance": "10% to 20%", "holds": SOON, "because": f"seed({D}) >= 2"}),
]  # fmt: skip


@pytest.mark.parametrize(("case", "thing", "one", "two"), TOOK)
def test_every_number_somebody_took_is_the_one_they_are_shown_with(app, case, thing, one, two):
    """Also where the two are weighed over fewer seasons than either was shown alone."""
    s = pick(app, case, draws=4000)
    for a, b in ((one, two), (two, one)):
        d, checked = between(app, s, thing, a, b), 0
        for who, p in d["people"].items():
            if p["holds"] == LEAST:
                assert not any(r["took"][who] for r in d["tests"]["rows"])
                continue
            assert d["chances"]["at"][who] == p["taken"]
            row, v = row_of(d, p["reason"]["event"]), p["view"]
            assert [r for r in d["tests"]["rows"] if r["took"][who]] == [row]
            assert row["views"][who]["value"] == pytest.approx(v["reason"]["value"], abs=1e-12)
            for w, k in (("yes", "with_it"), ("no", "without_it")):
                if v[k]:
                    assert row["then"][w][who]["value"] == pytest.approx(v[k]["value"], abs=1e-12)
            checked += 1
        assert checked


def test_weighing_fewer_seasons_moves_what_was_taken_only_where_it_is_put_back(app):
    """Without that, how likely a reason would have to be comes out otherwise over other seasons."""
    s = pick(app, TABLE, draws=4000)
    thing, two = f"first({A})", TOOK[-1][3]
    one = {"chance": "70%", "holds": SOON, "because": f"seed({C}) >= 3"}
    d = between(app, s, thing, one, two)
    assert d["seasons"]["open"] > d["people"]["one"]["seasons"]["open"]
    future = app.world(s).future
    world, p = World(future=future), d["people"]["one"]
    made, mine, other = (event(world, x)[1] for x in (thing, one["because"], two["because"]))
    cells = _Cells(future, made, mine, mine.needs | other.needs)
    again = _weighed(_Asker(future), cells, SOON, p["taken"], p["reason"], None)[1]
    kept, row = _weighed(
        _Asker(future), cells, SOON, p["taken"], p["reason"], None, _took(p["view"])
    )
    assert abs(again["reason"]["value"] - p["view"]["reason"]["value"]) > 1e-5
    assert row["reason"]["value"] == pytest.approx(p["view"]["reason"]["value"], abs=1e-12)
    # The sampling error of having worked it out is still all there.
    assert row["reason"]["error"] == pytest.approx(again["reason"]["error"], rel=0.05)
    assert row["reason"]["error"] > 0 and kept.weight.sum() == pytest.approx(1)


@pytest.mark.parametrize(("one", "two", "held", "at", "asked"), [
    # Whoever stays with the chance alone took no number, and goes as near as they allow.
    ({"chance": "30% to 45%"}, {"chance": "40%", "holds": SOON}, (0.40, 0.40), None, ""),
    ({"chance": "40% to 60%"}, {"chance": "30% to 45%", "holds": SOON}, (0.40, 0.30), 0.40, "two"),
    ({"chance": "under 12%"}, {"chance": "10% to 60%", "holds": YOURS, "because": RUN, "sure": "85%"},
     (0.12, 0.4745), 0.12, "two"),
    # Either could be asked, and it is the one further from what the seasons have.
    ({"chance": "30% to 60%", "holds": YOURS, "because": RUN, "sure": "85%"},
     {"chance": "35% to 60%", "holds": SOON}, (0.4745, 0.35), 0.35, "one"),
    # Neither is where the other could be, so both would have to be asked.
    ({"chance": "30% to 45%", "holds": SOON}, {"chance": "40% to 60%", "holds": YOURS, "because": RUN,
                                               "sure": "99%"}, (0.30, 0.5313), 0.40, "one two"),
    ({"chance": "10% to 17%", "holds": SOON}, {"chance": "5% to 15%", "holds": YOURS,
                                               "because": f"wins({B}, left) >= 4", "sure": "10%"},
     (0.17, 0.05), 0.15, "one two"),
    # Nor is there one where they do not allow the same.
    ({"chance": "30% to 40%", "holds": SOON}, {"chance": "45% to 60%", "holds": DESPITE},
     (0.30, 0.45), None, ""),
])  # fmt: skip
def test_who_would_have_to_take_it_anew_for_both_to_be_at_one_chance(
    app, one, two, held, at, asked
):
    s = pick(app, SOCCER, draws=4000)
    for flip in (False, True):
        a, b = (two, one) if flip else (one, two)
        d = between(app, s, LEAGUE, a, b)
        c, other = d["chances"], {"one": "two", "two": "one"}
        of = other if flip else {"one": "one", "two": "two"}
        assert c["why"] is None
        assert (c["at"][of["one"]], c["at"][of["two"]]) == pytest.approx(held, abs=1e-4)
        if at is None:
            assert c["together"] is None and d["apart"] != "unsettled"
            continue
        assert d["apart"] == "unsettled" and c["overlap"]
        assert c["together"]["at"] == pytest.approx(at)
        assert set(c["together"]["asks"]) == {of[k] for k in asked.split()}
        for who, v in c["together"]["asks"].items():  # As they would be shown it, and no other way.
            body = a if who == "one" else b
            on = d["people"][who]["reason"]["event"]
            there = believe(
                app, s, LEAGUE, body["chance"], because=on, sure=body.get("sure"), near=at
            )
            assert v == view(there, body["holds"])


def test_two_that_cannot_be_put_at_one_chance_are_not_said_to_differ_by_their_reasons(app):
    """Three wins running could bring a third, and not 60%, however sure one is of them."""
    s = pick(app, SOCCER, draws=4000)
    two = {"chance": "30% to 60%", "holds": SOON, "because": f"wins({B}, next(3)) >= 3"}
    d = between(app, s, LEAGUE, {"chance": "60%"}, two)
    c = d["chances"]
    assert c["overlap"] and c["at"] == {"one": 0.60, "two": 0.30} and c["by"] == pytest.approx(0.3)
    assert c["why"].startswith("what the second holds does not go with 60.0%: no chance from 0")
    assert c["together"] is None and d["widest"] and d["apart"] == "unsettled"
    # Both could be asked of the one, and neither of the other: the one that does is found.
    one = {"chance": "30% to 60%", "holds": YOURS, "because": RUN, "sure": "85%"}
    d = between(app, s, LEAGUE, one, two)
    assert d["chances"]["together"]["at"] == 0.30 and list(d["chances"]["together"]["asks"]) == [
        "one"
    ]


def test_where_one_of_them_cannot_be_weighed_beside_the_other_it_says_whose(app, monkeypatch):
    real = module._weighed

    def few(asker, cells, key, *more):
        return (None, {"why": "it would rest on too few"}) if key == SOON else real(
            asker, cells, key, *more)  # fmt: skip

    monkeypatch.setattr(module, "_weighed", few)
    s = pick(app, SOCCER, draws=4000, seed=44)
    with pytest.raises(
        Unsupported, match="what the second holds cannot be set beside the other: it"
    ):
        between(app, s, LEAGUE, {"chance": "45%"}, {"chance": "45%", "holds": SOON})


def test_what_would_be_taken_anew_is_of_the_seasons_they_would_be_shown(app):
    """And not of those that the two are weighed over together, which are fewer."""
    s = pick(app, TABLE, draws=4000)
    mine, thing = f"seed({C}) >= 3", f"first({A})"
    d = between(app, s, thing, {"chance": "70% to 80%", "holds": SOON, "because": mine},
                {"chance": "71%", "holds": YOURS, "because": f"seed({D}) >= 2", "sure": "90%"})  # fmt: skip
    there = believe(app, s, thing, "70% to 80%", because=mine, near="71%")
    assert d["seasons"]["open"] > there["seasons"]["open"]
    assert d["chances"]["together"] == {"at": 0.71, "asks": {"one": view(there, SOON)}}


def test_the_same_chance_written_in_two_ways_is_the_same(app):
    """33.3 over 100 is not quite 0.333 in a machine."""
    assert 33.3 / 100 < 0.333
    s = pick(app, SOCCER, draws=4000)
    for a, b in (("30% to 33.3%", "0.333 to 0.4"), ("33.3%", "0.333")):
        for holds in (LEAST, SOON):
            for one, two in ((a, b), (b, a)):
                d = between(app, s, LEAGUE, {"chance": one, "holds": holds}, {"chance": two})
                c = d["chances"]
                assert c["overlap"], (one, two, holds)
                if holds == LEAST or "30" not in one:
                    assert c["by"] == pytest.approx(0, abs=1e-12) and c["together"] is None
                    assert d["apart"] == ("same" if holds == LEAST else "reasons")
                else:
                    assert d["apart"] == "unsettled" and c["together"]["at"] == pytest.approx(0.333)


def test_a_suggested_reason_taken_again_at_another_chance_is_still_a_suggested_one(app):
    s = pick(app, SOCCER, draws=4000)
    body = {"chance": "30% to 45%", "holds": SOON, "because": RUN, "near": "45%"}
    for reason, whose in ((None, "you"), ("you", "you"), ("suggested", "suggested")):
        d = between(app, s, LEAGUE, {"chance": "45%"}, body | {"reason": reason})
        assert d["people"]["two"]["from"] == {"chance": "you", "reason": whose, "view": "suggested"}
        assert d["people"]["two"]["taken"] == 0.45
    with pytest.raises(
        ValueError, match="the reason the second holds is from 'you' or 'suggested'"
    ):
        between(app, s, LEAGUE, {"chance": "45%"}, body | {"reason": "them"})
    # How sure somebody is of it stays, and only what their chance comes to is asked of them again.
    own = {"chance": "30% to 60%", "holds": YOURS, "because": RUN, "sure": "85%", "near": "35%"}
    p = between(app, s, LEAGUE, own, {"chance": "35%"})["people"]["one"]
    assert (p["sure"], p["taken"], p["view"]["reason"]["value"]) == (0.85, 0.35, 0.85)
    with pytest.raises(ValueError, match="say the chance to be near to as one chance"):
        between(app, s, LEAGUE, own | {"near": "30% to 40%"}, {"chance": "35%"})


# What counts as far enough apart.


def test_a_limit_is_reached_by_what_comes_to_it_and_by_nothing_short_of_it():
    """In numbers as a machine has them, 70% less 65% is a hair under five points."""
    assert 0.70 - 0.65 < 0.05 < 0.90 - 0.85  # Why it is held to no exact number.
    for least in (0.05, 0.20):
        for k in range(1, 100):
            for by, reached in ((0, True), (1e-6, True), (-1e-6, False), (-0.001, False)):
                high = k / 100 + least + by
                if high <= 1:
                    assert _reaches(high - k / 100, least) is reached, (k, least, by)


@pytest.mark.parametrize(("least", "flag"), [(5, "enough"), (20, "far")])
@pytest.mark.parametrize("high", [95, 90, 70, 60, 45, 30])
def test_the_limits_hold_wherever_the_two_chances_are_and_whoever_is_first(app, least, flag, high):
    s, e = pick(app, SOCCER, draws=4000), f"beats({B}, next)"
    sure = lambda p: {"chance": "45%", "holds": YOURS, "because": e, "sure": f"{p}%"}  # noqa: E731
    for short, reached in ((0, True), (-0.01, True), (0.01, False)):
        low = f"{high - least + short:.2f}"
        for a, b in ((high, low), (low, high)):
            d = between(app, s, LEAGUE, sure(a), sure(b))
            row = row_of(d, e)
            assert row["clear"] and abs(row["gap"]) == pytest.approx((least - short) / 100)
            assert row[flag] is reached, (a, b)
            if flag == "far":
                assert (d["tests"]["first"] == e) is reached and row["enough"]
            else:
                assert d["apart"] == ("reasons" if reached else "same") and not row["far"]
                assert (d["widest"] == e) is reached


def test_a_limit_is_not_enough_where_the_seasons_cannot_tell(app):
    s = pick(app, SOCCER, draws=1000)
    one = {"chance": "25.3%", "holds": SOON, "because": f"beats({B}, next)"}
    d = between(app, s, LEAGUE, one, {"chance": "25.3%"})
    assert abs(row_of(d, f"beats({B}, next)")["gap"]) >= 0.20 and d["tests"]["first"] is None
    for r in d["tests"]["rows"]:
        assert r["enough"] == (r["clear"] and abs(r["gap"]) >= 0.05)
        assert r["far"] == (r["clear"] and abs(r["gap"]) >= 0.20)
    assert any(abs(r["gap"]) >= 0.05 and not r["enough"] for r in d["tests"]["rows"])


def test_the_other_limits_hold_to_the_limit_itself_too(app, monkeypatch):
    nine = 0.7 + 0.2  # 0.8999999999999999, and 1.1 - 0.2 is 0.9000000000000001.
    assert nine < 0.9 < 1.1 - 0.2
    for q, towards, built in ((1.1 - 0.2, True, True), (0.901, True, False), (0.1 - 1e-16, False, True),
                              (0.099, False, False)):  # fmt: skip
        row = {"reach": "can", "needs": {"value": q}, "towards": towards}
        assert (beliefs._built_on([row]) is row) is built, q
    s = pick(app, SOCCER, draws=4000)
    future = app.world(s).future
    made = event(World(future=future), LEAGUE)[1]
    for many, told in ((100 - 1e-10, True), (99.9, False)):  # A hundred seasons, less a hair.
        monkeypatch.setattr(_View, "effective", property(lambda v, n=many: n))
        got = _weighed(_Asker(future), _Cells(future, made, made), LEAST, 0.45, None, None)
        assert (got[0] is not None) is told
    share = np.array([0.1, 0.2, 0.15, 0.05, 0.25, 0.25])
    won = np.array([1, 1, 1, 1, 0, 0])
    assert share[won >= 1].sum() > 0.5  # A hair over the half that it is.
    held = SimpleNamespace(wins_next=lambda n: SimpleNamespace(values=lambda columns: won))
    few = SimpleNamespace(future=SimpleNamespace(team=lambda t: held, columns=None, _share=share),
                          called=lambda t: t)  # fmt: skip
    assert beliefs._middle(few, "x", 3, 9) == "wins(x, next(3)) >= 1"


# An answer is of what was asked.


def test_an_answer_to_one_question_is_not_taken_for_another(app):
    s = pick(app, SOCCER, draws=4000)
    other = "finishes(tallgrass, champion)"
    of = lambda thing, t: {"chance": t, "holds": LEAST, "thing": thing}  # noqa: E731
    assert between(app, s, LEAGUE, of(LEAGUE, "45%"), of(LEAGUE, "35%"))["apart"] == "chances"
    for one, two, who in ((of(other, "40%"), of(LEAGUE, "35%"), "second"),
                          (of(LEAGUE, "40%"), of(other, "35%"), "first")):  # fmt: skip
        with pytest.raises(
            Unsupported, match=f"the {who} answered of something else than this: fin"
        ):
            between(app, s, other, one, two)
    # The same thing in words is the same thing.
    words = "Brinmouth wins the title"
    told = between(app, s, words, of(TITLE.replace(C, B), "45%"), of(words.lower(), "35%"))
    assert told["people"]["two"]["taken"] == 0.35 and told["thing"]["event"] == f"champion({B})"
    with pytest.raises(ValueError, match="say what the chances are of"):
        between(app, s, " ", of(LEAGUE, "45%"), of(LEAGUE, "35%"))


def test_what_was_taken_has_a_name_that_is_anothers_where_anything_of_it_is(app):
    """The question, the seasons, the chances, the reason, how sure, and every number shown."""
    s, later = pick(app, SOCCER, draws=4000), pick(app, SOCCER, draws=4000, seed=43)
    base = believe(app, s, LEAGUE, "30% to 45%")
    assert set(base["stands"]) == {LEAST, SOON, DESPITE}
    others = [
        believe(app, later, LEAGUE, "30% to 45%"),
        believe(app, s, "finishes(tallgrass, champion)", "30% to 45%"),
        believe(app, s, LEAGUE, "31% to 45%"), believe(app, s, LEAGUE, "30% to 46%"),
        believe(app, s, LEAGUE, "30% to 45%", near="45%"),
        believe(app, s, LEAGUE, "30% to 45%", because=RUN),
        believe(app, s, LEAGUE, "30% to 45%", because=RUN, sure="80%"),
        believe(app, s, LEAGUE, "30% to 45%", because=RUN, sure="81%"),
    ]  # fmt: skip
    for k, d in enumerate(others):
        mine = {v for key, v in d["stands"].items() if key != LEAST}
        assert mine and not mine & set(base["stands"].values())
        # The chance alone is of the question, the seasons and the chances, whatever was tried.
        assert (d["stands"][LEAST] == base["stands"][LEAST]) == (k >= 4)
    names = [v for d in (base, *others) for key, v in d["stands"].items() if key != LEAST]
    assert len(names) == len(set(names))
    against = believe(app, s, f"not {LEAGUE}", "30% to 45%")  # Settled by the very same.
    assert against["stands"][LEAST] != base["stands"][LEAST]
    agreed = believe(app, s, LEAGUE, "22%")
    assert agreed["agrees"] and set(agreed["stands"]) == {LEAST}
    # A view that was refused has no name to be taken by.
    refused = believe(app, pick(app, TABLE, draws=4000), TITLE, "30%")
    assert view(refused, DESPITE)["why"] and set(refused["stands"]) == {LEAST, SOON, ONCE}


def test_the_games_that_settle_it_are_part_of_what_was_answered(app):
    """The next game of one week is not that of another, though it is called the same."""
    s, e = pick(app, SOCCER, draws=4000), f"beats({B}, next)"
    d = believe(app, s, LEAGUE, "45%", because=e, sure="70%")
    d |= {"built_on": d["built_on"] | {"event": e}}
    world = World(future=app.world(s).future)

    def name(d, games=None):
        def settled(world, text):
            made = event(world, text)
            return made if games is None or text != e else (text, SimpleNamespace(needs=games))

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(beliefs, "settled", settled)
            return _stands(SimpleNamespace(future=SimpleNamespace(id="one"), world=world), d, 0.7)

    assert name(d) == name(d) and name(d)[YOURS] != name(d, {("fixture", "another")})[YOURS]
    mine = view(d, YOURS)
    for k in (
        "reason",
        "with_it",
        "without_it",
    ):  # Any number of it, however it came to be another.
        other = mine | {k: {"value": mine[k]["value"] + 1e-6}}
        assert name(d | {"views": [other]})[YOURS] != name(d)[YOURS]
    both = name(d | {"views": [mine | {"key": SOON}, mine | {"key": DESPITE}]})
    assert both[SOON] != both[DESPITE]  # Nor are two ways to hold it one, where the numbers are.
    own = d | {"thing": d["thing"] | {"event": e}}
    assert name(own)[LEAST] != name(own, {("fixture", "another")})[LEAST]


def test_what_somebody_took_is_held_to_its_name(app):
    s = pick(app, SOCCER, draws=4000)
    d = believe(app, s, LEAGUE, "30% to 45%", because=RUN)
    body = {"chance": "30% to 45%", "holds": SOON, "because": RUN, "accepted": d["stands"][SOON]}
    two = {"chance": "45%"}
    assert between(app, s, LEAGUE, body, two)["people"]["one"]["view"] == view(d, SOON)
    alone = {"chance": "30% to 45%", "holds": LEAST, "because": RUN, "accepted": d["stands"][LEAST]}
    assert between(app, s, LEAGUE, alone, two)["people"]["one"]["holds"] == LEAST
    for change in ({"near": "45%"}, {"chance": "31% to 45%"}, {"holds": DESPITE}, {"holds": LEAST},
                   {"because": f"wins({B}, next(5)) >= 5"}, {"accepted": "0" * 16}):  # fmt: skip
        for a, b, who in ((body | change, two, "first"), (two, body | change, "second")):
            with pytest.raises(
                Unsupported, match=f"what the {who} took as theirs is not what stands"
            ):
                between(app, s, LEAGUE, a, b)


def test_who_is_first_makes_no_difference(app):
    s = pick(app, SOCCER, draws=4000)
    a = {"chance": "45%", "holds": YOURS, "because": f"beats({B}, next)", "sure": "90%"}
    b = {"chance": "35% to 60%", "holds": SOON}
    d, e = between(app, s, LEAGUE, a, b), between(app, s, LEAGUE, b, a)
    assert (d["people"]["one"], d["people"]["two"]) == (e["people"]["two"], e["people"]["one"])
    assert (d["apart"], d["widest"], d["seasons"]) == (e["apart"], e["widest"], e["seasons"])
    (x, y) = (z["chances"]["together"] for z in (d, e))
    assert x["at"] == y["at"] and [*x["asks"].values()] == [*y["asks"].values()]
    assert d["tests"]["first"] == e["tests"]["first"]
    for r, q in zip(d["tests"]["rows"], e["tests"]["rows"], strict=True):
        assert r["event"] == q["event"] and r["gap"] == -q["gap"] and r["clear"] == q["clear"]
        assert r["views"]["one"] == q["views"]["two"] and r["gap_error"] == pytest.approx(
            q["gap_error"]
        )
        for w in ("yes", "no"):
            assert r["tells"][w] == pytest.approx(1 - q["tells"][w])
            assert r["then"][w]["one"] == q["then"][w]["two"]
    assert [r["gap"] for r in d["also"]["own"]] == [-r["gap"] for r in e["also"]["own"]]


def test_a_reason_of_ones_own_is_told_from_one_that_was_suggested(app):
    s, reason = pick(app, SOCCER, draws=4000), f"wins({B}, next(5)) >= 4"
    own = {"chance": "45%", "holds": YOURS, "because": reason, "sure": "85%"}
    took = {"chance": "45%", "holds": DESPITE, "because": reason}
    d = between(app, s, LEAGUE, own, took)
    one, two = d["people"]["one"], d["people"]["two"]
    assert one["from"] == {"chance": "you", "reason": "you", "view": "you"} and one["sure"] == 0.85
    assert two["from"] == {"chance": "you", "reason": "you", "view": "suggested"}
    assert two["sure"] is None and one["reason"]["event"] == two["reason"]["event"] == reason
    (row,) = [r for r in d["tests"]["rows"] if r["event"] == reason]
    assert row["views"]["one"]["value"] == pytest.approx(0.85)
    assert row["views"]["two"]["value"] == pytest.approx(row["value"])  # As likely as it was.
    # One that could not do it is not what is built on: what is suggested then is StatsEye's.
    weak = {"chance": "45%", "holds": SOON, "because": f"beats({B}, next)"}
    d = between(app, s, LEAGUE, weak, took)
    assert d["people"]["one"]["from"]["reason"] == "suggested"
    assert d["people"]["one"]["reason"]["event"] != f"beats({B}, next)"
    # And the chance alone is said by them, with nothing else said.
    d = between(app, s, LEAGUE, {"chance": "45%", "because": reason}, own)
    p = d["people"]["one"]
    assert (p["holds"], p["reason"], p["view"], p["from"]["view"]) == (LEAST, None, None, None)


def test_what_either_of_them_rests_on_is_among_the_results_looked_at(app):
    """Neither is one of those that are looked at for everybody."""
    s = pick(app, SOCCER, draws=4000)
    reasons = [f"wins({B}, left) >= 6", f"wins({B}, next(5)) >= 4"]
    one, two = ({"chance": "45%", "holds": SOON, "because": x} for x in reasons)
    for a, b in ((one, two), (two, one)):
        rows = between(app, s, LEAGUE, a, b)["tests"]["rows"]
        assert set(reasons) <= {r["event"] for r in rows}


def test_both_are_weighed_over_the_seasons_that_settle_all_of_it(app):
    """Ties leave the places of three teams open in different seasons. Neither person's view counts
    a season that the other's reason leaves open."""
    s = pick(app, TABLE, draws=4000)
    title, second, third = f"first({A})", f"seed({B}) <= 2", f"seed({C}) <= 3"
    one = {"chance": "40%", "holds": YOURS, "because": second, "sure": "60%"}
    two = {"chance": "50%", "holds": YOURS, "because": third, "sure": "30%"}
    d = between(app, s, title, one, two)
    future = app.world(s).future
    world, asker = World(future=future), _Asker(future)
    thing, ra, rb = (event(world, x)[1] for x in (title, second, third))
    open_ = np.any([future._unknown(e.needs) for e in (thing, ra, rb)], 0)
    apart = [
        int((~future._unknown(thing.needs) & ~future._unknown(e.needs)).sum()) for e in (ra, rb)
    ]
    assert (~open_).sum() == d["seasons"]["seasons"] < min(apart)
    assert d["seasons"]["open"] == open_.sum()
    views, every = {}, ra.needs | rb.needs
    for who, reason, t, sure in (("one", ra, 0.4, 0.6), ("two", rb, 0.5, 0.3)):
        cells = _Cells(future, thing, reason, every)
        assert ((cells.share > 0) == ~open_).all()
        on = d["people"][who]["reason"]
        views[who], _ = _weighed(asker, cells, YOURS, t, on, sure, _took(d["people"][who]["view"]))
        assert float(views[who].weight @ cells.thing) == pytest.approx(t)
    asis = _View(cells, _as_is)
    checked = 0
    for r in d["tests"]["rows"] + d["also"]["own"] + d["also"]["others"]:
        sides = [r["views"][k]["value"] for k in ("one", "two")]
        assert r["gap"] == sides[0] - sides[1]
        if "event" not in r:
            continue
        e = event(world, r["event"])[1]
        x, known = e.holds(future.columns), ~future._unknown(e.needs)
        (a, pa), (b, pb) = (views[k].mean(x, known) for k in ("one", "two"))
        assert sides == pytest.approx([a, b])
        assert r["gap_error"] == pytest.approx(sqrt(float(((pa - pb) ** 2).sum())))
        assert r["value"] == pytest.approx(asis.mean(x, known)[0])
        assert r["seasons"] == (known & ~open_).sum()
        assert r["clear"] == (abs(r["gap"]) > 3 * r["gap_error"] + 1e-12)
        checked += 1
    assert checked > 5


def test_the_other_teams_told_of_are_those_the_two_are_most_apart_on(app):
    s = pick(app, SOCCER, draws=4000)
    one, two = {"chance": "60%", "holds": SOON}, {"chance": "10%", "holds": LEAST}
    for a, b in ((one, two), (two, one)):
        d = between(app, s, LEAGUE, a, b)
        rows, gaps = d["also"]["others"], [abs(r["gap"]) for r in d["also"]["others"]]
        assert gaps == sorted(gaps, reverse=True) and len(gaps) == 4 and d["also"]["looked"] == 19
        assert rows[0]["team"] == "tallgrass" and gaps[0] > 0.15  # The favourite loses the most.


def test_after_either_way_each_comes_back_to_what_they_say_now(app):
    s = pick(app, SOCCER, draws=4000)
    d = between(app, s, LEAGUE, {"chance": "45%", "holds": SOON}, {"chance": "8%"})
    for r in d["tests"]["rows"]:
        for who in ("one", "two"):
            q, yes, no = (
                r["views"][who]["value"],
                *(r["then"][w][who]["value"] for w in ("yes", "no")),
            )
            assert q * yes + (1 - q) * no == pytest.approx(d["people"][who]["taken"])


def test_what_cannot_come_but_by_the_final_is_not_held_without_it(app):
    s = pick(app, TABLE, draws=4000)
    d = between(app, s, TITLE, {"chance": "30%", "holds": SOON}, {"chance": "30%", "holds": ONCE})
    final = f"reaches({C}, final)"
    assert d["people"]["two"]["view"]["with_it"]["value"] > 0.7
    (row,) = [r for r in d["tests"]["rows"] if r["event"] == final]
    assert row["then"]["no"] == {k: {"value": 0, "error": 0} for k in ("engine", "one", "two")}
    with pytest.raises(
        Unsupported, match="what the second holds cannot be: by the rules the thing"
    ):
        between(app, s, TITLE, {"chance": "30%"}, {"chance": "30%", "holds": DESPITE})


def test_however_far_apart_it_is_not_said_where_the_seasons_cannot_tell(app):
    """From a thousand seasons, how sure one has to be of a reason that does little is not known
    well: 20 points apart is within three times the error of it."""
    s = pick(app, SOCCER, draws=1000)
    one = {"chance": "25%", "holds": SOON, "because": f"beats({B}, next)"}
    d = between(app, s, LEAGUE, one, {"chance": "25%"})
    (row,) = [r for r in d["tests"]["rows"] if r["event"] == f"beats({B}, next)"]
    assert 0.15 < row["gap"] < 3 * row["gap_error"] and not row["clear"]
    assert d["apart"] == "same" and d["widest"] is None and d["tests"]["first"] is None


# What is refused.


OWN = {"chance": "45%", "holds": YOURS, "because": f"beats({C}, next)", "sure": "70%"}


@pytest.mark.parametrize(("one", "two", "why"), [
    ({}, OWN, "the first has not said a chance"), (OWN, {"chance": " "}, "the second has not said"),
    ("[1]", OWN, "what the first holds is an object"), (OWN, "{", "what the second holds is an object"),
    ({"chance": "45%", "name": "Ana"}, OWN, "takes no name"),
    ({"chance": "45%", "holds": "mine"}, OWN, "the first holds one of: least, soon"),
    (OWN, {"chance": "45%", "holds": SOON, "because": f"beats({C}, next)", "sure": "70%"},
     "how sure the second is of a reason goes with a view of their own"),
    ({"chance": "45%", "holds": YOURS, "because": f"beats({C}, next)"}, OWN, "how sure the first is"),
    ({"chance": "45"}, OWN, "Say 45%"), ({"chance": "100%"}, OWN, "nothing to weigh"),
    (OWN, OWN | {"because": f"champion({B})"}, "what the second holds cannot be: by the rules the two"),
    (OWN, OWN | {"because": TITLE}, "the reason the second gives cannot be used: in these seasons"),
    ({"chance": "15%", "holds": SOON}, OWN, "not there for that chance, which is what these seasons have"),
])  # fmt: skip
def test_what_cannot_be_held_is_refused_and_says_whose_it_is(app, one, two, why):
    code, _, body = respond(app, "/api/between", {
        "s": json.dumps(pick(app, TABLE, draws=4000).to_dict()), "thing": TITLE,
        **{k: v if isinstance(v, str) else json.dumps(v) for k, v in (("one", one), ("two", two))},
    })  # fmt: skip
    assert code == 422 and why in json.loads(body)["refused"], body


def test_what_was_taken_of_other_seasons_is_not_held_of_these(app):
    s, later = pick(app, TABLE, draws=4000), pick(app, TABLE, draws=4000, seed=43)
    then = believe(app, s, TITLE, "30%")["now"]["simulation"]
    one, two = {"chance": "30%", "holds": SOON, "simulation": then}, {"chance": "20%"}
    assert between(app, s, TITLE, one, two)["people"]["one"]["holds"] == SOON
    with pytest.raises(Unsupported, match="the first answered of other seasons than these"):
        between(app, later, TITLE, one, two)


def test_what_somebody_holds_is_read_the_same_from_text_and_not(app):
    body = {"chance": 0.45, "holds": SOON, "because": None}
    assert said(body, "one") == said(json.dumps(body), "one") == {
        "chance": "0.45", "holds": SOON, "reason": "you"}  # fmt: skip
    assert said({"chance": "45%", "sure": "80%", "because": "x"}, "two")["holds"] == YOURS
    assert said({"chance": "45%"}, "two")["holds"] == LEAST
    # Whoever stays with the chance alone holds nothing else that they tried.
    tried = {"chance": "30% to 45%", "holds": LEAST, "because": "x", "sure": "99%", "near": "45%",
             "reason": "suggested"}  # fmt: skip
    assert said(tried, "two") == {"chance": "30% to 45%", "holds": LEAST}


# Nothing is kept, and everywhere the same is said.


def test_nothing_of_it_is_written_anywhere(app, tmp_path, monkeypatch):
    written = []
    real = Path.write_text
    monkeypatch.setattr(
        Path, "write_text", lambda p, *a, **k: written.append(p) or real(p, *a, **k)
    )
    monkeypatch.setattr(Path, "write_bytes", lambda p, *a, **k: written.append(p))
    before = app.kept and app.kept.read() if hasattr(app.kept, "read") else None
    between(app, pick(app, TABLE, draws=4000), TITLE, {"chance": "33%"}, {"chance": "21%"})
    assert written == []
    assert before is None or app.kept.read() == before


def test_the_same_is_said_by_the_api_and_the_command(app, capsys):
    s = pick(app, TABLE)
    one, two = {"chance": "45%"}, {"chance": "10%", "holds": YOURS, "because": f"beats({C}, next)",
                                   "sure": "20%"}  # fmt: skip
    here = app.answer("between", s, thing="Corran wins the title", one=json.dumps(one),
                      two=json.dumps(two))["data"]  # fmt: skip
    assert here == json.loads(json.dumps(between(app, s, "Corran wins the title", one, two)))
    with_ = [x for k, v in (("thing", "Corran wins the title"), ("one", json.dumps(one)),
                            ("two", json.dumps(two))) for x in ("--with", f"{k}={v}")]  # fmt: skip
    select = json.dumps({"cutoff": "2026-11-08T12:00:00Z", "draws": 900})
    assert main(["app", "--sport", "basketball", "--view", "between", "--select", select, *with_]) in (0, None)  # fmt: skip
    assert json.loads(capsys.readouterr().out)["data"] == here


def test_a_published_prediction_is_held_against_in_its_own_seasons(watched, monkeypatch):
    app, name = watched
    from statseye.engine.season import beliefs

    monkeypatch.setattr(beliefs, "SEEN", 20)  # These were published with few seasons.
    d = between(app, app.select(), TITLE, {"chance": "60%"}, {"chance": "40%"}, at=name)
    assert d["now"]["name"] == name
    assert d["thing"] == believe(app, app.select(), TITLE, "60%", at=name)["thing"]


# The page.


def play(folder, replies, steps, here=None, after="return JSON.stringify(seen);"):
    """The two go through it: each step is a button pressed or a box filled, by its label, and what
    the page says is read after each."""
    html = (Path(module.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("async function foretold(")
    body = html[i : html.index("\n// What it would take:", i)]
    stubs = STUBS.replace(
        "HERE", json.dumps({"sel": {"sport": "x"}, "inner": "between", **(here or {})})
    )
    stubs = stubs.replace("GAMES", "{}").replace("return REPLY", "return reply(of,more)")
    more = """
const REPLIES=__REPLIES__;function reply(of,more){const near=more.near??(of==="between"&&["one","two"].map(x=>JSON.parse(more[x]).near).find(x=>x));
 const k=JSON.stringify([of,more.chance??null,more.because??null,more.sure??null,...(near?[near]:[])]);
 const r=REPLIES[k];if(!r)throw Error("no reply to "+k);if(r.refused)throw r;return r}
const window={scrollTo(){}};let shown_=[];async function load(){shown_=(await theTwo()).flat(9)}
const all=(n,f,out=[])=>{if(!n||typeof n!=="object")return out;if(f(n))out.push(n);(n.kids||[]).forEach(x=>all(x,f,out));return out};
const tree=()=>({kids:shown_});const pause=()=>new Promise(r=>setTimeout(r,0));
async function press_(t,n=0){const b=all(tree(),x=>x.tag==="button"&&text(x).trim()===t)[n];if(!b)throw Error("no button "+t+" in "+text(tree()));
 b.opts.on.click();for(let k=0;k<5;k++)await pause()}
function fill(l,v){const b=all(tree(),x=>x.tag==="label"&&text(x).trim().startsWith(l))[0];if(!b)throw Error("no box "+l);
 all(b,x=>x.tag==="input"||x.tag==="textarea")[0].value=v}
const seen=[];await load();seen.push(text(tree()));
for(const [what,a,b] of __STEPS__){if(what==="press")await press_(a,b||0);else fill(a,b);if(what==="press")seen.push(text(tree()))}
"""
    more = more.replace("__REPLIES__", json.dumps(replies)).replace("__STEPS__", json.dumps(steps))
    return _script(stubs + body + more + after, folder)


def reply(app, s, thing, chance, because=None, sure=None, near=None):
    try:
        return believe(app, s, thing, chance, because=because, sure=sure, near=near)
    except (Unsupported, ValueError) as why:
        return {"refused": str(why)}


def key(of, *more, near=None):
    more = [of, *(more + (None,) * (3 - len(more))), *([near] if near else [])]
    return json.dumps(more, separators=(",", ":"))


WRONG = ("undefined", "NaN", "[object", "null", "Infinity")


def test_two_people_go_through_it_and_neither_sees_the_other_before_both_have_answered(
    app, tmp_path
):
    s = pick(app, SOCCER, draws=4000)
    alone = json.loads(json.dumps(reply(app, s, LEAGUE, "45%")))
    sim = alone["now"]["simulation"]
    both = between(app, s, LEAGUE, {"chance": "45%", "holds": SOON, "simulation": sim},
                   {"chance": "45%", "holds": DESPITE, "simulation": sim})  # fmt: skip
    replies = {key("believe", "45%"): alone, key("between"): json.loads(json.dumps(both))}
    steps = [["fill", "What", LEAGUE], ["fill", "Your chance", "45%"], ["fill", "Your name", "Ana"],
             ["fill", "What would change", "an injury"], ["press", "Go on"], ["press", "I think so too"],
             ["press", "I am the second"], ["fill", "Your chance", "45%"], ["press", "Go on"],
             ["press", "I do not think so"], ["press", "I think so too"], ["press", "Show us both"],
             ["press", "We both go by this"]]  # fmt: skip
    after = "return JSON.stringify({seen,asked,nav});"
    got = play(tmp_path, replies, steps, after=after)
    first, offered, hand, second, again, down, ready, told, agreed = got["seen"]
    for page in got["seen"]:
        assert not [w for w in WRONG if w in page], page
        assert "Names and your own words never leave this page" in page
        assert "may hold them in memory until it is stopped" in page
    now = f"{100 * alone['thing']['value']:.1f}%"
    assert now not in first and now not in second  # Each says a chance before StatsEye's is shown.
    assert "Say your chance before you see what StatsEye has" in first and now in offered
    assert offered.count("StatsEye suggests it") == 2 and "You said: “an injury”" in offered
    for page in (
        hand,
        second,
        again,
        down,
        ready,
    ):  # None of the first one's until the second is done.
        for mine in ("an injury", "StatsEye suggested it"):
            assert mine not in page
    assert "Ana is done" in hand and "45" not in hand and "45" not in second
    assert "Both of you are done" in ready and "45" not in ready
    assert "Turned down:" in down and down.count("StatsEye suggests it") == 1
    assert "The same chance, and not for the same reasons" in told
    assert told.count("StatsEye suggested it, you took it") == 2 and "an injury" in told
    row = next(r for r in both["tests"]["rows"] if r["event"] == both["tests"]["first"])
    for k in ("one", "two"):
        assert f"{100 * row['views'][k]['value']:.1f}%" in told
        for w in ("yes", "no"):
            assert f"{100 * row['then'][w][k]['value']:.1f}%" in told
    yes, no = row["tells"]["yes"], row["tells"]["no"]
    assert yes > 0.5 > no  # A run that the first has as likelier speaks for them if it comes.
    assert (f"If so: That speaks {yes / (1 - yes):.1f} to 1 for Ana. "
            f"If not: That speaks {(1 - no) / no:.1f} to 1 for the second of you.") in told  # fmt: skip
    assert "We both go by this" in told and "You both go by this one." in agreed
    # What is asked has no name and nothing in their own words, and the address has none of it.
    sent = json.dumps(got["asked"])
    assert "Ana" not in sent and "injury" not in sent
    (last,) = {json.dumps(m) for of, m in got["asked"] if of == "between"}
    one, two = (json.loads(json.loads(last)[k]) for k in ("one", "two"))
    stands = alone["stands"]
    assert one == {"chance": "45%", "holds": SOON, "thing": LEAGUE, "simulation": sim,
                   "accepted": stands[SOON]}  # fmt: skip
    assert two == one | {"holds": DESPITE, "accepted": stands[DESPITE]}
    assert not [x for x in got["nav"] if x.get("inner") == "between"]


def test_a_suggestion_can_be_changed_and_is_theirs_then(app, tmp_path):
    s = pick(app, SOCCER, draws=4000)
    run = f"wins({B}, next(3)) >= 2"
    replies = {key("believe", "45%"): reply(app, s, LEAGUE, "45%"),
               key("believe", "45%", run, "70%"): reply(app, s, LEAGUE, "45%", run, "70%")}  # fmt: skip
    sim = replies[key("believe", "45%")]["now"]["simulation"]
    own = {"chance": "45%", "holds": YOURS, "because": run, "sure": "70%", "simulation": sim}
    replies[key("between")] = between(app, s, LEAGUE, own, {"chance": "45%", "simulation": sim})
    steps = [["fill", "Your chance", "45%"], ["press", "Go on"], ["press", "Change it"],
             ["fill", "Wins", "2"], ["fill", "Of its next", "3"], ["fill", "How likely", "70%"],
             ["press", "Work it out"], ["press", "That is what I think"], ["press", "I am the second"],
             ["fill", "Your chance", "45%"], ["press", "Go on"], ["press", "Only my chance"],
             ["press", "Show us both"]]  # fmt: skip
    got = play(tmp_path, json.loads(json.dumps(replies)), steps, {"vt": LEAGUE},
               "return JSON.stringify({seen,asked});")  # fmt: skip
    for page in got["seen"]:
        assert not [w for w in WRONG if w in page], page
    _, _, change, worked, *_, told = got["seen"]
    assert "Leave it" in change and "wins at least so many of its next games" in change
    assert "Worked out from what you said" in worked and "StatsEye suggests it" not in worked
    assert "Your reason, and how sure you are. StatsEye worked out the rest, you took it" in told
    assert "Only the chance. Nothing is said of why." in told and "You said it" in told
    stands = replies[key("believe", "45%", run, "70%")]["stands"]
    assert json.loads(got["asked"][-1][1]["one"]) == own | {
        "thing": LEAGUE, "accepted": stands[YOURS]}  # fmt: skip


def test_the_page_asks_both_of_one_question_until_they_begin_again(app, tmp_path):
    """What it is about can be changed until somebody has answered it, and then not by either: the
    second's 35% was never said of anything else."""
    s, other = pick(app, SOCCER, draws=4000), "finishes(tallgrass, champion)"
    replies = {key("believe", t): reply(app, s, LEAGUE, t) for t in ("45%", "35%", "40%")}
    replies[key("between")] = between(app, s, LEAGUE, {"chance": "45%"}, {"chance": "35%"})
    steps = [["fill", "Your chance", "45%"], ["press", "Go on"], ["press", "Say another chance"],
             ["fill", "Your chance", "45%"], ["press", "Go on"], ["press", "Only my chance"],
             ["press", "I am the second"], ["fill", "Your chance", "35%"], ["press", "Go on"],
             ["press", "Only my chance"], ["press", "Show us both"],
             ["press", "The first of you: look again"], ["press", "Say another chance"],
             ["fill", "Your chance", "40%"], ["press", "Go on"], ["press", "Only my chance"],
             ["press", "The second of you: look again"], ["press", "Say another chance"],
             ["fill", "Your chance", "35%"], ["press", "Go on"], ["press", "Only my chance"],
             ["press", "The first of you: look again"], ["press", "Say another chance"]]  # fmt: skip
    after = f"""
    const asks=()=>all(tree(),x=>x.tag==="label"&&text(x).trim()==="What").length,bound=asks();
    const said=JSON.parse(JSON.stringify(PAIR.said));await press_("Begin again");
    const now=[asks(),JSON.stringify(PAIR.said),PAIR.thing,PAIR.step];
    fill("What",{json.dumps(other)});fill("Your chance","40%");await press_("Go on");await press_("Only my chance");
    const hand=text(tree());await press_("I am the second");
    return JSON.stringify({{seen,asked,bound,now,said,hand,second:text(tree()),thing:PAIR.thing}});"""
    replies |= {key("believe", "40%"): reply(app, s, LEAGUE, "40%")}
    got = play(tmp_path, json.loads(json.dumps(replies)), steps, {"vt": LEAGUE}, after)
    stays = "What it is about stays as it is, since it has been answered."
    seen = got["seen"]
    assert (
        "What" in seen[0] and "What" in seen[2]
    )  # Nobody has answered yet: it can still be another.
    assert stays not in seen[0] + seen[1] + seen[2] and stays in seen[-1] and got["bound"] == 0
    for of, more in got["asked"]:
        if of == "between":
            one, two = (json.loads(more[k]) for k in ("one", "two"))
            assert more["thing"] == one["thing"] == two["thing"] == LEAGUE
            assert two["chance"] == "35%"
    assert {p["thing"] for p in got["said"].values()} == {LEAGUE}
    # Beginning again leaves nothing of either, so the second is asked of the new one too.
    assert got["now"] == [1, '{"one":{},"two":{}}', LEAGUE, "one"]
    assert "The first of you is done" in got["hand"] and "The second of you, alone" in got["second"]
    assert "35" not in got["second"]


@pytest.mark.parametrize("whose", ["you", "suggested"])
def test_what_would_have_to_be_taken_anew_is_asked_of_them_alone(app, tmp_path, whose):
    """Nothing moves where it is only shown. It moves once they have looked at it and said so."""
    s = pick(app, SOCCER, draws=4000)
    first, wide = reply(app, s, LEAGUE, "45%"), "30% to 45%"
    because = RUN if whose == "you" else None
    start = reply(app, s, LEAGUE, wide, because)
    on = start["built_on"]["event"]
    there = reply(app, s, LEAGUE, wide, on, near="45%")
    sent = {"chance": wide, "holds": SOON, "because": because, "thing": LEAGUE,
            "simulation": start["now"]["simulation"], "accepted": start["stands"][SOON]}  # fmt: skip
    anew = sent | {"because": on, "near": "45%", "reason": whose, "accepted": there["stands"][SOON]}
    one = {"chance": "45%", "holds": SOON}
    before, after_ = between(app, s, LEAGUE, one, sent), between(app, s, LEAGUE, one, anew)
    replies = {key("believe", "45%"): first, key("believe", wide): reply(app, s, LEAGUE, wide),
               key("believe", wide, RUN): reply(app, s, LEAGUE, wide, RUN),
               key("believe", wide, on, near="45%"): there,
               key("between"): before, key("between", near="45%"): after_}  # fmt: skip
    own = [["fill", "Because", RUN], ["press", "Work it out"]] if whose == "you" else []
    steps = [["fill", "Your chance", "45%"], ["press", "Go on"], ["press", "I think so too"],
             ["press", "I am the second"], ["fill", "Your chance", wide], ["press", "Go on"], *own,
             ["press", "I think so too"], ["press", "Show us both"],
             ["press", "The second of you: look at it there, alone"], ["press", "I think so too"]]  # fmt: skip
    got = play(tmp_path, json.loads(json.dumps(replies)), steps, {"vt": LEAGUE},
               "return JSON.stringify({seen,asked,nav,said:PAIR.said});")  # fmt: skip
    for page in got["seen"]:
        assert not [w for w in WRONG if w in page], page
    *_, told, alone, then = got["seen"]
    was, now = (f"{100 * view(d, SOON)['reason']['value']:.1f}%" for d in (start, there))
    assert was != now and "but you are not compared at the same one" in told
    assert "The first of you is compared at 45.0% and the second of you at 30.0%." in told
    assert "Both of you allow 45.0%, but the second of you took theirs at 30.0%." in told
    assert (
        f"would be {now} likely where they took {was}. That is not theirs unless they say so."
        in told
    )
    assert (
        f"{was} as they took it" in told and f"{now} as they took it" not in told.split("second")[0]
    )
    # They see what they took, what it would be there, and can still turn it down.
    assert f"What you took before: at 30.0%, {was} for “" in alone and f"{now} likely" in alone
    assert "At 45.0% it comes to other numbers, and they are yours only if you say so." in alone
    assert "I do not think so" in alone and "Only my chance" in alone
    assert f"Taken before: at 30.0%, {was} for “" in then and "30% to 45%" in then
    assert "where your chances" not in then and "so that is where you are compared" not in then
    label = {"you": "Your reason. StatsEye worked out the rest, you took it",
             "suggested": "StatsEye suggested it, you took it"}[whose]  # fmt: skip
    assert then.count(label) == (2 if whose == "suggested" else 1)
    asked = [json.loads(m["two"]) for of, m in got["asked"] if of == "between"]
    assert asked[0] == {k: v for k, v in sent.items() if v} and asked[-1] == anew


ORIGINAL, LAST = "Keep my original answer", "Keep my last answer"


@pytest.mark.parametrize("holds", [SOON, YOURS])
def test_whoever_turns_down_another_chance_keeps_the_answer_they_had(app, tmp_path, holds):
    """With their reason, how sure they are of it and every number, and with nothing asked anew."""
    s, wide, sure = pick(app, SOCCER, draws=4000), "30% to 45%", "70%" if holds == YOURS else None
    start, there = (reply(app, s, LEAGUE, wide, RUN, sure, near=n) for n in (None, "45%"))
    one = {"chance": "45%", "holds": SOON}
    sent = {"chance": wide, "holds": holds, "because": RUN, "sure": sure, "thing": LEAGUE,
            "simulation": start["now"]["simulation"], "accepted": start["stands"][holds]}  # fmt: skip
    anew = sent | {"near": "45%", "reason": "you", "accepted": there["stands"][holds]}
    replies = {key("believe", "45%"): reply(app, s, LEAGUE, "45%"),
               key("believe", wide): reply(app, s, LEAGUE, wide),
               key("believe", wide, RUN, sure): start, key("believe", wide, RUN, sure, near="45%"): there,
               key("between"): between(app, s, LEAGUE, one, sent),
               key("between", near="45%"): between(app, s, LEAGUE, one, anew)}  # fmt: skip
    yes = "That is what I think" if holds == YOURS else "I think so too"
    no = [] if holds == YOURS else [["press", "I do not think so"]]
    look = ["press", "The second of you: look at it there, alone"]
    steps = [["fill", "Your chance", "45%"], ["press", "Go on"], ["press", "I think so too"],
             ["press", "I am the second"], ["fill", "Your chance", wide],
             ["fill", "What would change", "an injury"], ["press", "Go on"], ["fill", "Because", RUN],
             *([["fill", "How sure of", sure]] if sure else []), ["press", "Work it out"],
             ["press", yes], ["press", "Show us both"], ["press", "We both go by this"]]  # fmt: skip
    after = f"""
    const before=text(tree()),n=asked.length,had=JSON.stringify({{...PAIR.said.two,kept:null}});
    for(const [,b] of {json.dumps([look, *no])})await press_(b);
    const there=text(tree());await press_({json.dumps(ORIGINAL)});
    const back=text(tree()),same=JSON.stringify({{...PAIR.said.two,kept:null}})===had;
    await press_({json.dumps(look[1])});await press_({json.dumps(yes)});const taken=text(tree());
    await press_("The second of you: look again");const again=text(tree());
    await press_({json.dumps(LAST)});
    return JSON.stringify({{seen,before,there,back,same,taken,again,last:text(tree()),asked:asked.slice(n-1)}});"""
    got = play(tmp_path, json.loads(json.dumps(replies)), steps, {"vt": LEAGUE}, after)
    # Until somebody has answered there is nothing to keep, and nobody is told that the other has.
    assert not [page for page in got["seen"] if ORIGINAL in page or LAST in page]
    assert ORIGINAL in got["there"] and LAST not in got["there"]
    assert "You both go by this one." in got["before"] and "an injury" in got["before"]
    assert got["back"] == got["before"] and got["same"]  # What they settled on stands as well.
    # Once another is taken it is that one they can go back to, and it is not called the original.
    assert got["taken"] != got["before"] and "Taken before:" in got["taken"]
    assert LAST in got["again"] and ORIGINAL not in got["again"]
    assert got["last"] == got["taken"]
    asked = [json.loads(m["two"]) for of, m in got["asked"] if of == "between"]
    first, then = ({k: v for k, v in x.items() if v} for x in (sent, anew))
    assert asked == [first, first, then, then]
    assert not [m for m in got["asked"] if "injury" in json.dumps(m) or "kept" in json.dumps(m)]


def test_an_answer_is_kept_from_wherever_they_are_in_giving_another(app, tmp_path):
    s = pick(app, SOCCER, draws=4000)
    replies = {key("believe", t): reply(app, s, LEAGUE, t) for t in ("45%", "45", "35%")}
    replies[key("between")] = between(app, s, LEAGUE, {"chance": "45%", "holds": SOON},
                                      {"chance": "35%"})  # fmt: skip
    steps = [["fill", "Your chance", "45%"], ["press", "Go on"], ["press", "I think so too"],
             ["press", "I am the second"], ["fill", "Your chance", "35%"], ["press", "Go on"],
             ["press", "Only my chance"], ["press", "Show us both"]]  # fmt: skip
    ways = {
        "looking": [],
        "asked for a chance": [["press", "Say another chance"]],
        "with none given": [["press", "Say another chance"], ["fill", "Your chance", ""], ["press", "Go on"]],
        "what cannot be worked with": [["press", "Say another chance"], ["fill", "Your chance", "45"],
                                       ["press", "Go on"]],
        "changing it": [["press", "Change it"]],
        "another chance": [["press", "Say another chance"], ["fill", "Your chance", "35%"],
                           ["fill", "Your name", "Ana"], ["fill", "What would change", "a trade"],
                           ["press", "Go on"]],
    }  # fmt: skip
    after = f"""
    const before=text(tree()),got={{}};
    for(const [way,steps] of Object.entries({json.dumps(ways)})){{await press_("The first of you: look again");
     for(const [what,a,b] of steps)what==="press"?await press_(a):fill(a,b);
     const at=text(tree());await press_({json.dumps(ORIGINAL)});got[way]=[at,text(tree()),PAIR.no,PAIR.said.one.words,PAIR.said.one.edit||null]}}
    return JSON.stringify({{before,got,asked}});"""
    got = play(tmp_path, json.loads(json.dumps(replies)), steps, {"vt": LEAGUE}, after)
    for way, (_, back, no, words, edit) in got["got"].items():
        named = back.replace("Ana", "The first of you").replace(
            "The first of you", "the first of you"
        )
        assert named == got["before"].replace("The first of you", "the first of you"), way
        assert (no, words, edit) == (None, "", None), way
    at = {way: page for way, (page, *_) in got["got"].items()}
    assert "Say what it is, and your chance of it." in at["with none given"]
    assert "That cannot be worked with" in at["what cannot be worked with"]
    assert "you say 35.0%" in at["another chance"] and "a trade" in at["another chance"]
    assert "Leave it" in at["changing it"]
    # A name is not part of an answer, so one that was put in meanwhile stays.
    assert "Ana" in got["got"]["another chance"][1]
    asked = [json.loads(m["one"]) for of, m in got["asked"] if of == "between"]
    assert len(asked) == len(ways) + 1 and all(x == asked[0] for x in asked)
    assert (asked[0]["chance"], asked[0]["holds"]) == ("45%", SOON)


def test_what_they_then_say_themselves_is_not_taken_for_suggested_or_kept_near(app, tmp_path):
    s = pick(app, SOCCER, draws=4000)
    wide, own = "30% to 45%", f"wins({B}, next(5)) >= 3"
    start = reply(app, s, LEAGUE, wide)
    on = start["built_on"]["event"]
    there = reply(app, s, LEAGUE, wide, on, near="45%")
    likely = f"{100 * view(there, SOON)['reason']['value']:.0f}%"
    given = {"chance": wide, "holds": SOON}
    replies = {
        key("believe", "45%"): reply(app, s, LEAGUE, "45%"), key("believe", wide): start,
        key("believe", wide, on, near="45%"): there,
        key("believe", wide, own, near="45%"): reply(app, s, LEAGUE, wide, own, near="45%"),
        key("believe", wide, own, likely, near="45%"): reply(app, s, LEAGUE, wide, own, likely, "45%"),
        key("between"): between(app, s, LEAGUE, {"chance": "45%", "holds": SOON}, given),
    }  # fmt: skip
    steps = [["fill", "Your chance", "45%"], ["press", "Go on"], ["press", "I think so too"],
             ["press", "I am the second"], ["fill", "Your chance", wide], ["press", "Go on"],
             ["press", "I think so too"], ["press", "Show us both"]]  # fmt: skip
    run = re.fullmatch(r"wins\(\w+, next\((\d+)\)\) >= \d+", on)
    after = f"""
    const got=[],look=async()=>{{await press_("The second of you: look at it there, alone");keep()}},keep=()=>got.push({{...PAIR.said.two}});
    const back=async()=>{{PAIR.said.two={{...got[0]}};PAIR.step="two";await load()}};
    await look();
    await press_("Change it");fill("Wins","3");fill("Of its next","5");await press_("Work it out");keep();await back();
    fill("Because",{json.dumps(own)});await press_("Work it out");keep();await back();
    await press_("Say another chance");fill("Your chance","45%");await press_("Go on");keep();
    PAIR.said.two={{...got[0],near:null,because:null,reason:null,was:"at first"}};PAIR.step="both";await load();
    await press_("The second of you: look at it there, alone");const was=PAIR.said.two.was;
    here.sel.sport="another";await load();
    return JSON.stringify({{got,was,other:PAIR.said,bound:PAIR.bound,what:all(tree(),x=>x.tag==="label"&&text(x).trim()==="What").length}});"""
    got = play(tmp_path, json.loads(json.dumps(replies)), steps, {"vt": LEAGUE}, after)
    look, changed, said_, again = (
        {k: p.get(k) for k in ("chance", "because", "near", "reason", "sure")} for p in got["got"]
    )
    lent = {"chance": wide, "because": on, "near": "45%", "reason": "suggested", "sure": None}
    assert run and look == lent
    assert changed == lent | {"because": own, "reason": None, "sure": likely}
    assert said_ == lent | {"because": own, "reason": None}
    assert again == {"chance": "45%", "because": None, "near": None, "reason": None, "sure": None}
    # However often they are asked again, what they took at first is what stays in sight.
    assert got["was"] == "at first" and got["got"][0]["was"].startswith("at 30.0%, ")
    # Of another competition nobody has answered anything.
    assert (got["other"], got["bound"], got["what"]) == ({"one": {}, "two": {}}, False, 1)


def test_how_sure_somebody_is_goes_with_them_where_they_look_again(app, tmp_path):
    s, wide = pick(app, SOCCER, draws=4000), "30% to 60%"
    sure = {"because": RUN, "sure": "85%"}
    first = {"chance": "35%", "holds": SOON}
    start = reply(app, s, LEAGUE, wide, **sure)
    there = reply(app, s, LEAGUE, wide, **sure, near="35%")
    replies = {key("believe", "35%"): reply(app, s, LEAGUE, "35%"),
               key("believe", wide): reply(app, s, LEAGUE, wide),
               key("believe", wide, RUN, "85%"): start,
               key("believe", wide, RUN, "85%", near="35%"): there}  # fmt: skip
    for near in (None, "35%"):
        two = {"chance": wide, "holds": YOURS, **sure, "near": near}
        replies[key("between", near=near)] = between(app, s, LEAGUE, first, two)
    steps = [["fill", "Your chance", "35%"], ["press", "Go on"], ["press", "I think so too"],
             ["press", "I am the second"], ["fill", "Your chance", wide], ["press", "Go on"],
             ["fill", "Because", RUN], ["fill", "How sure of", "85%"], ["press", "Work it out"],
             ["press", "That is what I think"], ["press", "Show us both"],
             ["press", "The second of you: look at it there, alone"],
             ["press", "That is what I think"]]  # fmt: skip
    got = play(tmp_path, json.loads(json.dumps(replies)), steps, {"vt": LEAGUE},
               "return JSON.stringify({seen,asked});")  # fmt: skip
    told, alone, then = got["seen"][-3:]
    was, now = (f"{100 * view(d, YOURS)['with_it']['value']:.1f}%" for d in (start, there))
    assert "would be 85.0% likely, as they took it, and “" in told
    assert f"if it does {now} where they took {was}" in told and "85.0% as they said" in told
    assert f"is {now} likely" in alone and "Worked out from what you said" in alone
    assert "Your reason, and how sure you are. StatsEye worked out the rest, you took it" in then
    last = json.loads(got["asked"][-1][1]["two"])
    assert (last["sure"], last["near"], last["accepted"]) == ("85%", "35%", there["stands"][YOURS])


def test_what_somebody_said_at_first_stays_to_be_seen(app, tmp_path):
    s = pick(app, SOCCER, draws=4000)
    replies = {key("believe", t): reply(app, s, LEAGUE, t) for t in ("45%", "35%")}
    replies[key("between")] = between(app, s, LEAGUE, {"chance": "35%"}, {"chance": "45%"})
    steps = [["fill", "Your chance", "45%"], ["press", "Go on"], ["press", "Only my chance"],
             ["press", "I am the second"], ["fill", "Your chance", "45%"], ["press", "Go on"],
             ["press", "Only my chance"], ["press", "Show us both"],
             ["press", "The first of you: look again"], ["press", "Say another chance"],
             ["fill", "Your chance", "35%"], ["press", "Go on"], ["press", "Only my chance"]]  # fmt: skip
    seen = play(tmp_path, json.loads(json.dumps(replies)), steps, {"vt": LEAGUE})
    assert "At first:" not in seen[-5] and seen[-1].count("At first: 45%.") == 1


def test_what_does_not_go_together_can_be_said_again(app, tmp_path):
    s = pick(app, TABLE, draws=4000)
    out = f"champion({B})"
    replies = {key("believe", "45%"): reply(app, s, TITLE, "45%"), key("believe", "45"): reply(app, s, TITLE, "45"),
               key("believe", "45%", out, "70%"): reply(app, s, TITLE, "45%", out, "70%"),
               key("believe", "45%", "nonsense"): reply(app, s, TITLE, "45%", "nonsense")}  # fmt: skip
    steps = [["press", "Go on"], ["fill", "Your chance", "45"], ["press", "Go on"],
             ["press", "Say another chance"], ["fill", "Your chance", "45%"], ["press", "Go on"],
             ["fill", "Because", out], ["fill", "How sure of", "70%"], ["press", "Work it out"],
             ["press", "Back to what was suggested"], ["fill", "Because", "nonsense"],
             ["press", "Work it out"], ["press", "Back to what was suggested"]]  # fmt: skip
    got = play(tmp_path, json.loads(json.dumps(replies)), steps, {"vt": TITLE})
    _, empty, bare, again, offered, clash, back, lost, back2 = got
    assert "Say what it is, and your chance of it." in empty
    assert "That cannot be worked with" in bare and "Say 45%" in bare
    assert "The first of you, alone" in again and "Only my chance" in offered
    assert "The two do not go together" in clash and "come to 115%" in clash
    assert "That is what I think" not in clash and "Neither was changed to fit the other" in clash
    assert back == offered == back2 and "That cannot be worked with" in lost


def test_what_is_refused_of_the_two_can_be_looked_at_again(app, tmp_path):
    s = pick(app, SOCCER, draws=4000)
    replies = {key("believe", "45%"): reply(app, s, LEAGUE, "45%"),
               key("between"): {"refused": "the first answered of other seasons than these"}}  # fmt: skip
    steps = [["fill", "Your chance", "45%"], ["press", "Go on"], ["press", "Only my chance"],
             ["press", "I am the second"], ["fill", "Your chance", "45%"], ["press", "Go on"],
             ["press", "Only my chance"], ["press", "Show us both"],
             ["press", "The first of you: look again"],
             ["press", "Only my chance"], ["press", "Begin again"]]  # fmt: skip
    got = play(tmp_path, json.loads(json.dumps(replies)), steps, {"vt": LEAGUE})
    assert "They cannot be set side by side" in got[-4]
    assert "The first of you: you say 45.0%" in got[-3]  # And then it goes straight to both.
    assert "They cannot be set side by side" in got[-2] and "The first of you, alone" in got[-1]


@pytest.mark.parametrize(("case", "thing", "one", "two"), [
    (SOCCER, LEAGUE, {"chance": "45%", "holds": SOON}, {"chance": "45%", "holds": SOON}),
    (SOCCER, LEAGUE, {"chance": "24%"}, {"chance": "23%"}),
    (SOCCER, LEAGUE, {"chance": "45%", "holds": SOON}, {"chance": "30% to 45%", "holds": DESPITE}),
    (SOCCER, LEAGUE, {"chance": "60%"}, {"chance": "30% to 60%", "holds": SOON,
                                         "because": f"wins({B}, next(3)) >= 3"}),
    (SOCCER, LEAGUE, {"chance": "30% to 40%"}, {"chance": "50% to 60%", "holds": SOON}),
    (SOCCER, LEAGUE, {"chance": "at least 45%", "holds": SOON}, {"chance": "under 10%", "holds": SOON}),
    (TABLE, TITLE, {"chance": "30%", "holds": SOON}, {"chance": "30%", "holds": ONCE}),
    (TABLE, TITLE, {"chance": "45%", "holds": YOURS, "because": f"champion({B})", "sure": "55%"},
     {"chance": "30%"}),
    (TABLE, f"beats({C}, next)", {"chance": "60%"}, {"chance": "20%"}),
    (SOCCER, LEAGUE, {"chance": "32%"}, {"chance": "12%"}),
    (SOCCER, LEAGUE, {"chance": "40% to 50%"}, {"chance": "30% to 45%", "holds": SOON}),
    (SOCCER, LEAGUE, {"chance": "30% to 50%", "holds": YOURS, "because": RUN, "sure": "95%"},
     {"chance": "40% to 60%", "holds": DESPITE}),
    (SOCCER, LEAGUE, {"chance": "30% to 45%", "holds": DESPITE},
     {"chance": "40% to 60%", "holds": YOURS, "because": RUN, "sure": "99%"}),
])  # fmt: skip
def test_the_page_tells_all_there_is_of_the_two(app, tmp_path, case, thing, one, two):
    s = pick(app, case, draws=4000)
    d = json.loads(json.dumps(between(app, s, thing, one, two)))
    start = {"of": "x  ", "thing": thing, "step": "both", "test": None, "agreed": None,
             "said": {"one": one, "two": two}}  # fmt: skip
    html = (Path(module.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("async function foretold(")
    body = html[i : html.index("\n// What it would take:", i)]
    stubs = (STUBS.replace("HERE", json.dumps({"sel": {"sport": "x"}})).replace("GAMES", "{}")
             .replace("REPLY", json.dumps(d)))  # fmt: skip
    end = f"PAIR={json.dumps(start)};return JSON.stringify(text({{kids:await apart_(PAIR)}}));"
    told = _script(stubs + body + end, tmp_path)
    assert not [w for w in WRONG if w in told], told
    people, at = d["people"], d["chances"]["at"]
    ranged = any(p["low"] != p["high"] for p in people.values())
    shifted = [who for who, p in people.items() if p["taken"] != at[who]]
    same, together = at["one"] == at["two"], d["chances"]["together"]
    plain = bool(shifted) and not together
    assert ("so that is where you are compared" in told) == (plain and same)
    assert ("where your chances are nearest" in told) == (plain and not same)
    assert told.count("was shown it worked from") == len(shifted)
    assert ("So each stays where they were: " in told) == bool(d["chances"]["why"])
    assert (" took theirs at " in told) == bool(together)
    asks = together["asks"] if together else {}
    assert told.count("That is not theirs unless they say so.") == len(asks)
    for who, v in asks.items():
        take = people[who]["view"]
        assert "look at it there, alone" in told
        for k in ("reason", "with_it", "without_it"):  # All that would be another number is told.
            new, old = (f"{100 * x[k]['value']:.1f}%" for x in (v, take))
            assert (f"{new} likely where they took {old}" if k == "reason" else f"{new} where they took {old}") in told or new == old  # fmt: skip
    # Whose each part is, said under each of them.
    whose = {(None, None): "You said it", ("suggested", "suggested"): "StatsEye suggested it, you took it",
             ("you", "suggested"): "Your reason. StatsEye worked out the rest, you took it",
             ("you", "you"): "Your reason, and how sure you are. StatsEye worked out the rest, you took it"}  # fmt: skip
    labels = [whose[p["from"]["reason"], p["from"]["view"]] for p in people.values()]
    for label in whose.values():
        assert told.count(label) == labels.count(label), label
    head = {"same": "Nothing looked at here tells you apart", "unsettled": "not compared at the same one", "reasons": "not for the same reasons" if not ranged else "your reasons do not",
            "chances": "You give it different chances", "both": "would show it" if d["tests"].get("first") else "would say a little of it"}  # fmt: skip
    assert head[d["apart"]] in told
    if d["tests"]["why"]:
        assert d["tests"]["why"][1:] in told
        return
    for r in d["tests"]["rows"]:
        for x in (r["views"]["one"], r["views"]["two"], r):
            assert f"{100 * x['value']:.1f}%" in told
    assert ("The first result that clearly tells you apart" in told) == bool(d["tests"]["first"])
    assert ("A result that tells you apart" in told) == bool(
        d["widest"] and not d["tests"]["first"]
    )
    assert "Known by" not in told and "Last scheduled game" in told
    # Each one's row of the result that is shown: how likely they have it, and the thing now, which
    # is where they are compared and not only where they were shown.
    wanted = d["tests"]["first"] or d["widest"]
    row = next((r for r in d["tests"]["rows"] if r["event"] == wanted), d["tests"]["rows"][0])
    for who in ("one", "two"):
        has, now = (f"{100 * x:.1f}%" for x in (row["views"][who]["value"], at[who]))
        # What somebody said or took is marked as that, and all else as worked out.
        whose = ("as they said" if people[who]["holds"] == YOURS else "as they took it") if (
            people[who]["reason"] and people[who]["reason"]["event"] == row["event"]) else "worked out"  # fmt: skip
        assert re.search(rf"{re.escape(has)}\s*{whose}\s*{re.escape(now)}", told), (who, has, now)


def test_every_figure_of_statseyes_there_is_asks(app):
    s = pick(app, TABLE, draws=4000)
    d = between(app, s, TITLE, {"chance": "30%", "holds": SOON}, {"chance": "10%"})
    n = 0
    for x in figures(d):
        text = f"chance of {x['event']}" if "event" in x else f"average of {x['of']}"
        row = app.answer("ask", s, question=text)["data"]["answers"][-1]["rows"][0]
        # Views weigh seasons, so what is set beside them is the count of the seasons. One game
        # by itself has that beside the chance it is played with.
        row |= row.get("sampled") or {}
        told = x.get("asked", x)
        assert (told["value"], told["error"]) == (row["value"], row["error"]), text
        n += 1
    assert n > 8
