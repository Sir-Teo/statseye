"""F1 quote windows, time splits and subset isolation."""

import json

import numpy as np

from research.arena.data import checksum
from research.race.evaluate import COMMON, EXTRA
from research.tight.analysis import PLAN, designs, fit, fresh_cent
from research.tight.features import ladder, motion
from research.tight.fetch import HERE
from research.tight.live import slices


def bar(t, b=0.395, a=0.405):
    return dict(
        end_period_ts=t,
        yes_bid=dict(close_dollars=b),
        yes_ask=dict(close_dollars=a),
        volume_fp="2",
        open_interest_fp="3",
    )


def test_window_future_poison():
    xs = [bar(40, 0.1, 0.12), bar(3380, 0.52, 0.54), bar(3500, 0.51, 0.53), bar(4000)]
    a = motion(xs, 4000, 0.4)
    np.testing.assert_allclose(a[:3], [0.29, -0.13, -0.06])
    bad = bar(4001, 0.97, 0.99)
    bad["volume_fp"] = "never parse"
    np.testing.assert_equal(a, motion([bad, *xs[::-1]], 4000, 0.4))
    assert motion([bar(4000)], 4000, 0.4)[0] == 0


def test_cutoffs():
    w = np.array([0.01, 0.01000000000001, 0.0101, 0.01])
    age = np.array([120, 0, 60, 121])
    assert fresh_cent(w, age).tolist() == [True, True, False, False]


def test_hidden_labels_and_control():
    rng = np.random.default_rng(11)
    n = 110
    d = dict(
        cut=np.arange(n) * 43200,
        stat=np.full(n, "pts"),
        y=rng.integers(2, size=n),
        midpoint=rng.uniform(0.1, 0.9, n),
        opportunity=rng.uniform(0.1, 0.9, n),
        width=np.full(n, 0.01),
        age=np.zeros(n),
    )
    x = designs(d, np.zeros((n, 8)), np.zeros((n, 4)))
    z = designs(dict(d, opportunity=np.zeros(n)), np.zeros((n, 8)), np.zeros((n, 4)))
    for k in ("price", "motion", "ladder"):
        np.testing.assert_equal(x[k], z[k])
    p, folds = fit(d, x)
    start = folds[0]["start"]
    future = d["cut"] + 45000 > start
    d["y"][future] = 1 - d["y"][future]
    altered, _ = fit(d, x)
    first = d["cut"] < start + 604800
    for k in p:
        np.testing.assert_equal(p[k][first], altered[k][first])


def test_ladder_other_players_and_stale_data(tmp_path, monkeypatch):
    from research.tight import features

    monkeypatch.setattr(features, "D1", tmp_path)
    d = dict(event=["game"], pid=["pid"], stat=["pts"], threshold=[10], cut=[1000], midpoint=[0.6])

    def record(rows):
        path = tmp_path / "quotes.json"
        path.write_text(json.dumps(rows))
        (tmp_path / "archive.json").write_text(json.dumps(dict(quotes=checksum(path))))
        return ladder(d)

    below = ["game", "pid", "pts", 5, "L", 1000, 0.79, 0.81, 0]
    above = ["game", "pid", "pts", 15, "R", 1000, 0.19, 0.21, 0]
    assert record([below, above])[0, 0] < 0
    for j, value in [(1, "other"), (5, 1001), (8, 121)]:
        wrong = above.copy()
        wrong[j] = value
        assert record([below, wrong])[0, 0] == 0


def test_independent_live_slices():
    c = dict(
        dict.fromkeys(COMMON + EXTRA, 0.5),
        event="game",
        y=1,
        width=0.01,
        age=120,
        starts="2026-12-13T20:00:00Z",
    )
    r = slices([c, dict(c, age=121), dict(c, mid=0.56), dict(c, width=0.03)])
    assert [r[k]["n"] for k in ("all", "one_cent", "fresh_cent", "balanced")] == [4, 3, 2, 1]


def test_protocol():
    assert checksum(HERE / "plan.md") == PLAN


def test_f2_proxy_release_and_bound():
    from research.tight.movement import designs as make_x
    from research.tight.movement import predict_price, train

    t = np.arange(80) * 3600
    q = np.linspace(0.08, 0.90, len(t))
    x = make_x(q, q[::-1], np.full(len(t), 0.01), np.zeros(len(t)))
    y = (q > 0.4).astype(float)
    valid = np.ones(len(q), bool)
    future = q.copy()
    boundary = 200000
    first = train(x, q, y, t, future, valid, boundary)
    poison = t + 45000 > boundary
    y[poison] = 1 - y[poison]
    future[poison] = np.nan
    assert train(x, q, y, t, future, valid, boundary) == first
    assert first["last_release"] <= boundary
    np.testing.assert_allclose(predict_price([1.0, 0], q, q[:, None]), q + 0.02)


def test_same_ticker_for_later_price():
    from types import SimpleNamespace as Obj

    from research.tight.live import tracking
    from statseye.core import instant
    from statseye.exchange import EXCHANGE

    start = instant("2026-12-13T18:30:00Z")
    later = instant("2026-12-13T18:55:00Z")
    tip = "2026-12-13T19:00:00Z"
    schedule = Obj(data=dict(starts_at=tip, status="scheduled"))
    book = dict(
        expires_at=tip,
        stat="pts",
        quotes={"a": ["p", 15.5, 0.65, 0.36], "b": ["p", 16.5, 0.5, 0.51]},
    )

    class View:
        scope = "nba"

        def view(self, scope, watermark):
            return self

        def snapshot(self, event, cut, inputs_only):
            f = Obj(source=EXCHANGE, kind="player_book", data=book, published_at=cut)
            return Obj(facts=[f], to_dict=lambda: dict(snapshot_id="hash"))

    class Store:
        def select(self, event, tip, cut):
            line = dict.fromkeys(
                ("mid", "price", "informed", "width_model", "bounded", "independent"), 0.5
            )
            line.update(
                kind="prop", player="p", key="a", line=15.5, stat="pts", expires=tip, width=0.01
            )
            return dict(
                snapshot="hash",
                teams=["h", "a"],
                watermark=1,
                event=event,
                cutoff=cut,
                lines=[line],
            )

    view = View()
    view.ledger = view

    def run(at):
        return tracking(view, Store(), {"event": schedule}, at)

    assert run(start)["matched"] == 0
    assert np.isclose(run(later)["mse"]["mid"], 0.145**2)
    del book["quotes"]["a"]
    assert run(later)["matched"] == 0


def test_research_report_identity():
    report = json.loads((HERE / "results.json").read_text())
    assert report["plan"] == PLAN
    main = report["players"]["slices"]["fresh_cent"]
    assert main["n"] == 5209 and main["games"] == 160
    assert all(v >= main["brier"]["midpoint"] for v in main["brier"].values())
    f2 = json.loads((HERE / "movement.json").read_text())
    assert f2["results"]["main"]["tracking"]["n"] == 4338
    assert all(v["last_release"] <= v["start"] for v in f2["folds"])
