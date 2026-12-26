"""The three versions of the demo game on the project site."""

import pytest

pytest.importorskip("numpy")

from tools import season_story


def test_replay_of_the_sample_draw():
    # Counts from playing out the original and edited CSVs with the same seed.
    assert season_story.record() == {
        "home": "Juniper Hill",
        "away": "Amberley Vale",
        "date": "2025-10-21",
        "played": 10_000,
        "remaining": 40,
        "outcomes": {
            "0-0": {"same": 5748, "refit": 5748},
            "1-0": {"same": 8083, "refit": 8280},
            "0-1": {"same": 3199, "refit": 2949},
        },
    }


@pytest.mark.parametrize(
    "replacement", ["Amberley Vale,Juniper Hill,0,0", "Juniper Hill,Amberley Vale,1,0"]
)
def test_story_requires_the_original_fixture(monkeypatch, replacement):
    text = season_story.csv_of("season")
    changed = text.replace("Juniper Hill,Amberley Vale,0,0", replacement)
    monkeypatch.setattr(season_story, "csv_of", lambda name: changed)
    with pytest.raises(ValueError, match="0-0 draw"):
        season_story.record()
