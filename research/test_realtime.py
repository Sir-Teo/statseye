import json

import numpy as np
import pytest
from scipy.special import expit

from research.arena.data import checksum
from research.realtime import acquire, archive, grade, model, previous, timing


def play(second=1, kind="Made Shot", made=True):
    return dict(
        id=str(second),
        type=dict(text=kind),
        period=dict(number=4),
        clock=dict(displayValue="1:20.1"),
        homeScore=92,
        awayScore=91,
        team=dict(id="x"),
        scoringPlay=made,
        shootingPlay="Shot" in kind,
        wallclock=f"1970-01-01T00:00:{second:02}Z" if second is not None else None,
    )


def test_clock_visibility_and_first_missing_timestamp():
    seq = [play(t) for t in [1, 10, 5, None, 20]]
    states, n = archive.timeline(seq, {"x": 1}, {"1": 0.5})
    assert n == 1
    assert archive.observe(states, 15, 5) == (0, 80.1, 1, 1, 0.5, 14)
    assert archive.observe(states, 16, 5)[0] == 2
    assert archive.observe(states, 65, 0)[0] == 2
    assert archive.observe(states, 66, 0) is None
    assert archive.observe(archive.timeline([], {}, {})[0], 10, 0) is None
    for period, clock in [(3, "1:30"), (4, "0.0"), (5, "2:00")]:
        v = play()
        v["period"]["number"] = period
        v["clock"]["displayValue"] = clock
        assert archive.observe(archive.timeline([v], {}, {})[0], 10, 0) is None
    with pytest.raises(ValueError):
        archive.timeline([dict(play(), wallclock="2026-01-01T00:00:00")], {}, {})


@pytest.mark.parametrize("label", ["2:60", "12:01", "nan", "0:-1", "1:2:3", ""])
def test_rejects_bad_clock(label):
    with pytest.raises(ValueError):
        archive.seconds(label)


def test_possession_is_uncertain_when_unresolved():
    for kind, made, expected in [
        ("Free Throw 1 of 2", True, 0),
        ("Free Throw 2 of 2", True, 1),
        ("Free Throw 2 of 2", False, 0),
        ("Defensive Rebound", False, -1),
        ("Jump Ball", False, 0),
        ("Turnover", False, 1),
        ("Shot", False, 0),
        ("Timeout", False, -1),
    ]:
        assert archive.previous(play(1, kind, made), {"x": 1}, -1) == expected


def test_opposite_team_and_per_game_training_weight():
    m = np.array([-4, -3, 0, 1, 2, 6])[:, None]
    t = np.array([5, 15, 45, 120])
    x = model.features(m, t, 1, -3)
    np.testing.assert_allclose(x, -model.features(-m, t, -1, 3))
    np.testing.assert_allclose(model.normal(m, t) + model.normal(-m, t), 1)
    y = np.array([0, 0, 1, 0, 1, 1])
    beta = model.fit(x, y)
    np.testing.assert_allclose(model.fit(x.repeat(2, axis=1), y), beta, atol=1e-10)
    assert np.all(expit(x @ beta) > 0)
    with pytest.raises(ValueError):
        model.features(m, 121, 0, 0)


def test_execution_checks_delay_volume_and_original_side():
    n = 6
    book = np.full((n, 6, 2, 3), np.nan)
    book[:, 0, 0] = [0.51, 0.5, 100]
    book[:, 1, 0] = [0.50, 0.51, 1]
    book[1, 1, 0] = [0.50, 0.51, 0]
    book[2, 1, 0] = [0.52, 0.49, 2]
    book[3, 1, 0] = [np.nan, np.nan, 1]
    book[5, 1, 0] = [0.52, 0.49, 1]
    q = dict(
        index=np.arange(n),
        minute=np.zeros(n, int),
        book=book,
        paid=np.ones(n, int),
        open1=np.array([1, 1, 1, 1, 0, 1]),
        open3=np.ones(n),
        open5=np.ones(n),
    )
    out = grade.execution(q, np.arange(n), np.array([0.55] * 5 + [0.43]))
    v = out["1"]
    assert v["signals"] == 6 and v["matches"] == 2 and v["yes"] == 1
    assert all(v[k] == 1 for k in ("inactive_or_late", "missing", "worse", "no_volume"))
    assert v["net"] == pytest.approx(-0.03)
    assert v["without_best"] == pytest.approx(-0.51)
    assert out["3"]["matches"] == out["5"]["matches"] == 0
    with pytest.raises(ValueError, match="repeat game"):
        grade.execution(q, np.array([1, 1]), np.array([0.6, 0.6]))
    np.testing.assert_allclose(grade.revise(np.array([0, 1]), 0.5, 1), [0.42, 0.58])


def test_pinned_designs_and_no_promotion_without_support():
    for k, pin in [
        ("plan", acquire.DESIGN),
        ("method", archive.METHOD),
        ("previous", previous.PLAN),
        ("timing", timing.PLAN),
    ]:
        assert checksum(acquire.HERE / (k + ".md")) == pin
    for prefix in ("", "previous_"):
        path = acquire.HERE / (prefix + "grade.json")
        r = json.loads(path.read_text())["results"]["5_120"]["panels"]
        for name in ("book", "tight"):
            for k, passed in r[name]["passed"].items():
                if passed:
                    assert all(v["without_best"] > 0 for v in r[name]["execution"][k].values())


def test_receipt_timing_and_revision_audit(tmp_path):
    from research.realtime import receipt

    rows = {"123": dict(home="BOS", away="PHI", markets=["ABC"], tip=0)}
    assert receipt.active(rows, 5399) == receipt.active(rows, 14400) == {}
    assert receipt.active(rows, 5400) == rows
    db = receipt.connect(tmp_path / "test.sqlite")
    header = dict(
        id="123",
        competitions=[
            dict(
                competitors=[
                    dict(homeAway=k, team=dict(abbreviation=rows["123"][k]))
                    for k in ("home", "away")
                ]
            )
        ],
    )

    def append(key, payload, t):
        return receipt.capture(
            db, key, "local", lambda _: (json.dumps(payload).encode(), t, None), lambda: t - 1
        )

    prices = dict(
        markets=[
            dict(
                ticker="ABC",
                status="active",
                yes_ask_dollars=".51",
                no_ask_dollars=".5",
                yes_bid_size_fp="1",
                yes_ask_size_fp="1",
            )
        ]
    )
    assert append("prices", prices, 5) is None
    assert append("123", dict(header=header, plays=[play(1)]), 5) is None
    assert append("123", dict(header=header, plays=[play(1), play(6)]), 11) is None
    assert (
        append("123", dict(header=header, plays=[play(1), dict(play(6), homeScore=95)]), 66) is None
    )
    assert append("prices", prices, 67) is None
    assert append("123", {}, 70)
    out = receipt.audit(db, rows)
    assert out == dict(
        errors=1,
        new_plays=1,
        negative=0,
        snapshots=3,
        price_batches=2,
        matched_home=1,
        revisions=1,
        age_p50_p90=[5.0, 5.0],
    )
    db.execute("UPDATE receipts SET sha='wrong' WHERE id=2")
    with pytest.raises(ValueError, match="changed receipt"):
        receipt.audit(db, rows)
    db.close()


def test_price_stress_surrenders_improvement_and_skips_unknown_extrema():
    from research.realtime.stress import sensitivity

    r = sensitivity(
        np.array([1, 0, 0]),
        np.array([0.6, 0.4, 0.4]),
        np.array([0.5, 0.3, 0.3]),
        np.array([0.55, 0.45, np.nan]),
    )
    assert r["worst"]["matches"] == 1 and r["missing"] == 1
    assert r["worst"]["net"] == pytest.approx(0.43)
    assert r["improvement"] == pytest.approx(0.30)
    assert r["limit"]["net"] < r["close"]["net"]
