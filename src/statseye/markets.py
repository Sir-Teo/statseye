"""Provider-independent, exhaustive fixed-odds markets with explicit quote expiry."""

from datetime import datetime
from math import fsum, isfinite


def _decimal_number(value):
    return type(value) in (int, float) and isfinite(value)


def normalize(odds: dict[str, float]) -> dict[str, float]:
    """Proportional margin removal for a single complete market."""
    if (
        not isinstance(odds, dict)
        or len(odds) < 2
        or any(
            not isinstance(side, str)
            or not side.strip()
            or not _decimal_number(price)
            or price <= 1
            for side, price in odds.items()
        )
    ):
        raise ValueError("provide at least two decimal prices above one")
    total = fsum(1 / price for price in odds.values())
    return {side: (1 / price) / total for side, price in odds.items()}


def validate_quote(value: dict, published_at: datetime | None):
    from .core import identifier, instant, stamp

    if published_at is None:
        raise ValueError("quote requires a source timestamp")
    market = identifier(value.get("market"))
    if instant(value.get("expires_at")) <= published_at:
        raise ValueError("expiry must follow publication")
    if set(value) - {"market", "odds", "expires_at", "player_id", "stat", "line"}:
        raise ValueError("unrecognized quote field")
    odds = value.get("odds")
    normalize(odds)
    if market == "player_total":
        identifier(value.get("player_id"))
        identifier(value.get("stat"))
        if set(odds) != {"over", "under"} or "line" not in value:
            raise ValueError("player total requires a line and both over and under")
    if "line" in value and not _decimal_number(value["line"]):
        raise ValueError("invalid market line")
    return {**value, "expires_at": stamp(value["expires_at"])}


def market_rows(snapshot):
    """Expose expired and unverified quotes for diagnostics without a probability."""
    from .core import instant, stamp

    for fact in snapshot.facts:
        if fact.kind != "price_quote":
            continue
        value = fact.data
        state = "active"
        if fact.basis == "estimated":
            state = "unverified"
        elif snapshot.cutoff >= instant(value["expires_at"]):
            state = "expired"
        yield {
            **value,
            "source": fact.source,
            "subject": fact.subject,
            "revision": fact.revision,
            "basis": fact.basis,
            "state": state,
            "published_at": stamp(fact.published_at),
            "available_at": stamp(fact.available_at),
            "age_seconds": (snapshot.cutoff - fact.published_at).total_seconds(),
            "probabilities": normalize(value["odds"]) if state == "active" else None,
        }
