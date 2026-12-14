import math
from itertools import product

import pytest

from statseye.roster import roster


def test_enumerated_states_match_dp():
    priors = {"a": (0.85, 0.75), "b": (0.7, 0.25), "c": (0.8, 0.55), "d": (0.52, 0.04)}
    rows = []
    for states in product(range(3), repeat=4):
        if states.count(0) != 2:
            continue
        weight = math.prod(
            [p * c, p * (1 - c), 1 - p][s]
            for s, (p, c) in zip(states, priors.values(), strict=True)
        )
        rows.append((states, weight))
    players, outside = roster(priors, 2)
    assert outside == 0
    for i, r in enumerate(players.values()):
        expected = [
            sum(w for s, w in rows if s[i] == k) / sum(w for _, w in rows) for k in range(3)
        ]
        assert (r.start, r.bench, r.absent) == pytest.approx(expected)
        assert r.start_if_playing * r.play == pytest.approx(r.start)


@pytest.mark.parametrize("size", [1, 5, 11, 15])
@pytest.mark.parametrize("preserve", [True, False])
def test_permutation_and_partial_list(size, preserve):
    d = {str(i): (0.8, 0.25 + i * 0.02) for i in range(13)}
    a, out = roster(d, size, unlisted=0.02, preserve_play=preserve)
    b, other = roster(dict(reversed(d.items())), size, unlisted=0.02, preserve_play=preserve)
    assert sum(v.start for v in a.values()) + out == pytest.approx(size)
    assert out == pytest.approx(other)
    for k, v in a.items():
        assert v.start == pytest.approx(b[k].start)
        assert v.play == pytest.approx(b[k].play)
        assert v.start <= v.play <= 1 + 1e-14
        assert min(v.start, v.bench, v.absent) >= 0
        assert v.play + v.absent == pytest.approx(1.0)
        if preserve:
            assert v.play == pytest.approx(d[k][0])


@pytest.mark.parametrize("preserve", [True, False])
def test_observed_roles(preserve):
    d = {k: (0.7, 0.2) for k in "abcdef"}
    a, _ = roster(d, 2, news={"a": "out", "b": "reserve", "c": "starter"}, preserve_play=preserve)
    assert a["a"].absent == pytest.approx(1)
    assert a["b"].start == 0 and a["b"].play == pytest.approx(0.7)
    assert a["c"].start == pytest.approx(1)
    assert sum(v.start for v in a.values()) == pytest.approx(2)
    assert d["a"] == (0.7, 0.2)
    with pytest.raises(ValueError):
        roster(d, 1, news={"a": "starter", "b": "starter"}, preserve_play=preserve)
    assert roster({}, 2, unlisted=0.01, preserve_play=preserve)[1] == pytest.approx(2.0)


def test_edge_cases():
    for priors, size, kwargs in [
        ({"a": (0.8, 1)}, 2, {}),
        ({"a": (0.8, 1)}, 1, {"preserve_play": True}),
        ({"a": (0.7, math.nan)}, 1, {}),
        ({"a": (0.7, 1.2)}, 1, {}),
        ({"a": (-1, 0.1)}, 1, {}),
        ({"a": (0.5, 0.5)}, 1, {"news": {"b": "out"}}),
        ({"a": (0.5, 0.5)}, 1, {"news": {"a": "injury"}}),
        ({}, 0, {}),
        ({}, 1, {"unlisted": -1.0}),
        ({"a": (0.0, 0.1)}, 1, {}),
    ]:
        with pytest.raises(ValueError):
            roster(priors, size, **kwargs)
    d = {str(i): (1, 1e-150) for i in range(16)}
    a, _ = roster(d, 11)
    assert all(v.start == pytest.approx(11 / 16) for v in a.values())
    a, _ = roster({"a": (1, 1), "b": (0.8, 0.25)}, 1, preserve_play=True)
    assert a["a"].start == 1 and a["b"].start == 0
