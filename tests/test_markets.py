import pytest
from conftest import MIN, S, T, fact

from statseye.core import stamp
from statseye.markets import market_rows, normalize


def quote(**fields):
    return {
        "market": "winner",
        "odds": {"a": 2, "b": 3, "draw": 4},
        "expires_at": stamp(T + 15 * MIN),
        **fields,
    }


def test_price_release_expiry_and_cancellation(ledger):
    def row(i, **kw):
        return fact(i, kind="price_quote", subject="main", **kw)

    ledger.append(
        [
            row(4, value=quote(), published_at=T),
            row(
                18,
                value=quote(expires_at=stamp(T + 40 * MIN)),
                published_at=T + 12 * MIN,
                revision=2,
            ),
            row(20, value=None, withdrawn=True, revision=3),
        ]
    )

    def prices(t):
        return list(market_rows(ledger.view(S).snapshot("game", T + t * MIN)))

    assert prices(3) == []
    active = prices(4)[0]
    assert active["age_seconds"] == 240 and active["state"] == "active"
    assert sum(active["probabilities"].values()) == pytest.approx(1)
    assert prices(15)[0]["state"] == "expired"
    assert prices(17)[0]["probabilities"] is None
    assert prices(18)[0]["revision"] == 2
    assert prices(20) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"odds": {"x": 1.01}},
        {"odds": {"a": 2, "b": 1}},
        {"odds": {"a": True, "b": 2}},
        {"extra": "no"},
        {"expires_at": stamp(T)},
        {"line": float("nan")},
        {"market": "player_total", "player_id": "p", "stat": "pts", "line": 10},
    ],
)
def test_bad_quotes(fields):
    with pytest.raises(ValueError):
        fact(kind="price_quote", published_at=T, value=quote(**fields))


def test_no_source_clock_or_unverified_quote(ledger):
    assert normalize({"over": 1.5, "under": 3}) == pytest.approx({"over": 2 / 3, "under": 1 / 3})
    with pytest.raises(ValueError, match="source timestamp"):
        fact(kind="price_quote", value=quote())
    ledger.append(
        [fact(kind="price_quote", value=quote(), published_at=T, ready_at=T, basis="estimated")]
    )
    [item] = market_rows(ledger.view(S, mode="historical").snapshot("game", T))
    assert item["state"] == "unverified" and item["probabilities"] is None
