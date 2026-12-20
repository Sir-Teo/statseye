"""Work kept between runs: found only by what it was made from, and the same as made again."""

import os
import pickle
import types
from pathlib import Path

import numpy as np
import pytest

from statseye.engine.season import cache, places, synthetic
from statseye.engine.season.cache import Kept, files


@pytest.fixture
def kept_nowhere():
    yield
    places.keep(None)
    places._Shared._known.clear()


def test_what_is_kept_is_found_by_everything_it_was_made_from(tmp_path, monkeypatch):
    kept = Kept(tmp_path)
    value = {"names": types.MappingProxyType({"a": "Ann"}), "lead": np.arange(3.0) / 7}
    assert kept.get("people", [1, "x"]) == (False, None)
    assert kept.put("people", [1, "x"], value) is value
    found, back = Kept(tmp_path).get("people", [1, "x"])
    assert found and isinstance(back["names"], types.MappingProxyType)
    assert back["names"] == {"a": "Ann"} and np.array_equal(back["lead"], value["lead"])
    # Asked otherwise, of another kind, or by other code, it is not found.
    assert not kept.get("people", [1, "y"])[0] and not kept.get("law", [1, "x"])[0]
    monkeypatch.setattr(cache, "code", lambda: "another")
    assert not kept.get("people", [1, "x"])[0]
    monkeypatch.undo()
    assert kept.get("people", [1, "x"])[0] and (kept.found, kept.missed) == (1, 4)


def test_an_entry_that_is_not_what_it_says_is_removed_and_made_again(tmp_path):
    kept = Kept(tmp_path)
    kept.put("law", ["a"], [1, 2, 3])
    (path,) = (tmp_path / "law").iterdir()
    body = bytearray(path.read_bytes())
    body[-2] ^= 1
    path.write_bytes(bytes(body))
    assert kept.get("law", ["a"]) == (False, None) and not path.exists()
    # Changed so that it still reads, only the SHA-256 tells.
    kept.put("law", ["b"], b"x" * 40)
    (path,) = (tmp_path / "law").glob("*.pickle")
    body = path.read_bytes()
    path.write_bytes(body.replace(b"x" * 40, b"y" + b"x" * 39))
    assert pickle.loads(path.read_bytes()[64:]) == b"y" + b"x" * 39
    assert kept.get("law", ["b"]) == (False, None) and not path.exists()
    # Cut short, or not a pickle at all, it is the same.
    kept.put("law", ["a"], [1, 2, 3])
    path = kept._path("law", ["a"])
    path.write_bytes(path.read_bytes()[:70])
    assert not kept.get("law", ["a"])[0] and not path.exists()


def test_the_folder_keeps_no_more_than_it_is_given(tmp_path):
    kept = Kept(tmp_path, most=3000)
    for n in range(12):
        kept.put("law", [n], bytes(600))
        # Each entry used a second after the one before.
        os.utime(kept._path("law", [n]), (1e9 + n, 1e9 + n))
    held = list((tmp_path / "law").glob("*.pickle"))
    # Above a sixteenth of what it keeps, each entry has the folder looked over.
    assert sum(p.stat().st_size for p in held) <= 3000 and len(held) == 4
    assert [n for n in range(12) if kept._path("law", [n]).exists()] == [8, 9, 10, 11]
    with pytest.raises(ValueError, match="keep at least a byte"):
        Kept(tmp_path, most=0)


def test_a_full_folder_is_not_looked_over_for_every_entry(tmp_path, monkeypatch):
    kept, looked, glob = Kept(tmp_path, most=100_000), [], Path.glob

    def counted(self, pattern):
        looked.append(pattern)
        return glob(self, pattern)

    monkeypatch.setattr(Path, "glob", counted)
    for n in range(1_000):
        kept.put("law", n, bytes(220))  # A third of them fill it.
    assert 10 < len(looked) < 60
    monkeypatch.undo()
    held = sum(p.stat().st_size for p in tmp_path.rglob("*.pickle"))
    assert 90_000 < held <= 100_000 and kept.get("law", 999)[0] and not kept.get("law", 1)[0]


def test_a_folder_that_cannot_be_written_holds_nothing_up(tmp_path):
    (tmp_path / "file").write_text("not a folder")
    kept = Kept(tmp_path / "file")
    assert kept.put("law", ["a"], 7) == 7 and kept.get("law", ["a"]) == (False, None)


def test_files_are_named_by_their_bytes(tmp_path):
    folder = tmp_path / "plays"
    folder.mkdir()
    (folder / "a.gz").write_bytes(b"one")
    (folder / "b.gz").write_bytes(b"two")
    (folder / "late").mkdir()
    (folder / "late" / "a.gz").write_bytes(b"one")
    first = files([folder, folder / "a.gz"])
    assert [x[:2] for x in first] == [
        ["plays", "a.gz"], ["plays", "b.gz"], ["plays", "late/a.gz"], ["a.gz", "a.gz"],
    ]  # fmt: skip
    os.utime(folder / "a.gz", (0, 0))
    assert files([folder, folder / "a.gz"]) == first
    (folder / "b.gz").write_bytes(b"tw0")
    assert files([folder, folder / "a.gz"]) != first
    assert len(cache.code()) == 64


def test_a_kept_law_plays_a_season_as_one_worked_out(tmp_path, kept_nowhere):
    season = synthetic.four()
    worked = season.simulate(300, seed=4, provider=places.learned(season))
    places.keep(tmp_path)
    places._Shared._known.clear()
    first = season.simulate(300, seed=4, provider=places.learned(season))
    put = places.KEPT
    assert put.missed > 0 and put.found == 0
    # Another run: nothing in memory, everything from the folder.
    places.keep(tmp_path)
    places._Shared._known.clear()
    again = season.simulate(300, seed=4, provider=places.learned(season))
    assert places.KEPT.found == put.missed and places.KEPT.missed == 0
    assert worked.id == first.id == again.id
    assert worked.championship_odds() == again.championship_odds()
    law = next(iter(places._Shared._known.values()))
    assert not law.chance.flags.writeable and not law.winner.flags.writeable


def test_a_season_s_players_are_read_once_for_the_same_files(tmp_path, monkeypatch, kept_nowhere):
    data, plays = tmp_path / "nba", tmp_path / "plays"
    data.mkdir()
    plays.mkdir()
    (data / "schedule-2026.parquet").write_bytes(b"s")
    (data / "schedule-2027.parquet").write_bytes(b"other year")
    (plays / "20260412.gz").write_bytes(b"day")
    read = []

    def reading(data, year, folders):
        read.append(year)
        return {"names": types.MappingProxyType({"p1": "Pat"}), "numbers": {}}

    monkeypatch.setattr(places, "_read_players", reading)
    places.keep(tmp_path / "cache")
    assert places._players(data, 2026, plays)["names"] == {"p1": "Pat"}
    places.keep(tmp_path / "cache")
    assert places._players(data, 2026, [plays])["names"] == {"p1": "Pat"} and read == [2026]
    # Another year's file changes nothing. A changed play list is read again.
    (data / "schedule-2027.parquet").write_bytes(b"changed")
    places._players(data, 2026, plays)
    (plays / "20260412.gz").write_bytes(b"day, corrected")
    places._players(data, 2026, plays)
    assert read == [2026, 2026]
    places.keep(None)
    places._players(data, 2026, plays)
    assert read == [2026, 2026, 2026]


def test_the_application_answers_the_same_with_a_folder_and_without(tmp_path, capsys, kept_nowhere):
    from statseye.engine.season.__main__ import main

    asked = ["app", "--sport", "basketball", "--view", "season"]
    told = []
    for more in ([], ["--cache", str(tmp_path)], ["--cache", str(tmp_path)]):
        places._Shared._known.clear()
        assert main([*asked, *more]) == 0
        told.append(capsys.readouterr().out)
        if more:
            assert places.KEPT.folder == tmp_path
    assert told[0] == told[1] == told[2]
    # The second run with the folder found every law the first one kept.
    kept = len(list((tmp_path / "law").glob("*.pickle")))
    assert kept > 0 and places.KEPT.found == kept and places.KEPT.missed == 0


def test_the_folder_never_holds_more_than_it_may(tmp_path):
    kept = Kept(tmp_path, most=10_000)
    for n in range(60):
        kept.put("law", n, bytes(100 + n))
        held = sum(p.stat().st_size for p in tmp_path.rglob("*.pickle"))
        assert held <= 10_000, (n, held)
        assert kept._path("law", n).exists()
    # One larger than the whole folder is worked out and not kept, and takes nothing out.
    before = sorted(tmp_path.rglob("*.pickle"))
    assert kept.put("law", "big", bytes(20_000)) == bytes(20_000)
    assert not kept._path("law", "big").exists() and sorted(tmp_path.rglob("*.pickle")) == before
    # Another program's entries count too.
    other = Kept(tmp_path, most=10_000)
    for n in range(60, 80):
        other.put("law", n, bytes(100))
    kept.put("law", 99, bytes(4_000))
    assert sum(p.stat().st_size for p in tmp_path.rglob("*.pickle")) <= 10_000
