import numpy as np
import pytest

from research.linked.corrections import adjust
from research.linked.data import compare
from research.linked.history import predict
from research.linked.ladder import features
from research.linked.movement import simulate
from research.linked.space import vector


def test_replay_updates_only_at_release_and_per_group():
    cut = np.array([5, 1, 4, 5, 4])
    release = np.array([10, 5, 8, 9, np.inf])
    x = np.ones((5, 1))
    base = np.full(5, 0.5)
    labels = np.array([0, 1, 0, 1, np.nan])
    p = adjust(x, cut, release, base, labels)
    np.testing.assert_allclose(p, [0.5 + 0.5 / 11, 0.5, 0.5, 0.5 + 0.5 / 11, 0.5])
    with pytest.raises(ValueError, match="release"):
        adjust(x, cut, cut, base, labels)


def test_unknown_and_nonappearance_history_cannot_change_forecasts():
    d = dict(
        cut=np.array([1, 4, 5, 6, 9]),
        pid=["a"] * 5,
        stat=["pts"] * 5,
        strike=[3] * 5,
        midpoint=[0.5] * 5,
    )
    a = dict(
        ready=np.array([7, 3, 5, 8]),
        pid=["a", "a", "a", "b"],
        y=np.array(
            [[1, 0, 0, 0, 0, 0], [1, 4, 1, 0, 0, 5], [0, 0, 0, 0, 0, 0], [1, 9, 1, 0, 0, 10]]
        ),
    )
    p = predict(d, a)
    np.testing.assert_allclose(p[:4], [0.5, 0.6, 0.6, 0.6])
    assert p[-1] < 0.5


def test_ladder_only_uses_inputs_and_respects_one_sided_reset():
    bars = np.full((1, 3, 11, 5), np.nan)
    bars[..., 4] = 0
    bars[:, :, 4, :2] = [[0.71, 0.30], [0.51, 0.50], [0.21, 0.80]]
    bars[:, :, 4, 4] = 1
    bars[0, 1, 5, 4] = 1
    a = dict(bars=bars, levels=np.array([[1, 2, 3]]), game=np.array(["g"]), stat=np.array(["pts"]))
    d, x, _, cols = features(a, 5, np.array([100]))
    np.testing.assert_array_equal(cols, [0, 2])
    bars[:, :, 6:] = 1
    later, z, *_ = features(a, 5, np.array([100]))
    for key in x:
        np.testing.assert_array_equal(x[key], z[key])
    np.testing.assert_array_equal(d["midpoint"], later["midpoint"])


def test_two_fees_limit_rejection_and_settle_missing_exit():
    close = np.full((3, 5, 2), np.nan)
    close[:, 0] = [[0.5, 0.51], [0.5, 0.51], [0.52, 0.49]]
    close[0, 4] = [0.71, 0.3]
    d = dict(
        close=close,
        midpoint=np.full(3, 0.495),
        width=np.full(3, 0.01),
        volume=np.ones((3, 5)),
        paid=np.array([0, 1, 1]),
    )
    p = np.full(3, 0.8)
    s = simulate(d, p, 1, False)
    assert (s["signals"], s["matched"], s["exited"], s["held"]) == (3, 2, 1, 1)
    assert s["net"] == pytest.approx(0.16 + 0.48)
    assert s["hold_all"] == pytest.approx(-0.04)
    d["volume"][0, 4] = 0
    assert simulate(d, p, 1, True)["net"] == pytest.approx(-0.04)


def test_explicit_joint_support_conditions_independent_table():
    models, removed = vector(
        ["pts", "fg3m"], [6, 2], np.array([0.6, 0.5]), {"pts_fg3m": np.ones((6, 6))}
    )
    assert removed == pytest.approx((0.2, 0.2))
    assert models["tree"].mass[2] == 0
    np.testing.assert_allclose(models["tree"].mass, models["feasible"].mass)


def test_unpaired_and_infinite_losses_fail():
    d = dict(event=np.array(["a", "b"]), cut=np.array([1, 2]))
    for bad in [[0.1, np.nan], [0.1, np.inf]]:
        with pytest.raises(ValueError, match="unpaired"):
            compare(d, {"k": (np.array([0.1, 0.2]), np.array(bad))})


def test_choice_is_outcome_blind_and_deterministic():
    from research.linked.replication import select

    d = dict(
        event=["g"] * 4,
        pid=["p"] * 4,
        stat=["pts"] * 4,
        strike=[6, 5, 4, 4],
        midpoint=[0.5 + 0.1, 0.51, 0.49, 0.49],
        ticker=["a", "b", "d", "c"],
    )
    assert select(d).tolist() == [3]


def test_live_snapshot_integrity_and_release(tmp_path):
    from contextlib import closing
    from datetime import timedelta
    from types import SimpleNamespace

    from research.linked.pilot import grade, issue
    from research.race.store import Store
    from statseye.core import instant, stamp

    pin = dict(stats=["pts", "reb", "ast", "fg3m", "pra"])
    tables = {"pts_fg3m": np.ones((6, 6))}
    tip = instant("2026-12-15T00:00:00Z")
    deadline = tip - timedelta(minutes=30)
    event = "0022600123"

    def when(seconds):
        return stamp(deadline + timedelta(seconds=seconds))

    s = SimpleNamespace(
        event_id=event, data=dict(starts_at=stamp(tip), participants=["h", "a"], status="scheduled")
    )

    def line(k, stat, threshold, p):
        return dict(
            key=k,
            stat=stat,
            threshold=threshold,
            mid=p,
            player="p",
            width=0.01,
            published=when(-120),
            expires=when(1),
        )

    pmf = {k: [1] for k in pin["stats"]}
    player = dict(team="h", play=0.8, W4=[0] * 9, pairs=[0] * 9, mass=dict(W4=pmf, pairs=pmf))
    lines = [
        line("x", "pts", 8, 0.6),
        line("y", "pts", 10, 0.32),
        line("z", "fg3m", 3, 0.4),
        dict(line("w", "reb", 1, 0.5), expires=when(0)),
    ]
    parent = dict(
        event=event,
        model="source",
        starts=stamp(tip),
        teams=["h", "a"],
        snapshot="A",
        watermark=1,
        cutoff=when(-90),
        receipt_finished=when(-86),
        finished=when(-80),
        lines=lines,
        players={"p": player},
    )
    with (
        closing(Store(tmp_path / "src.db", "source")) as feed,
        closing(Store(tmp_path / "out.db", "new")) as dest,
    ):
        feed.append(parent)
        ticks = iter([deadline, deadline + timedelta(microseconds=1)])
        assert not issue(feed, dest, s, pin, tables, lambda: next(ticks))
        assert issue(feed, dest, s, pin, tables, lambda: deadline)
        assert not issue(feed, dest, s, pin, tables, lambda: deadline)
        row = dest.latest(event)
        assert [v["key"] for v in row["lines"]] == ["x", "z"]
        assert row["vectors"][0]["tree"][2] == 0
        player = dict(min=25, team_id="h", pts=8, reb=3, ast=2, fg3m=1)
        label = SimpleNamespace(
            event_id=event,
            effective_at=tip,
            available_at=tip + timedelta(hours=13),
            data={"players": {"p": player}},
        )

        def result(hours):
            return grade(
                {event: s}, {event: label}, feed, dest, pin, tables, tip + timedelta(hours=hours)
            )

        assert result(12)["coverage"] == {"pending": [event]}
        assert result(13)["log_loss"]["base"] == pytest.approx(-np.log(0.36))
        assert result(13)["log_loss"]["tree"] == pytest.approx(-np.log(0.36 / 0.84))
        player.update(pts=5, fg3m=3)
        assert result(13)["errors"] and not result(13)["log_loss"]
        player.update(min=0)
        assert result(13)["coverage"] == {"no_minutes": [event]}
        feed.append(dict(parent, finished=when(-20)))
        assert result(13)["coverage"] == {"missed": [event]}
