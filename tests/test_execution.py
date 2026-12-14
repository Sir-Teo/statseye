from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta

import pytest

from statseye.execution import Offers, PaperCosts

T = datetime(2026, 12, 14, tzinfo=UTC)
LAG = timedelta(minutes=1)
Q = Offers("league/game/participant/strike", T, 0.51, 0.50)
KEY = Q.contract


def test_cost_rounding_edge_boundary_and_abstention():
    c = PaperCosts()
    assert c.debit(0.51) == 0.53
    assert c.debit(0.10) == 0.11
    assert PaperCosts(ticks=10000).debit(0.51) == 0.5275
    assert Q.midpoint == pytest.approx(0.505)
    assert c.decide(Q, 0.5399, at=T) is None
    assert c.decide(Q, 0.4701, at=T) is None
    yes = c.decide(Q, 0.54, at=T)
    assert yes.yes and yes.limit == 0.51 and yes.edge == pytest.approx(0.01)
    no = c.decide(Q, 0.47, at=T)
    assert not no.yes and no.limit == 0.5 and no.edge == pytest.approx(0.01)
    with pytest.raises(FrozenInstanceError):
        no.estimate = 0.99


def test_quote_age_and_exact_later_time():
    c = PaperCosts()
    with pytest.raises(ValueError, match="future"):
        c.decide(Q, 0.8, at=T - LAG)
    assert c.decide(Q, 0.8, at=T + LAG) is None
    d = c.decide(Q, 0.8, at=T + LAG, max_age=LAG)
    for q in (Q, Offers("other", T + LAG * 2, 0.5, 0.5), Offers(KEY, T + LAG, 0.5, 0.5)):
        with pytest.raises(ValueError):
            d.observe(LAG, q)
    with pytest.raises(ValueError):
        d.observe(LAG * 0, None)
    assert d.observe(LAG, None).status == "missing"
    assert d.observe(LAG, Offers(KEY, T + 2 * LAG, 0.52, 0.49, 10)).status == "worse"


def test_volume_gate_and_fractional_payout():
    d = PaperCosts().decide(Q, 0.12, at=T)
    for volume in [None, 0, 0.1]:
        later = Offers(KEY, T + LAG, 0.55, 0.46, volume)
        row = d.observe(LAG, later)
        assert row.status == "inactive"
        assert row.net(KEY, 0, available_at=T + 2 * LAG) is None
        assert d.observe(LAG, later, minimum_volume=0).status == "matched"
    matched = d.observe(LAG, Offers(KEY, T + LAG, 0.55, 0.46, 1))
    assert matched.status == "matched"
    assert matched.net(KEY, 0.4, available_at=T + LAG) == pytest.approx(0.12)
    for k, p, t in [(KEY, 0.4, T), ("different", 0.4, T + LAG), (KEY, 2, T + LAG)]:
        with pytest.raises(ValueError):
            matched.net(k, p, available_at=t)


@pytest.mark.parametrize(
    "yes,no,volume",
    [
        (0, 0.99, 1),
        (0.6, 0.01, 3),
        (0.9, 1, 0),
        (0.5, 0.6, -1),
        (0.5, 0.5, float("nan")),
        (0.5, None, None),
        (True, 0.5, 0.2),
    ],
)
def test_invalid_prices(yes, no, volume):
    with pytest.raises(ValueError):
        Offers(KEY, T, yes, no, volume)


@pytest.mark.parametrize(
    "params", [dict(ticks=0), dict(ticks=True), dict(rate=float("inf")), dict(minimum_edge=-1)]
)
def test_invalid_costs(params):
    with pytest.raises(ValueError):
        PaperCosts(**params)
