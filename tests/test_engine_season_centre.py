"""One place to ask a season eight questions: each answered by the view that answers it, with
what kind of answer it is, whether it is supported and why not, and what it rests on; and the
same answer however it is asked."""

import json
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("numpy")

from statseye.core import instant, stamp
from statseye.engine.season import centre
from statseye.engine.season.application import Application
from statseye.engine.season.history import History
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


def test_what_a_game_matters_is_what_its_result_says_and_not_what_putting_it_in_does(tmp_path):
    """Where strengths are drawn the two are apart, and each answer says which of them it is."""
    from statseye.engine.season.places import doubting, invented

    app = Application(doubting(invented(tmp_path, ["basketball"])))
    s = _select(app, "basketball", draws=8000)
    a = centre.ask(app, s, "matters", team="corran", top="1")["answer"]
    (g,) = a["games"]
    ways = {b["winner"]: b["then"] for b in g["branches"]}
    learned = ways["corran"] - next(p for t, p in ways.items() if t != "corran")
    put = centre.ask(app, s, "what-if", team="corran", game=g["fixture"])["answer"]
    assert learned - put["worth"] > 3 * put["error"]
    assert "also news of who is strong" in a["note"] and "what-if" in a["note"]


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
    assert a["answer"]["kept"]["why"].startswith("no edition asked this way is kept from")


WEEK = timedelta(days=7)


@pytest.fixture
def said(app, tmp_path):
    """Basketball with an empty folder of editions, what is asked, and the same a week before."""
    own = Application(list(app.places.values()), patience=None, editions=tmp_path / "editions")
    s = _select(own, "basketball")
    return own, s, s.cutoff - WEEK


def _edition(app, at):
    return app.answer("edition", app.select({"sport": "basketball", "draws": DRAWS, "cutoff": at}))[
        "data"]  # fmt: skip


def _kept(app, s):
    return centre.ask(app, s, "then")["answer"]["kept"]


def test_an_edition_kept_after_the_time_asked_of_was_not_said_then(said):
    app, s, at = said
    e = _edition(app, at)
    app.editions.keep(e, now=at + timedelta(days=6))
    k = _kept(app, s)
    assert (k["status"], k["edition"], k["issued"], k["at"]) == (
        "unavailable", e["id"], stamp(at), stamp(at))  # fmt: skip
    assert (k["kept"], k["rebuilt"], k["receipt"]) == (stamp(at + timedelta(days=6)), True, None)
    assert k["why"] == (f"it was there only from {k['kept']}, after then: it is a reconstruction, "
                        "made later from what was known then, not what was said then")  # fmt: skip
    # One kept minutes after, as it was issued, is no reconstruction, but was not there by then.
    early = _edition(app, at - timedelta(hours=1))
    app.editions.keep(early, now=at + timedelta(minutes=5))
    assert _kept(app, s)["edition"] == e["id"]  # None was there by then: the latest as of then.


def test_an_edition_its_store_says_was_there_is_conditional_and_one_made_since_stands_behind(said):
    app, s, at = said
    early, late = _edition(app, at - timedelta(hours=4)), _edition(app, at)
    app.editions.keep(early, now=at - timedelta(hours=3))
    app.editions.keep(late, now=at + timedelta(minutes=2))
    k = _kept(app, s)
    # The later knows more, but was kept two minutes after the time: the earlier was believed.
    assert (k["status"], k["edition"], k["rebuilt"]) == ("conditional", early["id"], False)
    assert k["why"] == (f"its store says it was kept at {stamp(at - timedelta(hours=3))}, and no "
                        "receipt says it was there by then")  # fmt: skip
    # Kept just as it was asked of, it was there.
    exact = _edition(app, at - timedelta(minutes=30))
    app.editions.keep(exact, now=at)
    assert _kept(app, s)["edition"] == exact["id"]


def _issued(app, s, folder, replay):
    """The two morning editions of a day with games, issued as each was due: the app that reads
    them, and each issue."""
    from statseye.engine.season.issue import Issuer, Slot

    at = [instant("2026-10-20T11:00:00Z")]
    issuer = Issuer(app, folder, sport="basketball", draws=DRAWS, seed=s.seed, replay=replay,
                    slots=[Slot("six", days=0, clock="06:00"), Slot("nine", days=0, clock="09:00")],
                    clock=lambda: at[0])  # fmt: skip
    rows = []
    issuer.run(at[0])
    for due in [x.at for x in issuer.due(at[0]) if x.at > at[0]][:2]:
        at[0] = due
        rows += issuer.run(due)["issued"]
    return Application(list(app.places.values()), patience=None, editions=issuer.store.folder), rows


def _believed(app, s, at):
    return app.answer("history", s, at=stamp(at))["data"]["believed"]


def test_only_a_receipt_written_as_it_was_issued_says_an_edition_was_there(said, tmp_path):
    app, s, _ = said
    own, (six, nine) = _issued(app, s, tmp_path / "issued", False)
    told = _believed(own, s, instant(nine["available"]))
    assert (told["status"], told["why"], told["edition"]) == ("supported", None, nine["edition"])
    assert told["receipt"] == {"available": nine["available"], "replay": False}
    assert not told["rebuilt"]
    # A minute before it was there, the one before it was.
    told = _believed(own, s, instant(nine["available"]) - timedelta(minutes=1))
    assert (told["status"], told["edition"]) == ("supported", six["edition"])
    # Its receipt, and not when its store says it was kept, says when it was there.
    r = {"as_of": six["as_of"], "kept": six["kept"], "rebuilt": False}
    late = {"available": stamp(instant(six["kept"]) + timedelta(minutes=9)), "replay": False}
    status, why = History._there(r, instant(six["kept"]) + timedelta(minutes=8), late)
    assert status == "unavailable" and late["available"] in why
    assert why.endswith("after then: it is not what was said then")  # Late, and no rebuilding.
    # Where the receipts cannot be read, what they would say is not guessed.
    (tmp_path / "issued" / "issues" / "basketball" / "four" / "schedule.json").write_text("{")
    told = _believed(own, s, instant(nine["available"]))
    assert told["status"] == "conditional" and "The receipts cannot be read: " in told["why"]


def test_an_edition_a_replay_issued_was_never_said(said, tmp_path):
    app, s, _ = said
    own, (six, nine) = _issued(app, s, tmp_path / "issued", True)
    told = _believed(own, s, s.cutoff)
    assert (told["status"], told["edition"]) == ("unavailable", nine["edition"])
    assert told["receipt"]["replay"] and "it was issued by a replay" in told["why"]


def test_what_was_said_then_is_the_same_everywhere_and_in_words_on_the_page(
        said, tmp_path, capsys):  # fmt: skip
    from statseye.engine.season.__main__ import main

    app, s, at = said
    asked = {"draws": DRAWS, "date": DAYS["basketball"]}

    def told():
        once = centre.ask(app, s, "then")
        assert app.answer("centre", s, question="then")["data"] == once
        code, _, text = respond(app, "/api/centre", {"s": json.dumps(s.to_dict()),
                                                     "question": "then"})  # fmt: skip
        assert (code, json.loads(text)["data"]) == (200, once)
        assert main(["app", "--sport", "basketball", "--view", "centre", "--editions",
                     str(app.editions.folder), "--select", json.dumps(asked),
                     "--with", "question=then"]) == 0  # fmt: skip
        assert json.loads(capsys.readouterr().out)["data"] == once
        return once["answer"]["kept"], _page(once, tmp_path)

    k, shown = told()
    assert f"Said by then: nothing, as {k['why']}." in shown
    e = _edition(app, at)
    app.editions.keep(e, now=at + timedelta(days=6))
    k, shown = told()
    assert k["rebuilt"] and k["kept"] in k["why"]
    assert f"nothing that is kept. Edition {e['id']} is as of" in shown and k["why"] in shown
    early = _edition(app, at - timedelta(hours=4))
    app.editions.keep(early, now=at - timedelta(hours=4))
    k, shown = told()
    assert k["status"] == "conditional"
    assert f"Said by then: edition {early['id']}, as of" in shown and k["why"][4:] in shown
    proved = {"status": "supported", "why": None, "receipt": {"available": "NOW", "replay": False}}
    once = centre.ask(app, s, "then")
    once["answer"]["kept"] |= proved
    assert "and there at NOW, at, by its receipt." in _page(once, tmp_path)


def _page(answer, folder):
    """What the page's Ask section says of one question answered."""
    from pathlib import Path

    from test_engine_season_edition import _script

    from statseye.engine.season import server

    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("// What was said by a time")
    code = html[i : html.index("// Ask.\n", i)]
    stubs = """
const here={cq:"then"},el=(tag,opts,...kids)=>({kids:kids.flat(9)}),teams=()=>["a"],pct=x=>x,likely=pct;
const name=t=>t,what_=t=>t;
const text=n=>n==null||n===false?"":typeof n==="string"?n:n.kids?n.kids.map(text).join(" "):"";
const section=(t,x,...k)=>({kids:[t,x,...k]}),card=(...k)=>({kids:k}),cells=x=>({kids:x}),code=t=>t;
const table=(h,r)=>({kids:[...h,...r]}),rows=l=>({kids:l.flat()}),teamPick=()=>"",go=()=>0;
const cap=t=>t[0].toUpperCase()+t.slice(1),md=t=>t,hm=t=>"at",link=t=>t;
const listed={questions:[{question:"then",words:"Then?",kind:"reconstruction",status:"supported",needs:[]}]};
function view(name,asked){return asked?payload:listed}
"""
    return _script(f"const payload={json.dumps(answer)};{stubs}{code}"
                   "return JSON.stringify(text(await questions()));", folder)  # fmt: skip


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
    for q in listed:
        told = centre.ask(app, s, q["question"], **({"team": "anyone"} if q["needs"] else {}))
        assert (told["status"], told["why"], told["answer"]) == ("unavailable", q["why"], None)
        assert told["from"]["cutoff"] is told["from"]["simulation"] is None
        code, _, text = respond(app, "/api/centre", {"s": json.dumps(s.to_dict()),
                                                     "question": q["question"], "team": "anyone"}
                                if q["needs"] else {"s": json.dumps(s.to_dict()),
                                                    "question": q["question"]})  # fmt: skip
        assert (code, json.loads(text)["data"]) == (200, told)


def test_a_time_no_calendar_holds_is_refused_and_not_worked_out(said):
    app, s, at = said
    app.editions.keep(_edition(app, at), now=at)
    for days in (10**9, 10**12):
        with pytest.raises(ValueError, match="days before the cutoff is no time"):
            centre.ask(app, s, "then", days=days)
        with pytest.raises(ValueError, match="days before the cutoff is no time"):
            app.answer("history", s, ago=days)
    with pytest.raises(ValueError, match="a whole number of days"):
        centre.ask(app, s, "then", days=0)
