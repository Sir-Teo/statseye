import json

import numpy as np
import pytest

from research.arena.data import checksum
from research.replacements.balance import PLAN as BALANCE
from research.replacements.data import HERE, PLAN
from research.replacements.export import score, state
from research.replacements.impact import select
from research.replacements.links import HALF, probabilities, streams
from research.replacements.opening import PROTOCOL, target
from research.replacements.players import missing
from statseye_lab.substitutions import Change


def test_directed_target_prior_and_unknown():
    links = np.array([[0, 3, 0], [0, 0, 0]], float)
    f = probabilities(links, np.array([1, 1, 1]), np.ones(2))
    for v in f.values():
        np.testing.assert_array_equal(v.diagonal(), 0)
        np.testing.assert_allclose(v.sum(1), 1)
    assert f["directed"][0, 1] > f["symmetric"][0, 1] > f["pooled"][0, 1]
    assert f["directed"][1, 0] == 0.5
    assert probabilities(np.zeros((1, 2)), np.ones(2), np.ones(1))["directed"][0, -1] == 1


def test_delayed_history_and_exact_expiry():
    r = [
        dict(ready=i + 1, role={"a": [12, 2], "b": [24, 6]}, links=[("a", "b", 1.0)])
        for i in range(33)
    ]
    rows = [np.array([0, 1]), np.array([2, 3]), np.array([4, 5])]
    alt = list(streams(rows, r, np.array(["a", "b"] * 3), np.repeat([1, 3, 34], 2), 1))
    assert alt[0][1].sum() == 0
    assert alt[1][1][0, 1] == pytest.approx(1 + HALF)
    assert alt[2][1][0, 1] == pytest.approx(sum(HALF**i for i in range(30)))
    np.testing.assert_array_equal(alt[1][3], [[12, 2], [24, 6]])
    summary = state([(i + 1, str(i), row["links"], []) for i, row in enumerate(r)], 33)
    assert summary["weights"][0][2] == pytest.approx(alt[2][1][0, 1])


def test_target_preserves_unknowns_in_batch():
    y = target(["a", "b", "c"], Change(3.0, ("a", "z"), ("b", "d")))
    np.testing.assert_array_equal(y, [[0.5, 0], [0, 0.5], [0, 0], [0.5, 0.5]])


def test_absence_threshold_and_selection():
    d = dict(club=np.array([1, 0, 0, 1]), **{"15": np.array([0.099, 0.1, 0.9, 0.8])})
    z = missing(d, np.array([[25, 4], [27, 1], [3, 4], [1, 5]]))
    np.testing.assert_array_equal(z, [False, False, False, True])
    np.testing.assert_array_equal(select(d["club"], z, np.arange(4)), [3])
    np.testing.assert_array_equal(select(d["club"], ~z, np.ones(4)), [1, 0])


def example():
    snapshot = dict(
        asof=50,
        latest=45,
        clubs={"team": dict(latest=45, weights=[["a", "b", 2.0, 1.0], ["b", "x", 1.0, 0.0]])},
        slopes=[[0.1] * 20, [-0.1] * 20, [1.0, 0.5]],
    )
    row = dict(
        at=51,
        team="team",
        ids=["a", "b", "c"],
        play=[0.9, 0.6, 0.8],
        start_if_playing=[0.9, 0.2, 0.5],
        minutes=[33, 15, 27],
        attempts=[15, 8, 12],
    )
    return snapshot, row


def test_preserve_marginals_and_reorder():
    model, row = example()
    q = score(model, **row)
    p = q["balanced"]
    assert not np.allclose(p, q["links"])
    assert not np.allclose(p, q["history"])
    for axis in (0, 1):
        np.testing.assert_allclose(p.sum(axis), q["history"].sum(axis), rtol=0, atol=1e-12)
    assert p[-1, -1] > 0
    assert not p.diagonal()[:-1].any()
    order = [2, 0, 1]
    inv = np.argsort([*order, 3])
    for k in ("ids", "play", "start_if_playing", "minutes", "attempts"):
        row[k] = np.asarray(row[k])[order]
    b = score(model, **row)
    np.testing.assert_allclose(b["balanced"][np.ix_(inv, inv)], p, atol=1e-12)


def test_out_omits_both_sides():
    model, row = example()
    row["play"][0] = 0.0
    for q in score(model, **row).values():
        assert not q[0].any() and not q[:, 0].any()
        assert q.sum() == pytest.approx(1.0)
    row["play"] = [0.0] * 3
    assert score(model, **row)["balanced"][-1, -1] == 1.0


@pytest.mark.parametrize(
    "bad",
    [
        dict(ids=["a", "a", "b"]),
        dict(at=49),
        dict(play=[1.0, 0.0]),
        dict(attempts=[np.inf, 1.0, 2.0]),
        dict(team="missing"),
        dict(minutes=[49.0, 1.0, 2.0]),
    ],
)
def test_invalid_request(bad):
    model, row = example()
    with pytest.raises(ValueError):
        score(model, **dict(row, **bad))


def test_checked_artifact_chain():
    def saved(name):
        return json.loads((HERE / (name + ".json")).read_text())

    for name in ("data", "links", "players", "impact"):
        assert saved(name)["plan"] == PLAN == checksum(HERE / "plan.md")
    assert saved("opening")["plan"] == PROTOCOL == checksum(HERE / "opening.md")
    assert (
        saved("balance")["plan"]
        == saved("export")["plan"]
        == BALANCE
        == checksum(HERE / "balance.md")
    )
    for child, field, parent in (
        ("links", "data", "data"),
        ("players", "links", "links"),
        ("impact", "players", "players"),
        ("balance", "opening", "opening"),
        ("export", "source", "balance"),
    ):
        assert saved(child)[field] == checksum(HERE / (parent + ".json"))
