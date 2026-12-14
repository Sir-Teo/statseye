import numpy as np
import pytest

from research.arena.data import checksum
from research.intermission import archive, execution, market, model, plays


def play(kind, sec, ids=(), period=2, clock="1:00", **kw):
    return (
        dict(
            type=dict(text=kind),
            text="",
            wallclock=f"1970-01-01T00:00:{sec:02}Z",
            period=dict(number=period),
            clock=dict(displayValue=clock),
            team=dict(id="a"),
            participants=[dict(athlete=dict(id=i)) for i in ids],
        )
        | kw
    )


def test_marker_waits_on_regression_and_excludes_exact_endpoint():
    p = [play("Timeout", 55), play("End Period", 45), play("Made Shot", 57, period=3)]
    assert archive.marker(p) == (1, 240)
    assert archive.marker(p[:2]) == archive.marker(p)
    assert archive.marker([dict(p[0], wallclock=None), p[1]]) is None
    assert archive.marker([p[2], p[1]]) is None


def test_substitution_minutes_and_clock_issues():
    assert plays.exposure([(100, 0), (200, -1), (600, 1)]) == (320, 1, 1, 0)
    assert plays.exposure([(420, 1), (520, 0)]) == (300, 0, 1, 0)
    assert plays.exposure([]) == (0, 0, 0, 0)
    assert plays.exposure([(101, 1), (99, -1)])[-1] == 1
    assert plays.exposure([(100, 1), (200, 1)])[-1] == 1


def test_prefix_does_not_credit_future_or_double_count_turnovers():
    rows = [
        play("Substitution", 10, ["u", "v"], clock="5:00", text="U enters the game for V"),
        play(
            "Made Shot",
            14,
            ["u", "w"],
            scoringPlay=True,
            shootingPlay=True,
            scoreValue=3,
            pointsAttempted=3,
            text="U makes jumper (W assists)",
        ),
        play("Offensive Foul", 15, ["u"]),
        play("Offensive Foul Turnover", 16, ["u"]),
        play("Defensive Rebound", 17, ["w"]),
        play("Free Throw - 1 of 1", 19, ["w"], shootingPlay=True, scoringPlay=True, scoreValue=1),
        play("End Period", 25),
        play("Defensive Rebound", 29, ["u"], period=3),
    ]
    a, _, _ = plays.prefix(rows, 6)
    assert a["u"]["minutes"] == 5 and a["v"]["minutes"] == 7
    assert a["u"]["pts"] == 3 and a["u"]["fg3m"] == 1 and a["u"]["fga"] == 1 and a["u"]["foul"] == 1
    assert a["u"]["reb"] == 0 and a["w"]["ast"] == 1 and a["w"]["pra"] == 3
    assert a["w"]["fga"] == 0 and a["w"]["fta"] == 1
    assert plays.prefix(rows[:7], 6)[0] == a


def test_preferred_ticker_stays_fixed_under_label_changes():
    d = dict(
        participant=np.array([0, 0, 0, 1]),
        stat=np.array(["pts", "pts", "reb", "reb"]),
        ticker=np.array(["Y", "B", "C", "Z"]),
    )
    scores = np.array([1, 1, 2, 1.0])
    for paid in (np.zeros(4), np.ones(4)):
        sub = dict(d, paid=paid)
        np.testing.assert_array_equal(market.choose(sub, np.ones(4, bool), scores), [0, 1, 1, 1])
        np.testing.assert_array_equal(
            market.choose(sub, np.ones(4, bool), scores, player=True), [0, 1, 0, 1]
        )
    assert not market.choose(d, np.zeros(4, bool), scores).any()


def test_no_hindsight_on_delayed_matches_and_best_game_is_grouped():
    d = dict(
        event=np.array(["a", "a", "b", "c", "d", "e"]),
        cut=np.zeros(6),
        after=np.array([500, 500, 500, 500, 60, 500]),
        actual=np.ones(6),
        paid=np.array([1.0, 1, 0, 1, 1, 1]),
        first=np.array([True] * 3 + [False] * 3),
    )
    bars = np.full((6, 9, 5), np.nan)
    bars[:, 3] = [0.51, 0.50, 0.51, 0.5, 7]
    bars[:, 4] = [0.50, 0.51, 0.51, 0.52, 1]
    bars[3, 4, 4] = 0
    bars[5, 4, 0] = 0.55
    bars[1, 4, 2] = 0.53
    r, pnl = execution.outcomes(d, bars, np.ones(6, bool), np.zeros(6, int), 1)
    assert r["signals"] == 6 and r["no_volume"] == r["late"] == r["worse"] == 1
    assert r["close"]["matches"] == 3 and r["worst"]["matches"] == 2
    assert r["close"]["without_best"] == pytest.approx(-0.52)
    assert pnl.sum() == pytest.approx(0.44)
    assert r["limit"]["net"] == pytest.approx(0.41)


def test_immutable_protocols_and_clock_grid():
    for name, pin in (
        ("plan", archive.PLAN),
        ("identity", plays.IDENTITY),
        ("method", model.METHOD),
    ):
        assert checksum(archive.HERE / (name + ".md")) == pin
    at = np.r_[0, 60 * np.arange(1, 402), np.full(100, 90 * 60)]
    parts = list(archive.batches(at))
    assert np.array_equal(np.sort(np.concatenate(parts)), np.flatnonzero(at))
    assert all(len(ix) <= 88 and np.ptp(at[ix]) <= 36 * 60 for ix in parts)
    with pytest.raises(ValueError):
        archive.extract([dict(end_period_ts=11)], 10)


def test_observed_half_and_offers_never_carry_over_failures_or_restart():
    from research.intermission import receipts as rr

    assert rr.active({"tip": 0}, 2700) and not rr.active({"tip": 0}, 6000)
    p = {"plays": [play("End Period", 50)]}
    later = {"plays": [*p["plays"], play("Shot", 55, period=3)]}

    def book(yes):
        return dict(
            markets=[
                dict(
                    status="active",
                    ticker="x",
                    yes_bid_size_fp=1,
                    yes_ask_size_fp=1,
                    yes_ask_dollars=yes,
                    no_ask_dollars=1.01 - yes,
                )
            ]
        )

    plays = [(56, p), (225, p), (299, p), (412, later)]
    prices = [(232, book(0.55)), (283, book(0.58)), (411, book(0.5))]
    result = rr.assess(plays, prices)
    assert result["cut"] == 240 and result["clock_difference"] == 60 and result["lag"] == 6
    assert result["tight"] == 1 and result["delays"] == {
        "1": dict(common=1, yes=0, no=1),
        "3": None,
        "5": None,
    }
    assert rr.assess(plays, [(232, book(0.55)), (235, None)])["state"] == "missing at decision"
    assert rr.assess([(56, later)], prices)["state"] == "already resumed"
    assert rr.snapshot(prices, 232) is None and rr.snapshot(prices, 278) is None
    assert rr.snapshot(prices, 277) == book(0.55)


def test_offline_tail_lookup_and_followup_groups():
    from research.intermission.explorer import tails
    from research.intermission.increment import slices

    assert tails(np.array([[0.5, 0.25, 0.25, 0], [1, 0, 0, 0]])) == [[5000, 2500], []]
    bars = np.full((3, 9, 5), np.nan)
    bars[:2, 2, :2] = [[0.51, 0.49], [0.52, 0.48]]
    bars[:2, 3, 4] = [0, 1]
    d = dict(
        market=np.full(3, 0.51), participant=np.array([0, 0, 1]), ticker=np.array(["Z", "A", "B"])
    )
    s = slices(d, bars)
    for groups in [("trade", "quiet", "unknown"), ("same", "moved", "missing")]:
        np.testing.assert_array_equal(sum(s[k].astype(int) for k in groups), np.ones(3))
    np.testing.assert_array_equal(s["player"], [0, 1, 1])


def test_receipt_round_trip_from_sqlite_and_integrity_check(tmp_path):
    import json

    from research.intermission import receipts as rr

    rows = {"espn": dict(tip=-2700, markets=["KXNBAGAME-26DEC14TORCHA-TOR"])}
    endpoint = rr.url(rows["espn"])
    db = rr.source.connect(tmp_path / "test.sqlite")
    try:
        for key, t, body in [
            ("espn", 56, dict(header=dict(id="espn"), plays=[play("End Period", 50)])),
            ("espn", 211, dict(header=dict(id="espn"), plays=[play("End Period", 50)])),
            (
                "prices",
                228,
                dict(
                    markets=[
                        dict(
                            event_ticker="KXNBAPTS-26DEC14TORCHA",
                            ticker="a",
                            status="active",
                            yes_ask_dollars="0.5",
                            no_ask_dollars="0.51",
                            yes_bid_size_fp="1",
                            yes_ask_size_fp="2",
                        )
                    ]
                ),
            ),
        ]:

            def request(url, body=body, t=t):
                return json.dumps(body).encode(), t, None

            assert (
                rr.source.capture(
                    db,
                    key,
                    endpoint if key == "prices" else "test",
                    request=request,
                    clock=lambda t=t: t - 1,
                )
                is None
            )
        with db:
            result = rr.audit(db, rows)
        assert result["errors"] == 0 and result["rows"]["espn"]["tight"] == 1
        with db:
            db.execute("UPDATE receipts SET sha='bad' WHERE id=1")
        with pytest.raises(ValueError, match="integrity"):
            rr.audit(db, rows)
    finally:
        db.close()
