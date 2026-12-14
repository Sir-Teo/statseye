import json

import numpy as np
import pytest

from research.arena.data import checksum
from research.ripple.data import HERE, PLAN, rolling, winner
from research.ripple.extension import PLAN as EXTENSION
from research.ripple.fit import peer_features, rotations
from research.ripple.market import shift, tight
from research.ripple.nfl import TRANSFER, competition, history
from research.ripple.run import attribution


def test_out_changes_only_teammate_and_side_of_game():
    a = dict(
        group=np.array([0, 0, 1, 1, 2]),
        team=np.array([1, 1, 2, 2, 1]),
        home=np.ones(5),
        game=np.array([0, 0, 0, 0, 1]),
        role=np.full(5, 20.0),
        recent=np.full(5, 30.0),
        mu=np.full((5, 6), 12.0),
        fraction=np.full(5, 0.9),
    )
    p = np.ones(5)
    q = p.copy()
    q[0] = 0
    delta = peer_features(a, q) - peer_features(a, p)
    np.testing.assert_array_equal(delta[:, 0], [0, -30, 0, 0, 0])
    assert not delta[[0, 2, 3, 4]].any()
    np.testing.assert_array_equal((rotations(a, q, 2) - rotations(a, p, 2))[:, 0], [-30, 0])
    q[2] = 0
    np.testing.assert_array_equal(rotations(a, q, 2), rotations(a, p, 2))


def test_weekly_training_admits_exact_boundary_and_skips_future():
    monday = 345600
    week = 604800
    cut = monday + np.array([0, 0, week, week + 1000, 2 * week])
    release = monday + np.array([week, week + 1, 3 * week, 3 * week, 4 * week])
    x = np.ones((len(cut), 1))
    errors = np.array([2.0, 4.0, 10.0, 20.0, 30.0])[:, None]
    result = rolling(cut, release, x, errors, 10, 1)
    np.testing.assert_array_equal(result[:, 0], [0.0, 0.0, 2.0, 2.0, 3.0])
    with pytest.raises(ValueError, match="invalid"):
        rolling(cut, cut, x, errors, 10, 1)


def test_attribution_interaction_is_shared():
    # A switch in either path alone leaves the expectation at zero.
    row = attribution(np.array([4.0]), 0.0, 1.0, 0.0, 4.0)
    assert row["own"][0] == row["peers"][0] == 8.0
    assert row["total"][0] == 16.0


def test_tight_book_requires_recent_uncleared_quotes():
    bars = np.full((6, 5, 5), np.nan)
    bars[:, :, 4] = 0
    bars[0, 2] = bars[1, 1] = bars[2, 3] = [0.41, 0.6, 0.4, 1, 1]
    bars[2, 4] = [0.41, np.nan, np.nan, 0, 1]
    bars[3:, 4] = [[0.4, 0.6, 0.4, 1, 1], [0.42, 0.6, 0.4, 2, 1], [0.44, 0.57, 0.4, 1, 1]]
    ok, ask, age = tight(bars)
    np.testing.assert_array_equal(ok, [True, False, False, False, False, True])
    np.testing.assert_array_equal(age[ok], [2, 0])
    np.testing.assert_array_equal(ask[ok, 0], [0.41, 0.44])


def test_market_shift_and_winner_are_bounded():
    q = np.array([0.5, 0.5, 0.5])
    np.testing.assert_allclose(shift(q, np.array([-1e6, 0, 1e6]), 7), [0.42, 0.5, 0.58])
    p = winner(np.array([-1e6, 0, 1e6]))
    assert 0 < p[0] < p[1] == 0.5 < p[2] < 1


def test_position_is_last_released_positive_snap_on_unit():
    times = [0, 10000, 20000, 30000]
    records = [
        (t, 2025, str(i), "A", {"p": (n, 1)})
        for i, (t, n) in enumerate(zip(times, [4, 0, 8, 9], strict=True))
    ]
    pos = {(str(i), "A", "p"): v for i, v in enumerate(["WR", "T", "CB", "S"])}
    d = dict(
        cut=np.array(times[1:]) - 1800,
        year=[2025] * 3,
        team=["A"] * 3,
        pid=["p"] * 3,
        y=np.zeros(3),
    )
    np.testing.assert_array_equal(history(d, records, pos, 0, 1), ["WR", "WR", "CB"])
    np.testing.assert_array_equal(history(d, records, pos, 1, 1), ["WR", "T", "CB"])


def test_position_group_is_specific_to_team_and_raw_role():
    d = dict(
        c=np.array([0, 0, 0, 1]), p=np.ones(4), m=np.arange(4), last=np.ones(4), average=np.ones(4)
    )
    own, x = competition(d, np.array(["X", "X", "Y", "X"]))
    assert own[:, -1].all()
    np.testing.assert_array_equal(x[:, 0], [1, 1, 0, 0])
    np.testing.assert_array_equal(x[:, 2], [1, 0, 0, 0])


def test_protocol_and_output_chain():
    def saved(k):
        return json.loads((HERE / (k + ".json")).read_text())

    assert (
        checksum(HERE / "plan.md") == PLAN == saved("replay0")["plan"] == saved("replay48")["plan"]
    )
    assert (
        checksum(HERE / "transfer.md") == TRANSFER == saved("nfl")["plan"] == saved("fixed")["plan"]
    )
    assert checksum(HERE / "extension.md") == EXTENSION == saved("extension")["plan"]
    assert (
        checksum(HERE / "replay0.json") == saved("market")["replay"] == saved("fixed")["baseline"]
    )
    assert saved("extension")["design"] == TRANSFER


def test_scenario_validates_and_preserves_input():
    from research.ripple.scenario import override

    ids = np.array(["a", "b"])
    p = np.array([0.75, 0.4])
    np.testing.assert_array_equal(override(ids, p, [("b", 0), ("a", 1)]), [1, 0])
    np.testing.assert_array_equal(p, [0.75, 0.4])
    for bad in [[("unknown", 0)], [("a", 0), ("a", 1)], [("b", np.nan)], [("a", 1.01)]]:
        with pytest.raises(ValueError):
            override(ids, p, bad)


def test_simultaneous_games_and_unreleased_labels_cannot_change_scenario():
    from research.ripple.scenario import estimate

    games = 110
    n = games * 12
    t = 345600 + 604800 * np.arange(games)
    t[-1] = t[-2]
    g = dict(cut=t, anchor=np.full(games, 2.0), released=t + 86400, spread=np.full(games, 3.0))
    a = dict(
        game=np.repeat(np.arange(games), 12),
        group=np.repeat(np.arange(games * 2), 6),
        team=np.tile([1] * 6 + [2] * 6, games),
        home=np.ones(n),
        recent=np.full(n, 20.0),
        role=np.full(n, 18.0),
        fraction=np.full(n, 0.8),
        own=np.ones((n, 1)),
        statusblind=np.zeros((n, 5)),
        priorblind=np.full(n, 0.8),
        mu=np.full((n, 6), 9.0),
        y=np.full((n, 6), 10.0),
        minutes=np.full(n, 10.0),
        cut=t.repeat(12),
        ready=t.repeat(12) + 86400,
    )
    p = a["priorblind"].copy()
    p[-24] = 0

    def pred():
        return estimate(a, g, p, games - 2, "blind")

    mu, model = pred()
    np.testing.assert_allclose(mu, 10.0)
    assert model["home_margin"] == pytest.approx(3.0)
    a["y"][-24:] = -999
    a["minutes"][-24:] = 0
    g["spread"][-2:] = 99
    after, other = pred()
    np.testing.assert_array_equal(mu, after)
    assert other == model
