"""A day's edition: every game accounted for, every answer from one future, kept as issued."""

import json
import os
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from statseye.core import instant
from statseye.engine.season import edition as editions
from statseye.engine.season.application import Application
from statseye.engine.season.edition import FORMAT, KINDS, Editions, changes, edition
from statseye.engine.season.horizons import future
from statseye.engine.season.places import doubting, league
from statseye.engine.season.server import respond

DRAWS = 400
BEFORE = "2026-11-17T12:00:00Z"
"""The morning the second semifinal games are listed, to be played that evening."""
EARLY = "2026-11-03T18:00:00Z"
DAY = "2026-11-17"
GAME, OTHER = "1-4-game-2", "2-3-game-2"


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    return league(tmp_path_factory.mktemp("edition") / "four.sqlite")


@pytest.fixture(scope="module")
def app(place):
    return Application([place])


def starting(season, zone, day: str) -> set[str]:
    return {x.id for x in season.fixtures
            if x.starts and x.starts.astimezone(zone).date().isoformat() == day}  # fmt: skip


# Every game of the day.


def test_every_game_of_the_day_is_accounted_for(app):
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    f = future(app, cutoff=BEFORE, draws=DRAWS)
    assert e["format"] == FORMAT and e["for"] == DAY and e["as_of"] == e["issued"]
    assert {g["id"] for g in e["games"]} == starting(f.season, f.zone, DAY) == {GAME, OTHER}
    assert all(g["kind"] in KINDS for g in e["games"])
    assert sum(e["accounted"].values()) == len(e["games"])
    for g in e["games"]:
        assert g["kind"] == "forecast" and g["why"] is None
        # The chance every page shows, and the seasons every page reads.
        shown = next(x for x in f.day(DAY) if x["id"] == g["id"])
        assert g["chance"] == shown["chance"] and g["seasons"] == shown["seasons"]
        assert g["margin"] == shown["margin"]
    # A day with none says so, and is no error.
    quiet = edition(app, cutoff=BEFORE, draws=DRAWS, day="2026-11-16")
    assert quiet["games"] == [] and quiet["accounted"] == {}


def test_each_kind_of_game_says_what_became_of_it(app):
    f = future(app, cutoff=BEFORE, draws=DRAWS)
    x = f.season.fixture(GAME)
    told = {s: editions._account(f, replace(x, status=s), None)
            for s in ("postponed", "canceled", "unresolved")}  # fmt: skip
    assert told["postponed"]["kind"] == "postponed" and told["postponed"]["why"]
    assert told["canceled"]["kind"] == "cancelled" and told["canceled"]["why"] == "called off"
    assert told["unresolved"]["kind"] == "unsupported" and told["unresolved"]["why"]
    unknown = editions._account(f, replace(x, home=None, status="conditional"), None)
    assert unknown["kind"] == "conditional" and "not known" in unknown["why"]
    assert (
        editions._account(f, x, "it was refused")["why"]
        == "no season was simulated: it was refused"
    )
    for row in (*told.values(), unknown):
        assert row["chance"] is None and row["stakes"] == []
    # One that is over has its result.
    first = f.season.fixture("1-4-game-1")
    over = editions._account(f, first, None)
    assert over["kind"] == "over" and over["result"]["winner"] == first.result.winner


def test_what_was_put_in_is_said_and_every_game_is_still_accounted_for(app):
    home = future(app, cutoff=BEFORE, draws=DRAWS).season.fixture(GAME).home
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY,
                scenario={"force": {GAME: {"winner": home}}, "cancel": [OTHER]})  # fmt: skip
    kinds = {g["id"]: g for g in e["games"]}
    assert kinds[GAME]["kind"] == "conditional" and kinds[GAME]["why"] == "its result is put in"
    assert kinds[OTHER]["kind"] == "cancelled"
    assert kinds[OTHER]["why"] == "called off by what was put in"
    assert len(e["scenario"]) == 2 and e["asked"]["scenario"]["cancel"] == [OTHER]
    # A result put in is no upset, and moves nothing: every season has it.
    assert e["upsets"] == [] and kinds[GAME]["stakes"] == []
    assert any("put in" in a for a in e["confidence"]["assumes"])


def test_a_refused_world_still_accounts_for_every_game(app):
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY,
                scenario={"force": {GAME: {"winner": "nobody-at-all"}}})  # fmt: skip
    assert e["why"] and e["simulation"] is None
    assert {g["id"] for g in e["games"]} == {GAME, OTHER}
    assert all(g["kind"] == "unsupported" and g["why"].startswith("no season was simulated")
               for g in e["games"])  # fmt: skip
    assert e["upsets"] == e["stakes"] == e["teams"] == e["season"] == []


# The day it is for, and when it is as of.


@pytest.mark.parametrize(
    "cutoff, day",
    [
        ("2026-11-17T04:59:59Z", "2026-11-17"),  # 23:59:59 on the 16th in New York
        ("2026-11-17T05:00:00Z", "2026-11-17"),  # midnight: all of the 16th is known
        ("2026-11-17T05:00:01Z", "2026-11-18"),
        ("2026-11-16T23:30:00Z", "2026-11-17"),  # the 17th in UTC, the 16th in New York
    ],
)
def test_it_is_for_the_day_after_the_cutoff_s_own_by_the_competition_s_clock(app, cutoff, day):
    e = edition(app, cutoff=cutoff, draws=DRAWS)
    assert e["for"] == day and e["zone"] == "America/New_York"
    assert e["horizon"] == {"for": day, "days": 7,
                            "through": (date.fromisoformat(day) + timedelta(days=6)).isoformat()}  # fmt: skip


def test_the_day_and_what_is_known_are_apart(app):
    one = edition(app, cutoff=EARLY, draws=DRAWS, day=DAY)
    two = edition(app, cutoff=EARLY, draws=DRAWS, day="2026-11-15")
    assert one["as_of"] == two["as_of"] and one["simulation"] == two["simulation"]
    assert one["selection"] != two["selection"]
    # The selection's own date is the edition's day, whatever it was before.
    s = app.select({"cutoff": EARLY, "draws": DRAWS, "date": "2026-11-05"})
    assert edition(app, s, day=DAY) == one


# One answer everywhere.


def test_the_same_edition_through_python_the_api_another_app_and_the_command(app, place, capsys):
    from statseye.engine.season.__main__ import main

    asked = {"cutoff": BEFORE, "draws": DRAWS}
    e = edition(app, **asked, day=DAY)
    assert edition(Application([place]), **asked, day=DAY) == e
    status, _, body = respond(app, "/api/edition", {"s": json.dumps(asked), "day": DAY})
    assert status == 200
    served = json.loads(body)["data"]
    assert served["id"] == e["id"] and {k: v for k, v in served.items() if k != "changes"} == {
        k: v for k, v in e.items() if k != "changes"
    }
    main(["app", "--sport", "basketball", "--view", "edition", "--select", json.dumps(asked),
          "--with", f"day={DAY}"])  # fmt: skip
    printed = json.loads(capsys.readouterr().out)["data"]
    assert printed["id"] == e["id"]
    assert printed["games"] == e["games"] and printed["stakes"] == e["stakes"]
    # Its name is its contents, all but what is said of the one before it.
    assert editions._id(e) == e["id"]
    assert editions._id({**e, "changes": {"anything": 1}}) == e["id"]
    assert editions._id({**e, "for": "2026-11-18"}) != e["id"]


def test_what_a_view_is_not_given_is_refused(app):
    status, _, body = respond(
        app, "/api/edition", {"s": json.dumps({"cutoff": BEFORE}), "days": "0"}
    )
    assert status == 422 and "days" in json.loads(body)["refused"]
    with pytest.raises(ValueError, match="days"):
        edition(app, cutoff=BEFORE, draws=DRAWS, days=0)
    with pytest.raises(ValueError, match="questions"):
        edition(app, cutoff=BEFORE, draws=DRAWS, questions=["x"] * 21)
    with pytest.raises(ValueError, match="not both"):
        edition(app, app.select({"cutoff": BEFORE}), draws=DRAWS)


# Upsets and what results do.


def test_upsets_are_the_underdogs_chances_the_likeliest_first(app):
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    games = {g["id"]: g for g in e["games"]}
    assert [u["id"] for u in e["upsets"]] == sorted(
        games, key=lambda id: -min(games[id]["chance"]["home"], games[id]["chance"]["away"])
    )
    for u in e["upsets"]:
        g = games[u["id"]]
        chance = {g["home"]: g["chance"]["home"], g["away"]: g["chance"]["away"]}
        assert u["chance"] == chance[u["underdog"]] < chance[u["favourite"]]


def test_what_each_result_does_is_read_from_the_same_seasons(app):
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    f = future(app, cutoff=BEFORE, draws=DRAWS)
    from statseye.engine.season.dashboard import _asked

    for g in e["games"]:
        home, away = f.wins(g["id"], g["home"]), f.wins(g["id"], g["away"])
        p = f.probability(home)
        assert g["stakes"]
        for r in g["stakes"]:
            event = _asked(f.future, r["team"])[r["what"]]
            assert r["now"]["chance"] == pytest.approx(f.probability(event))
            assert r["if"]["home"]["chance"] == pytest.approx(f.probability(event & home) / p)
            assert r["if"]["away"]["chance"] == pytest.approx(f.probability(event & away) / (1 - p))
            # Every season goes one way or the other, so the two add back up to now.
            both = p * r["if"]["home"]["chance"] + (1 - p) * r["if"]["away"]["chance"]
            assert both == pytest.approx(r["now"]["chance"], abs=1e-12)
            ways = sorted(v["chance"] for v in r["if"].values())
            assert r["swing"]["chance"] == pytest.approx(ways[-1] - ways[0])
            assert r["swing"]["clear"] == (r["swing"]["chance"] > 3 * r["swing"]["error"] + 1e-12)
    largest = [s["chance"] for s in e["stakes"]]
    assert largest == sorted(largest, reverse=True) and len(largest) <= editions.STAKES
    # What no result moves is no stake: both sides are in the semifinals in every season.
    assert all(s["chance"] > 0 for s in e["stakes"])
    assert {s["what"] for s in e["stakes"]} == {"champion"}
    # Winning the semifinal's second game leaves nothing of reaching the final unchanged.
    title = [r for g in e["games"] for r in g["stakes"] if r["what"] == "champion"]
    assert title and all(r["if"]["home"] != r["if"]["away"] for r in title)


# Each team.


def test_a_run_is_of_the_last_results_and_goes_on_only_where_every_game_does(app):
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    f = future(app, cutoff=BEFORE, draws=DRAWS)
    assert {r["team"] for r in e["teams"]} == {"alder-bay", "brinmouth", "corran", "dunmere"}
    for row in e["teams"]:
        team, run = row["team"], row["run"]
        done = sorted((x for x in f.world.season.fixtures if team in x.sides and x.result),
                      key=lambda x: x.starts, reverse=True)  # fmt: skip
        signs = [x.result.winner * (1 if team == x.home else -1) for x in done]
        assert run["way"] == {1: "won", -1: "lost"}[signs[0]]
        assert signs[: run["games"]] == [signs[0]] * run["games"]
        assert len(signs) == run["games"] or signs[run["games"]] != signs[0]
        (id,) = run["ahead"]
        won = f.probability(f.wins(id, team))
        assert run["keeps"]["chance"] == pytest.approx(won if signs[0] == 1 else 1 - won)
        # The week's own counts are the forecast's.
        assert {k: v for k, v in row.items() if k != "run"} == next(
            r for r in f.week(DAY, 7) if r["team"] == team
        )


def test_every_team_s_season_is_there_to_compare_with(app):
    from statseye.engine.season.application import _main

    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    f = future(app, cutoff=BEFORE, draws=DRAWS)
    main = _main(f.future)
    assert main == ["champion", "reaches semifinals"]
    assert [(r["team"], r["what"]) for r in e["season"]] == [
        (t, w) for t in f.season.competition.ids for w in main
    ]
    for r in e["season"]:
        team = f.team(r["team"])
        event = team.champion if r["what"] == "champion" else team.makes_playoffs
        told = f.estimate(event)
        assert (r["chance"], r["error"]) == (told.probability, told.standard_error)


# Questions and trust.


def test_questions_are_answered_from_the_same_seasons(app):
    asked = ["chance of champion(alder-bay)", "no such question at all"]
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY, questions=asked)
    one, two = e["questions"]
    told = future(app, cutoff=BEFORE, draws=DRAWS).ask(asked[0])["answers"][-1]
    assert one["answer"] == told["text"] and one["rows"] == told["rows"] and one["why"] is None
    assert two["answer"] is None and two["why"]
    # Asking more changes the edition, and nothing else of it.
    plain = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    assert plain["id"] != e["id"]
    assert {k: v for k, v in plain.items() if k not in ("id", "questions")} == {
        k: v for k, v in e.items() if k not in ("id", "questions")
    }


def test_how_far_to_trust_it(app):
    from statseye.engine.season.views import health

    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    c, s = e["confidence"], app.select({"cutoff": BEFORE, "draws": DRAWS})
    told = health(app, s)
    assert c["fresh"]["last"] == told["last"] and c["fresh"]["records"] == told["records"]
    assert c["fresh"]["silent"] == (s.cutoff - instant(told["last"])).total_seconds() > 0
    assert c["graded"] is False and c["simulation"]["draws"] == DRAWS
    errors = [g["seasons"]["error"] for g in e["games"]] + [r["error"] for r in e["stakes"]]
    assert c["simulation"]["error"] == max(
        errors + [t["run"]["keeps"]["error"] for t in e["teams"]]
    )
    assert c["assumes"] and all(isinstance(a, str) and a for a in c["assumes"])


# Since an earlier edition.


def test_changes_are_from_an_earlier_edition_of_the_same_competition(app):
    before = edition(app, cutoff=EARLY, draws=DRAWS, day=DAY)
    now = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY, previous=before)
    ch = now["changes"]
    assert ch["since"] == before["as_of"] and ch["edition"] == before["id"] and ch["why"] is None
    was = {g["id"]: g for g in before["games"]}
    for row in ch["games"]:
        assert row["home"]["was"] == was[row["id"]]["chance"]["home"]
        assert row["home"]["error"] == 0.0
    seen = {(r["team"], r["what"]): r for r in before["season"]}
    for row in ch["teams"]:
        w, n = (
            seen[(row["team"], row["what"])],
            next(r for r in now["season"] if (r["team"], r["what"]) == (row["team"], row["what"])),
        )
        assert row["change"] == n["chance"] - w["chance"]
        assert row["clear"] == (abs(row["change"]) > 3 * row["error"] + 1e-12)
    # The games of the day were listed after the edition before was issued.
    assert ch["added"] == [GAME, OTHER] and ch["gone"] == [] and before["games"] == []
    assert changes(now, {**before, "for": "2026-11-16"})["added"] == []
    changed = [abs(r["change"]) for r in ch["teams"]]
    assert changed == sorted(changed, reverse=True)
    # Saying what changed does not change the edition.
    assert now["id"] == edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)["id"]
    with pytest.raises(ValueError, match="earlier"):
        changes(before, now)
    with pytest.raises(ValueError, match="same competition"):
        changes(now, {**before, "competition": "elsewhere"})
    assert changes(now, None)["since"] is None


# Kept editions.


def test_an_edition_is_kept_once_and_never_changed(app, tmp_path):
    store = Editions(tmp_path / "editions")
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    path = store.keep(e)
    held = path.read_bytes()
    record = json.loads(held)
    assert record["edition"] == e and record["kept"] and record["code"]["code"]
    assert path.is_relative_to(tmp_path / "editions" / "basketball")
    # Kept again, it is the same file, untouched.
    assert store.keep(e) == path and path.read_bytes() == held
    assert store.read("basketball", e["competition"], e["id"]) == e
    # One that is not as it was issued is refused.
    with pytest.raises(ValueError, match="not as it was issued"):
        store.keep({**e, "for": "2026-11-18"})
    with pytest.raises(ValueError, match="format"):
        store.keep({**e, "format": "something else"})
    # Nothing is left half written.
    assert [p.name for p in path.parent.iterdir()] == [path.name]


def test_two_programs_keeping_at_once_leave_one_edition(app, tmp_path, monkeypatch):
    store = Editions(tmp_path)
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    path = store._path(e)
    real = os.link

    def first(source, target):
        # The other program keeps it between the look and the write.
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"kept": "x", "code": {}, "edition": e}))
        real(source, target)

    monkeypatch.setattr(editions.os, "link", first)
    assert store.keep(e) == path
    assert json.loads(path.read_text())["kept"] == "x"
    assert [p.name for p in path.parent.iterdir()] == [path.name]
    # Had it kept another edition there, that is said, and nothing is written over it.
    path.unlink()
    other = {**e, "id": "someone-else"}

    def second(source, target):
        path.write_text(json.dumps({"kept": "y", "code": {}, "edition": other}))
        real(source, target)

    monkeypatch.setattr(editions.os, "link", second)
    with pytest.raises(ValueError, match="holds another edition"):
        store.keep(e)
    assert json.loads(path.read_text())["edition"] == other
    assert [p.name for p in path.parent.iterdir()] == [path.name]


def test_the_one_before_is_the_latest_kept_earlier_and_asked_the_same_way(app, tmp_path):
    store = Editions(tmp_path)
    a = edition(app, cutoff=EARLY, draws=DRAWS, day=DAY)
    b = edition(app, cutoff="2026-11-10T12:00:00Z", draws=DRAWS, day="2026-11-11")
    other = edition(app, cutoff="2026-11-12T12:00:00Z", draws=DRAWS + 1, day=DAY)
    later = edition(app, cutoff="2026-11-20T12:00:00Z", draws=DRAWS, day=DAY)
    for e in (later, b, other, a):
        store.keep(e)
    now = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    assert store.before(now)["id"] == b["id"]
    assert store.before(a) is None
    assert [r["id"] for r in store.all("basketball", now["competition"])] == [
        a["id"], b["id"], other["id"], later["id"]
    ]  # fmt: skip
    assert [r["id"] for r in store.all("basketball", now["competition"], DAY)] == [
        a["id"], other["id"], later["id"]
    ]  # fmt: skip
    # The application compares with it, and the editions view lists them.
    kept = Application(list(app.places.values()), editions=tmp_path)
    s = kept.select({"cutoff": BEFORE, "draws": DRAWS})
    told = kept.answer("edition", s, day=DAY)["data"]
    assert told["changes"]["edition"] == b["id"] and told["id"] == now["id"]
    listed = kept.answer("editions", s)["data"]["kept"]
    assert [r["id"] for r in listed] == [a["id"], b["id"], other["id"], later["id"]]
    assert "path" not in listed[0]
    alone = Application(list(app.places.values())).answer("edition", s, day=DAY)["data"]
    assert alone["changes"]["since"] is None and "no editions are kept" in alone["changes"]["why"]


def test_the_command_keeps_the_edition_it_prints(tmp_path, capsys):
    from statseye.engine.season.__main__ import main

    asked = json.dumps({"cutoff": BEFORE, "draws": DRAWS})
    common = ["app", "--sport", "basketball", "--view", "edition", "--select", asked]
    main([*common, "--editions", str(tmp_path), "--keep-edition"])
    told = json.loads(capsys.readouterr().out)
    kept = Path(told["kept"])
    assert kept.is_relative_to(tmp_path)
    assert json.loads(kept.read_text())["edition"]["id"] == told["data"]["id"]
    assert main([*common, "--keep-edition"]) == 2
    assert "--keep-edition goes with" in capsys.readouterr().err


# The page.


def _page(
    body: str, payload, folder, kept=None, history=None, issued=None, slate=None, coverage=None
) -> object:
    """Run the page's Tomorrow code on stubs."""
    from statseye.engine.season import server

    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("async function tomorrow()")
    code = html[i : html.index("// Research.", i)]
    stubs = """
const D={zone:"America/New_York"},here={part:"tomorrow"};let ENV={selection:{date:"x"}},asked={};
const out=[];function el(tag,opts,...kids){return {tag,kids:kids.flat(9)}}
const text=n=>n==null||n===false?"":typeof n==="string"?n:n.kids?n.kids.map(text).join(" "):"";
const section=(t,x,...k)=>({kids:[t,x,...k].flat(9)}),card=(...k)=>({kids:k.flat(9)}),note=t=>t;
const table=(h,r)=>({kids:[...h,...r]}),cells=x=>({kids:x}),rows=l=>({kids:l.flat()}),code=t=>t;
let link=t=>t;const gameLink=t=>t,name=t=>t,cap=t=>t&&t[0].toUpperCase()+t.slice(1),md=t=>t,hm=t=>"";
const pct=p=>p==null?"none":(100*p).toFixed(1)+"%",num=(v,n=1)=>v.toFixed(n);
const plural=(n,one)=>`${n} ${one}${n===1?"":"s"}`;
function view(name,more){asked[name]=more||null;if(name==="issued")return issued;
 if(name==="slate")return slate;if(name==="coverage")return coverage;
 if(name!=="history")return name==="editions"?kept:payload;
 if(history.refused)throw history;return history}
"""
    kept = {"kept": kept, "why": None if kept else "none"}
    history = history or {"refused": "no edition asked this way is kept"}
    issued = issued or {"issues": None, "why": "no folder of editions was given"}
    slate = slate or {"games": None, "why": "no folder of editions was given"}
    coverage = coverage or {"games": None, "total": None, "why": "no folder of editions was given"}
    source = (stubs + f"const payload={json.dumps(payload)},kept={json.dumps(kept)},"
              f"history={json.dumps(history)},issued={json.dumps(issued)},"
              f"slate={json.dumps(slate)},coverage={json.dumps(coverage)};" + code + body)  # fmt: skip
    return _script(source, folder)


def relied(html: str) -> str:
    """The page's own code for how far something could be relied on."""
    i = html.index("const RELY=")
    return html[i : html.index("\n// ", i)] + "\n"


def _script(source: str, folder) -> object:
    """What a script returns, run with Node or macOS's own engine."""
    import re
    import shutil
    import subprocess

    file = folder / "run.js"
    if shutil.which("node"):
        file.write_text(f"(async()=>{{{source}}})().then(x=>process.stdout.write(String(x)))")
        command = ["node", str(file)]
    elif shutil.which("osascript"):
        # It waits for nothing: every function is plain, arrows written async() too.
        plain = re.sub(r"\basync(?= |\()|\bawait\b", "", source)
        file.write_text(f"(()=>{{{plain}}})()")
        command = ["osascript", "-l", "JavaScript", str(file)]
    else:
        pytest.skip("nothing here runs JavaScript")
    done = subprocess.run(command, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip())


def test_the_page_shows_every_game_and_the_day_it_is_for(app, tmp_path):
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY,
                scenario={"cancel": [OTHER]})  # fmt: skip
    shown = _page("const k=await tomorrow();return JSON.stringify({text:text({kids:k}),"
                  "date:ENV.selection.date,asked});", e, tmp_path)  # fmt: skip
    assert shown["date"] == DAY
    assert shown["asked"] == {
        "edition": {},
        "editions": None,
        "issued": None,
        "slate": {"day": DAY},
    }
    assert "Before each game" not in shown["text"]
    assert "Kept editions" not in shown["text"]
    for g in e["games"]:
        assert g["id"] in shown["text"]
    assert "Called off" in shown["text"] and "Called off by what was put in." in shown["text"]
    assert "Forecast" in shown["text"] and "Upsets" in shown["text"]
    assert "No editions are kept here" not in shown["text"]  # None was asked for here.
    refused = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY,
                      scenario={"force": {GAME: {"winner": "nobody-at-all"}}})  # fmt: skip
    shown = _page("const k=await tomorrow();return JSON.stringify(text({kids:k}));", refused,
                  tmp_path)  # fmt: skip
    assert shown.count("No season was simulated") == 2 and "Upsets" not in shown


def test_the_page_asks_for_the_day_it_was_moved_to(app, tmp_path):
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    shown = _page("here.day='2026-11-17';await tomorrow();return JSON.stringify(asked);", e,
                  tmp_path)  # fmt: skip
    assert shown["edition"] == {"day": DAY}


def test_an_edition_of_another_forecast_says_so_and_is_compared_with_none_of_the_default(
    place, tmp_path
):  # fmt: skip
    plain, other = Application([place]), Application(doubting([place]))
    store = Editions(tmp_path)
    asks = [dict(cutoff=at, draws=DRAWS, day=DAY) for at in (EARLY, BEFORE)]
    one, two = (edition(plain, **asked) for asked in asks)
    a, b = (edition(other, **asked) for asked in asks)
    # The default forecast's editions hold no more than they always did, and so keep their names.
    assert "forecast" not in one and a["forecast"] == b["forecast"] == "doubted"
    assert one["asked"] == a["asked"]
    for e in (one, a):
        store.keep(e)
    assert store.before(two)["id"] == one["id"] and store.before(b)["id"] == a["id"]
    store.keep(b | {"changes": changes(b, a)})
    assert {r["id"]: r["forecast"] for r in store.all("basketball", place.competition)} == {
        one["id"]: None, a["id"]: "doubted", b["id"]: "doubted"}  # fmt: skip
    # Nobody can compare the two by hand either.
    for now, before in ((b, one), (two, a)):
        with pytest.raises(ValueError, match="made by the same forecast"):
            changes(now, before)
    # Each application is told of its own, and the list says which are of the other forecast.
    for app_, first in ((plain, one), (other, a)):
        kept = Application(list(app_.places.values()), editions=tmp_path)
        s = kept.select({"cutoff": BEFORE, "draws": DRAWS})
        assert kept.answer("edition", s, day=DAY)["data"]["changes"]["edition"] == first["id"]
        listed = {r["id"]: r for r in kept.answer("editions", s)["data"]["kept"]}
        assert "forecast" not in listed[one["id"]]
        assert listed[a["id"]]["forecast"] == "doubted"
    # With only the other forecast's kept, there is none before it.
    alone = Editions(tmp_path / "alone")
    alone.keep(one)
    assert alone.before(b) is None


def test_the_page_says_which_editions_are_of_another_forecast(place, tmp_path):
    plain, other = Application([place]), Application(doubting([place]))
    old = edition(other, cutoff=EARLY, draws=DRAWS, day=DAY)
    for app_ in (plain, other):
        e = edition(app_, cutoff=BEFORE, draws=DRAWS, day=DAY)
        kept = [{"id": x["id"], "as_of": x["as_of"], "for": x["for"], "asked": x["asked"],
                 "kept": "2026-12-18T00:00:00Z",
                 **({"forecast": x["forecast"]} if "forecast" in x else {})}
                for x in (old, e)]  # fmt: skip
        shown = _page(
            "const opened=[];link=(t,c)=>{if(t==='Open')opened.push(c);return t};"
            "const t=text({kids:await tomorrow()});return JSON.stringify({t,n:opened.length});",
            e, tmp_path, kept,
        )  # fmt: skip
        assert "with the doubt about each team kept" in shown["t"]
        # One of another forecast would come out otherwise here, so it does not open.
        assert shown["n"] == (0 if app_ is plain else 1)
        assert ("By another forecast than this page's" in shown["t"]) == (app_ is plain)
        assert ("With the doubt about each team kept" in shown["t"]) == (app_ is other)


def test_the_page_lists_the_editions_kept_and_opens_each_as_it_was(app, tmp_path):
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    old = edition(app, cutoff=EARLY, draws=DRAWS, day=DAY)
    kept = [{"id": x["id"], "as_of": x["as_of"], "for": x["for"], "kept": "2026-12-18T00:00:00Z",
             "asked": x["asked"]} for x in (old, e)]  # fmt: skip
    shown = _page(
        "const opened=[];link=(t,c)=>{if(t==='Open')opened.push(c);return t};"
        "const t=text({kids:await tomorrow()});"
        "return JSON.stringify({has:t.includes('Kept editions'),this:t.includes('This one'),opened});",
        e, tmp_path, kept,
    )  # fmt: skip
    assert shown["has"] and shown["this"]
    # The one before opens as it was asked: its own time, its own day, its own draws.
    (opened,) = shown["opened"]
    assert opened["day"] == old["for"] and opened["sel"]["cutoff"] == old["as_of"]
    assert opened["sel"]["draws"] == DRAWS and opened["sel"]["scenario"] == old["asked"]["scenario"]


# Where a game can be drawn.


@pytest.fixture(scope="module")
def soccer(tmp_path_factory):
    from statseye.engine.season.places import invented

    return Application(invented(tmp_path_factory.mktemp("soccer"), ["soccer"]))


def test_a_draw_is_a_way_a_game_goes_and_a_run_of_losses_is_of_losses(soccer):
    s = soccer.select({"draws": DRAWS})
    e = edition(soccer, s, day="2027-05-19")
    f = future(soccer, s)
    assert e["accounted"] == {"forecast": 10}
    for g in e["games"]:
        assert g["chance"]["draw"] > 0
        p = {way: f.probability(f.wins(g["id"], g[way])) for way in ("home", "away")}
        p["draw"] = 1 - p["home"] - p["away"]
        for r in g["stakes"]:
            assert set(r["if"]) == {"home", "away", "draw"}
            both = sum(p[w] * r["if"][w]["chance"] for w in p if r["if"][w] is not None)
            assert both == pytest.approx(r["now"]["chance"], abs=1e-12)
    runs = {t["team"]: t["run"] for t in e["teams"]}
    lost = [t for t, r in runs.items() if r["way"] == "lost"]
    differs = 0
    for team in lost:
        (id,) = runs[team]["ahead"]
        assert runs[team]["keeps"]["chance"] == f.probability(f._loses(id, team))
        differs += f.probability(f._loses(id, team)) != f.probability(~f.wins(id, team))
    assert lost and differs  # A draw ends a run of losses.
    drawn = [r for r in runs.values() if r["way"] == "drawn"]
    assert drawn and all(r["keeps"] is None and "draws" in r["why"] for r in drawn)


def test_a_draw_is_of_a_game_that_is_played(app):
    """A game played only if needed has no draw where it is not played."""
    from statseye.engine.season.application import _main

    f = future(app, cutoff=BEFORE, draws=DRAWS)
    two = f.season.fixture(GAME)
    three = replace(two, id="1-4-game-3", starts=two.starts + timedelta(days=1))
    season = replace(f.season, fixtures=(*f.season.fixtures, three))
    seasons = season.simulate(DRAWS, seed=7, provider=f.place.chances(season))
    f.world = replace(f.world, before=seasons, after=seasons)
    g = editions._account(f, three, None)
    assert g["kind"] == "conditional" and 0 < g["seasons"]["plays"] < 1
    g["chance"] = {**g["chance"], "draw": 0.1}  # As if it could be drawn.
    for r in editions._stakes(f, g, _main(seasons)):
        assert r["if"]["draw"] is None


# Upsets, swings and runs, exactly.


def test_a_game_with_no_favourite_is_no_upset():
    games = [
        {"id": "a", "starts": "1", "home": "x", "away": "y", "kind": "forecast", "put": None,
         "under_way": False, "chance": {"home": 0.4, "draw": 0.2, "away": 0.4}},
        {"id": "b", "starts": "1", "home": "x", "away": "y", "kind": "forecast", "put": None,
         "under_way": False, "chance": {"home": 0.3, "draw": 0.0, "away": 0.7}},
    ]  # fmt: skip
    assert [u["id"] for u in editions._upsets(games)] == ["b"]


def test_a_swing_s_error_adds_the_errors_of_its_two_ends(app):
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    for g in e["games"]:
        for r in g["stakes"]:
            ends = sorted(r["if"].values(), key=lambda v: v["chance"])
            assert r["swing"]["error"] == pytest.approx(
                (ends[0]["error"] ** 2 + ends[-1]["error"] ** 2) ** 0.5
            )


def test_a_run_counts_the_games_of_the_last_day_too(app):
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY, days=1)
    assert e["horizon"]["through"] == DAY
    assert all(len(t["run"]["ahead"]) == 1 and t["run"]["keeps"] for t in e["teams"])


def test_a_question_is_answered_with_what_was_put_in(app):
    home = future(app, cutoff=BEFORE, draws=DRAWS).season.fixture(GAME).home
    put = {"force": {GAME: {"winner": home}}}
    asked = "chance of champion(alder-bay)"
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY, scenario=put, questions=[asked])
    told = future(app, cutoff=BEFORE, draws=DRAWS, scenario=put).ask(asked)["answers"]
    assert [a["of"] for a in told] == ["as it was", "with what was put in"]
    assert told[0]["rows"] != told[1]["rows"]
    assert e["questions"][0]["rows"] == told[1]["rows"]


def test_an_edition_is_compared_only_with_one_made_earlier(app):
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    with pytest.raises(ValueError, match="earlier"):
        changes(e, e)


def test_a_file_holding_another_edition_is_never_written_over(app, tmp_path):
    store = Editions(tmp_path)
    e = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    path = store._path(e)
    path.parent.mkdir(parents=True)
    other = {"kept": "x", "code": {}, "edition": {**e, "id": "someone-else"}}
    path.write_text(json.dumps(other))
    with pytest.raises(ValueError, match="holds another edition"):
        store.keep(e)
    assert json.loads(path.read_text()) == other


def _kept_pair(app, folder):
    """Two editions kept, the second saying what changed since the first."""
    store = Editions(folder)
    one = edition(app, cutoff=BEFORE, draws=DRAWS, day=DAY)
    store.keep(one)
    two = edition(app, cutoff="2026-11-17T18:00:00Z", draws=DRAWS, day=DAY,
                  previous=store.before({**one, "as_of": "2026-11-17T18:00:00Z"}))  # fmt: skip
    assert two["changes"]["edition"] == one["id"]
    return store, one, two, store.keep(two)


def test_an_edition_changed_after_it_was_kept_is_not_read_and_not_written_over(app, tmp_path):
    store, one, two, path = _kept_pair(app, tmp_path)
    record = json.loads(path.read_text())
    record["edition"]["season"][0]["chance"] = 0.1234567
    path.write_text(json.dumps(record))
    changed = path.read_bytes()
    for read in (lambda: store.all("basketball", "four"),
                 lambda: store.read("basketball", "four", two["id"]),
                 lambda: store.keep(two)):  # fmt: skip
        with pytest.raises(ValueError, match=f"{path} is not an edition as it was kept"):
            read()
    assert path.read_bytes() == changed


def test_what_an_edition_says_changed_is_checked_against_the_one_it_names(app, tmp_path):
    """Its name leaves out what changed, so that is made again from the two."""
    store, one, two, path = _kept_pair(app, tmp_path)
    assert store.read("basketball", "four", two["id"]) == json.loads(path.read_text())["edition"]
    record = json.loads(path.read_text())
    record["edition"]["changes"]["teams"][0]["change"] += 0.01
    path.write_text(json.dumps(record))
    assert [r["id"] for r in store.all("basketball", "four")] == [one["id"], two["id"]]
    with pytest.raises(ValueError, match="what it says has changed is not what comparing it"):
        store.read("basketball", "four", two["id"])
    with pytest.raises(ValueError, match="what it says has changed is not what comparing it"):
        store.keep(two)


def test_an_edition_in_a_file_its_name_and_times_do_not_give_is_not_read(app, tmp_path):
    store, one, two, path = _kept_pair(app, tmp_path)
    moved = path.with_name(path.name.replace(two["id"], one["id"]))
    path.rename(moved)
    with pytest.raises(ValueError, match=f"{moved} is not an edition as it was kept"):
        store.all("basketball", "four")
    moved.write_text("{")
    with pytest.raises(ValueError, match=f"{moved} is not an edition as it was kept"):
        store.all("basketball", "four")


# The page.


def test_every_part_of_the_page_has_something_to_draw():
    import re

    from statseye.engine.season import server

    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    parts = re.findall(r'\["(\w+)","[^"]+"\]', html[html.index("const PARTS=") :].split(";")[0])
    inner = set(re.findall(r"(\w+):\[\[", html[html.index("const INNER=") :].split(";")[0]))
    drawn = re.search(r"DRAW\[here\.part\]\[here\.inner\]:\{([\w,:]+)\}\[here\.part\]", html)
    assert "tomorrow" in parts
    assert set(parts) <= inner | {x.split(":")[0] for x in drawn.group(1).split(",")}


def test_the_page_moves_only_the_day_of_the_edition(app, tmp_path):
    from test_engine_season_horizons import _page as head

    e = edition(app, cutoff=EARLY, draws=DRAWS, day=DAY)
    s = app.select({"cutoff": EARLY, "draws": DRAWS}).to_dict()
    moved = head("""
here.part="tomorrow";here.sel=payload.sel;ENV={selection:payload.sel};
SHELL={places:[],days:[[payload.day]],start:payload.sel.date,end:payload.day};
paintHead();nextDay();return JSON.stringify(read());""",
                 {"sel": s, "day": DAY}, tmp_path)  # fmt: skip
    assert moved["day"] == DAY
    assert moved["sel"]["cutoff"] == s["cutoff"] and moved["sel"]["date"] == s["date"]
    assert e["for"] == DAY


def test_an_edition_is_found_by_its_own_file_and_names_only(place, tmp_path):
    """Read by name, an edition is found by its own file alone. A name that is not one finds
    none; one kept twice, or compared with one gone, is refused."""
    import shutil

    app = Application([place])
    store = Editions(tmp_path / "kept")
    one = edition(app, cutoff="2026-11-04T14:00:00Z", draws=200, day="2026-11-04")
    two = edition(app, cutoff="2026-11-04T20:00:00Z", draws=200, day="2026-11-04", previous=one)
    first, second = store.keep(one), store.keep(two)
    for name in ("*", "../four", "", one["id"].upper()):
        with pytest.raises(KeyError):
            store.read("basketball", "four", name)
    assert store.read("basketball", "four", two["id"]) == two
    first.rename(tmp_path / "gone.json")
    with pytest.raises(ValueError, match=f"compared with edition {one['id']}, which is not kept"):
        store.read("basketball", "four", two["id"])
    (tmp_path / "gone.json").rename(first)
    other = second.parent.parent / "2026-11-05"
    other.mkdir()
    shutil.copy(second, other / second.name)
    with pytest.raises(ValueError, match=f"edition {two['id']} is kept more than once"):
        store.read("basketball", "four", two["id"])


def test_the_first_edition_kept_through_the_command_reads_back_and_is_compared_with(tmp_path,
                                                                                   capsys):  # fmt: skip
    """Kept with none before it, the first edition says what the store, reading it back, gives:
    the next one asked for is compared with it, not refused."""
    from statseye.engine.season.__main__ import main

    kept = tmp_path / "kept"
    base = ["app", "--sport", "basketball", "--view", "edition", "--editions", str(kept)]
    first = {"date": "2026-10-28", "draws": 200}
    assert main([*base, "--keep-edition", "--select", json.dumps(first)]) == 0
    one = json.loads(capsys.readouterr().out)["data"]
    assert one["changes"]["since"] is None
    assert Editions(kept).read("basketball", "four", one["id"]) == one
    assert main([*base, "--select", json.dumps(first | {"date": "2026-10-29"})]) == 0
    two = json.loads(capsys.readouterr().out)["data"]
    assert two["changes"]["edition"] == one["id"]
