"""That the question answered is the one that was asked, and the same one wherever it is asked."""

import itertools
import json
from pathlib import Path

import numpy as np
import pytest
from test_engine_season_edition import _script

from statseye.engine.future import Unsupported
from statseye.engine.season import published, synthetic
from statseye.engine.season.application import Application
from statseye.engine.season.ask import Lacking, Mistake, World
from statseye.engine.season.ask import event as made
from statseye.engine.season.places import invented, league
from statseye.engine.season.server import respond

A, B, C, D = synthetic.four().competition.ids
CUT = {"cutoff": "2026-11-10T12:00:00Z", "draws": 600}
UNDER_WAY = "2026-11-11T23:30:00Z"
"""Half an hour into both games of the day."""
FORCED = {"force": {"game-11-1": {"winner": C}}}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return Application([league(tmp_path_factory.mktemp("same") / "four.sqlite")], patience=None)


def asked(app, question, selection=CUT, **more):
    """Every answer there is: of the season as it was, and with what was put in."""
    return app.answer("ask", app.select(selection), question=question, **more)["data"]["answers"]


def row(app, question, selection=CUT, **more):
    (found,) = asked(app, question, selection, **more)[0]["rows"]
    return found


# Games still to come, and games of the whole season.


@pytest.mark.parametrize(("verb", "what"), [("win", "wins"), ("lose", "losses")])
def test_more_games_are_those_still_to_come(app, verb, what):
    more = row(app, f"How many more games will Corran {verb}?")
    (read,), counts = more["reads"], more.get("counts")
    assert [g["game"] for g in read["games"]] == ["game-11-1", "game-12-2"] and counts is None
    assert more["value"] == row(app, f"average of {what}(corran, next(2))")["value"]
    # The whole season is another question, and says what it is made of.
    whole = row(app, f"How many games will Corran {verb}?")
    (made,) = whole["counts"]
    assert whole["value"] == pytest.approx(made["so_far"] + more["value"])
    assert (made["says"], made["left"]) == (f"{what}(corran)", 2)
    assert row(app, f"average of {what}(corran)")["value"] == whole["value"]


def test_both_figures_are_the_ones_the_review_worked_out(app):
    found = [row(app, f"How many more games will Corran {v}?")["value"] for v in ("win", "lose")]
    assert [round(x, 4) for x in found] == [0.9217, 1.0783] and sum(found) == pytest.approx(2)


def test_what_is_left_adds_up_to_the_season_for_every_team(app):
    """Counted here from the results themselves, and not by the code under test."""
    for cut in ("2026-11-06T12:00:00Z", CUT["cutoff"], UNDER_WAY, "2026-11-12T12:00:00Z"):
        s = CUT | {"cutoff": cut}
        season = app.world(app.select(s)).season
        for t in (A, B, C, D):
            own = [f for f in season.regular if t in f.sides]
            done = [f for f in own if f.status == "settled"]
            won = sum((f.result.winner == 1) == (f.home == t) for f in done)
            for what, so_far in (("wins", won), ("losses", len(done) - won)):
                whole = row(app, f"average of {what}({t})", s)
                assert whole["counts"][0]["so_far"] == so_far
                assert whole["counts"][0]["left"] == len(own) - len(done)
                left = row(app, f"average of {what}({t}, left)", s)["value"]
                assert whole["value"] == pytest.approx(so_far + left)


def test_a_game_under_way_is_still_to_come_and_is_said_to_have_begun(app):
    s = CUT | {"cutoff": UNDER_WAY}
    (answer,) = asked(app, "How many more games will Corran win?", s)
    (read,) = answer["rows"][0]["reads"]
    assert [(g["game"], g["under_way"]) for g in read["games"]] == [
        ("game-11-1", True), ("game-12-2", False)]  # fmt: skip
    assert "(game-11-1, under way), Dunmere at Corran (game-12-2)" in answer["text"]


def test_a_team_with_none_left_wins_none_more(app):
    """Both its games are called off: it has none left, and the rest of the league has."""
    s = CUT | {"scenario": {"cancel": ["game-11-1", "game-12-2"]}}
    was, now = asked(app, "How many more games will Corran win?", s)
    assert was["rows"][0]["value"] > 0 and now["rows"][0]["value"] == 0
    assert now["rows"][0]["reads"][0]["games"] == []
    assert "wins(corran, left): no game, as none is left" in now["text"]
    (_, whole) = asked(app, "average of wins(corran)", s)
    assert whole["rows"][0]["value"] == pytest.approx(3)
    assert whole["rows"][0]["counts"][0] == {"says": "wins(corran)", "so_far": 3, "left": 0}
    assert app.world(app.select(s)).future.team(C).wins_left().label == "Corran wins over no game"
    # Put in with ``if``, the games are still the ones the question was read of.
    with pytest.raises(Unsupported, match="game-11-1 is not played once the changes are made"):
        asked(app, "average of wins(corran, left) if cancel(game-11-1)")


def test_the_table_is_over_in_the_playoffs(app):
    for cut in ("2026-11-14T12:00:00Z", "2026-11-16T12:00:00Z"):
        with pytest.raises(Lacking, match=r"the table is over.*games_won\(corran, final\)"):
            asked(app, "How many more games will Corran win?", CUT | {"cutoff": cut})


@pytest.mark.parametrize(("sentence", "question"), [
    ("Will Corran win at least 2 more games?", "chance of wins(corran, left) >= 2"),
    ("Will Corran lose exactly one more game?", "chance of losses(corran, left) = 1"),
    ("How many games will Corran win the rest of the season?", "average of wins(corran, left)"),
    ("How many more games will Corran win over its next 2 games?",
     "average of wins(corran, next(2))"),
    ("expected remaining wins for Corran", "average of wins(corran, left)"),
    ("Expected wins for Corran over its remaining games", "average of wins(corran, left)"),
    ("Will Corran win at least 4 games?", "chance of wins(corran) >= 4"),
])  # fmt: skip
def test_which_games_a_sentence_means_is_read_from_its_words(app, sentence, question):
    (answer,) = asked(app, sentence)
    assert answer["question"] == question and answer["said"] == sentence


def test_more_by_a_day_is_refused_and_not_read_as_the_season_so_far(app):
    with pytest.raises(Mistake, match="has those so far in it. Leave out 'more'"):
        asked(app, "How many more games will Corran win by 2026-11-12?")


# One thing is counted once.

SAME = [
    ("beats(corran, next)", "beats(corran, game-11-1)"),
    ("beats(corran, next)", "beats(corran, alder-bay)"),
    ("beats(corran, next)", "beats(corran, alder-bay, 2026-11-11)"),
    ("beats(corran, next)", "loses(alder-bay, next)"),
    ("loses(corran, game-11-1)", "beats(alder-bay, corran)"),
    ("(not beats(corran, next))", "loses(corran, next)"),
    ("(not (not champion(corran)))", "champion(corran)"),
    ("(wins(corran, next(1)) = 1)", "beats(corran, next)"),
    ("(wins(corran, next(1)) >= 1)", "beats(corran, game-11-1)"),
    ("(losses(corran, next(1)) < 1)", "beats(corran, next)"),
    ("(wins(corran, next(2)) >= 1)", "(wins(corran, left) >= 1)"),
    ("(wins(corran) > 3)", "(wins(corran) >= 4)"),
    ("first(brinmouth)", "(seed(brinmouth) = 1)"),
    ("playoffs(corran)", "reaches(corran, semifinals)"),
    ("meets(corran, dunmere, final)", "meets(dunmere, corran, final)"),
    ("(wins(corran) > 3)", "(not (wins(corran) <= 3))"),
    ("(4 <= wins(corran))", "(wins(corran) > 3)"),
    ("(wins(corran) between 4 and 5)", "(wins(corran) >= 4 and not (wins(corran) > 5))"),
    ("(wins(corran) > wins(dunmere))", "(wins(dunmere) < wins(corran))"),
    ("(champion(corran) and beats(dunmere, next))", "(beats(dunmere, next) and champion(corran))"),
    ("(champion(corran) or champion(dunmere))", "(champion(dunmere) or champion(corran))"),
]
APART = [
    ("beats(corran, next)", "beats(corran, dunmere)"),
    ("beats(corran, next)", "loses(corran, next)"),
    ("beats(corran, next)", "beats(brinmouth, next)"),
    ("beats(corran, next)", "champion(corran)"),
    ("(wins(corran) > 3)", "(wins(corran) > 4)"),
    ("(wins(corran, left) >= 1)", "(wins(corran) >= 1)"),
    ("(wins(corran, next(1)) >= 1)", "(wins(corran, next(2)) >= 1)"),
    ("(champion(corran) and beats(dunmere, next))", "(champion(corran) or beats(dunmere, next))"),
]


def _seasons(app, event):
    world = app.world(app.select(CUT))
    _, found = made(World(future=world.before), event)
    return found.holds(world.before.columns)


@pytest.mark.parametrize(("one", "two"), SAME)
def test_one_thing_said_in_two_ways_is_not_counted_twice(app, one, two):
    assert np.array_equal(_seasons(app, one), _seasons(app, two))  # They are one, seen otherwise.
    for pair in ((one, two), (two, one)):
        with pytest.raises(Mistake, match="count takes each thing once"):
            asked(app, f"chance of count({', '.join(pair)}) = 2")


@pytest.mark.parametrize(("one", "two"), APART)
def test_two_things_are_counted_as_two(app, one, two):
    both = int((_seasons(app, one) & _seasons(app, two)).sum())
    found = row(app, f"chance of count({one}, {two}) = 2")
    assert found["value"] * 600 == pytest.approx(both, abs=1)  # A season left open is not counted.


def test_the_title_of_a_table_is_its_place_by_another_name(tmp_path):
    """Where no round follows the table, whoever ends in its first place is the champion."""
    (place,) = [p for p in invented(tmp_path, ["soccer"])]
    soccer = Application([place], patience=None)
    s = soccer.select({"draws": 200})
    t = soccer.world(s).season.competition.ids[0]
    for q in (f"champion({t}), finishes({t}, champion)", f"finishes({t}, champion), champion({t})"):
        with pytest.raises(Mistake, match="are the same thing"):
            soccer.answer("ask", s, question=f"chance of count({q}) = 2")


def test_things_that_only_happen_together_are_counted_with_a_word_on_it(app):
    """Being in the final and playing a game of it are two things as they are said, and one in
    every season: nothing in the words says so."""
    one, two = "reaches(corran, final)", "(games(corran, final) >= 1)"
    assert np.array_equal(_seasons(app, one), _seasons(app, two))
    (answer,) = asked(app, f"chance of count({one}, {two}) = 2")
    assert any("happen in the very same simulated seasons" in n for n in answer["notes"])
    (other,) = asked(app, "chance of count(reaches(corran, final), champion(corran)) = 2")
    assert not any("very same simulated seasons" in n for n in other["notes"])


def test_of_each_team_one_thing_for_some_is_said_of_those(app):
    """Corran's next game is game-11-1, so for that team alone the two are one."""
    (answer,) = asked(app, "chance of count(beats(team, next), beats(corran, game-11-1)) = 2 "
                           "for each team")  # fmt: skip
    found = {r["team"]: r for r in answer["rows"]}
    assert "are the same thing" in found[C]["why"] and found[C]["value"] is None
    assert all(found[t]["value"] is not None for t in (A, B, D))


# What is sent with a question is asked, or refused by its name.


@pytest.mark.parametrize("more", [
    c for n in (1, 2, 3) for c in itertools.combinations(("team", "time", "given"), n)])  # fmt: skip
def test_what_is_sent_beside_a_question_is_never_let_go(app, more):
    values = {"team": C, "time": "next 2", "given": "Corran wins its next game"}
    s, sent = app.select(CUT), {k: values[k] for k in more}
    with pytest.raises(ValueError, match="written out takes no") as why:
        app.answer("ask", s, question="chance of beats(corran, next)", **sent)
    for k in ("team", "time", "given"):
        assert (f"{k} beside it" in str(why.value) or f"{k} or " in str(why.value)) == (k in more)
    assert ("given EVENT" in str(why.value)) == ("given" in more)
    code, _, body = respond(app, "/api/ask", {
        "s": json.dumps(CUT), "question": "chance of beats(corran, next)", **sent})  # fmt: skip
    assert code == 422 and json.loads(body)["refused"] == str(why.value)


def test_a_condition_is_asked_where_it_belongs(app):
    assert row(app, "chance of beats(corran, next) given beats(corran, next)")["value"] == 1
    s = app.select(CUT)
    put = app.answer("ask", s, team=C, target="champion", given="Corran wins its next game")
    ((own,),) = (a["rows"] for a in put["data"]["answers"])
    assert own["value"] == row(app, "chance of champion(corran) given beats(corran, next)")["value"]
    for alone in ({"given": "Corran wins its next game"}, {"time": "next 2"}):
        with pytest.raises(ValueError, match="goes with a target"):
            app.answer("ask", s, **alone)


# The same in Ask and in Insight.

BACK = 2
OF = {
    "chance of champion({t})": "chance",
    "chance of wins({t}) >= 4": "chance",
    "chance of wins({t}, left) >= 1": "chance",
    "chance of beats({t}, next)": "chance",
    "chance of wins({t}, next(2)) = 2 and playoffs({t})": "chance",
    "average of wins({t})": "average",
    "average of wins({t}, left)": "average",
    "average of losses({t}, next(2))": "average",
    "average of wins({t}, 2026-11-12)": "average",
}
MODIFIERS = {
    "given": " given beats(brinmouth, dunmere)",
    "each": " for each team",
    "top": " top 2",
    "if": " if game-12-1 = alder-bay",
    "scenario": None,  # These two are of the selection.
    "under way": None,
}
REFUSED = {"if": "'if' is not asked of two times", "scenario": "what was put in is no part"}


def _put(of, modifiers):
    """One question and one selection, with each modifier in its place."""
    text = of.format(t="team" if "each" in modifiers else C)
    for m in ("each", "given", "if", "top"):
        text += MODIFIERS[m] if m in modifiers else ""
    s = dict(CUT)
    if "under way" in modifiers:
        s["cutoff"] = UNDER_WAY
    if "scenario" in modifiers:
        s["scenario"] = FORCED
    return text, s


PAIRS = [c for n in (0, 1, 2) for c in itertools.combinations(
    ("given", "each", "top", "if", "scenario", "under way"), n)
    if "top" not in c or "each" in c]  # fmt: skip


@pytest.mark.parametrize("modifiers", PAIRS, ids=lambda m: "+".join(m) or "plain")
@pytest.mark.parametrize("of", OF)
def test_insight_answers_what_ask_answers_or_names_what_it_does_not_take(app, of, modifiers):
    text, selection = _put(of, modifiers)
    s = app.select(selection)
    told = app.answer("ask", s, question=text)["data"]["answers"]
    assert len(told) == (2 if "scenario" in modifiers else 1)
    if refused := [m for m in modifiers if m in REFUSED]:
        with pytest.raises(Unsupported) as why:
            app.answer("insight", s, of="asked", question=text, back=BACK)
        assert any(REFUSED[m] in str(why.value) for m in refused)
        return
    d = app.answer("insight", s, of="asked", question=text, back=BACK)["data"]
    (own,) = told
    assert (d["question"], d["shown"]) == (own["question"], own["shown"])
    assert d["now"]["simulation"] == own["basis"]["simulation_id"]
    same = lambda r, v, reads, counts: (r.get("team"), v, reads, counts)  # noqa: E731
    assert [same(r, r["now"], r["reads"][1], r["counts"][1]) for r in d["rows"]] == [
        same(r, r["value"], r.get("reads", []), r.get("counts", [])) for r in own["rows"]]  # fmt: skip
    # And the earlier side is Ask's own at the earlier time, for the same teams.
    then = app.answer("ask", app.select(selection | {"cutoff": d["was"]["cutoff"]}),
                      question=text.replace(MODIFIERS["top"], ""))  # fmt: skip
    was = {r.get("team"): r["value"] for r in then["data"]["answers"][0]["rows"]}
    assert {r.get("team"): r["was"] for r in d["rows"]} == {
        r.get("team"): was[r.get("team")] for r in d["rows"]}  # fmt: skip


@pytest.mark.parametrize("scenario", [None, FORCED], ids=["plain", "scenario"])
@pytest.mark.parametrize("what", ["champion", "reaches final"])
def test_what_is_to_come_is_of_the_season_that_is_selected(app, scenario, what):
    s = app.select(CUT | ({"scenario": scenario} if scenario else {}))
    event = {"champion": "champion(corran)", "reaches final": "reaches(corran, final)"}[what]
    answers = app.answer("ask", s, question=f"chance of {event}")["data"]["answers"]
    own = answers[-1]
    d = app.answer("insight", s, of="together", team=C, what=what)["data"]
    assert d["now_at"] == own["rows"][0]["value"]
    g = app.answer("insight", s, of="games", what=what)["data"]
    for side in (d["now"], g["now"]):
        assert side["simulation"] == own["basis"]["simulation_id"]
        assert side["put_in"] == scenario
    # A game whose result was put in has nothing left to tell.
    named = {x["game"] for x in g["games"]}
    assert ("game-11-1" in named) == (scenario is None) and "game-11-2" in named


def test_the_top_few_are_the_same_few_at_both_times(app):
    q = "chance of champion(team) for each team"
    s = app.select(CUT)
    every = app.answer("insight", s, of="asked", question=q, back=BACK)["data"]
    assert every["ranked"] is None and len(every["rows"]) == 4
    for n in (1, 2, 3):
        d = app.answer("insight", s, of="asked", question=f"{q} top {n}", back=BACK)["data"]
        assert d["ranked"] == {"top": n, "by": "now", "of": 4}
        best = sorted(every["rows"], key=lambda r: -r["now"])[:n]
        assert d["rows"] == best


@pytest.mark.parametrize("question", [
    "stakes of champion(corran)", "spread of wins(corran)", "distribution of wins(corran)",
    "path to champion(corran) at 50%"])  # fmt: skip
def test_what_is_not_asked_of_two_times_is_refused_by_its_name(app, question):
    with pytest.raises(Unsupported, match=f"'{question.split()[0]}' is not asked of two times"):
        app.answer("insight", app.select(CUT), of="asked", question=question, back=BACK)


def test_the_page_says_what_each_side_was_read_of(app, tmp_path):
    """Beside an answer stand the games it was read of, with any that has begun, what a total has
    in it already, and whose ranking it is."""
    html = (Path(published.__file__).parent / "application.html").read_text(encoding="utf-8")
    cut = lambda a, b: html[html.index(a) : html.index(b, html.index(a))]  # noqa: E731
    stubs = """
const SHELL={games:{}},gameLink=x=>x,code=t=>"`"+t+"`",plural=(n,w)=>`${n} ${w}${n===1?"":"s"}`;
const note=t=>[t].flat(9).join("");
"""
    code = cut("// What a total is made of", "// A question put together") + cut(
        "const scopeOf=", "\n\n")  # fmt: skip
    s = app.select(CUT | {"cutoff": UNDER_WAY})

    def said(question):
        d = app.answer("insight", s, of="asked", question=question, back=BACK)["data"]
        source = f"return JSON.stringify(scopeOf({json.dumps(d)}).filter(Boolean));"
        return _script(stubs + code + source, tmp_path)

    assert said("average of wins(corran, left)") == [
        "Then, `wins(corran, left)` is Corran at Brinmouth, under way; Corran at Alder Bay; "
        "Dunmere at Corran",
        "Now, `wins(corran, left)` is Corran at Alder Bay, under way; Dunmere at Corran"]  # fmt: skip
    assert said("average of wins(corran)") == [
        "Then, `wins(corran)` is over the whole table: 3 so far, and 3 games left",
        "Now, `wins(corran)` is over the whole table: 3 so far, and 2 games left"]  # fmt: skip
    assert said("chance of champion(team) for each team top 2") == [
        "The 2 of 4 teams that lead now, as Ask has them, and the same teams then."]  # fmt: skip
    assert said("chance of champion(corran)") == []
