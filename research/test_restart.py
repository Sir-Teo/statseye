from collections import Counter, defaultdict
from datetime import UTC, datetime

import numpy as np
import pytest

from research.intermission.execution import outcomes
from research.restart.archive import batches, extract, restart
from research.restart.rotation import Rotation
from research.restart.state import lineup, rotation


def play(t, period=3):
    return dict(wallclock=datetime.fromtimestamp(t, UTC).isoformat(), period=dict(number=period))


def test_restart_is_fixed_at_first_play_and_strict_boundary():
    seq = [play(80, 2), play(210), play(999)]
    assert restart(seq, 0, 120) == (1, 300)
    assert restart(seq[:2], 0, 120) == (1, 300)
    assert restart([play(80, 2), play(209)], 0, 120) == (1, 240)
    assert restart([play(80, 2), play(209, 4)], 0, 120) is None
    assert restart([play(80, 2), {}, play(209)], 0, 120) is None
    assert restart([play(80, 2), play(2821)], 0, 120) is None


def test_batches_cover_every_contract_once_within_limits():
    cuts = np.repeat([0, 36 * 60, 37 * 60, 80 * 60], 101)[::-1]
    groups = list(batches(cuts))
    np.testing.assert_array_equal(np.sort(np.concatenate(groups)), np.arange(len(cuts)))
    assert all(len(g) <= 96 and np.ptp(cuts[g]) <= 36 * 60 for g in groups)


def test_candles_do_not_fill_missing_or_borrow_later_quotes():
    candle = dict(
        end_period_ts=180,
        yes_ask=dict(close=0.6, high=0.7),
        yes_bid=dict(close=0.5, low=0.3),
        volume_fp="2",
    )
    a = extract([candle], 120)
    assert np.isnan(a[0]).all() and np.isnan(a[2:]).all()
    np.testing.assert_allclose(a[1], [0.6, 0.5, 0.7, 0.7, 2])
    for bad in (
        [candle, candle],
        [dict(candle, end_period_ts=181)],
        [dict(candle, volume=-1, volume_fp=-1)],
    ):
        with pytest.raises(ValueError):
            extract(bad, 120)


def test_third_quarter_only_with_assist_and_substitution():
    def event(t, kind, text, *ids):
        return dict(
            period=dict(number=3),
            clock=dict(displayValue=t),
            type=dict(text=kind),
            text=text,
            participants=[dict(athlete=dict(id=k)) for k in ids],
        )

    shot = event("11:20", "three pointer", "A makes 3 (B assists)", "A", "B")
    shot.update(shootingPlay=True, scoringPlay=True, scoreValue=3, pointsAttempted=3)
    sub = event("11:10", "substitution", "C enters the game for A", "C", "A")
    g, s, _ = rotation([shot, sub, event("10:30", "timeout", "")])
    assert s["B"]["ast"] == 1 and s["A"]["pra"] == 3
    assert g.state("A").played == 50 and g.state("C").played == 40 and g.state("B").played == 90
    assert g.state("D").active is None
    with pytest.raises(ValueError):
        rotation([shot, play(10, 4)])


def test_outside_and_visible_players_take_capacity_before_unknowns():
    g = Rotation()
    g.advance(20)
    ids = {i: str(i) for i in range(6)}
    d = {k: np.ones(6) for k in ("first", "minutes", "finish", "prior_minutes", "foul")}
    for i in range(3):
        g.observe(ids[i], "touch")
    g.observe(ids[3], "exit")

    def calc(outside):
        return dict(lineup(d, list(ids), ids, g, defaultdict(Counter), outside))

    rows = calc(1)
    assert rows[0][8] == pytest.approx(1) and rows[3][8] == 0 and 0 < rows[4][8] < 0.5
    assert calc(2)[4][8] == 0 and calc(3)[4][-2] == 1


def test_paper_ignores_unmatched_volume_or_a_later_period():
    d = dict(
        cut=np.full(4, 120),
        after=np.array([180, 310, 310, 310]),
        paid=np.ones(4),
        actual=np.ones(4),
        first=np.ones(4, bool),
        event=np.arange(4),
    )
    bars = np.full((4, 9, 5), np.nan)
    bars[:, 3, 0] = 0.55
    bars[:, 4, 0] = [0.4, 0.4, 0.6, 0.5]
    bars[:, 4, 2] = 0.6
    bars[:, 4, 4] = [1, 0, 2, 2]
    r, pnl = outcomes(d, bars, np.ones(4, bool), np.zeros(4, int), 1)
    np.testing.assert_allclose(pnl, [0, 0, 0, 0.48])
    assert r["late"] == r["no_volume"] == r["worse"] == 1
    assert r["worst"]["matches"] == 0


def test_neighbor_forecast_keeps_unquoted_rows_and_downweights_wide_quotes():
    from research.restart.anchors import adjust

    prior = np.full((3, 4), 0.25)
    r = np.array([0, 1])
    k = np.array([2, 2])
    pred = adjust(prior, r, k, np.array([[0.71, 0.31], [0.85, 0.45]]))
    for p in pred.values():
        np.testing.assert_array_equal(p[2], prior[2])
        np.testing.assert_allclose(p.sum(1), 1)
    a, b = pred["precision"][:2, 2:].sum(1)
    assert 0.5 < b < a < 0.7
    np.testing.assert_allclose(pred["mid"][:2, 2:].sum(1), 0.698)


def test_delayed_bar_cannot_change_the_decision():
    from research.restart.prices import issue

    d = {}
    table = np.zeros((1, 15, 5))
    table[0, 9, :2] = [0.46, 0.55]
    bars = issue(d, np.array([120]), table, 9)
    assert d["cut"][0] == 660
    assert d["market"][0] == pytest.approx(0.455)
    table[:, 10:] = np.nan
    newer = {}
    changed = issue(newer, np.array([120]), table, 9)
    np.testing.assert_equal(newer, d)
    np.testing.assert_array_equal(bars[:, 3], changed[:, 3])
