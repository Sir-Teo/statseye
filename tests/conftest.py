from datetime import UTC, datetime, timedelta

import pytest

from statseye import Fact, Ledger, Scope

S = Scope("basketball", "nba", "2026")
T = datetime(2025, 12, 1, 12, tzinfo=UTC)
MIN = timedelta(minutes=1)


def fact(minute=0, **kw):
    attrs = dict(
        scope=S,
        event_id="game",
        source="official",
        kind="status",
        revision=1,
        value={"player": "ready"},
        received_at=T + minute * MIN,
    )
    return Fact(**(attrs | kw))


def schedule(start=60, at=0, revision=1, **kw):
    return fact(
        at,
        kind="schedule",
        revision=revision,
        value={"starts_at": (T + start * MIN).isoformat(), "status": "scheduled"},
        **kw,
    )


@pytest.fixture
def ledger(tmp_path):
    with Ledger(tmp_path / "data.sqlite") as db:
        yield db
