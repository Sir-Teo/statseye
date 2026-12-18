"""One place to ask a season eight questions: each answered by the view that answers it, with
what kind of answer it is, whether it is supported and why not, and what it rests on; and the
same answer however it is asked."""

import json
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("numpy")

from statseye.core import stamp
from statseye.engine.season import centre
from statseye.engine.season.application import Application
from statseye.engine.season.places import invented
from statseye.engine.season.server import _given, respond
from statseye.engine.season.timeline import _asked

DRAWS = 400
DAYS = {"basketball": "2026-10-28", "soccer": "2027-03-01"}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    folder = tmp_path_factory.mktemp("centre")
    return Application(invented(folder, ("basketball", "soccer")), patience=None,
                       editions=folder / "editions")  # fmt: skip


def _select(app, sport, **more):
    return app.select({"sport": sport, "draws": DRAWS, "date": DAYS[sport]} | more)


def _simulation(app, s):
    world = app.world(s)
    return world.after and world.after.id


def test_every_question_is_listed_with_whether_it_can_be_answered(app):
    basketball, soccer = (centre.catalogue(app, _select(app, x)) for x in DAYS)
    assert [q["question"] for q in basketball["questions"]] == [
        "winner", "score", "first", "what-if", "matters", "path", "why", "then"]  # fmt: skip
    told = {q["question"]: (q["status"], q["why"]) for q in basketball["questions"]}
    assert told["score"] == ("unavailable", centre._NO_SCORES)
    assert told["winner"] == told["first"] == ("supported", None)
    assert told["what-if"][0] == "conditional" and "put in" in told["what-if"][1]
    # A way there is results put in, on the same terms as what-if.
    assert told["path"] == told["what-if"]
    assert {q["question"]: q["status"] for q in soccer["questions"]}["score"] == "supported"
    for q in basketball["questions"]:
        assert q["kind"] == centre.BY[q["question"]].kind and q["view"]
    over, opening = ({q["question"]: (q["status"], q["why"]) for q in centre.catalogue(
        app, _select(app, "basketball", date=d))["questions"]} for d in ("2026-12-31", "2026-10-15"))  # fmt: skip
    # Over, no game is left to put a result in or to matter; what happened still answers.
    for key in ("what-if", "matters", "path"):
        assert over[key] == ("unavailable", "no game of the season is left")
    assert over["why"] == over["first"] == over["then"] == ("supported", None)
    # At its opening, a week before is not on record.
    assert opening["then"][0] == "unavailable" and "is on record from" in opening["then"][1]


@pytest.mark.parametrize(("sport", "date", "team"), [
    ("basketball", "2026-10-28", "corran"),  # under way
    ("basketball", "2026-10-15", "corran"),  # held to its opening: no game the next day
    ("basketball", "2026-12-31", "corran"),  # over: no game left
    ("soccer", "2027-03-01", "redfield"),
])  # fmt: skip
def test_the_catalogue_says_what_asking_gives(app, sport, date, team):
    """A question that needs nothing is answered as listed, and why. One listed as unavailable
    is unavailable when asked. One of a team is answered as listed, or is unavailable for that
    team alone."""
    s = app.select({"sport": sport, "draws": DRAWS, "date": date})
    for listed in centre.catalogue(app, s)["questions"]:
        q = centre.BY[listed["question"]]
        told = centre.ask(app, s, q.key, **({"team": team} if q.needs else {}))
        if not q.needs and q.key != "then":
            assert (told["status"], told["why"]) == (listed["status"], listed["why"])
        elif listed["status"] == "unavailable":
            assert told["status"] == "unavailable"
        else:
            assert told["status"] in (listed["status"], "unavailable")


def test_who_wins_tomorrow_accounts_for_every_game_of_the_day(app):
    s = _select(app, "basketball")
    a = centre.ask(app, s, "winner")
    e = app.answer("edition", s)["data"]
    assert (a["status"], a["kind"], a["answer"]["day"]) == ("supported", "probability", e["for"])
    assert [g["game"] for g in a["answer"]["games"]] == [g["id"] for g in e["games"]]
    assert a["answer"]["accounted"] == e["accounted"]
    for g in a["answer"]["games"]:
        if g["favourite"] is not None:
            side = "home" if g["favourite"] == g["home"] else "away"
            assert g["chance"][side] == max(g["chance"]["home"], g["chance"]["away"])
    assert a["from"] == {"view": "edition", "selection": s.id, "cutoff": stamp(s.cutoff),
                         "draws": DRAWS, "seed": 42, "edition": e["id"],
                         "simulation": _simulation(app, s)}  # fmt: skip
    empty = centre.ask(app, s, "winner", day="2026-10-30")
    assert (empty["status"], empty["why"]) == ("unavailable", "no game is set for 2026-10-30")


def test_the_likeliest_scores_where_scores_are_told_and_why_not_where_not(app):
    s = _select(app, "soccer")
    a = centre.ask(app, s, "score", top="4")
    assert a["status"] == "supported" and a["answer"]["games"]
    plan = app.world(s).future.plan
    for g in a["answer"]["games"]:
        law, held = plan.ends(g["game"]), {}
        for home, away, p in zip(law.home, law.away, law.chance, strict=True):
            held[(int(home), int(away))] = held.get((int(home), int(away)), 0.0) + float(p)
        best = sorted(held.items(), key=lambda x: (-x[1], x[0]))[:4]
        assert [((x["home"], x["away"]), x["chance"]) for x in g["scores"]] == best
    b = centre.ask(app, _select(app, "basketball"), "score")
    assert (b["status"], b["why"], b["answer"]) == ("unavailable", centre._NO_SCORES, None)
    assert all(len(g["margins"]) == 3 for g in b["nearest"]["games"])


def test_who_finishes_first_is_one_team_in_every_season(app):
    for sport, place in (("basketball", "first"), ("soccer", "champion")):
        a = centre.ask(app, _select(app, sport), "first")
        assert a["status"] == "supported"
        for group in a["answer"]["groups"]:
            assert group["place"] == place
            chances = [t["chance"] for t in group["teams"]]
            assert chances == sorted(chances, reverse=True)
            # A season in which only a tie-break would settle first place counts for each team
            # tied: one more for each team past the first, and only in a season left open.
            more = (len(chances) - 1) * a["answer"]["unresolved"]
            assert 1 - 1e-9 <= sum(chances) <= 1 + more + 1e-9


def test_what_if_puts_the_result_of_the_team_s_next_game_in(app):
    s = _select(app, "basketball")
    a = centre.ask(app, s, "what-if", team="corran")
    assert (a["status"], a["kind"]) == ("conditional", "intervention")
    left = sorted((f for f in app.world(s).future.season.remaining if "corran" in f.sides),
                  key=lambda f: (f.starts, f.id))  # fmt: skip
    assert a["answer"]["game"] == left[0].id
    stake = app.answer("outcome", s, id=left[0].id, team="corran")["data"]["stake"]
    assert a["answer"]["if"] == {"loses": stake["lost"], "wins": stake["won"]}
    assert a["answer"]["worth"] == stake["worth"]
    apart = next(f for f in app.world(s).future.season.remaining if "corran" not in f.sides)
    no = centre.ask(app, s, "what-if", team="corran", game=apart.id)
    assert (no["status"], no["why"]) == ("unavailable", f"corran does not play in {apart.id}")


def test_the_games_that_matter_most_come_first_and_add_back_up(app):
    s = _select(app, "basketball")
    a = centre.ask(app, s, "matters", team="corran", top="3")
    games = a["answer"]["games"]
    assert len(games) == 3 and a["kind"] == "conditional"
    assert [g["moves"] for g in games] == sorted((g["moves"] for g in games), reverse=True)
    for g in games:
        back = sum(b["chance"] * b["then"] for b in g["branches"] if b["then"] is not None)
        assert back == pytest.approx(g["baseline"])
    future = app.world(s).future
    best = future.leverage(_asked(future, "corran")["champion"], top=1)[0]
    assert games[0]["fixture"] == best.fixture


def test_a_way_there_is_the_path_search_s_or_why_there_is_none(app):
    s = _select(app, "basketball", draws=2000)
    found = centre.ask(app, s, "path", team="alder-bay", level="0.6")
    t = app.answer("takes", s, question="champion(alder-bay)", level="0.6")["data"]
    assert (found["status"], found["kind"]) == ("conditional", "intervention") and t["steps"]
    assert found["answer"]["steps"] == t["steps"] and found["answer"]["reached"] == t["reached"]
    assert found["from"]["simulation"] == _simulation(app, s)
    none = centre.ask(app, s, "path", team="corran", level="0.9")
    t = app.answer("takes", s, question="champion(corran)", level="0.9")["data"]
    assert (none["status"], none["why"], none["answer"]) == ("unavailable", t["why"], None)
    # Refused, an answer still names the seasons it was asked of.
    assert none["from"]["simulation"] == _simulation(app, s)


def test_why_it_moved_is_each_game_that_moved_it_the_most_first(app):
    s = _select(app, "basketball")
    a = centre.ask(app, s, "why", team="corran", top="3")
    t = app.answer("trace", s, team="corran", what="champion")["data"]
    assert a["kind"] == "attribution" and a["answer"]["now"] == t["now"]["chance"]
    moved = [x for x in t["steps"] if x.get("change") is not None]
    assert a["answer"]["most"] == sorted(moved, key=lambda x: (-abs(x["change"]), x["at"],
                                                               x.get("fixture") or ""))[:3]  # fmt: skip


def test_what_was_believed_then_is_rebuilt_and_what_was_said_then_is_kept_apart(app):
    s = _select(app, "basketball")
    a = centre.ask(app, s, "then", days=7)
    rebuilt = a["answer"]["rebuilt"]
    assert rebuilt["cutoff"] == stamp(s.cutoff - timedelta(days=7))
    then = app.select({"sport": "basketball", "draws": DRAWS, "cutoff": rebuilt["cutoff"]})
    # Asked as of then, and nothing else: not of the later day it was asked from.
    assert rebuilt["selection"] == then.id
    assert rebuilt["first"] == centre.ask(app, then, "first")["answer"]
    assert a["answer"]["kept"]["status"] == "unavailable"
    assert "kept" in a["answer"]["kept"]["why"] or "edition" in a["answer"]["kept"]["why"]
    made = app.answer("edition", then)["data"]
    app.editions.keep(made)
    kept = centre.ask(app, s, "then", days=7)["answer"]["kept"]
    assert kept == {"status": "supported", "at": rebuilt["cutoff"], "edition": made["id"],
                    "issued": made["issued"]}  # fmt: skip


def test_the_same_question_gets_the_same_answer_however_it_is_asked(app, capsys):
    from statseye.engine.season.__main__ import main

    s = _select(app, "basketball")
    for question, more in (("winner", {}), ("first", {}), ("matters", {"team": "corran"})):
        once = centre.ask(app, s, question, **more)
        assert centre.ask(app, s, question, **more) == once
        served = app.answer("centre", s, **_given("centre", {"question": question} | more))
        assert served["data"] == once
        code, kind, text = respond(app, "/api/centre", {"s": json.dumps(s.to_dict()),
                                                         "question": question, **more})  # fmt: skip
        assert (code, kind, json.loads(text)["data"]) == (200, "application/json", once)
        given = [x for k, v in ({"question": question} | more).items()
                 for x in ("--with", f"{k}={v}")]  # fmt: skip
        assert main(["app", "--sport", "basketball", "--view", "centre", "--select",
                     json.dumps({"draws": DRAWS, "date": DAYS["basketball"]}), *given]) == 0  # fmt: skip
        assert json.loads(capsys.readouterr().out)["data"] == once


def test_a_question_asked_wrongly_is_refused_with_what_it_takes(app):
    s = _select(app, "basketball")
    with pytest.raises(KeyError, match="there is no question called 'who'"):
        centre.ask(app, s, "who")
    with pytest.raises(ValueError, match="what-if needs team .*give team"):
        centre.ask(app, s, "what-if")
    with pytest.raises(ValueError, match="level is not one of them"):
        centre.ask(app, s, "winner", level="0.5")
    with pytest.raises(ValueError, match="name a question to give it team"):
        app.answer("centre", s, team="corran")


def test_the_likeliest_ends_count_each_end_once_with_all_its_chance():
    ends = [(1, 0), (0, 0), (1, 0), (2, 1)]
    assert centre._likeliest(ends, [0.2, 0.4, 0.3, 0.1], 2) == [
        {"home": 1, "away": 0, "chance": 0.5}, {"home": 0, "away": 0, "chance": 0.4}]  # fmt: skip
    # Of two as likely, the lower first; a margin is an end of one number.
    assert centre._likeliest([(3,), (-2,), (3,)], [0.25, 0.5, 0.25], 2) == [
        {"margin": -2, "chance": 0.5}, {"margin": 3, "chance": 0.5}]  # fmt: skip


def test_a_team_s_next_game_is_its_earliest_with_both_sides_known():
    from types import SimpleNamespace as Game

    at = datetime(2026, 11, 1, tzinfo=UTC)
    games = [
        Game(id="a-late", sides=("corran", "dunmere"), starts=at + timedelta(days=2)),
        Game(id="b-unknown", sides=("corran", None), starts=at),
        Game(id="c-unlisted", sides=("corran", "brinmouth"), starts=None),
        Game(id="z-early", sides=("alder-bay", "corran"), starts=at + timedelta(days=1)),
        Game(id="y-other", sides=("alder-bay", "dunmere"), starts=at),
    ]  # fmt: skip
    assert centre._next(games, "corran").id == "z-early"
    assert centre._next(games, "brinmouth") is None


def test_where_nothing_can_be_forecast_every_question_says_why(tmp_path):
    """A place with no competition declared: the catalogue still lists every question, each
    unavailable with the reason, and asking one says the same."""
    app = Application(invented(tmp_path, ("football",)), patience=None)
    s = app.select({"sport": "football", "draws": 200})
    listed = centre.catalogue(app, s)["questions"]
    assert [q["question"] for q in listed] == list(centre.BY)
    assert {(q["status"], q["why"].split(":")[0]) for q in listed} == {
        ("unavailable", "no football competition is declared here")}  # fmt: skip
    told = centre.ask(app, s, "winner")
    assert (told["status"], told["answer"]) == ("unavailable", None)
    assert told["why"].startswith("no football competition is declared here")
