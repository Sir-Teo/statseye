"""Checks for inventory, date cutoffs, paired scoring and grouped resampling."""

import numpy as np
import pytest

from research.adaptive.simulation import league
from research.league_blend.data import blocks
from research.league_blend.replay import COLUMNS, METHODS, compare, jobs
from research.league_blend.report import clusters, scores, selections
from statseye.gui.history import replay


def test_gaps_and_era_changes_start_separate_histories():
    assert list(blocks([2001, 2002, 2003, 2005, 2006], 2)) == [[2001, 2002], [2003], [2005, 2006]]
    assert list(blocks([2001, 2002, 2005, 2006], 0)) == [[2001, 2002], [2005, 2006]]
    sets = []
    for mode, n in (("opening", 213), ("pairs", 112), ("continuous", 16)):
        inventory = jobs(mode)
        assert len(inventory) == n
        keys = [(k, y) for k, s, years in inventory for y in years]
        assert len(keys) == len(set(keys)) == 213
        assert max(y for k, y in keys if k == "nba_recent") == 2026
        sets.append(set(keys))
    assert sets[0] == sets[1] == sets[2]
    assert len(jobs("fresh")) == 192
    assert not {g[2][0] for g in jobs("simulation")} & {g[2][0] for g in jobs("fresh")}


def test_research_probabilities_are_the_same_as_the_three_user_facing_replays():
    rows, recent = league(1)
    meta, p = compare(rows, "other", recent=recent)
    for idx, options in enumerate([{}, dict(adaptive=True), dict(adaptive=True, sport="other")]):
        games = list(replay(rows, **options))
        assert len(meta) == len(games)
        np.testing.assert_array_equal(meta[:, 1], [g.prior for g in games])
        np.testing.assert_array_equal(meta[:, -1], [g.outcome for g in games])
        np.testing.assert_allclose(p[:, idx, :], [g.prediction for g in games], rtol=0, atol=1e-12)
    # A jump is a label for scoring, never an input to any forecast.
    no_label, q = compare(rows, "other")
    assert meta[:, COLUMNS.index("jump")].sum() > 0
    assert not no_label[:, COLUMNS.index("jump")].any()
    np.testing.assert_array_equal(p, q)


def test_opening_counts_whole_days_and_preserves_all_predictions_before_feedback():
    rows, _ = league(0)
    meta, p = compare(rows, "soccer", opening=True)
    assert min(meta[:, 1]) == 8 and max(meta[:, 1]) == 96
    assert len(meta) == 96
    assert sum(meta[:, 1] < 20) == 16
    edited = rows[:]
    edited[32] = edited[32] | dict(home_score="99")
    newer, q = compare(edited, "soccer", opening=True)
    # First date was training. Third and fourth scored dates cannot learn
    # any of the eight outcomes of the fifth calendar date.
    np.testing.assert_array_equal(p[meta[:, 1] <= 32], q[newer[:, 1] <= 32])
    assert not np.array_equal(p[meta[:, 1] > 32], q[newer[:, 1] > 32])
    assert p.shape[1] == len(METHODS)


def test_independent_selections_separate_debuts_from_other_sparse_opponents():
    meta = np.array(
        [[2024, 20, low, high, 0, 0, 0, 0] for low, high in [(0, 5), (4, 8), (5, 5), (0, 4)]]
    )
    groups = dict(selections("continuous", meta, np.repeat("nba", 4)))
    assert groups["all"].sum() == 4 and groups["20-99"].sum() == 4
    for i, name in enumerate(["debut", "limited", "established", "both_new"]):
        assert np.flatnonzero(groups[name]).tolist() == [i]


def test_loss_floor_and_credit_for_ties():
    p = np.array([[[0.5, 0, 0.5], [0, 1, 0], [0.6, 0.2, 0.2]]])
    brier, loss, credit = scores(p, np.array([0]))[0].T
    assert list(brier) == pytest.approx([0.25, 1, 0.12])
    assert list(loss) == pytest.approx(-np.log([0.5, 1e-9, 0.6]))
    assert list(credit) == [0.5, 0, 1]


def test_interval_uses_whole_leagues_and_gives_no_precision_for_one_league():
    values = np.zeros((3, 3, 3))
    values[:, 2, 0] = [0.1, 0.3, 0.8]
    result = next(clusters(values, ["nba", "nba", "mlb"], samples=1000))
    assert result["clusters"] == 2
    assert result["average_delta"] == pytest.approx(0.4)
    assert result["low95"] == pytest.approx(0.2)
    assert result["high95"] == pytest.approx(0.8)
    one = next(clusters(values, ["one"] * 3))
    assert one["high95"] == one["low95"] == ""
