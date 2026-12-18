"""A night issued whole, with a stop, a start moved, a result told otherwise late and a game not
heard of for hours: each game as the issues before it left it, and how far they reached it.

The invented league's 15 November has two games of its semifinals, at 6 PM and 6:30 PM in New
York. Its throwaway ledger is told more than the league:

- an exhibition at 10 AM that day, which counts for nothing, and whose result comes only at
  6:20 PM. From 2 PM, four hours after its start with nothing heard, no season is simulated;
- at 5:40 PM, that the 6:30 PM game is moved to 8 PM;
- at 6:10 PM, that a result of the 13th was the other way round.

The issuer runs through the day, and is stopped once, after keeping the half-hour issue's
edition and before saying so.
"""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from test_engine_season_issue import Clock, issuer, run

from statseye.core import Fact, Scope, instant, stamp
from statseye.engine.season import issue as module
from statseye.engine.season import views
from statseye.engine.season.application import Application
from statseye.engine.season.edition import Editions, edition
from statseye.engine.season.frozen import Frozen
from statseye.engine.season.issue import Issuer, Slot, slots_for
from statseye.engine.season.places import league
from statseye.engine.season.slate import coverage, slate
from statseye.ledger import Ledger

DAY = "2026-11-15"
RUNS = ("2026-11-15T11:00:00Z", "2026-11-15T12:01:00Z", "2026-11-15T14:05:00Z",
        "2026-11-15T14:31:00Z", "2026-11-15T14:50:00Z", "2026-11-15T22:31:00Z",
        "2026-11-15T23:01:00Z", "2026-11-15T23:15:00Z", "2026-11-16T00:31:00Z",
        "2026-11-16T02:00:00Z")  # fmt: skip
"""When the issuer runs. The run at 14:31 is stopped after it keeps the half-hour edition."""
ASKED = ("2026-11-15T14:40:00Z", "2026-11-15T23:10:00Z", "2026-11-16T00:35:00Z")
"""Times the night is read as of, each before a later run, and again once the night is over."""
DRAWS = 400


def _told(place):
    """What the throwaway ledger is told on top of the league."""
    read = place.read(instant("2026-11-15T12:00:00Z"))
    games, c = {x.id: x for x in read.season.fixtures}, read.season.competition
    said = dict(scope=Scope(c.sport, c.key, c.season), source="invented", basis="recorded")
    moved, twelve = games["2-3-game-1"], games["game-12-2"]

    def listed(id, sides, starts, at, stage="regular", counts=False, revision=1):
        return Fact(event_id=id, kind="schedule", revision=revision, received_at=instant(at),
                    value={"participants": list(sides), "starts_at": starts, "status": "scheduled",
                           "stage": stage, "counts": counts}, **said)  # fmt: skip

    return [
        listed("exhibition-1", ("corran", "alder-bay"), "2026-11-15T15:00:00.000000Z",
               "2026-11-14T12:00:00Z"),
        Fact(event_id="exhibition-1", kind="result", revision=1,
             received_at=instant("2026-11-15T23:20:00Z"),
             value={"score": {"corran": 101, "alder-bay": 99}}, **said),
        listed(moved.id, moved.sides, "2026-11-16T01:00:00.000000Z", "2026-11-15T22:40:00Z",
               moved.stage, moved.counts, revision=2),
        Fact(event_id=twelve.id, kind="result", revision=2,
             received_at=instant("2026-11-15T23:10:00Z"),
             value={"score": {twelve.home: twelve.result.away, twelve.away: twelve.result.home}},
             **said),
    ]  # fmt: skip


@pytest.fixture(scope="module")
def night(tmp_path_factory):
    folder = tmp_path_factory.mktemp("night")
    place = league(folder / "four.sqlite")
    with Ledger(folder / "four.sqlite") as ledger:
        ledger.append(_told(place), provenance={"writer": "statseye tests", "simulated": True})
    i, clock = issuer(place, folder / "editions", at=RUNS[0])
    asked = {at: i.app.select({"cutoff": at, "draws": DRAWS}) for at in ASKED}
    then, told = {}, {}
    for at in RUNS:
        if at == "2026-11-15T14:31:00Z":
            with pytest.MonkeyPatch.context() as m:
                once = module._once

                def stop(path, record, once=once):
                    if record.get("kind") == "issued":
                        raise KeyboardInterrupt
                    once(path, record)

                m.setattr(module, "_once", stop)
                with pytest.raises(KeyboardInterrupt):
                    run(i, clock, at)
        else:
            told[at] = run(i, clock, at)
        # Each time read as of, read now, before anything later is written.
        later = [r for r in RUNS if instant(r) > instant(at)]
        for t, s in asked.items():
            if instant(at) <= instant(t) and (not later or instant(later[0]) > instant(t)):
                then[t] = _read(i.app, s)
    return i, then, asked, told


def _read(app, s):
    return {name: getattr(views, name)(app, s, **({"day": DAY} if name == "slate" else {}))
            for name in ("issued", "slate", "coverage")}  # fmt: skip


def test_each_issue_of_the_night_is_made_once_from_the_schedule_known_at_its_time(night):
    i, _, _, told = night
    said = [(r["for"], r["slot"], stamp(instant(r["due"]))[11:16], r["kind"], r["start"],
             r["games"]) for r in i.issues() if r["for"] == DAY]  # fmt: skip
    assert said == [
        # Three hours before the day's first start: the exhibition's, at 10 AM.
        (DAY, "three-hours", "12:00", "issued", "2026-11-15T15:00:00.000000Z", ["exhibition-1"]),
        (DAY, "morning", "14:00", "issued", None, None),
        (DAY, "half-hour", "14:30", "issued", "2026-11-15T15:00:00.000000Z", ["exhibition-1"]),
        (DAY, "start-1800", "22:30", "issued", "2026-11-15T23:00:00.000000Z", ["1-4-game-1"]),
        # Not half an hour before 6:30 PM: by then the game was known to be moved to 8 PM.
        (DAY, "start-2000", "00:30", "issued", "2026-11-16T01:00:00.000000Z", ["2-3-game-1"]),
    ]
    every = [(r["for"], r["slot"]) for r in i.issues()]
    assert len(every) == len(set(every))
    assert not list(i.root.glob(f"{DAY}/*-start-1830.json"))
    # Stopped after keeping, the half-hour issue is said on the next run, with its own times.
    (half,) = [r for r in i.issues() if r["slot"] == "half-hour"]
    assert half["kept"] == "2026-11-15T14:31:00.000000Z"
    assert half["written"] == "2026-11-15T14:50:00.000000Z"
    assert [r["slot"] for r in told["2026-11-15T14:50:00Z"]["issued"]] == ["half-hour"]
    assert all(not t["missed"] and not t["failed"] for t in told.values())


def test_what_is_read_as_of_a_time_is_the_same_once_the_night_is_over(night):
    i, then, asked, _ = night
    assert set(then) == set(ASKED)
    for t, s in asked.items():
        assert _read(i.app, s) == then[t], t


def test_each_game_keeps_its_last_forecast_before_it_began_and_says_when_it_went_stale(night):
    """As of 6:10 PM, the issue of 5:30 PM could not forecast either semifinal: each keeps the
    forecast issued at 9:30 AM, with its own edition and time, marked stale beside why."""
    i, then, _, _ = night
    by = then["2026-11-15T23:10:00Z"]["slate"]
    games = {g["game"]: g for g in by["games"]}
    half, at_1800 = (next(r for r in i.issues() if r["slot"] == s)
                     for s in ("half-hour", "start-1800"))  # fmt: skip
    kept = i.store.read("basketball", "four", half["edition"])
    for id in ("1-4-game-1", "2-3-game-1"):
        g = games[id]
        assert g["forecast"]["edition"] == half["edition"] and g["forecast"]["slot"] == "half-hour"
        assert g["forecast"]["as_of"] == "2026-11-15T14:30:00.000000Z"
        own = next(x for x in kept["games"] if x["id"] == id)
        assert g["forecast"]["chance"] == own["chance"]  # As it was issued, from its edition.
        assert g["stale"] and g["refused"]["edition"] == at_1800["edition"]
        assert (
            g["refused"]["kind"] == "unsupported"
            and "exhibition-1: its start has passed" in (g["refused"]["why"])
        )
    assert not games["exhibition-1"]["stale"]
    assert games["1-4-game-1"]["players"] is None
    assert games["1-4-game-1"]["players_why"].startswith("no player is projected: none is played")
    # As of then, the 6:30 PM game had been moved, but no issue since knew it.
    assert games["2-3-game-1"]["starts"] == "2026-11-15T23:30:00.000000Z"
    season = by["season"]
    assert season["stale"] and season["from"]["edition"] == half["edition"]
    assert season["refused"]["edition"] == at_1800["edition"]
    # Once the night is over: the moved game was forecast again before its new start, and the
    # 6 PM game's last forecast stays the stale one.
    end = {g["game"]: g for g in views.slate(i.app, i.app.select(
        {"cutoff": "2026-11-16T02:00:00Z", "draws": DRAWS}), day=DAY)["games"]}  # fmt: skip
    assert end["2-3-game-1"]["forecast"]["slot"] == "start-2000" and not end["2-3-game-1"]["stale"]
    assert end["2-3-game-1"]["starts"] == "2026-11-16T01:00:00.000000Z"
    assert end["1-4-game-1"]["stale"] and end["1-4-game-1"]["forecast"]["slot"] == "half-hour"
    assert end["1-4-game-1"]["now"]["kind"] in ("over", "forecast")


def test_how_far_the_issues_reached_each_game_is_counted_with_every_gap_said(night):
    i, _, _, _ = night
    c = coverage(i.store.folder, "basketball", "four")
    games = {g["game"]: g for g in c["games"]}
    assert [x["slot"] for x in games["1-4-game-1"]["reached"]] == [
        "three-hours", "morning", "half-hour", "start-1800"]  # fmt: skip
    assert games["1-4-game-1"]["last"] == "unsupported" and games["1-4-game-1"]["forecast"]
    assert [x["said"] for x in games["2-3-game-1"]["reached"]] == [
        "forecast", "forecast", "forecast", "unsupported", "forecast"]  # fmt: skip
    assert games["2-3-game-1"]["last"] == "forecast" and games["2-3-game-1"]["gap"] is None
    assert c["total"] == {
        "games": 3, "named once and since on no day": 0, "listings": 3,
        "with an issue due before the start": 3, "with an edition there before the start": 3,
        "forecast before the start": 3, "forecast by the last issue before the start": 2,
        "gaps": {}, "players projected before the start": 0,
        "players by the last issue before the start": {"nothing said": 3},
        "by slot": {"half-hour": {"forecast": 3}, "morning": {"forecast": 3},
                    "start": {"forecast": 1, "unsupported": 2}, "three-hours": {"forecast": 3}},
    }  # fmt: skip


def test_a_result_told_otherwise_late_changes_nothing_issued_before_it(night):
    """The 13th's result was told the other way round at 6:10 PM. Each issue before it is the
    edition made again now as of its time: what was known then."""
    i, _, _, _ = night
    app = Application([i.app.places[("basketball", "four")]])
    for r in i.issues():
        if instant(r["due"]) < instant("2026-11-15T23:10:00Z"):
            again = edition(app, cutoff=r["due"], draws=DRAWS, day=r["for"])
            assert again["id"] == r["edition"], r["slot"]


def test_the_page_shows_each_game_s_last_forecast_and_when_it_went_stale(night, tmp_path):
    from test_engine_season_edition import _page

    i, then, asked, _ = night
    s = asked["2026-11-15T23:10:00Z"]
    shown = _page("return JSON.stringify(text({kids:await tomorrow()}));",
                  views.edition(i.app, s, day=DAY), tmp_path, views.editions(i.app, s)["kept"],
                  None, then["2026-11-15T23:10:00Z"]["issued"], then["2026-11-15T23:10:00Z"][
                      "slate"], then["2026-11-15T23:10:00Z"]["coverage"])  # fmt: skip
    assert "Before each game" in shown
    assert "Stale: the issue as of" in shown and "could not forecast it, as no season" in shown
    assert "The season was last simulated as of" in shown
    assert (
        "Of 3 games named by the issues, 3 had an issue due before they started, 3 an edition "
        "there before they started, and 3 a forecast there before they started" in shown
    )
    # No player forecasts were given: said once, for every game.
    assert shown.count("No player is projected") + shown.count("no player is projected") == 1
    end = asked["2026-11-16T00:35:00Z"]
    later = _page("return JSON.stringify(text({kids:await tomorrow()}));",
                  views.edition(i.app, end, day=DAY), tmp_path, views.editions(i.app, end)["kept"],
                  None, *(then["2026-11-16T00:35:00Z"][k] for k in ("issued", "slate",
                                                                    "coverage")))  # fmt: skip
    assert (
        "issued as of 2026-11-16T00:30:00.000000Z,  (before the 20:00 starts), there by "
        "2026-11-16T00:31:00.000000Z, " in later
    )
    assert "Players: no player is projected" in later
    # Served as the views are, by the application's own address.
    from statseye.engine.season.server import respond

    for name, more in (("slate", {"day": DAY}), ("coverage", {})):
        status, _, body = respond(i.app, f"/api/{name}", {"s": json.dumps(
            {"cutoff": "2026-11-15T23:10:00Z", "draws": DRAWS}), **more})  # fmt: skip
        assert status == 200 and json.loads(body)["data"] == json.loads(
            json.dumps(then["2026-11-15T23:10:00Z"][name]))  # fmt: skip


def test_the_issue_before_each_start_takes_the_frozen_forecasts_lead(tmp_path):
    from types import SimpleNamespace

    place = league(tmp_path / "four.sqlite")
    app = Application([place], frozen={place.key: SimpleNamespace(lead=3600)})
    i = Issuer(app, tmp_path / "e", clock=Clock("2026-11-15T12:00:00Z"))
    assert [x for x in i.slots if x.each] == [Slot("start", before=3600, each=True)]
    assert Issuer(Application([place]), tmp_path / "f").slots == slots_for(None)
    with pytest.raises(ValueError, match="before each start, so some time before it"):
        Slot("each", days=0, clock="09:00", each=True)
    due = [(x.slot, stamp(x.at)) for x in i.due(instant("2026-11-15T12:00:00Z"),
                                                 date.fromisoformat(DAY))]  # fmt: skip
    # An hour before the 6 PM start is its own issue. An hour before the 6:30 PM start is half
    # an hour before the first: the half-hour issue, which is that issue.
    assert due[-3:] == [("three-hours", "2026-11-15T20:00:00.000000Z"),
                        ("start-1800", "2026-11-15T22:00:00.000000Z"),
                        ("half-hour", "2026-11-15T22:30:00.000000Z")]  # fmt: skip


def test_without_a_folder_or_issues_nothing_is_made_up(tmp_path):
    place = league(tmp_path / "four.sqlite")
    s = Application([place]).select({"cutoff": "2026-11-15T23:10:00Z", "draws": DRAWS})
    assert views.slate(Application([place]), s)["why"] == "no folder of editions was given"
    assert views.coverage(Application([place]), s)["total"] is None
    app = Application([place], editions=tmp_path / "e")
    assert views.slate(app, s) == {"selection": s.id, "for": DAY, "games": [], "moved": [],
                                   "season": None, "delivery": None,
                                   "why": f"no issue of {DAY} was due by then"}  # fmt: skip
    assert views.coverage(app, s)["why"] == "nothing was issued on a schedule into this folder"
    assert Editions(tmp_path / "e").all("basketball", "four") == []
    assert slate(tmp_path / "e", "basketball", "four", DAY)["why"] == f"no issue of {DAY} was due"


def _moved(record):
    later = stamp(instant(record["start"]) + timedelta(minutes=30))
    yield "not due the time its slot gives", record | {"start": later}
    yield "not due the time its slot gives", record | {"start": None}
    sooner = {k: stamp(instant(record[k]) - timedelta(minutes=30)) for k in ("start", "due")}
    yield "the start it is before is not one of its day's games", record | sooner
    # Before the exhibition's start, as its name is not yet checked: not its edition's time.
    other = {"start": "2026-11-15T15:00:00.000000Z", "due": "2026-11-15T14:30:00.000000Z"}
    yield "its due is not its edition's", record | other
    yield "the games it names before its start", record | {"games": ["2-3-game-1"]}
    yield "the games it names before its start", record | {"games": []}
    yield "its name is not its slot's and a time", record | {"slot": "start-6pm"}
    yield "its name is not the time, on its competition's clock", record | {"slot": "start-1830"}


def _file(i, r) -> Path:
    return i.root / r["for"] / f"{module._compact(instant(r['due']))}-{r['slot']}.json"


@pytest.mark.parametrize("case", range(8))
def test_an_issue_before_a_start_must_be_named_and_timed_by_it(night, case):
    i, _, _, _ = night
    (record,) = [r for r in i.issues() if r["slot"] == "start-1800"]
    what, changed = list(_moved(record))[case]
    own, path = _file(i, record), _file(i, changed)
    held = own.read_text()
    try:
        if path != own:
            own.rename(path)
        path.write_text(json.dumps(changed))
        with pytest.raises(ValueError, match=f"{path} is not a record of an issue as it was "
                                             f"written: .*{what}"):  # fmt: skip
            i.issues()
    finally:
        path.unlink()
        own.write_text(held)
    assert [r["slot"] for r in i.issues() if r["for"] == DAY][-2:] == ["start-1800", "start-2000"]


def test_an_issue_is_never_made_or_missed_for_a_start_not_known_at_its_time(tmp_path):
    """At 5:45 PM the 6:30 PM game is moved to 6:10 PM. Its issue would have been due at
    5:40 PM, when nobody knew of it, so there is none; and none at 6 PM, as by then the game was
    at 6:10 PM. Its last issue is the half-hour one, at 5:30 PM."""
    place = league(tmp_path / "four.sqlite")
    games = {x.id: x for x in place.read(instant("2026-11-15T12:00:00Z")).season.fixtures}
    moved, c = games["2-3-game-1"], place.read(instant("2026-11-15T12:00:00Z")).season.competition
    fact = Fact(event_id=moved.id, kind="schedule", revision=2,
                received_at=instant("2026-11-15T22:45:00Z"), scope=Scope(c.sport, c.key, c.season),
                source="invented", basis="recorded",
                value={"participants": list(moved.sides), "starts_at": "2026-11-15T23:10:00.000000Z",
                       "status": "scheduled", "stage": moved.stage, "counts": moved.counts})  # fmt: skip
    with Ledger(tmp_path / "four.sqlite") as ledger:
        ledger.append([fact], provenance={"writer": "statseye tests", "simulated": True})
    i, clock = issuer(place, tmp_path / "editions", at="2026-11-15T22:25:00Z")
    run(i, clock, "2026-11-15T22:25:00Z")
    assert [x["slot"] for x in run(i, clock, "2026-11-15T22:31:00Z")["issued"]] == ["half-hour"]
    found = i.due(instant("2026-11-15T23:01:00Z"), date.fromisoformat(DAY))
    sooner = next(x for x in found if x.slot == "start-1810")
    owed = i.owed(instant("2026-11-15T22:31:00Z"), instant("2026-11-15T23:01:00Z"))
    assert sooner.at == instant("2026-11-15T22:40:00Z") and sooner.key not in [x.key for x in owed]
    told = run(i, clock, "2026-11-15T23:01:00Z")
    assert told["issued"] == told["missed"] == told["failed"] == []
    assert [r["slot"] for r in i.issues() if r["for"] == DAY] == ["half-hour"]
    assert not list((i.root / DAY).glob("*-start-1810.json"))
    assert not list((i.root / "tries" / DAY).glob("*-start-18*"))
    (game,) = [g for g in coverage(i.store.folder, "basketball", "four")["games"]
               if g["game"] == moved.id]  # fmt: skip
    assert [x["slot"] for x in game["reached"]] == ["half-hour"] and game["last"] == "forecast"


QUIET = (Slot("nine", days=0, clock="09:00"), Slot("noon", days=0, clock="12:00"),
         Slot("four", days=0, clock="16:00"), Slot("six", days=0, clock="18:00"),
         Slot("quarter-past", days=0, clock="18:15"), Slot("twenty-five", days=0, clock="18:25"))  # fmt: skip
"""Six issues of a day by the clock. The six o'clock one is due as the 6 PM game starts."""


@pytest.fixture(scope="module")
def quiet(tmp_path_factory):
    """The 15th with an exhibition at 4 AM never heard of again, so that no issue of the day
    simulates a season, and another at 6:45 PM; frozen player forecasts of both semifinals,
    issued half an hour before each, and none of the exhibitions; and the noon issue and the
    one at 6:25 PM missed."""
    from test_engine_season_frozen import made

    folder = tmp_path_factory.mktemp("quiet")
    place = league(folder / "four.sqlite")
    read = place.read(instant("2026-11-15T12:00:00Z"))
    c, games = read.season.competition, {x.id: x for x in read.season.fixtures}
    facts = [Fact(event_id=id, kind="schedule", revision=1,
                  received_at=instant("2026-11-14T12:00:00Z"), scope=Scope(c.sport, c.key, c.season),
                  source="invented", basis="recorded",
                  value={"participants": sides, "status": "scheduled", "starts_at": starts,
                         "stage": "regular", "counts": False})
             for id, sides, starts in (
                 ("exhibition-1", ["corran", "alder-bay"], "2026-11-15T09:00:00.000000Z"),
                 ("exhibition-2", ["corran", "dunmere"], "2026-11-15T23:45:00.000000Z"))]  # fmt: skip
    with Ledger(folder / "four.sqlite") as ledger:
        ledger.append(facts, provenance={"writer": "statseye tests", "simulated": True})
    frozen = Frozen([made(games[id], games[id].starts) for id in ("1-4-game-1", "2-3-game-1")],
                    source="made.jsonl")  # fmt: skip
    clock = Clock("2026-11-15T13:59:00Z")
    app = Application([place], editions=folder / "editions", frozen={place.key: frozen})
    i = Issuer(app, folder / "editions", draws=DRAWS, clock=clock, slots=QUIET)
    told = [run(i, clock, at) for at in ("2026-11-15T13:59:00Z", "2026-11-15T14:01:00Z",
            "2026-11-15T17:31:00Z", "2026-11-15T21:01:00Z", "2026-11-15T23:01:00Z",
            "2026-11-15T23:16:00Z", "2026-11-15T23:56:00Z")]  # fmt: skip
    return i, told


def test_a_game_never_forecast_is_not_stale_and_its_last_refusal_is_said(quiet):
    i, told = quiet
    assert [[x["slot"] for x in t["missed"]] for t in told] == [
        [], [], ["noon"], [], [], [], ["twenty-five"]]  # fmt: skip
    assert not any(t["failed"] for t in told)
    by = slate(i.store.folder, "basketball", "four", DAY)
    games = {g["game"]: g for g in by["games"]}
    assert list(games) == ["exhibition-1", "1-4-game-1", "2-3-game-1", "exhibition-2"]
    # The 6 PM game: the six o'clock issue is as of its start, not before it.
    six = games["1-4-game-1"]
    assert [(x["slot"], x["said"]) for x in six["issues"]] == [
        ("nine", "unsupported"), ("noon", None), ("four", "unsupported")]  # fmt: skip
    assert six["forecast"] is None and not six["stale"]
    assert six["refused"]["slot"] == "four" and "exhibition-1: its start has passed" in (
        six["refused"]["why"])  # fmt: skip
    assert six["players"] is None and six["players_why"] == (
        "not yet: the frozen model issues it 30 minutes before the start, at "
        "2026-11-15T22:30:00.000000Z, which is after this time")  # fmt: skip
    assert six["now"]["kind"] == "unsupported"
    # The 6:30 PM game: refused last by the quarter past six, which projected its players.
    half = games["2-3-game-1"]
    assert half["forecast"] is None and not half["stale"]
    assert half["refused"]["slot"] == "quarter-past"
    assert half["players"]["slot"] == "quarter-past"
    assert half["players"]["issued"] == "2026-11-15T23:00:00.000000Z"
    # None was made of the late exhibition: said first not to be due yet, then to be none.
    assert games["exhibition-2"]["players_why"] == (
        "uncovered: the frozen model made no forecast of this game by this time"
    )
    exhibition = games["exhibition-1"]
    assert exhibition["issues"] == [] and exhibition["refused"] is None
    assert exhibition["players_why"] == "no player forecast of it was there before it started"
    assert by["season"]["from"] is None and not by["season"]["stale"]
    assert by["season"]["refused"]["slot"] == "quarter-past"


def test_coverage_says_why_each_game_went_without_a_forecast(quiet):
    i, _ = quiet
    c = coverage(i.store.folder, "basketball", "four")
    games = {g["game"]: g for g in c["games"]}
    assert games["exhibition-1"]["gap"] == "no issue naming it was due before it started"
    assert [(x["slot"], x["said"]) for x in games["1-4-game-1"]["reached"]] == [
        ("nine", "unsupported"), ("noon", "missed"), ("four", "unsupported")]  # fmt: skip
    assert games["1-4-game-1"]["gap"] == "no edition there before it started could forecast it"
    assert (games["1-4-game-1"]["projected"], games["1-4-game-1"]["players"]) == (False, "not yet")
    assert (games["2-3-game-1"]["projected"], games["2-3-game-1"]["players"]) == (
        True, "projected")  # fmt: skip
    # The last issue before the late exhibition was missed: what it was told of last stands.
    assert [(x["slot"], x["players"]) for x in games["exhibition-2"]["reached"]][-3:] == [
        ("six", "not yet"), ("quarter-past", "uncovered"), ("twenty-five", None)]  # fmt: skip
    assert (games["exhibition-2"]["projected"], games["exhibition-2"]["players"]) == (
        False, "uncovered")  # fmt: skip
    assert c["total"] == {
        "games": 4, "named once and since on no day": 0, "listings": 4,
        "with an issue due before the start": 3, "with an edition there before the start": 3,
        "forecast before the start": 0, "forecast by the last issue before the start": 0,
        "gaps": {"no edition there before it started could forecast it": 3,
                 "no issue naming it was due before it started": 1},
        "players projected before the start": 1,
        "players by the last issue before the start": {
            "not yet": 1, "nothing said": 1, "projected": 1, "uncovered": 1},
        "by slot": {"four": {"unsupported": 3}, "nine": {"unsupported": 3},
                    "noon": {"missed": 3}, "quarter-past": {"unsupported": 2},
                    "six": {"unsupported": 2}, "twenty-five": {"missed": 2}},
    }  # fmt: skip


def test_a_first_start_moved_sooner_than_its_issue_is_known_leaves_no_issue_before_it(tmp_path):
    """At 4:55 PM the 6 PM game is moved to 5:15 PM. The half-hour issue was due at 5:30 PM
    as the day was known until then, and at 4:45 PM as it was known after: at no time was it
    both known and due, so it is neither made nor missed, and the three-hours issue, made at
    3 PM, is the game's last."""
    place = league(tmp_path / "four.sqlite")
    read = place.read(instant("2026-11-15T12:00:00Z"))
    moved, c = {x.id: x for x in read.season.fixtures}["1-4-game-1"], read.season.competition
    fact = Fact(event_id=moved.id, kind="schedule", revision=2,
                received_at=instant("2026-11-15T21:55:00Z"), scope=Scope(c.sport, c.key, c.season),
                source="invented", basis="recorded",
                value={"participants": list(moved.sides), "starts_at": "2026-11-15T22:15:00.000000Z",
                       "status": "scheduled", "stage": moved.stage, "counts": moved.counts})  # fmt: skip
    with Ledger(tmp_path / "four.sqlite") as ledger:
        ledger.append([fact], provenance={"writer": "statseye tests", "simulated": True})
    i, clock = issuer(place, tmp_path / "editions", at="2026-11-15T19:01:00Z")
    said = [run(i, clock, at) for at in ("2026-11-15T19:01:00Z", "2026-11-15T20:01:00Z",
            "2026-11-15T21:50:00Z", "2026-11-15T22:01:00Z", "2026-11-15T23:01:00Z")]  # fmt: skip
    assert [[x["slot"] for x in t["issued"]] for t in said] == [[], ["three-hours"], [], [],
                                                                 ["start-1830"]]  # fmt: skip
    assert not any(t["missed"] or t["failed"] for t in said)
    assert [r["slot"] for r in i.issues() if r["for"] == DAY] == ["three-hours", "start-1830"]
    (game,) = [g for g in coverage(i.store.folder, "basketball", "four")["games"]
               if g["game"] == moved.id]  # fmt: skip
    assert game["starts"] == "2026-11-15T22:15:00.000000Z"
    assert [x["slot"] for x in game["reached"]] == ["three-hours"] and game["last"] == "forecast"
