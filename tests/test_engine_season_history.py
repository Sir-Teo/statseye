"""What was said, and when: kept editions read back as one record, never graded."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from test_engine_season_edition import _page

from statseye.core import instant
from statseye.engine.future import Unsupported
from statseye.engine.season.application import Application
from statseye.engine.season.dashboard import _asked
from statseye.engine.season.edition import Editions, _moved, changes, edition
from statseye.engine.season.history import History, told
from statseye.engine.season.horizons import future
from statseye.engine.season.places import league
from statseye.engine.season.server import respond

DRAWS = 400
KEPT = datetime(2026, 12, 1, tzinfo=UTC)
NOON = "T12:00:00Z"
DAYS = ("2026-11-04", "2026-11-05", "2026-11-06", "2026-11-07", "2026-11-08")
NOW, LATER, LAST = "2026-11-08" + NOON, "2026-11-10" + NOON, "2026-11-11" + NOON
BEGUN = "2026-11-09T23:30:00Z"
"""Half an hour after the 9th's two games began."""
GAME = "game-10-1"
"""Dunmere at home to Alder Bay on the evening of 9 November."""


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    return league(tmp_path_factory.mktemp("history") / "four.sqlite")


@pytest.fixture(scope="module")
def folder(tmp_path_factory, place):
    folder = tmp_path_factory.mktemp("editions")
    keep = Editions(folder).keep
    app = Application([place])
    for day in DAYS:
        keep(edition(app, cutoff=day + NOON, draws=DRAWS), now=KEPT)
    # The 9th: three days ahead, once its games began, once they were over, and again later.
    keep(edition(app, cutoff=DAYS[2] + NOON, draws=DRAWS, day="2026-11-09"), now=KEPT)
    keep(edition(app, cutoff=BEGUN, draws=DRAWS, day="2026-11-09"), now=KEPT)
    keep(edition(app, cutoff=LATER, draws=DRAWS, day="2026-11-09"), now=KEPT)
    keep(edition(app, cutoff=LAST, draws=DRAWS, day="2026-11-09"), now=KEPT)
    # Asked another way: with a result put in, and with other draws.
    put = {"force": {"game-09-2": {"winner": "dunmere"}}}
    keep(edition(app, cutoff=DAYS[3] + NOON, draws=DRAWS, scenario=put), now=KEPT)
    keep(edition(app, cutoff=DAYS[3] + NOON, draws=200), now=KEPT)
    return folder


@pytest.fixture(scope="module")
def app(place, folder):
    return Application([place], editions=folder)


def history(app, cutoff=NOW) -> History:
    return History(app, app.select({"cutoff": cutoff, "draws": DRAWS}))


def kept(app, **asked) -> list[dict]:
    return [r for r in app.editions.all("basketball", "four") if all(
        r[k] == v for k, v in asked.items())]  # fmt: skip


# What is read.


def test_only_editions_asked_the_same_way_up_to_the_cutoff_are_read(app):
    h = history(app)
    plain = {"scenario": {}, "turned": None, "draws": DRAWS, "seed": 42}
    assert len(app.editions.all("basketball", "four")) == 11
    want = [r["id"] for r in app.editions.all("basketball", "four")
            if r["asked"] == plain and instant(r["as_of"]) <= instant(NOW)]  # fmt: skip
    assert [r["id"] for r in h.kept] == want and len(want) == 6
    assert len([r["id"] for r in history(app, LATER).kept]) == 8
    for r in h.kept:
        assert h.edition(r["id"]) == app.editions.read("basketball", "four", r["id"])


def test_what_was_said_then_is_the_latest_edition_then(app):
    h = history(app)
    on = {e["as_of"][:10]: e for e in h.editions() if e["for"] != "2026-11-09" or
          e["as_of"].startswith("2026-11-08")}  # fmt: skip
    assert h.said("2026-11-06T18:00:00Z") is not None
    # Two made from what was known at noon on the 6th: the one for the later day.
    assert h.said("2026-11-06T18:00:00Z")["for"] == "2026-11-09"
    assert h.said("2026-11-07" + NOON)["id"] == on["2026-11-07"]["id"]
    assert h.said("2026-11-07T11:59:59Z")["as_of"].startswith("2026-11-06")
    with pytest.raises(Unsupported, match="no edition asked this way is kept from 2026-11-04T11"):
        h.said("2026-11-04T11:59:59Z")
    s = app.select({"cutoff": NOW, "draws": DRAWS})
    assert told(app, s, ago=1)["edition"]["id"] == on["2026-11-07"]["id"]
    assert told(app, s, at="2026-11-05T13:00:00Z")["edition"]["id"] == on["2026-11-05"]["id"]
    assert told(app, s, ago=1)["at"] == "2026-11-07T12:00:00.000000Z"


def test_a_team_s_chance_is_as_each_edition_said_it(app):
    h = history(app)
    said = h.team("dunmere")["said"]
    # One a time: the two made at noon on the 6th are of the same seasons.
    assert [p["as_of"][:10] for p in said] == list(DAYS)
    before = None
    for p in said:
        e = h.edition(p["edition"])
        row = next(r for r in e["season"] if (r["team"], r["what"]) == ("dunmere", "champion"))
        assert (p["chance"], p["error"]) == (row["chance"], row["error"])
        if before is None:
            assert p["moved"] is None
        else:
            assert p["moved"] == _moved(before["chance"], p["chance"], before["error"], p["error"])
            # As the edition says of the one before it.
            (same,) = [r for r in changes(e, h.edition(before["edition"]))["teams"]
                       if (r["team"], r["what"]) == ("dunmere", "champion")]  # fmt: skip
            assert {k: same[k] for k in p["moved"]} == p["moved"]
        before = p
    # By any of its names.
    assert h.team("Dunmere") == h.team("dunmere") and h.revision("Dunmere") == h.revision("dunmere")
    with pytest.raises(Unsupported, match="'Dunmore' is no team of four"):
        h.team("Dunmore")
    # And of the other thing they say of every team.
    semi = h.team("dunmere", "reaches semifinals")["said"]
    assert [p["chance"] for p in semi] == [next(
        r["chance"] for r in h.edition(p["edition"])["season"]
        if (r["team"], r["what"]) == ("dunmere", "reaches semifinals")) for p in semi]  # fmt: skip


def test_the_largest_move_and_the_results_that_came_in_between(app):
    h = history(app)
    r = h.revision("dunmere")
    said = h.team("dunmere")["said"]
    largest = max(said[1:], key=lambda p: abs(p["moved"]["change"]))
    assert r["to"] == largest and r["from"] == said[said.index(largest) - 1]
    assert r["from"]["as_of"][:10] == "2026-11-07" and r["to"]["moved"]["change"] < -0.1
    assert r["remade"] and r["why"] is None
    # What came in between, found apart: the games over by the later noon and not the earlier.
    was = future(app, cutoff="2026-11-07" + NOON, draws=DRAWS)
    now = future(app, cutoff=NOW, draws=DRAWS)
    over = {x.id for x in now.season.fixtures if x.status == "settled"} - {
        x.id for x in was.season.fixtures if x.status == "settled"}  # fmt: skip
    assert {x["game"] for x in r["results"]} == over == {"game-09-1", "game-09-2"}
    seasons = was.future
    title = _asked(seasons, "dunmere")["champion"]
    every = None
    for x in r["results"]:
        f = now.season.fixture(x["game"])
        winner = f.home if f.result.winner == 1 else f.away
        assert x["result"]["winner"] == f.result.winner and x["home"] == f.home
        way = seasons.wins_fixture(x["game"], winner)
        every = way if every is None else every & way
        assert x["alone"]["share"] == seasons.probability(way)
        assert x["alone"]["chance"] == seasons.given(way).probability(title)
        assert x["alone"]["by"] == pytest.approx(x["alone"]["chance"] - seasons.probability(title))
    # The one that moved it most alone first: Dunmere's own loss to Corran.
    assert r["results"][0]["game"] == "game-09-2" and r["results"][0]["alone"]["by"] < 0
    assert abs(r["results"][0]["alone"]["by"]) > abs(r["results"][1]["alone"]["by"])
    assert r["together"]["chance"] == seasons.given(every).probability(title)
    assert r["together"]["share"] == seasons.probability(every)
    later = said[-1] if r["to"] is said[-1] else r["to"]
    assert r["rest"] == _moved(r["together"]["chance"], later["chance"], r["together"]["error"],
                               later["error"])  # fmt: skip


def test_a_game_is_as_each_edition_said_it_until_one_says_it_is_over(app):
    for cutoff, days in ((NOW, ["11-06", "11-08"]), (LATER, ["11-06", "11-08", "11-09"]),
                         (LAST, ["11-06", "11-08", "11-09"])):  # fmt: skip
        h = history(app, cutoff)
        g = h.game(GAME)
        nine = [e for e in h.editions() if e["for"] == "2026-11-09"]
        said = [e for e in nine if next(x for x in e["games"] if x["id"] == GAME)["kind"] != "over"]
        assert [p["edition"] for p in g["said"]] == [e["id"] for e in said]
        assert [p["as_of"][5:10] for p in g["said"]] == days
        for p, e in zip(g["said"], said, strict=True):
            row = next(x for x in e["games"] if x["id"] == GAME)
            assert p["chance"] == row["chance"] and p["margin"] == row["margin"]
            assert p["kind"] == row["kind"] == "forecast" and p["for"] == "2026-11-09"
        # Before it began: the last one made before its start, and how far to trust it. The one
        # made once it was under way is not that.
        assert g["before"]["edition"] == said[1]["id"]
        assert g["before"]["confidence"] == said[1]["confidence"]
        assert instant(g["before"]["as_of"]) < instant(g["starts"])
    assert history(app).game(GAME)["done"] is None
    assert history(app, LATER).game(GAME)["said"][-1]["as_of"] == instant(BEGUN).isoformat(
        timespec="microseconds").replace("+00:00", "Z")  # fmt: skip
    # Over: the first edition that said so, of the two.
    for cutoff in (LATER, LAST):
        done = history(app, cutoff).game(GAME)["done"]
        assert done["as_of"][:10] == "2026-11-10" and done["kind"] == "over"
    with pytest.raises(Unsupported, match="no edition asked this way lists game-12-1"):
        history(app).game("game-12-1")


def test_a_gain_alone_comes_first_where_it_is_the_largest(app):
    """Known at noon on the 6th, Dunmere's largest move was the day before: its home win over
    Brinmouth on the 4th: a gain, and larger than the loss Alder Bay's win at Corran was to it."""
    r = history(app, "2026-11-06" + NOON).revision("dunmere")
    assert r["from"]["as_of"][:10] == "2026-11-04" and r["to"]["moved"]["change"] > 0
    by = [x["alone"]["by"] for x in r["results"]]
    assert r["results"][0]["game"] == "game-08-2" and by[0] > 0 > by[1]
    assert [abs(b) for b in by] == sorted((abs(b) for b in by), reverse=True)


def test_what_came_in_is_a_result_new_or_told_otherwise():
    from dataclasses import replace

    from statseye.engine.season.history import _came
    from statseye.engine.season.snapshot import Result

    played = [x for x in league_season().fixtures if x.status == "settled"][:3]
    one, two, three = played
    told = replace(two, result=Result(winner=-two.result.winner, home=two.result.away,
                                      away=two.result.home))  # fmt: skip
    unplayed = replace(three, status="upcoming", result=None)
    # Over in both and the same: nothing new. Told otherwise, or over only later: new.
    assert _came([one, two, unplayed], [one, two, three]) == [three]
    assert _came([one, two, three], [one, told, three]) == [told]
    assert _came([], [three, one]) == sorted([one, three], key=lambda x: (x.starts, x.id))


def test_seasons_that_cannot_be_made_as_they_were_issued_are_said_to_be_made_again(
    app, place, tmp_path
):
    import shutil

    copy = tmp_path / "editions"
    shutil.copytree(app.editions.folder, copy)
    other = Application([place], editions=copy)
    h = History(other, other.select({"cutoff": NOW, "draws": DRAWS}))
    (path,) = [Path(r["path"]) for r in h.kept if r["as_of"].startswith("2026-11-07")]
    body = json.loads(path.read_text())
    body["edition"]["selection"] = "made from records since told otherwise"
    path.write_text(json.dumps(body))
    r = History(other, other.select({"cutoff": NOW, "draws": DRAWS})).revision("dunmere")
    assert not r["remade"] and r["why"].startswith("the records known at the earlier edition's")
    assert r["results"] == history(app).revision("dunmere")["results"]


def league_season():
    return future(Application([league_place()]), cutoff=NOW, draws=DRAWS).season


def league_place():
    import tempfile

    return league(Path(tempfile.mkdtemp()) / "four.sqlite")


# As the application serves it.


def test_the_same_through_python_the_api_another_app_and_the_command(app, place, folder, capsys):
    from statseye.engine.season.__main__ import main

    asked = {"cutoff": NOW, "draws": DRAWS}
    s = app.select(asked)
    for more in ({"team": "Dunmere"}, {"game": GAME}, {"ago": 2}, {"at": "2026-11-05" + NOON}):
        mine = told(app, s, **more)
        status, _, body = respond(app, "/api/history",
                                  {"s": json.dumps(asked)} | {k: str(v) for k, v in more.items()})  # fmt: skip
        assert status == 200, body
        assert json.loads(body)["data"] == json.loads(json.dumps({"selection": s.id, **mine}))
        other = Application([place], editions=folder)
        assert told(other, other.select(asked), **more) == mine
    main(["app", "--sport", "basketball", "--editions", str(folder), "--view", "history",
          "--select", json.dumps(asked), "--with", "team=dunmere"])  # fmt: skip
    printed = json.loads(capsys.readouterr().out)["data"]
    assert printed["said"] == json.loads(json.dumps(told(app, s, team="dunmere")["said"]))
    assert printed["revision"]["results"] == json.loads(json.dumps(
        told(app, s, team="dunmere")["revision"]["results"]))  # fmt: skip


def test_what_cannot_be_said_is_refused(app, place):
    s = app.select({"cutoff": NOW, "draws": DRAWS})
    with pytest.raises(Unsupported, match="no folder of editions was given"):
        told(Application([place]), s, team="dunmere")
    with pytest.raises(Unsupported, match="ask of a team, a game, a time or how many days"):
        told(app, s)
    with pytest.raises(Unsupported, match="ask of a team, a game, a time or how many days"):
        told(app, s, team="dunmere", ago=1)
    with pytest.raises(Unsupported, match="'nobody' is no team of four"):
        told(app, s, team="nobody")
    with pytest.raises(Unsupported, match="these editions say each team's chance of champion and "
                                          "reaches semifinals, not field"):  # fmt: skip
        told(app, s, team="dunmere", what="field")
    with pytest.raises(Unsupported, match="ago is a whole number of days, 1 or more"):
        told(app, s, ago=0)
    with pytest.raises(Unsupported, match="'yesterday' is no time"):
        told(app, s, at="yesterday")
    with pytest.raises(Unsupported, match="no edition asked this way is kept from"):
        told(app, app.select({"cutoff": NOW, "draws": 300}), team="dunmere")
    with pytest.raises(Unsupported, match="no edition asked this way is kept from"):
        told(app, app.select({"cutoff": "2026-11-03" + NOON, "draws": DRAWS}), team="dunmere")
    # One edition: nothing moved.
    one = told(app, app.select({"cutoff": "2026-11-04" + NOON, "draws": DRAWS}), team="dunmere")
    assert len(one["said"]) == 1 and one["revision"] == {
        "why": "only one edition asked this way says anything of dunmere"
    }
    status, _, body = respond(app, "/api/history", {"s": json.dumps({"cutoff": NOW}),
                                                    "ago": "a week"})  # fmt: skip
    assert status == 422 and json.loads(body) == {"refused": "ago is a whole number"}


# The page.


def test_the_page_shows_a_team_s_chance_over_the_editions_and_its_largest_move(app, tmp_path):
    from statseye.engine.season import views

    s = app.select({"cutoff": NOW, "draws": DRAWS})
    e = views.edition(app, s)  # With what changed since the one before: Dunmere the most.
    assert e["changes"]["teams"][0]["team"] == "dunmere"
    w = told(app, s, team="dunmere")
    listed = [{k: r[k] for k in ("id", "as_of", "for", "kept", "asked")}
              for r in app.editions.all("basketball", "four")]  # fmt: skip
    shown = _page("const t=text({kids:await tomorrow()});return JSON.stringify({t,asked});",
                  e, tmp_path, listed, w)  # fmt: skip
    t = shown["t"]
    assert "What was said before" in t and shown["asked"]["history"] == {"team": "dunmere"}
    for p in w["said"]:
        assert f"{100 * p['chance']:.1f}% ± {100 * p['error']:.1f}%" in t
    r = w["revision"]
    assert f"Its largest move was from {100 * r['from']['chance']:.1f}%" in t
    for x in r["results"]:
        assert x["game"] in t and f"{100 * x['alone']['share']:.1f}%" in t
    assert f"All of them came about together in {100 * r['together']['share']:.1f}%" in t
    assert "No change" in t  # The 6th to the 7th: the same seasons.
    # Refused, it says why; with nothing kept, it is not there.
    shown = _page("return JSON.stringify(text({kids:await tomorrow()}));", e, tmp_path, listed,
                  {"refused": "no edition asked this way is kept"})  # fmt: skip
    assert "No edition asked this way is kept." in shown
    shown = _page("return JSON.stringify(text({kids:await tomorrow()}));", e, tmp_path)
    assert "What was said before" not in shown
    # Another team is asked for by its own name.
    shown = _page("here.ht='corran';await tomorrow();return JSON.stringify(asked);", e,
                  tmp_path, listed, w)  # fmt: skip
    assert shown["history"] == {"team": "corran"}
