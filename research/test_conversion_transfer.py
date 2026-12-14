import json

import numpy as np

from research.arena.data import checksum
from research.conversion import data, grade, tennis
from statseye.counts import balanced_subset


def test_allocations_match_scalar_reference_and_obey_budget():
    rng = np.random.default_rng(8912)
    a, b = rng.dirichlet(np.ones(23), size=(2, 50))
    for weighted in (False, True):
        out = grade.balanced(a, b, weighted=weighted)
        for i, joint in enumerate(out):
            expected = balanced_subset(a[i], b[i], weighted=weighted)
            np.testing.assert_allclose(joint, expected, rtol=0, atol=1e-12)
            np.testing.assert_allclose(joint.sum(1), a[i])
            assert not np.triu(joint, 1).any()


def test_identity_permutation_preserves_tennis_input():
    row = dict(
        match_id="event",
        winner_id="x",
        loser_id="y",
        w_bpFaced="4",
        w_bpSaved="2",
        l_bpFaced="2",
        l_bpSaved="0",
        surface="Clay",
        score="RET",
        minutes="125",
        start_time_utc="2026-01-25T15:00:00Z",
    )
    status, rows = tennis.records(row, 2026)
    assert status == "retirement"
    other = dict(
        row, winner_id="y", loser_id="x", w_bpFaced="2", w_bpSaved="0", l_bpFaced="4", l_bpSaved="2"
    )
    assert rows == tennis.records(other, 2026)[1]
    assert tennis.records(dict(row, w_bpFaced="1"), 2026) == ("invalid", [])
    assert tennis.records(dict(row, l_bpFaced=""), 2026) == ("missing", [])


def test_frozen_inputs_and_service_outputs():
    assert checksum(data.HERE / "plan.md") == data.PLAN
    assert checksum(data.HERE / "transfer.md") == tennis.PLAN
    result = json.loads((data.HERE / "service.json").read_text())
    assert result["reference"] == checksum(data.HERE / "controls.json")
    assert sum(x["rows"] for x in result["results"].values()) == 44105
    assert all(max(r["max_rate"], r["max_chance"]) <= 1e-12 for r in result["results"].values())


def test_four_cell_probabilities_and_threshold_ties():
    from research.conversion.questions import collapse, score, threshold

    a = np.array([[0.25, 0.5, 0.25], [0.8, 0.15, 0.05]])
    np.testing.assert_array_equal(threshold(a), [1, 1])
    joint = np.array([[[0.25, 0, 0], [0.15, 0.25, 0], [0.1, 0.2, 0.05]]])
    p = collapse(joint, np.array([2]), np.array([1]))
    np.testing.assert_allclose(p, [[0.4, 0.25, 0.1, 0.25]])
    losses = score(dict(primary=p), np.array([3]))
    np.testing.assert_allclose(losses["both_brier"]["primary"], [0.75**2])
    np.testing.assert_allclose(losses["split_log"]["primary"], [-np.log(0.9)])


def test_question_calibration_never_uses_pending_labels():
    from research.conversion.calibrate import adjust

    week = np.array([0, 0, 10, 20])
    ready = np.array([10, 11, 30, 31])
    p = np.array([0.4, 0.6, 0.7, 0.3])
    y = np.array([0, 1, 1, 0])
    q = adjust(p, y, week, ready)
    changed = adjust(p, 1 - np.array([1, 1, 1, 0]), week, ready)
    for name in ("bias", "slope"):
        np.testing.assert_array_equal(q[name][:2], p[:2])
        np.testing.assert_array_equal(q[name][:3], changed[name][:3])
        assert q[name][2] < p[2] and q[name][3] != changed[name][3]
