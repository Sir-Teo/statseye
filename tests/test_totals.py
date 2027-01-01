"""How many two sides score between them."""

import pytest

pytest.importorskip("numpy")
import numpy as np

from statseye.skill import DAY
from statseye_lab.totals import Totals, preset


def game(n, home="a", away="b"):
    return dict(event=f"g{n}", at=n * DAY, season="1", home=home, away=away)


def test_both_sides_add_to_a_total_wherever_they_play():
    model, rng = Totals(200, 18), np.random.default_rng(5)
    push = {"a": 9, "b": 3, "c": -4, "d": -8}
    for n in range(500):
        h, w = rng.choice(list(push), 2, replace=False)
        model.learn(**game(n, h, w), total=206 + push[h] + push[w] + rng.normal(0, 17))
    fast, slow = model.forecast(**game(501, "a", "b")), model.forecast(**game(501, "c", "d"))
    assert fast.mean == pytest.approx(218, abs=6) and slow.mean == pytest.approx(194, abs=6)
    assert model.forecast(**game(501, "b", "a")).mean == pytest.approx(fast.mean)
    assert fast.above(205) > 0.6 > 0.4 > slow.above(205)
    assert sum(fast.parts.values()) == pytest.approx(fast.mean)
    assert fast.parts["typical"] == 200 and "level" in fast.parts
    low, high = fast.range(0.8)
    assert low < fast.mean < high


def test_a_past_line_is_worth_more_than_a_score_and_a_start_knows_nothing():
    scored, lined = (Totals(**preset("soccer")) for _ in range(2))
    assert scored.forecast(**game(0)).mean == pytest.approx(2.7)
    scored.learn(**game(0), total=5)
    lined.learn(**game(0), total=5, line=3.6)
    assert 2.7 < scored.forecast(**game(1)).mean < lined.forecast(**game(1)).mean
    with pytest.raises(KeyError, match="not tuned"):
        preset("curling")
