"""Small deterministic checks. Run with python research/test_trials.py."""

import unittest
from collections import defaultdict
from datetime import date, timedelta

from adjustment import innovations
from player_trials import Lookup, multi_ridge
from simulation_trial import enumerate_outcomes
from transfer import states
from trials import game_features, np


class Tests(unittest.TestCase):
    def setUp(self):
        self.games = [
            (2025, date(2025, 1, 1) + timedelta(days=i), str(i), "a", "b", False, 2, 4.0, None, None)
            for i in range(3)
        ]

    def test_own_price_and_score_do_not_leak(self):
        before = game_features(self.games, "NFL")
        self.games[1] = (*self.games[1][:6], -50, -18, None, None)
        after = game_features(self.games, "NFL")
        np.testing.assert_array_equal(before[:2, 4:14], after[:2, 4:14])
        self.assertNotEqual(before[2, 13], after[2, 13])
        self.assertNotEqual(before[2, 4], after[2, 4])

    def test_own_box_score_excluded(self):
        boxes = defaultdict(dict)
        reports = {("1", "a"): {"p": "Out"}, ("2", "a"): {"p": "Out"}}
        before = game_features(self.games, "NBA", boxes, reports)
        boxes["1", "a"] = {"p": (40, 30)}
        after = game_features(self.games, "NBA", boxes, reports)
        np.testing.assert_array_equal(before[:2], after[:2])
        self.assertEqual(after[2, 10], 20.0)

    def test_no_double_count(self):
        inputs = np.array([[2.0], [2.0], [0.0]])
        diff = innovations(self.games, inputs)
        np.testing.assert_allclose(diff.ravel(), [2, 1.2, -1.28])

    def test_transfer_current_odds(self):
        rows = [
            ("E0", a, b, d, e, 0, g, np.array([0.6, 0.2, 0.2]))
            for a, b, c, d, e, f, g, *_ in self.games
        ]
        before = states(rows)
        rows[1] = (*rows[1][:-1], np.array([0.2, 0.2, 0.6]))
        after = states(rows)
        np.testing.assert_array_equal(before[:2, 7:], after[:2, 7:])
        self.assertNotEqual(before[2, 12], after[2, 12])

    def test_crps_direct(self):
        mu = np.arange(12)
        obs = mu % 3
        model = Lookup(mu, obs, 3)
        out = model.crps(mu, obs)
        direct = np.sum((model.cdf[model.ids(mu)] - (np.arange(151) >= obs[:, None])) ** 2, 1)
        np.testing.assert_allclose(out, direct)

    def test_ridge_excludes_holdout(self):
        x = np.arange(40.0).reshape(20, 2)
        y = np.column_stack([x[:, 0], x[:, 1]])
        fit = np.arange(20) < 16
        times = defaultdict(lambda: np.zeros(2))
        ref = multi_ridge(x, y, fit, ~fit, "r", times)
        y[~fit] += 900
        np.testing.assert_allclose(multi_ridge(x, y, fit, ~fit, "r", times), ref)

    def test_exact_cases(self):
        val = enumerate_outcomes(
            np.array([0.0, 0.0]),
            np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]),
            np.array([[1.0, 2.0, 3.0], [1.0, 2.0, -3.0]]),
            np.ones(2),
        )
        np.testing.assert_allclose(val, [0.5, 0.5])

    def test_joint_preserves_combinations(self):
        from dependence import distributions

        # Three counts always move together. Independent sums invent two more outcomes.
        j, i = distributions(np.array([[[0, 0, 0], [1, 1, 1]]]))
        np.testing.assert_allclose(j[0, :4], [0.5, 0, 0, 0.5])
        np.testing.assert_allclose(i[0, :4], [0.125, 0.375, 0.375, 0.125])


if __name__ == "__main__":
    unittest.main()
