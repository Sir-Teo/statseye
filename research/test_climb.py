"""The study's guards, and that what ships is what was frozen."""

import json
from pathlib import Path

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sklearn")
from research.climb import data, totals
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
    first, second = (json.loads((HERE / f"{n}.json").read_text())["settings"]
                     for n in ("frozen", "frozen2"))
    frozen = first | {"tennis": second["tennis"]}
    assert set(frozen) == set(TUNED)
    for sport, flat in frozen.items():
        want, have = settings(flat).to_dict(), TUNED[sport].to_dict()
        kinds, kept = want.pop("kinds"), have.pop("kinds")
        assert want == have
        assert all(kinds[k] == v for k, v in kept.items())
        assert not any(v["sd"] or v["drift"] for k, v in kinds.items() if k not in kept)
