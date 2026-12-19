"""Two people's chances of one thing: what each is shown to hold is the view they were shown, both are
weighed over the same seasons, and nothing of it is anybody's who did not say so."""

import json
import re
from math import sqrt
from pathlib import Path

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
    app,
    figures,
    pick,
    watched,
)

from statseye.engine.future import Unsupported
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


def test_a_range_is_held_for_the_same_reason_at_the_chance_both_allow(app):
    s = pick(app, SOCCER, draws=4000)
    one, two = {"chance": "45%", "holds": SOON}, {"chance": "30% to 45%", "holds": SOON}
    reason = f"wins({B}, next(5)) >= 4"
    d = between(app, s, LEAGUE, one, two | {"because": reason})
    assert d["apart"] == "same" and d["chances"]["at"] == {"one": 0.45, "two": 0.45}
    assert d["people"]["two"]["taken"] == 0.30  # What they were shown, and took.
    d = between(app, s, LEAGUE, one, two | {"because": reason, "holds": DESPITE})
    same = between(app, s, LEAGUE, one, {"chance": "45%", "holds": DESPITE})
    assert d["apart"] == "reasons" and d["tests"] == same["tests"]


def test_what_does_not_stretch_to_the_other_is_compared_as_it_was_shown(app):
    """Three wins running could bring a third, and not 60%, however sure one is of them."""
    s = pick(app, SOCCER, draws=4000)
    two = {"chance": "30% to 60%", "holds": SOON, "because": f"wins({B}, next(3)) >= 3"}
    d = between(app, s, LEAGUE, {"chance": "60%"}, two)
    c = d["chances"]
    assert c["overlap"] and c["at"] == {"one": 0.60, "two": 0.30} and c["by"] == pytest.approx(0.3)
    assert c["why"].startswith("what the second holds does not go with 60.0%: no chance from 0")
    assert d["apart"] == "reasons"


def test_who_is_first_makes_no_difference(app):
    s = pick(app, SOCCER, draws=4000)
    a = {"chance": "45%", "holds": YOURS, "because": f"beats({B}, next)", "sure": "90%"}
    b = {"chance": "35%", "holds": SOON}
    d, e = between(app, s, LEAGUE, a, b), between(app, s, LEAGUE, b, a)
    assert (d["people"]["one"], d["people"]["two"]) == (e["people"]["two"], e["people"]["one"])
    assert (d["apart"], d["widest"], d["seasons"]) == (e["apart"], e["widest"], e["seasons"])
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
        views[who], _ = _weighed(asker, cells, YOURS, t, on, sure)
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
    assert said(body, "one") == said(json.dumps(body), "one") == {"chance": "0.45", "holds": SOON}
    assert said({"chance": "45%", "sure": "80%", "because": "x"}, "two")["holds"] == YOURS
    assert said({"chance": "45%"}, "two")["holds"] == LEAST
    # Whoever stays with the chance alone holds nothing else that they tried.
    tried = {"chance": "30% to 45%", "holds": LEAST, "because": "x", "sure": "99%"}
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
const REPLIES=__REPLIES__;function reply(of,more){const k=JSON.stringify([of,more.chance??null,more.because??null,more.sure??null]);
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


def reply(app, s, thing, chance, because=None, sure=None):
    try:
        return believe(app, s, thing, chance, because=because, sure=sure)
    except (Unsupported, ValueError) as why:
        return {"refused": str(why)}


def key(of, *more):
    return json.dumps([of, *(more + (None,) * (3 - len(more)))], separators=(",", ":"))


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
        assert "Names and your own words never leave this page." in page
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
    assert one == {"chance": "45%", "holds": SOON, "simulation": sim} and two["holds"] == DESPITE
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
    assert json.loads(got["asked"][-1][1]["one"]) == own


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
    same = at["one"] == at["two"]
    assert ("so that is where you are compared" in told) == (bool(shifted) and same)
    assert ("where your chances are nearest" in told) == (bool(shifted) and not same)
    assert told.count("was shown it worked from") == len(shifted)
    assert ("So each is compared from what they were shown." in told) == bool(d["chances"]["why"])
    # Whose each part is, said under each of them.
    whose = {(None, None): "You said it", ("suggested", "suggested"): "StatsEye suggested it, you took it",
             ("you", "suggested"): "Your reason. StatsEye worked out the rest, you took it",
             ("you", "you"): "Your reason, and how sure you are. StatsEye worked out the rest, you took it"}  # fmt: skip
    labels = [whose[p["from"]["reason"], p["from"]["view"]] for p in people.values()]
    for label in whose.values():
        assert told.count(label) == labels.count(label), label
    head = {"same": "You agree, as far as", "reasons": "not for the same reasons" if not ranged else "your reasons do not",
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
    # Each one's row of the result that is shown: how likely they have it, and the thing now, which
    # is where they are compared and not only where they were shown.
    wanted = d["tests"]["first"] or d["widest"]
    row = next((r for r in d["tests"]["rows"] if r["event"] == wanted), d["tests"]["rows"][0])
    for who in ("one", "two"):
        has, now = (f"{100 * x:.1f}%" for x in (row["views"][who]["value"], at[who]))
        assert re.search(rf"{re.escape(has)}\s*{re.escape(now)}", told), (who, has, now)


def test_every_figure_of_statseyes_there_is_asks(app):
    s = pick(app, TABLE, draws=4000)
    d = between(app, s, TITLE, {"chance": "30%", "holds": SOON}, {"chance": "10%"})
    n = 0
    for x in figures(d):
        text = f"chance of {x['event']}" if "event" in x else f"average of {x['of']}"
        row = app.answer("ask", s, question=text)["data"]["answers"][-1]["rows"][0]
        told = x.get("asked", x)
        assert (told["value"], told["error"]) == (row["value"], row["error"]), text
        n += 1
    assert n > 8
