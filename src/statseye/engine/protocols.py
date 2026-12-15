"""The contract between the engine and a model adapter, as typed protocols.

Every adapter is a ``ForecastAdapter``. The other protocols are optional
capabilities. An adapter implements only those its model has, and the
engine asks for a capability before using it. ``INTERFACE`` is the version
of this contract. It changes when a member or a required keyword changes.
"""

from collections.abc import Iterable
from datetime import datetime
from inspect import Parameter, signature
from typing import Protocol, runtime_checkable

from .future import EventKey, Future
from .sports import Checkpoint

INTERFACE = 1


@runtime_checkable
class ForecastAdapter(Protocol):
    """Required of every adapter: an identity and a forecast for one event."""

    name: str
    interface: int
    interventions: frozenset
    """Scenario fields the model can represent."""

    def supports(self, checkpoint: Checkpoint) -> bool: ...

    def forecast(
        self, event: EventKey | str, *, checkpoint, known, state, scenario, at
    ) -> Future: ...


@runtime_checkable
class PregameAdapter(Protocol):
    """Stores decisions the engine can list, such as one per scheduled game."""

    def events(self) -> Iterable[EventKey]: ...

    def decision(self, event: EventKey | str, at: datetime | None = None) -> datetime: ...


@runtime_checkable
class InPlayAdapter(Protocol):
    """Forecasts from moments of play. ``ready`` says when it had something to go on."""

    def checkpoints(self) -> Iterable[Checkpoint]: ...

    def ready(self, checkpoint: Checkpoint, cutoff: datetime) -> bool: ...


@runtime_checkable
class OutcomeProvider(Protocol):
    """Holds released results and can say what was known at a time."""

    def outcome(self, event: EventKey | str, at: datetime | None = None) -> dict | None: ...


@runtime_checkable
class SimulationAdapter(Protocol):
    """Draws whole games. The same seed must return the same draws."""

    def simulate(
        self, event: EventKey | str, *, checkpoint, known, state, scenario, at, draws, seed
    ) -> Future: ...


@runtime_checkable
class LearningAdapter(Protocol):
    """Learns from observations the caller releases. Arguments are the model's own."""

    def learn(self, *observations, **details) -> None: ...


@runtime_checkable
class ActionLearner(Protocol):
    """Learns a game from every version of its actions, dating each figure itself.

    Learning the same actions again must add nothing, so the engine can
    teach it from a ledger. Returns what it learned, empty when nothing.
    """

    def learn_game(self, rules, actions) -> Iterable: ...


CAPABILITIES = {
    "pregame": PregameAdapter,
    "in_play": InPlayAdapter,
    "outcomes": OutcomeProvider,
    "simulation": SimulationAdapter,
    "learning": LearningAdapter,
    "actions": ActionLearner,
}
# Keywords the engine passes. An adapter must accept each by name.
KEYWORDS = {
    "forecast": ("checkpoint", "known", "state", "scenario", "at"),
    "decision": ("at",),
    "outcome": ("at",),
    "simulate": ("checkpoint", "known", "state", "scenario", "at", "draws", "seed"),
}


def capabilities(adapter) -> tuple[str, ...]:
    """The optional capabilities an adapter implements."""
    return tuple(name for name, kind in CAPABILITIES.items() if isinstance(adapter, kind))


def check(adapter) -> tuple[str, ...]:
    """Reject an adapter that does not meet this version of the contract.

    Returns its capabilities. Raises ``TypeError`` naming what is missing.
    """
    label = getattr(adapter, "name", type(adapter).__name__)
    if not isinstance(adapter, ForecastAdapter):
        need = ("name", "interface", "interventions", "supports", "forecast")
        missing = [member for member in need if not hasattr(adapter, member)]
        raise TypeError(f"{label} is not a forecast adapter. Missing: {', '.join(missing)}")
    if adapter.interface != INTERFACE:
        raise TypeError(
            f"{label} declares adapter interface {adapter.interface!r}. "
            f"This engine uses interface {INTERFACE}"
        )
    if not isinstance(adapter.name, str) or not isinstance(adapter.interventions, frozenset):
        raise TypeError(f"{label} needs a text name and a frozenset of interventions")
    for method, keywords in KEYWORDS.items():
        call = getattr(adapter, method, None)
        if call is None:
            continue
        accepted = signature(call).parameters
        if any(p.kind is Parameter.VAR_KEYWORD for p in accepted.values()):
            continue
        missing = [k for k in keywords if k not in accepted]
        if missing:
            raise TypeError(f"{label}.{method} must accept {', '.join(missing)}")
    return capabilities(adapter)


__all__ = [
    "CAPABILITIES",
    "INTERFACE",
    "ActionLearner",
    "ForecastAdapter",
    "InPlayAdapter",
    "LearningAdapter",
    "OutcomeProvider",
    "PregameAdapter",
    "SimulationAdapter",
    "capabilities",
    "check",
]
