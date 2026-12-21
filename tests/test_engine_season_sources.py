"""Which records to predict from where nobody said: the ones that heard the latest, read no
further than they are whole, with every other one that was looked at said, and why."""

import hashlib
import json
import os
from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from test_engine_season_predict import DRAWS, Wall, real, seen, stopped
from test_engine_season_predictions import STUBS, _script
from test_engine_season_travel import four

from statseye.core import instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import predict, server, sources
from statseye.engine.season.__main__ import main
from statseye.engine.season.predict import FRESH, Desk
from statseye.engine.season.sources import age, probe, taken, told

assert four
NOON, NEXT = "2026-10-24T16:00:00Z", "2026-10-25T16:00:00Z"
FOLLOWED = os.environ.get("STATSEYE_FOLLOWED")
NBA = os.environ.get("STATSEYE_NBA_CACHE")


def looked(kind, place, title=None):
    return probe(kind, title or place.title, ["somewhere"], lambda: place)


def test_the_records_that_heard_the_latest_are_taken_whenever_they_were_copied(four, tmp_path):
    # One stopped at noon and was copied two days later. The other heard a day more and was
    # copied before it.
    early = looked("archive", stopped(four, tmp_path, NOON, "2026-10-26T16:00:00Z"), "Zed")
    late = looked("archive", stopped(four, tmp_path, NEXT, "2026-10-25T17:00:00Z"), "Abel")
    assert early.place.end > late.place.end and early.heard < late.heard
    for order in ([early, late], [late, early]):
        assert taken(order) is late
    # Nor is it the name: with the names the other way round, the same one is taken.
    again = looked("archive", late.place, "Zed"), looked("archive", early.place, "Abel")
    assert taken(again) is again[0] and taken(again[::-1]) is again[0]
    body = told([early, late], late)(instant("2026-10-27T16:00:00Z"))
    assert body["taken"]["title"] == "Abel" and body["taken"]["age"]["says"] == "2 days"
    (other,) = body["others"]
    assert other["title"] == "Zed" and other["less"].startswith("they last heard ")
    assert "before the ones taken" in other["less"]


def test_where_two_heard_equally_late_the_service_s_own_are_taken(four, tmp_path):
    place = stopped(four, tmp_path, NOON, NOON)
    kept, own = looked("archive", place, "Abel"), looked("recorded", place, "Zed")
    assert kept.heard == own.heard
    assert taken([kept, own]) is own and taken([own, kept]) is own
    (other,) = told([kept, own], own)(instant(NOON))["others"]
    assert other["less"] == "they heard as late, and are of a kind that comes after"
    with pytest.raises(ValueError, match="records are one of recorded, archive"):
        looked("guessed", place)


def test_records_that_cannot_be_opened_are_kept_with_why(four, tmp_path):
    def gone():
        raise FileNotFoundError("there is no such file")

    def refused():
        raise Unsupported("it has nothing in its season ledger yet")

    missing = probe("recorded", "The service", ["a", "b"], gone)
    empty = probe("recorded", "Another", ["c"], refused)
    made_up = looked("archive", four)
    assert (missing.why, missing.usable) == ("there is no such file", False)
    assert empty.why == "it has nothing in its season ledger yet"
    assert made_up.why == "it is made up, and of nothing that is on"
    assert taken([missing, empty, made_up]) is None
    with pytest.raises(Unsupported, match="The service cannot be used: there is no such file"):
        missing.open()
    whole = looked("archive", stopped(four, tmp_path, NOON, NOON))
    assert taken([missing, whole, empty]) is whole
    body = told([missing, whole, empty], whole, [made_up])(instant(NOON))
    # None is left out without a word.
    assert [(f["title"], f["why"]) for f in body["others"]] == [
        ("The service", "there is no such file"),
        ("Another", "it has nothing in its season ledger yet"),
    ]
    assert body["gone"][0]["why"] == "it is made up, and of nothing that is on"
    text = sources.words(body)
    assert "Not taken: The service. It cannot be used: there is no such file." in text
    nothing = told([missing], None)(instant(NOON))
    assert nothing["taken"] is None
    assert sources.words(nothing).startswith("No records of anything that is on can be used.")


def test_records_with_games_missing_are_read_up_to_the_last_noon_nothing_was_missing(
    four, tmp_path
):
    # Copied a day after the source stopped: two games should have begun, with no word of them.
    old = looked("recorded", stopped(four, tmp_path, NOON, NEXT))
    assert old.games["unresolved"] == 2 and old.at == instant(NOON) < old.place.end
    assert old.heard < instant(NOON)
    whole = looked("recorded", stopped(four, tmp_path, NEXT, NEXT))
    assert whole.games["unresolved"] == 0 and whole.at == whole.place.end
    # From their end nothing is forecast. From where they are whole, it is.
    wall = Wall(NEXT)
    left = Desk([old.place], wall=wall)
    assert seen(left)["now"]["refused"]
    app = Desk([old.open()], now=old.at, wall=wall, source=told([old], old))
    body = seen(app)
    assert not body["now"]["refused"] and body["now"]["at"] == stamp(instant(NOON))
    found = body["source"]["taken"]
    assert found["short"] and found["at"] == stamp(instant(NOON))
    assert found["games"]["unresolved"] == 2 and not found["age"]["current"]
    # What has begun since is not taken a chance of, however whole the records are read.
    assert body["now"]["begun"] == 2 and body["now"]["unresolved"] == 0
    assert body["on"]["rows"] == [] and "not of this minute" in body["on"]["why"]
    # How old they are goes by the wall, and by what they heard, not by when they were copied.
    before = found["age"]["seconds"]
    wall.now += timedelta(days=3)
    later = seen(app)["source"]["taken"]["age"]
    assert later["seconds"] == before + 3 * 86400 and later["says"] == "5 days"
    text = predict.words(seen(app))
    assert "It is read up to " in text and "2 games that had begun by its end had no result" in text
    # Records that were given, and not found, say nothing of a choice.
    assert seen(Desk([old.open()], now=old.at, wall=wall))["source"] is None


def test_how_old_is_said_in_words_that_say_no_more_than_is_known():
    at = instant(NOON)
    says = lambda **gone: age(at, at + timedelta(**gone))  # noqa: E731
    assert says(seconds=20) == {"seconds": 20, "says": "less than a minute", "current": True}
    assert says(seconds=60)["says"] == "1 minute"
    assert says(minutes=15)["current"] and not says(minutes=15, seconds=1)["current"]
    assert FRESH == timedelta(minutes=15)
    assert says(minutes=119)["says"] == "119 minutes" and says(hours=2)["says"] == "2 hours"
    assert says(hours=47)["says"] == "47 hours" and says(days=2)["says"] == "2 days"
    # A wall that stands before what was heard is no age below nothing.
    assert says(seconds=-30)["seconds"] == 0
    assert age(None, at) is None


def test_the_seasons_of_an_archive_go_by_their_number_and_what_is_missing_is_said(tmp_path):
    data = tmp_path / "nba"
    data.mkdir()
    for name in ("schedule-2019.parquet", "schedule-2021.parquet", "schedule-2020.parquet",
                 "schedule-old.parquet", "team_game_logs-2023.parquet", "schedule-2021.csv"):  # fmt: skip
        (data / name).write_bytes(b"")
    assert sources.years(data) == [2021, 2020, 2019]
    found = sources.on(tmp_path / "work", service=tmp_path / "no", follower=tmp_path / "none",
                       data=tmp_path / "empty")  # fmt: skip
    assert [f.kind for f in found] == ["recorded", "archive"] and taken(found) is None
    assert found[0].why == f"there is no folder {tmp_path / 'no'}"
    assert found[1].why == f"{tmp_path / 'empty'} holds no schedule of any season"
    past = sources.gone(tmp_path / "work", data=tmp_path / "empty", soccer=tmp_path / "s",
                        tennis=None)  # fmt: skip
    # One line for each league of the folder, so that none is missing without a word.
    assert [f.why for f in past] == [f"there is no folder {tmp_path / 's'}"] * 5


def test_the_command_says_what_is_here_and_refuses_to_predict_from_nothing(tmp_path, capsys):
    where = ["--service", str(tmp_path / "no"), "--follower", str(tmp_path / "none"),
             "--data", str(tmp_path / "empty")]  # fmt: skip
    past = ["--soccer", str(tmp_path / "s"), "--tennis", str(tmp_path / "t")]
    assert main(["sources", *where, *past]) == 1
    out = capsys.readouterr().out
    assert out.startswith("No records of anything that is on can be used.")
    assert f"It cannot be used: there is no folder {tmp_path / 'no'}." in out
    assert main(["sources", *where, *past, "--json"]) == 1
    body = json.loads(capsys.readouterr().out)
    assert body["taken"] is None and len(body["others"]) == 2 and "heard the latest" in body["rule"]
    for want, given in (
        ("no records of anything that is on can be used here", ["--auto", *where]),
        ("give one of --nba, --recorded, --watch, --auto and --sport", ["--auto", "--sport", "soccer"]),
        ("--service and --follower go with --auto", ["--sport", "soccer", "--service", str(tmp_path)]),
    ):  # fmt: skip
        assert main(["predict", "--list", *given]) == 2
        assert f"refused: {want}" in capsys.readouterr().err


PAGE = """
const D={zone:"America/New_York"},bad=t=>"! "+t;
const noon=t=>"<"+t+">";
"""


def test_the_page_says_which_records_these_are(four, tmp_path):
    def gone():
        raise FileNotFoundError("there is no such file")

    old = looked("recorded", stopped(four, tmp_path, NOON, NEXT), "The service")
    kept = looked("archive", stopped(four, tmp_path, "2026-10-20T16:00:00Z", NEXT), "The archive")
    lost = probe("archive", "A lost one", ["x"], gone)
    body = told([kept, old], old, [lost])(instant(NEXT) + timedelta(hours=3))
    html = (Path(server.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("function sourced(")
    code = html[i : html.index("const weekLeft=", i)]
    stubs = STUBS.replace("HERE", json.dumps({"sel": {}}))
    stubs = stubs[: stubs.index("const dialogs=")]
    end = f"return JSON.stringify({{text:text({{kids:[sourced({json.dumps(body)})].flat(9)}})}});"
    text = " ".join(_script(stubs + PAGE + code + end, tmp_path)["text"].split())
    for wrong in ("undefined", "NaN", "[object", "null"):
        assert wrong not in text, wrong
    assert "The service. The last it heard is of <" in text and " ago." in text
    assert "So nothing here is of this minute" in text
    assert "2 games that had begun by its end had no result" in text
    assert "The archive. They last heard" in text
    assert "A lost one. It cannot be used: there is no such file." in text
    assert "Nothing was asked of anybody outside." in text
    assert DRAWS  # The draws the desk's own tests use: none are made here.


def _bytes(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(folder).rglob("*")) if p.is_file() and not p.name.endswith("-shm")}  # fmt: skip


@pytest.mark.skipif(not (FOLLOWED and NBA), reason="needs the saved ledgers and the NBA archive")
def test_the_saved_ledgers_are_found_taken_and_left_as_they_lie(tmp_path):
    follower = Path(FOLLOWED).parent
    service = follower.parent / "live-nba"
    before = _bytes(service), _bytes(follower / "kept")
    found = sources.on(tmp_path / "work", service=service, follower=follower, data=NBA)
    pick = taken(found)
    assert pick.kind == "recorded" and pick.heard > found[1].heard and found[1].usable
    assert pick.at <= pick.place.end and pick.games["settled"] > found[1].games["settled"]
    assert (_bytes(service), _bytes(follower / "kept")) == before
    past = sources.gone(tmp_path / "work", data=NBA, soccer=None, tennis=None,
                        apart=[str(pick.place.records.competition.season)])  # fmt: skip
    assert sum(f.usable for f in past) >= 3 and all(f.why for f in past if not f.usable)
    assert real  # The helper that makes a competition count as played somewhere.
