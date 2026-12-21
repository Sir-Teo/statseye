"""How somebody's judgment is changing: their own answers in the order they gave them, the two
kinds apart, and nothing said of better or worse that the answers cannot carry."""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from test_engine_season_blind import dealer, whole
from test_engine_season_blind import through as dealt
from test_engine_season_predictions import STUBS, _script
from test_engine_season_travel import four, refused, soccer
from test_engine_season_weekon import ends, first, open_, second, through

from statseye.engine.future import Unsupported
from statseye.engine.season import develop as module
from statseye.engine.season import server
from statseye.engine.season.application import Application
from statseye.engine.season.develop import BETTER, EARLY, OPEN, STRETCH, WORSE, change, stretch
from statseye.engine.season.record import CLEAR, ENOUGH, FEW
from statseye.engine.season.travel import FREE
from statseye.engine.season.views import VIEWS

assert four and soccer and whole
START = datetime.fromisoformat("2026-12-01T09:00:00+00:00")


def seen(app, **more):
    return app.answer("develop", app.select(), **more)["data"]


def said(chances, came, kind="game", season="2018"):
    """Chances in the order they were given, a minute apart."""
    return [{"way": "round", "wall": (START + timedelta(minutes=k)).isoformat(), "kind": kind,
             "season": ["soccer", "league", season], "basis": [], "chance": p, "came": c,
             "score": (p - c) ** 2} for k, (p, c) in enumerate(zip(chances, came, strict=True))]  # fmt: skip


# What can be said of better and worse.


def test_too_few_answers_are_not_set_side_by_side():
    told = change(said([0.6] * (2 * FEW - 1), [True] * (2 * FEW - 1)))
    assert told == {"verdict": EARLY, "says": module.SAYS[EARLY], "answers": 2 * FEW - 1,
                    "needs": 2 * FEW}  # fmt: skip
    assert change([])["verdict"] == EARLY


def test_a_large_difference_of_few_answers_stays_open():
    # Ten that were mostly wrong, then ten that were mostly right. It looks like a leap, and is
    # more than three times what chance leaves open. With ten on each side nothing is said of it.
    rows = said([0.9] * 20, [k < 2 for k in range(10)] + [k < 9 for k in range(10)])
    told = change(rows)
    assert (told["verdict"], told["enough"], told["needs"]) == (OPEN, False, 2 * ENOUGH)
    assert told["by"] == pytest.approx(0.09 - 0.65) and told["early"]["answers"] == 10
    assert abs(told["by"]) > CLEAR * told["error"] > 0
    assert "within what chance alone does" in told["says"]


def test_better_and_worse_are_said_only_beyond_what_chance_leaves_open():
    n = ENOUGH
    wrong = [k % 3 == 0 for k in range(n)]  # Sure of it, and right one time in three.
    right = [k % 10 != 0 for k in range(n)]  # As sure, and right nine times in ten.
    better = change(said([0.9] * 2 * n, wrong + right))
    assert better["verdict"] == BETTER and better["enough"]
    assert better["by"] < 0 and abs(better["by"]) > CLEAR * better["error"]
    assert better["late"]["score"] < better["early"]["score"]
    worse = change(said([0.9] * 2 * n, right + wrong))
    assert worse["verdict"] == WORSE and worse["by"] == pytest.approx(-better["by"])
    # The same halves, a little apart: open, with as many answers.
    mixed = [k % 2 == 0 for k in range(2 * n)]
    told = change(said([0.6] * 2 * n, mixed))
    assert (told["verdict"], told["enough"]) == (OPEN, True)
    # An odd one in the middle belongs to neither half.
    odd = change(said([0.9] * (2 * n + 1), wrong + [True] + right))
    assert odd["early"]["answers"] == odd["late"]["answers"] == n


def test_a_stretch_says_how_near_how_sure_and_whether_too_much_was_asked():
    rows = said([0.8, 0.8, 0.6, 0.2], [True, False, True, False])
    told = stretch(rows)
    assert told["answers"] == 4 and told["seasons"] == 1
    assert told["score"] == pytest.approx((0.04 + 0.64 + 0.16 + 0.04) / 4)
    assert told["due"] == pytest.approx((0.16 + 0.16 + 0.24 + 0.16) / 4)
    assert told["sure"] == pytest.approx((0.3 + 0.3 + 0.1 + 0.3) / 4)
    assert told["over"] == pytest.approx((0.8 + 0.8 + 0.6 + 0.2 - 2) / 4)
    assert (told["from"], told["to"]) == (rows[0]["wall"], rows[-1]["wall"])
    both = stretch(rows + said([0.5], [True], season="2019"))
    assert both["seasons"] == 2


# From what was played.


def test_it_is_of_a_season_that_is_travelled_and_is_shown_before_any_answer(four):
    assert "develop" in VIEWS and "develop" in FREE
    refused("no season is being travelled", Application([four]).answer, "develop",
            Application([four]).select())  # fmt: skip
    app = dealer(four)
    d = seen(app)
    assert d["answers"] == 0 and d["ranges"] is None and d["again"] is None and d["bases"] == []
    assert {k: v["change"]["verdict"] for k, v in d["kinds"].items()} == {"game": EARLY,
                                                                         "season": EARLY}  # fmt: skip
    assert (d["stretch"], d["few"], d["enough"]) == (STRETCH, FEW, ENOUGH)
    with pytest.raises(KeyError, match="nobody called Zed"):
        seen(app, player="Zed")
    assert not isinstance(Unsupported("x"), KeyError)


def test_what_came_of_a_week_counts_once_it_was_told_and_not_before(whole):
    app = dealer(whole)
    for _ in range(3):
        through(app)
    d = seen(app)
    # The games are over within the week. How the season ended is held until it is asked for.
    assert d["kinds"]["game"]["answers"] == 3 and d["kinds"]["season"]["answers"] == 0
    assert d["ranges"] is None and d["again"] is None
    assert d["kinds"]["game"]["ways"] == {"round": 0, "blind": 0, "weekon": 3}
    # One that is on is left out until both of its answers are in.
    o = open_(app)
    first(app, o)
    assert seen(app)["kinds"]["game"]["answers"] == 3
    second(app, o)
    assert seen(app)["kinds"]["game"]["answers"] == 4
    ends(app)
    d = seen(app)
    assert d["kinds"]["season"]["answers"] == 4 and d["answers"] == 8
    assert d["ranges"]["all"]["answers"] == 4 and d["ranges"]["level"] == 0.8
    # Three of the four said the chance again and changed it. The last one kept it.
    again = d["again"]["all"]
    assert again["answers"] == 8 and again["revised"] == 3
    assert again["nearer"] + again["further"] <= again["revised"]
    whole_ = d["kinds"]["game"]["all"]
    assert whole_["answers"] == 4 and whole_["seasons"] == 1
    assert whole_["score"] == pytest.approx(
        sum(
            (0.6 - c) ** 2
            for c in (r["came"] for r in module.answers(app)[0] if r["kind"] == "game")
        )
        / 4
    )


def test_answers_go_in_the_order_they_were_given_from_each_way_of_playing(whole):
    app = dealer(whole)
    through(app)
    dealt(app, 0.7)
    through(app)
    ends(app)
    chances, ranges, again = module.answers(app)
    assert [r["wall"] for r in chances] == sorted(r["wall"] for r in chances)
    assert {r["way"] for r in chances} == {"weekon", "blind"}
    assert sum(r["way"] == "blind" for r in chances) == 1
    assert all(0 <= r["score"] <= 1 and r["kind"] in module.KINDS for r in chances)
    assert len(ranges) == 2 and len(again) == 4
    # A chance of a game and a chance of how a season ends are never counted together.
    d = seen(app)
    assert sum(k["answers"] for k in d["kinds"].values()) == d["answers"] == len(chances)
    for kind, k in d["kinds"].items():
        assert k["answers"] == sum(r["kind"] == kind for r in chances)
        assert sum(k["ways"].values()) == k["answers"]


def test_what_is_practice_is_no_part_of_it(whole):
    app = dealer(whole)
    o = open_(app)
    first(app, o, remembers="yes")
    second(app, o)
    ends(app)
    d = seen(app)
    assert d["answers"] == 0 and d["ranges"] is None and d["again"] is None


def test_what_a_chance_rests_on_is_counted_only_from_enough_answers():
    from statseye.engine.season.challenge import BASES

    rows = said([0.7] * (FEW + 2), [True] * (FEW + 2))
    for r in rows[:FEW]:
        r["basis"] = ["form"]
    rows[FEW]["basis"] = ["form", "venue"]
    told = module._bases(rows, BASES)
    assert [(b["basis"], b["answers"]) for b in told] == [("form", FEW + 1), ("venue", 1)]
    assert told[0]["score"] == pytest.approx(0.09) and told[1]["score"] is None


# The page.

PAGE = """
const signed=(v,n)=>(v>0?"+":"-")+Math.abs(v).toFixed(n);
async function view(of){return BODY}
"""


def shown(body, folder):
    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("async function developing(")
    code = html[i : html.index("// Here that ends.", i)]
    stubs = STUBS.replace("HERE", json.dumps({"sel": {}}))
    stubs = stubs[: stubs.index("const dialogs=")]
    end = "const k=await developing();return JSON.stringify({text:text({kids:[k].flat(9)})});"
    text = _script(stubs + PAGE.replace("BODY", json.dumps(body)) + code + end, folder)["text"]
    for wrong in ("undefined", "NaN", "[object", "null"):
        assert wrong not in text, wrong
    return " ".join(text.split())


def test_the_page_says_what_is_open_and_what_is_better(whole, tmp_path, monkeypatch):
    app = dealer(whole)
    text = shown(seen(app), tmp_path)
    assert "Nothing of your own is settled yet." in text and "is said from 60 on" in text
    through(app)
    ends(app)
    text = shown(seen(app), tmp_path)
    assert "Who wins a game" in text and "It takes 20, and there is 1." in text
    assert "Your ranges" in text and "What you said again a week on" in text
    # With enough answers that were first far off and then near, it says so.
    n = ENOUGH
    rows = said([0.9] * 2 * n, [k % 3 == 0 for k in range(n)] + [k % 10 != 0 for k in range(n)])
    monkeypatch.setattr(module, "answers", lambda app, who=None: (rows, [], []))
    text = shown(seen(app), tmp_path)
    assert "Better. Your later answers were nearer" in text and "In stretches of 10" in text
    assert "The earlier half" in text and "All of them" in text
    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    assert '["develop","Your judgment"]' in html and "develop:developing" in html


def test_an_answer_of_a_round_behind_a_clock_goes_in_by_when_it_was_given(four):
    from test_engine_season_challenge import all_of, week
    from test_engine_season_travel import Wall, noons

    (at,) = noons(four, 4)
    wall = Wall()
    app = week(four, at, team="corran", wall=wall)
    games = [a for a in app.round.asks if a["kind"] == "games"]
    given = wall.now
    all_of(app, 0.8)
    assert seen(app)["answers"] == 0  # Nothing of it is over yet.
    wall.now += timedelta(days=3)
    app.act({"do": "advance", "by": "week"})
    chances, ranges, again = module.answers(app)
    assert len(chances) == len(games) and not ranges and not again
    assert {r["way"] for r in chances} == {"round"} and {r["kind"] for r in chances} == {"game"}
    # When it was said on the wall, and not the day of the season it was said of.
    assert {r["wall"] for r in chances} == {given.isoformat(timespec="seconds")}
    assert all(r["basis"] == ["feeling"] and r["chance"] == 0.8 for r in chances)
    assert [(b["basis"], b["answers"]) for b in seen(app)["bases"]] == [("feeling", len(games))]
    d = seen(app)
    assert d["kinds"]["game"]["ways"]["round"] == len(games)
    assert d["first"] == d["last"] == given.isoformat(timespec="seconds")
    # A second go at the same games adds nothing: one game is one trial.
    app.act({"do": "reset"})
    all_of(app, 0.1)
    app.act({"do": "advance", "by": "week"})
    assert seen(app)["answers"] == len(games)
