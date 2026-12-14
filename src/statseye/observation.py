"""Online binary forecasts for events that require a shared observation first."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from .backoff import Backoff
from .core import identifier, instant


@dataclass(frozen=True, slots=True)
class ObservationForecast:
    """Probabilities from the global through the most specific grouping."""

    coverage: tuple[float, ...]
    conditional: tuple[float, ...]
    direct: tuple[float, ...]

    @property
    def joint(self) -> float:
        return self.coverage[-1] * self.conditional[-1]


def _path(value):
    if not isinstance(value, (list, tuple)):
        raise ValueError("expected a path of group names")
    return tuple(identifier(k) for k in value)


class ObservationModel:
    """Predict a shared observation and a nested event given that observation.

    Call observe once per group in availability order. A group can be
    a roster release containing many players or a book with many prices.
    A missing group is one coverage failure and a direct failure for each
    question. It supplies no labels to the conditional model. A received
    group must give an explicit boolean outcome for each question.
    """

    def __init__(self, *, strength=30.0, prior=1.0):
        self._coverage, self._conditional, self._direct = (
            Backoff(("no", "yes"), strength=strength, prior=prior) for _ in range(3)
        )

    def forecast(self, group, context, *, at: datetime) -> ObservationForecast:
        def probabilities(model, path):
            return tuple(v[1] for v in model.forecast(path, at=at))

        return ObservationForecast(
            probabilities(self._coverage, group),
            probabilities(self._conditional, context),
            probabilities(self._direct, context),
        )

    def observe(
        self,
        group: Sequence[str],
        questions,
        *,
        observed: bool,
        issued_at: datetime,
        available_at: datetime,
    ):
        start, end = instant(issued_at), instant(available_at)
        group = _path(group)
        rows = [(_path(path), value) for path, value in questions]
        if (
            type(observed) is not bool
            or not rows
            or any(type(value) is not bool if observed else value is not None for _, value in rows)
        ):
            raise ValueError("inconsistent group outcomes")

        # Validate every path and label before the first count changes.
        # Coverage advances on every update and has the latest release clock.
        def update(model, path, value):
            model.observe(path, "yes" if value else "no", issued_at=start, available_at=end)

        update(self._coverage, group, observed)
        for path, value in rows:
            if observed:
                update(self._conditional, path, value)
            update(self._direct, path, observed and value)
