"""What a watch delivered over a night, in one report: every game, every answer and every gap,
counted from its folder alone, and the same to be read."""

import json
import sqlite3
from dataclasses import replace

import pytest

pytest.importorskip("numpy")

from test_engine_season_current import DOWN, DRAWS, HOUR, MIN, SIX, _opener, night
from test_engine_season_watched import _edition, noon

from statseye.core import instant, stamp
from statseye.engine.season import nightly
from statseye.engine.season.current import ANSWERS
from statseye.engine.season.frozen import Frozen

__all__ = ["night", "noon"]  # Used by name, as fixtures.


@pytest.fixture(scope="module")
def told(night):
    return nightly.report(night["watch"])


def test_every_game_the_season_lists_is_named_and_counted_once(night, told):
    """The moved game is one game, though it was known by two names and on two days."""
    s = told["schedule"]
    assert (s["days"], s["listed"], s["why"]) == (
        ["2026-11-04", "2026-11-05", "2026-11-06"],
        2,
        None,
    )
    assert s["unnamed"] == s["unlisted"] == []
    assert [(g["game"], g["home"], g["away"]) for g in told["games"]] == [
        ("9006", "corran", "brinmouth"), ("9011", "alder-bay", "dunmere")]  # fmt: skip
    assert told["total"] == night["watch"].coverage()["total"]
    assert told["total"]["games"] == s["listed"]
    assert told["delivered"] == "replayed"


def test_a_game_named_only_as_it_was_known_before_is_the_one_listed_since():
    """Off the days watched before it was listed by its later name, it is the same game still. One
    moved from a day to another between two predictions is on both schedules, and one game."""

    def r(tonight, tomorrow, **on):
        days = {day: [{"id": x[0], "names": list(x)} for x in games] for day, games in on.items()}
        return {"proved": True, "manifest": {"days": days, "teams": {"t": tonight}},
                "answers": {"tonight": {"day": tonight}, "tomorrow": {"day": tomorrow}}}  # fmt: skip

    made = [r("d1", "d2", d1=[("9006",), ("gone",)], d2=[("7", "moved")]),
            r("d1", "d2", d1=[("9006",), ("moved",)], d2=[]),
            r("d2", "d3", d2=[("7", "moved"), ("new", "old")], d3=[])]  # fmt: skip
    games = [{"game": "9006", "names": ["9006"]}, {"game": "old", "names": ["old"]},
             {"game": "7", "names": ["7", "moved"]}, {"game": "lost", "names": ["lost"]}]  # fmt: skip
    s, teams = nightly._schedule(None, made, {"games": games})
    # Each day is as the last prediction to name it had it.
    assert (s["days"], s["by"]) == (["d1", "d2", "d3"], {"d1": 2, "d2": 2, "d3": 0})
    assert (s["listed"], s["unnamed"], s["unlisted"]) == (3, [], ["lost"])
    assert teams == {"t": "d2"}
    s, _ = nightly._schedule(None, made, {"games": games[:1]})
    assert (s["unnamed"], s["unlisted"]) == (["moved", "new"], [])


def test_each_game_s_last_forecast_is_the_one_there_before_it_started(night, told):
    store = night["watch"].store
    early, _ = told["games"]
    assert early["forecast"]["available"] == "2026-11-04T22:00:00.000000Z"
    assert early["forecast"]["ahead"] == 3600.0
    made = {r["available"]: r for r in night["watch"].made()}
    for g in told["games"]:
        f = g["forecast"]
        assert instant(f["available"]) < instant(g["starts"])
        # No prediction between it and the start forecast the game.
        for at, r in made.items():
            if instant(f["available"]) < instant(at) < instant(g["starts"]):
                words = [a["games"][i]["kind"] for n in ("tonight", "tomorrow")
                         for a in (r["answers"][n],) for i in g["names"] if i in a["games"]]  # fmt: skip
                assert "forecast" not in words
        kept = store.read("basketball", "four", f["edition"])
        row = next(x for x in kept["games"] if x["id"] in g["names"])
        assert (f["chance"], f["margin"]) == (row["chance"], row["margin"])
    assert early["forecasts"] == early["predictions"] == 12
    assert early["missed"] == []


def test_each_span_a_game_was_not_forecast_is_listed_with_its_reason(told):
    assert [g["missed"] for g in told["games"]] == [[], []]  # Both were, from first to last.

    def word(hour, name, kind, why=None, id="a"):
        game = {id: {"kind": kind, "why": why}}
        answers = {n: {"edition": "e", "games": game if n == name else {}}
                   for n in ("tonight", "tomorrow")}  # fmt: skip
        return {"available": f"2026-11-04T{hour}:00:00.000000Z", "answers": answers}

    made = [word("10", "tomorrow", "unsupported", "one"),
            word("11", "tomorrow", "unsupported", "one"),
            word("12", "tonight", "unsupported", "two"), word("13", "tonight", "forecast"),
            word("14", "tonight", "forecast", id="other"),  # Nothing of it: no word on it.
            word("15", "tonight", "conditional", "if needed", id="b"),
            word("18", "tonight", "forecast")]  # fmt: skip
    g = {"game": "b", "names": ["a", "b"], "starts": "2026-11-04T18:00:00.000000Z"} | dict.fromkeys(
        ("day", "days", "status", "left", "there", "last", "players", "players_last", "settled",
         "under_way", "perhaps"))  # fmt: skip
    found = nightly._game(g, made, {}, {"a": {"home": "h", "away": "w"}})
    assert (found["home"], found["away"]) == ("h", "w")  # By the schedule, with no edition of it.
    at = "2026-11-04T{}:00:00.000000Z".format
    assert found["missed"] == [
        {"from": at(10), "to": at(12), "kind": "unsupported", "why": "one", "predictions": 2},
        {"from": at(12), "to": at(13), "kind": "unsupported", "why": "two", "predictions": 1},
        {"from": at(15), "to": at(18), "kind": "conditional", "why": "if needed",
         "predictions": 1}]  # fmt: skip
    # The one there only as it started is not one there before it.
    assert (found["predictions"], found["forecasts"]) == (5, 1)
    assert found["forecast"] == {"available": at(13), "edition": "e", "ahead": 5 * 3600.0,
                                 "chance": None, "margin": None}  # fmt: skip


def test_every_unavailable_answer_is_listed_by_span_with_every_reason(night, told):
    made = night["watch"].made()
    by = {}
    for x in told["unavailable"]:
        by.setdefault(x["answer"], []).append(x)
    assert set(by) == set(ANSWERS)
    # No player was projected in any prediction.
    (players,) = by["players"]
    assert (players["predictions"], players["to"]) == (len(made), None)
    for name in ("tonight", "tomorrow", "season"):
        spans = by[name]
        lost = [r["available"] for r in made if r["answers"][name]["why"]]
        assert sum(x["predictions"] for x in spans) == len(lost)
        assert all(sum(w["predictions"] for w in x["whys"]) == x["predictions"] for x in spans)
        for x in spans:
            assert x["from"] in lost and x["to"] not in lost
            inside = [at for at in lost if x["from"] <= at and (x["to"] is None or at < x["to"])]
            assert len(inside) == x["predictions"]


def test_the_season_s_moves_are_between_the_first_and_last_simulated(night, told):
    s, store = told["season"], night["watch"].store
    held = [r for r in night["watch"].made() if r["answers"]["season"]["simulation"]]
    assert (s["simulated"], s["first"]["available"], s["last"]["available"]) == (
        len(held), held[0]["available"], held[-1]["available"])  # fmt: skip
    was, now = ({(x["team"], x["what"]): x for x in store.read(
        "basketball", "four", s[k]["edition"])["season"]} for k in ("first", "last"))  # fmt: skip
    assert len(s["teams"]) == len(now)
    for x in s["teams"]:
        key = x["team"], x["what"]
        assert (x["was"], x["now"]) == (was[key]["chance"], now[key]["chance"])
        assert x["clear"] == (abs(x["change"]) > 3 * x["error"] + 1e-12)
    assert [abs(x["change"]) for x in s["teams"]] == sorted(
        (abs(x["change"]) for x in s["teams"]), reverse=True)  # fmt: skip


def test_the_delivery_and_checks_are_the_watch_s_own(night, told):
    d = told["delivery"]
    own = night["watch"].status()["delivery"]
    assert {k: v for k, v in d.items() if k != "took"} == own
    assert d["took"] == {"median": 0.0, "most": 120.0}  # Two minutes late to save, once.
    assert told["checks"]["unserved"] == told["checks"]["apart"] == []
    editions = {a["edition"] for r in night["watch"].made() for a in (
        r["answers"]["tonight"], r["answers"]["tomorrow"])}  # fmt: skip
    assert told["checks"]["editions"] == len(editions)
    assert told["checks"]["lost"] == [] and told["operational"]["bytes"] > 0
    for x, r in zip(told["timing"], night["watch"].made(), strict=True):
        assert (x["prediction"], x["begun"], x["available"], x["code"]) == (
            r["name"], r["at"], r["available"], r["code"])  # fmt: skip
        assert x["begun"] <= x["ready"] <= x["available"] and x["uncertain"] is None


def test_as_of_a_time_it_is_what_had_been_written_by_then(night, told):
    w = night["watch"]
    at = SIX - HOUR
    early = nightly.report(w, at)
    assert early["as_of"] == stamp(at) and early["to"] == stamp(at)
    assert early["total"] == w.coverage(at)["total"]
    assert [g["settled"] for g in early["games"]] == [None, None]
    (slate,) = early["slates"]
    assert slate["day"] == "2026-11-05"
    assert [g["game"] for g in slate["games"]] == ["9011"]  # Moved past midnight.
    with pytest.raises(ValueError, match="nothing was predicted in"):
        nightly.report(w, SIX - 1000 * HOUR)


def test_it_reads_in_words_with_the_times_of_the_competition_s_clock(told):
    said = nightly.text(told)
    for line in (
        "a replay: what a watch running then would have had. Nothing here is graded.",
        "| Games the season lists on the days watched | 2 |",
        "| Listed and never named by the watch | none |",
        "| Forecast before the start | 2 |",
        "| Still forecast by the last word before it | 2 |",
        f"| Predictions | {told['delivery']['predictions']} |",
        "## Day by day", "| What | Wed Nov 4 | Thu Nov 5 | Fri Nov 6 |", "| Games the season lists | 1 | 1 | 0 |",
        "## Every game", "## Thu Nov 5, as the next day", "## Fri Nov 6, as the next day",
        "| Wed Nov 4 | 1 | 0 | 1: no player is projected", "## The season", "## Players", "## Delivery",
        "## Not predicted, and why", "0.0 seconds at the median, 31.0 minutes at most, over 5",
        "| not running | ", "| 2.5 hours | after 60.0 seconds |",
    ):  # fmt: skip
        assert line in said, line
    assert "None" not in said and "{" not in said
    # By the competition's own clock, whatever it is.
    west = nightly.text(told | {"zone": "America/Los_Angeles"})
    assert "by the Los Angeles clock" in west
    assert "| Brinmouth at Corran | Nov 4, 3:00 PM |" in west  # 11 PM in UTC.
    begun = told | {"total": told["total"] | {"last before the start: not there": 3}}
    assert "| Begun before any prediction was there | 3 |" in nightly.text(begun)
    # Games not forecast over the same span for the same reason are one line.
    lost = {"from": stamp(SIX - HOUR), "to": stamp(SIX), "kind": "unsupported", "why": "this|that",
            "predictions": 1}  # fmt: skip
    many = nightly.text(told | {"games": [g | {"missed": [lost]} for g in told["games"]]})
    (line,) = [x for x in many.splitlines() if "this/that" in x]
    assert (
        line.startswith("| Brinmouth at Corran, Dunmere at Alder Bay |") and line.count(" at ") == 2
    )
    one = nightly.text(told | {"season": told["season"] | {"simulations": 1}})
    assert "all as one simulation: no chance moved." in one
    # Nothing to list is said in words.
    quiet = told | {"unavailable": [], "games": [g | {"missed": []} for g in told["games"]],
                    "delivery": told["delivery"] | {"gaps": [], "outages": [], "latency": None},
                    "season": {"last": None}, "schedule": told["schedule"] | {
                        "listed": None, "why": "no pin is kept to read the schedule from"}}  # fmt: skip
    said = nightly.text(quiet)
    for line in ("Every answer was there in every prediction.", "No season was simulated.",
                 "Each game there before its start was forecast from then until it started.",
                 "It was never out: no gap in its ticks, and the service was read at each.",
                 "| Listed and never named by the watch | no pin is kept to read the schedule from |",
                 "nothing new was taken in"):  # fmt: skip
        assert line in said, line
    assert nightly._for(89) == "89.0 seconds" and nightly._for(90) == "1.5 minutes"
    assert nightly._for(2 * 86400) == "2.0 days"


def test_what_is_lost_or_out_is_said_and_not_counted_as_there(noon, tmp_path):
    from test_engine_season_current import _watch

    service, clock = noon
    from test_engine_season_frozen import made

    g = next(x for x in service.records.read(clock.at).season.fixtures if x.id == "9006")
    w = _watch(tmp_path, clock, frozen=Frozen([made(g, SIX)]))
    w.tick()
    clock.at += HOUR
    w.tick()
    _edition(w).unlink()
    away = (tmp_path / "follower").rename(tmp_path / "away")
    clock.at += MIN
    w.tick()
    for pin in (w.folder / "pins").iterdir():
        (pin / "pinned.json").unlink()
    told = nightly.report(w)
    assert [(x["prediction"], x["answer"]) for x in told["checks"]["unserved"]] == [
        (w.made()[-1]["name"], "tonight")]  # fmt: skip
    # With no pin left, the schedule is the one each prediction kept.
    assert (told["schedule"]["why"], told["schedule"]["listed"]) == (None, 2)
    assert told["season"]["simulated"] == 1  # The other's edition is gone.
    # Its last forecast was there in time, and its chances can no longer be read.
    assert [(x["forecasts"], x["forecast"]["chance"]) for x in told["games"]] == [(2, None)] * 2
    (out,) = told["delivery"]["outages"]
    said = nightly.text(told)
    assert out["to"] is None and "| service not read | " in said and "| not yet |" in said
    assert "the next due at Nov 4, 10:30 PM" in said  # A reason's own time, by the same clock.
    assert not nightly.STAMP.search(said)
    assert "| Begun before any prediction was there | 0 |" in said
    assert "1 failed: the service could not be read" in said or "1 failed: Unsupported" in said
    away.rename(tmp_path / "follower")


def test_answers_from_more_than_one_simulation_are_named(night, monkeypatch):
    watch = night["watch"]
    rows = json.loads(json.dumps(watch.made()))
    rows[1]["answers"]["tomorrow"]["simulation"] = "another"
    for r in rows:
        r["proved"] = False
    stood = watch.stand()
    monkeypatch.setattr(watch, "stand", lambda as_of=None: replace(stood, made=rows))
    told = nightly.report(watch)
    assert told["checks"]["apart"] == [rows[1]["name"]]
    # It is not the edition the prediction was made with, either.
    assert [(x["prediction"], x["answer"]) for x in told["checks"]["unserved"]] == [
        (rows[1]["name"], "tomorrow")]  # fmt: skip
    assert "| Predictions whose answers are from more than one simulation | 1 |" in nightly.text(
        told
    )


def test_what_is_kept_is_counted_the_same_while_a_pin_is_being_read(tmp_path):
    """A pin that is open has files beside it that go when it is closed. Two reports made of one
    folder, one of them while the page has a pin open, say the same size."""
    pin = tmp_path / "pins" / "one"
    pin.mkdir(parents=True)
    path = pin / "facts.sqlite"
    made = sqlite3.connect(path)
    made.execute("PRAGMA journal_mode=WAL")
    made.execute("CREATE TABLE facts (id)")
    made.commit()
    made.close()
    (tmp_path / "checks.jsonl").write_text("{}\n")
    kept = path.stat().st_size + 3
    assert {p.name for p in pin.iterdir()} == {"facts.sqlite"} and nightly._bytes(tmp_path) == kept
    reading = sqlite3.connect(path)
    assert reading.execute("SELECT count(*) FROM facts").fetchone() == (0,)
    assert {p.name for p in pin.iterdir()} > {"facts.sqlite"}
    assert nightly._bytes(tmp_path) == kept
    reading.close()


def test_the_command_prints_it_to_be_read_or_as_json(night, told, capsys, monkeypatch):
    from statseye.engine.season import recorded
    from statseye.engine.season.__main__ import main

    monkeypatch.setattr(recorded, "nba", lambda into, data, forecast="doubted": _opener(into))
    top = night["top"]
    base = ["current", "report", str(top / "live"), str(top / "follower"), "--into",
            str(top / "watch"), "--draws", str(DRAWS)]  # fmt: skip
    assert main(base) == 0

    def lasting(said):  # All of it but how much is on the disk as it is read.
        return [x for x in said.strip().splitlines() if not x.startswith("| On disk, at ")]

    assert lasting(capsys.readouterr().out) == lasting(nightly.text(told))
    assert main([*base, "--json", "--as-of", stamp(DOWN[0])]) == 0
    printed, own = json.loads(capsys.readouterr().out), nightly.report(night["watch"], DOWN[0])
    assert printed.pop("operational")["bytes"] == own.pop("operational")["bytes"]
    assert printed == json.loads(json.dumps(own))
    assert main(["current", "status", *base[2:], "--json"]) == 2
    assert "--json goes with report" in capsys.readouterr().err
