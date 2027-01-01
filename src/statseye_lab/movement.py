"""Online features for two-sided markets, including markets with a draw."""

from datetime import timedelta
from math import isfinite

from statseye.core import identifier, instant
from statseye.online import _probabilities


def _pair(first, second):
    if identifier(first) == identifier(second):
        raise ValueError("expected two distinct competitors")


class Movement:
    """Decayed, signed changes in market expectation per competitor.

    Use a separate instance per competition and market. Supply one settled
    pair per event, in availability order, after any embargo. On correction
    rebuild from the revised stream. The caller owns event deduplication.
    The first competitor corresponds to the last probability, the second to
    the first probability. An optional middle class is a draw.
    """

    def __init__(self, *, half_life=timedelta(days=120), prior=4.0):
        if not isinstance(half_life, timedelta) or half_life <= timedelta(0):
            raise ValueError("expected a positive half-life")
        if type(prior) not in (float, int) or not isfinite(prior) or prior <= 0:
            raise ValueError("expected positive prior weight")
        self._half = half_life
        self._prior = prior
        self._through = None
        self._values = {}
        self._classes = None

    def _read(self, participant, at):
        if self._through is not None and at < self._through:
            raise ValueError("history includes feedback after requested cutoff")
        previous, n, total = self._values.get(participant, (at, 0.0, 0.0))
        weight = 2 ** ((previous - at) / self._half)
        return n * weight, total * weight

    def observe(self, first, second, early, close, *, started_at, available_at):
        _pair(first, second)
        start, at = instant(started_at), instant(available_at)
        if at < start:
            raise ValueError("feedback before event")
        if not isinstance(early, (tuple, list)) or len(early) not in (2, 3):
            raise ValueError("expected binary or three-way opening probabilities")
        nclass = len(early)
        if self._classes is not None and nclass != self._classes:
            raise ValueError("inconsistent market classes")
        p = _probabilities(early, nclass)
        q = _probabilities(close, nclass)
        if q is None:
            raise ValueError("missing closing probabilities")
        move = (q[-1] - q[0]) - (p[-1] - p[0])
        # Decay from the event, even when an older result arrives late.
        weight = 2 ** ((start - at) / self._half)
        for key, value in ((first, move), (second, -move)):
            n, total = self._read(key, at)
            self._values[key] = at, n + weight, total + value * weight
        self._through = at
        self._classes = nclass

    def difference(self, first, second, *, cutoff, project_to=None):
        """Only use feedback through cutoff. Optionally age it to a scheduled start."""
        _pair(first, second)
        at = instant(cutoff)
        project = at if project_to is None else instant(project_to)
        if project < at:
            raise ValueError("projection before cutoff")
        decay = 2 ** ((at - project) / self._half)

        def value(key):
            n, total = self._read(key, at)
            return total * decay / (n * decay + self._prior)

        return value(first) - value(second)
