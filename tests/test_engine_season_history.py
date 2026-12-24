"""What was said, and when: kept editions read back as one record, never graded."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from test_engine_season_edition import _page

from statseye.core import instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season.application import Application
from statseye.engine.season.dashboard import _asked
from statseye.engine.season.edition import Editions, _moved, changes, edition
from statseye.engine.season.history import History, told
from statseye.engine.season.horizons import future
from statseye.engine.season.places import doubting, league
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


def test_editions_of_another_forecast_are_not_read_as_one_record(place, tmp_path):
    keep = Editions(tmp_path).keep
    plain, other = Application([place]), Application(doubting([place]))
    for app_, days in ((plain, DAYS[:2]), (other, DAYS[1:3])):
        for day in days:
            keep(edition(app_, cutoff=day + NOON, draws=DRAWS), now=KEPT)
    for places, days in (([place], DAYS[:2]), (doubting([place]), DAYS[1:3])):
        h = history(Application(places, editions=tmp_path))
        assert [e["as_of"][:10] for e in h.editions()] == list(days)
        assert [p["as_of"][:10] for p in h.team("corran")["said"]] == list(days)
        assert h.revision("corran")["remade"]
    # With none of its own forecast by then, it says whose there are.
    with pytest.raises(Unsupported, match="not counting 1 made by another forecast"):
        history(Application(doubting([place]), editions=tmp_path), DAYS[0] + NOON)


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


def test_what_came_in_is_a_result_new_told_otherwise_withdrawn_or_called_off():
    from dataclasses import replace

    from statseye.engine.season.history import _came
    from statseye.engine.season.snapshot import Result

    played = [x for x in league_season().fixtures if x.status == "settled"][:3]
    one, two, three = played
    told = replace(two, result=Result(winner=-two.result.winner, home=two.result.away,
                                      away=two.result.home))  # fmt: skip
    unplayed = replace(three, status="upcoming", result=None)
    off = replace(three, status="canceled", result=None)
    # Over in both and the same: nothing. Over only later: a result. Told otherwise: corrected.
    assert _came([one, two, unplayed], [one, two, three]) == [("result", unplayed, three)]
    assert _came([one, two, three], [one, told, three]) == [("corrected", two, told)]
    assert _came([], [three, one]) == [("result", None, x) for x in
                                       sorted([one, three], key=lambda x: (x.starts, x.id))]  # fmt: skip
    # Over before and not now, listed or not: withdrawn. To come before, called off now.
    assert _came([one, three], [one, unplayed]) == [("withdrawn", three, unplayed)]
    assert _came([one, two], [one]) == [("withdrawn", two, None)]
    assert _came([unplayed], [off]) == [("called off", unplayed, off)]
    assert _came([off], [off]) == []


def test_seasons_made_from_records_told_otherwise_are_not_said_to_be_the_ones_issued(app, tmp_path):
    """The same question, asked of records that differ since: the selection is the same, the
    seasons are not, and the revision says its results are not of the seasons issued."""
    changed = Application([league(tmp_path / "other.sqlite", seed=5)], editions=app.editions.folder)
    was = history(app).said("2026-11-07" + NOON)
    again = edition(changed, cutoff=was["as_of"], draws=DRAWS, day=was["for"])
    assert again["selection"] == was["selection"] and again["simulation"] != was["simulation"]
    r = history(changed).revision("dunmere")
    assert not r["remade"]
    assert r["why"].startswith("the earlier edition's seasons, made again from the records as "
                               "they are now, are not the ones it was issued with")  # fmt: skip
    assert "; the later edition's seasons, made again, are not the ones it was" in r["why"]
    kept, made = r["simulations"]["from"]["kept"], r["simulations"]["from"]["made"]
    assert kept == history(app).edition(r["from"]["edition"])["simulation"] and made != kept
    # From the records it was issued from, the same edition's seasons are the ones issued.
    same = history(app).revision("dunmere")
    assert same["remade"] and same["why"] is None
    assert same["simulations"]["from"]["kept"] == same["simulations"]["from"]["made"]
    assert same["simulations"]["to"]["kept"] == same["simulations"]["to"]["made"]


def test_each_end_of_a_move_is_checked_against_what_its_edition_said(app):
    """The earlier edition's seasons must give the chance it said, and the later edition's
    seasons must be the ones it was issued with."""
    from statseye.engine.season.history import _between

    h = history(app)
    r = h.revision("dunmere")
    was, now = (h.edition(r[k]["edition"]) for k in ("from", "to"))
    assert _between(h, "dunmere", "champion", was, now)["remade"]
    said = [dict(x) for x in was["season"]]
    (row,) = [x for x in said if (x["team"], x["what"]) == ("dunmere", "champion")]
    row["chance"] += 0.01
    told = _between(h, "dunmere", "champion", {**was, "season": said}, now)
    assert not told["remade"]
    assert told["why"] == ("the earlier edition's seasons, made again, do not give the chance "
                           "it said of dunmere")  # fmt: skip
    told = _between(h, "dunmere", "champion", was, {**now, "simulation": "another"})
    assert not told["remade"] and told["simulations"]["to"]["kept"] == "another"
    assert told["why"].startswith("the later edition's seasons, made again, are not the ones")
    assert told["results"] == r["results"]


# What is not read.


def test_only_an_edition_of_the_history_can_be_asked_for_by_name(app):
    h, later = history(app), history(app, LAST)
    ahead = [r["id"] for r in later.kept if r["id"] not in {k["id"] for k in h.kept}]
    other = [r["id"] for r in kept(app) if r["asked"] != h.asked]
    assert ahead and len(other) == 2
    for id in ahead + other:
        with pytest.raises(Unsupported, match=f"no edition {id} asked this way is kept from "
                                              "2026-11-08T12"):  # fmt: skip
            h.edition(id)
        # The store itself still reads any kept.
        assert app.editions.read("basketball", "four", id)["id"] == id


def test_an_edition_changed_since_it_was_kept_is_refused_by_its_file(app, tmp_path):
    import shutil

    copy = tmp_path / "editions"
    shutil.copytree(app.editions.folder, copy)
    other = Application([app.places[("basketball", "four")]], editions=copy)
    (path,) = [Path(r["path"]) for r in history(other).kept
               if r["as_of"].startswith("2026-11-07")]  # fmt: skip
    body = json.loads(path.read_text())
    body["edition"]["season"][0]["chance"] = 0.1234567
    path.write_text(json.dumps(body))
    with pytest.raises(Unsupported, match=f"{path} is not an edition as it was kept"):
        history(other)


def test_when_each_edition_was_kept_is_said_and_one_kept_late_is_rebuilt(app, tmp_path):
    from statseye.engine.season.edition import LATE

    # Every edition of the fixture was kept on 1 December, weeks after the time it is as of.
    h = history(app)
    assert all(p["rebuilt"] and p["kept"] == "2026-12-01T00:00:00.000000Z"
               for p in h.team("dunmere")["said"])  # fmt: skip
    one = Application([app.places[("basketball", "four")]], editions=tmp_path / "kept")
    e = edition(one, cutoff=NOW, draws=DRAWS)
    one.editions.keep(e, now=instant(NOW) + LATE)
    said = told(one, one.select({"cutoff": NOW, "draws": DRAWS}), at=NOW)
    assert said["rebuilt"] is False and said["kept"] == "2026-11-08T13:00:00.000000Z"
    later = Application([app.places[("basketball", "four")]], editions=tmp_path / "late")
    later.editions.keep(e, now=instant(NOW) + LATE + LATE / 3600)
    assert told(later, later.select({"cutoff": NOW, "draws": DRAWS}), at=NOW)["rebuilt"]


def test_a_correction_alone_is_said_and_nothing_put_together(place, tmp_path):
    from statseye.engine.season.history import LIMITS

    one = Application([place], editions=tmp_path / "editions")
    game = future(one, cutoff=NOW, draws=DRAWS).season.fixture("game-04-1")
    times = [stamp(game.starts + timedelta(hours=h)) for h in (11, 35)]
    for t in times:
        one.editions.keep(edition(one, cutoff=t, draws=DRAWS, day=game.starts.date()), now=KEPT)
    r = History(one, one.select({"cutoff": times[1], "draws": DRAWS})).revision(game.home)
    assert [(x["game"], x["kind"]) for x in r["results"]] == [("game-04-1", "corrected")]
    assert r["results"][0]["alone"]["why"] == LIMITS["corrected"] and r["rest"] is None
    assert r["together"]["apart"] == ["game-04-1"] and r["together"]["chance"] is None
    assert (
        r["together"]["why"] == "no result that came in between can be put to the earlier seasons"
    )


def test_a_result_told_otherwise_since_is_listed_apart_with_both(place, tmp_path):
    """The invented league first has game-04-1 as 113–134, and a day later as 134–113. By the
    second edition, the two games of 29 October are over too."""
    from statseye.engine.season.history import LIMITS

    one = Application([place], editions=tmp_path / "editions")
    game = future(one, cutoff=NOW, draws=DRAWS).season.fixture("game-04-1")
    times = [stamp(game.starts + timedelta(hours=h)) for h in (11, 109)]
    for t in times:
        one.editions.keep(edition(one, cutoff=t, draws=DRAWS, day=game.starts.date()), now=KEPT)
    s = one.select({"cutoff": times[1], "draws": DRAWS})
    r = History(one, s).revision(game.home)
    assert r["remade"]
    (row,) = [x for x in r["results"] if x["game"] == "game-04-1"]
    assert row["kind"] == "corrected" and row["alone"]["why"] == LIMITS["corrected"]
    assert row["was"] == {"winner": -1, "home": 113, "away": 134}
    assert row["result"] == {"winner": 1, "home": 134, "away": 113}
    assert r["together"]["apart"] == ["game-04-1"]
    # The rest are put to the earlier seasons as ever, and the answer is served whole.
    rest = [x for x in r["results"] if x["game"] != "game-04-1"]
    assert sorted(x["game"] for x in rest) == ["game-05-1", "game-05-2"]
    assert all(x["kind"] == "result" and x["alone"]["share"] for x in rest)
    assert r["together"]["chance"] is not None and r["rest"] is not None
    served = told(one, s, team=game.home)["revision"]
    assert served["results"] == json.loads(json.dumps(r["results"]))
    listed = [{k: x[k] for k in ("id", "as_of", "for", "kept", "asked")}
              for x in one.editions.all("basketball", "four")]  # fmt: skip
    w = {"selection": s.id, **told(one, s, team=game.home)}
    shown = _page("return JSON.stringify(text({kids:await tomorrow()}));", edition(one, s),
                  tmp_path, listed, w)  # fmt: skip
    assert "dunmere 134–113 alder-bay, told since; it was dunmere 113–134 alder-bay" in shown
    assert "The rest of them came about together" in shown
    assert "It leaves out one game the earlier seasons cannot say: game-04-1." in shown
    assert ", rebuilt later" in shown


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
