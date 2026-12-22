"""The study's guards, and that what ships is what was frozen."""

import json
from pathlib import Path

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sklearn")
from research.climb import data, lower, totals
from research.climb.model import settings
from statseye.presets import TUNED
from statseye.totals import Totals, preset

HERE = Path(__file__).parent / "climb"


def test_sealed_games_do_not_open_without_the_key():
    for load in (data.nba, data.nfl):
        with pytest.raises(PermissionError, match="sealed"):
            load(sealed=True)


def test_totals_that_ship_are_the_ones_the_study_scored():
    frozen = json.loads((HERE / "frozen2.json").read_text())["totals"]
    for sport, v in frozen.items():
        mine = totals.settings(sport, v)
        model = Totals(**preset(sport) | {"out": v["out"]})
        assert model.model.settings == mine and model.typical == totals.TYPICAL[sport]


def test_what_ships_is_what_was_frozen_and_scored():
    # NBA and NFL additions of the second round did not repeat on fresh games. Tennis did.
    first, second, third = (json.loads((HERE / f"{n}.json").read_text())["settings"]
                            for n in ("frozen", "frozen2", "frozen3"))
    frozen = first | {"tennis": second["tennis"], "soccer-lineups": third["soccer"]}
    assert set(frozen) == set(TUNED)
    for sport, flat in frozen.items():
        want, have = settings(flat).to_dict(), TUNED[sport].to_dict()
        kinds, kept = want.pop("kinds"), have.pop("kinds")
        assert want == have
        assert all(kinds[k] == v for k, v in kept.items())
        assert not any(v["sd"] or v["drift"] for k, v in kinds.items() if k not in kept)


def test_a_rating_that_holds_a_matchs_own_result_is_caught():
    day, ids = 86400, {"a": "1", "b": "2"}

    def match(tip, margin=1.0):
        return data.Match(f"m{tip}", "atp", 2025, tip * day, tip * day + day / 2,
                          [("a", "team", 1.0)], [("b", "team", 1.0)], True, margin, 0.0, None)

    rows = [match(100), match(110)]
    kept = [(100.5 * day, 98 * day, 1, "1", "2", "hard"),
            (110.5 * day, 108 * day, 1, "1", "2", "hard")]
    assert lower.leaks(rows, ids, kept) == 0
    early = [kept[0], (109 * day, 108 * day, 1, "1", "2", "hard")]
    assert lower.leaks(rows, ids, early) == 1
    assert lower.leaks([match(100, -1.0)], ids, [(99 * day, 98 * day, 1, "2", "1", "hard")]) == 1
