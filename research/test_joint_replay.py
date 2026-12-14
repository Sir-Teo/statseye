import numpy as np
import pytest

from research.joint.controls import empirical
from research.joint.data import nfl_total
from research.joint.model import fit
from research.joint.overtime import group, issue, train
from research.joint.replay import grade
from statseye.joint import ScoreGrid


def data():
    d = dict(
        league="nfl",
        x=np.array([2.0, 3, 1, -2]),
        mu=np.full(4, 45.0),
        margin=np.array([3, 7, 6, 1]),
        total=np.array([27, 33, 36, 47]),
        sides=[("h", "a")] * 4,
        cut=np.array([1, 2, 2, 4]),
        ready=np.array([4, 6, 5, np.inf]),
    )
    p = np.zeros((4, 201))
    p[:, 103] = 1
    return dict(d, p=p)


def test_feature_and_label_order():
    d = data()
    params, w = fit(d)
    np.testing.assert_equal(params[:3, 0], 14)
    np.testing.assert_equal(w[:3], 1)
    assert params[-1, 0] == pytest.approx(np.sqrt((19600 + 18**2) / 101))
    assert w[-1, 15] > 1 and w[-1, 12] > 1
    hist = empirical(d, 131)
    np.testing.assert_allclose(hist[0], hist[2])
    assert hist[-1, 15] > hist[0, 15]
    a = nfl_total(d, np.array([40, 50, 30, 42]))
    b = nfl_total(d, np.array([40, 1, 1, 1]))
    np.testing.assert_equal(a, b)
    np.testing.assert_equal(a[:3], 45)
    assert a[3] < 45


def test_extra_time_prior_and_estimation():
    d = data()
    params = train(d, [True, False, True, False])
    np.testing.assert_equal(
        group(np.array([1, -3, 4, -6, 7, 9, 12, 13, 15, -16, 94])),
        [0, 0, 1, 1, 2, 2, 3, 4, 4, 5, 5],
    )
    np.testing.assert_allclose(params[:3, 4:], 0.05)
    assert params[-1, 5] == pytest.approx(3.5 / 51)
    assert params[-1, 4] == pytest.approx(6 / 101)
    g = ScoreGrid(6, 80)
    p = np.zeros(13)
    p[9] = 0.2
    p[10] = 0.8
    (_, common), (f, risk) = issue(g, p, 45, params[-1])
    assert common == pytest.approx(6 / 101)
    assert risk == pytest.approx(0.2 * 3.5 / 51 + 0.8 * 0.05)
    np.testing.assert_allclose(f.pmf("margin"), p)


def test_push_conditioning_matches_manual_probabilities():
    g = ScoreGrid(2, 6)
    f = g.normal([0.1, 0.2, 0.3, 0.1, 0.3], 3, 1)
    result = grade(f, 2, 4, 2.0)
    expected = f.probability(lambda h, a: (h > a) & (h + a > 2)) / (1 - f.pmf("total")[2])
    assert result["both"] == pytest.approx((1 - expected) ** 2)
    assert np.isnan(grade(f, 2, 4, 4.0)["over"])


def test_pair_table_handles_push_and_holds_marginals():
    from research.joint.pairs import pair

    cells = np.array([[0.1, 0.3], [0.2, 0.1], [0.2, 0.1]])
    joint, prod = pair(cells, np.array([False, False, True]), np.array([True, False, True]))
    np.testing.assert_allclose(joint, np.array([[1, 3], [2, 1]]) / 7)
    for axis in (0, 1):
        np.testing.assert_allclose(joint.sum(axis), prod.sum(axis))


def test_copula_release_boundaries():
    from research.joint.players import history
    from statseye.copula import ranks

    x = ranks([0, 0.1, 0.2, 0.5], [0.1] * 4)
    cut = np.array([1, 2, 2, 4])
    ready = np.array([4, np.inf, 5, 7])
    tables, i = history(cut, ready, x, x)
    np.testing.assert_allclose(tables[i[:3]], 1)
    assert tables[i[3], 0, 0] > 1
    changed = x.copy()
    changed[1:] = x[1:, ::-1]
    np.testing.assert_array_equal(tables, history(cut, ready, x, changed)[0])


def test_pilot_roundtrip_and_cutoffs(tmp_path):
    from contextlib import closing
    from datetime import timedelta
    from types import SimpleNamespace

    from research.joint.pilot import grade, issue
    from research.race.store import Store
    from statseye.core import instant, stamp

    pin = dict(stats=["pts", "reb", "ast", "fg3m", "pra"])
    density = {"pts_fg3m": np.ones((6, 6))}
    tip = instant("2026-12-15T00:00:00Z")
    deadline = tip - timedelta(minutes=30)
    start = stamp(tip)

    def offset(seconds):
        return stamp(deadline + timedelta(seconds=seconds))

    event = "0022600123"
    s = SimpleNamespace(
        event_id=event, data=dict(status="scheduled", participants=["h", "a"], starts_at=start)
    )
    pmf = {k: [1] for k in pin["stats"]}
    player = dict(team="h", play=0.95, W4=[0] * 9, pairs=[0] * 9, mass=dict(W4=pmf, pairs=pmf))

    def line(stat, k, mid):
        return dict(
            key=stat,
            player="p",
            threshold=k,
            stat=stat,
            width=0.01,
            mid=mid,
            published=offset(-100),
            expires=offset(1),
        )

    parent = dict(
        model="W11",
        event=event,
        starts=start,
        teams=["h", "a"],
        snapshot="S",
        watermark=1,
        cutoff=offset(-90),
        receipt_finished=offset(-85),
        finished=offset(-80),
        players={"p": player},
        lines=[
            line("pts", 8, 0.6),
            line("fg3m", 3, 0.4),
            dict(line("reb", 1, 0.5), expires=offset(0)),
            dict(line("ast", 2, 0.4), published=offset(-121)),
        ],
    )
    with (
        closing(Store(tmp_path / "parent.sqlite", "W11")) as feed,
        closing(Store(tmp_path / "new.sqlite", "W76")) as dest,
    ):
        feed.append(parent)
        ticks = iter([deadline, deadline + timedelta(microseconds=1)])
        assert not issue(feed, dest, s, pin, density, lambda: next(ticks))
        assert dest.first() is None
        assert issue(feed, dest, s, pin, density, lambda: deadline)
        assert not issue(feed, dest, s, pin, density, lambda: deadline)
        record = dest.latest(event)
        assert len(record["lines"]) == 2 and len(record["pairs"]) == 1
        assert record["pairs"][0]["shared"][1] == 0
        label = SimpleNamespace(
            event_id=event,
            effective_at=tip,
            available_at=tip + timedelta(hours=4),
            data=dict(players={"p": dict(min=15, team_id="h", pts=9, reb=2, ast=1, fg3m=3)}),
        )

        def run(hours):
            return grade(
                {event: s}, {event: label}, feed, dest, pin, density, tip + timedelta(hours=hours)
            )

        assert run(5)["coverage"] == {"pending": [event]}
        assert run(12)["coverage"] == {"graded": [event]}
        assert run(12)["scores"]["shared"][1] == pytest.approx(0.36)
        label.data["players"]["p"]["min"] = 0
        assert run(12)["coverage"] == {"no_minutes": [event]}
        s.data["starts_at"] = stamp(tip + timedelta(minutes=10))
        assert run(13)["coverage"] == {"missed": [event]}
        s.data["starts_at"] = start
        feed.append(dict(parent, finished=offset(-10)))
        assert run(13)["coverage"] == {"missed": [event]}
