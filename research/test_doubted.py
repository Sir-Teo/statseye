"""The count of season ranges with the doubt kept: what it reads, and how it judges."""

import pytest

pytest.importorskip("numpy")
from research.doubted import evaluate as e


def test_no_season_but_the_four_is_read():
    with pytest.raises(ValueError, match="2027"):
        e.season(("nba", "2027", "nowhere", ["nowhere"]), draws=10, seed=1, workers=1)


def _season(name, frozen, doubted, *, holds=8):
    say = lambda score: {"low": 40, "high": 50, "mass": 0.8, "score": score}  # noqa: E731
    rows = [{"left": 30, "owed": k % 2, "came": 45 if k < holds else 60,
             "said": {w: say(doubted if w == e.DOUBTED else frozen) for w in e.WAYS}}
            for k in range(10)]  # fmt: skip
    flat = dict.fromkeys(e.WAYS, 0.6)
    return {"season": name, "ranges": rows, "titles": [flat], "games": [flat]}


def test_the_rule_is_the_one_in_the_plan():
    good = [_season("a", 2.0, 1.9), _season("b", 2.0, 1.8)]
    told = e.judged(good)
    assert told["passed"] and told["nearer_in"] == 2
    assert told["all"][e.DOUBTED]["score"] == pytest.approx(1.85)
    assert not e.judged([good[0], _season("b", 2.0, 2.1)])["passed"]
    assert not told["reproduced"] and set(told["by_schedule"]) == {"all listed", "some not listed"}
    off = e.judged([_season("a", 2.0, 1.9, holds=5)])
    assert off["rule"]["nearer in every season"] and not off["rule"]["holds what it states"]
    worse = _season("a", 2.0, 1.9)
    worse["games"] = [dict.fromkeys(e.WAYS, 0.6) | {e.DOUBTED: 0.602}]
    assert not e.judged([worse])["rule"]["single games no worse"]


def test_a_whole_invented_season_is_counted():
    told = e.season(("invented", "basketball"), draws=200, seed=1, workers=2)
    assert told["ranges"] and told["games"]
    assert all(set(r["said"]) == set(e.WAYS) for r in told["ranges"])
