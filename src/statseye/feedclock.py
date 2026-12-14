"""Replay ordered updates with a strict time cutoff, independent of sport."""

from bisect import bisect_left
from dataclasses import dataclass
from math import isfinite
from numbers import Real


def _seconds(v):
    if isinstance(v, bool) or not isinstance(v, Real) or not isfinite(v):
        raise ValueError("expected finite seconds")
    return float(v)


@dataclass(frozen=True, slots=True, init=False)
class FeedClock:
    """Index a single dependent stream in publication order.

    Supply timestamps in seconds, ideally measured receipt times. If a
    timestamp is absent (None), nothing from that update onward can be
    released. Regressions must wait for all preceding updates. Independent
    streams need separate indexes. Revisions belong at their arrival time.
    """

    stamps: tuple[float, ...]
    released: tuple[float, ...]

    def __init__(self, stamps):
        times = []
        ready = []
        for stamp in stamps:
            if stamp is None:
                break
            t = _seconds(stamp)
            times.append(t)
            ready.append(max(ready[-1], t) if ready else t)
        object.__setattr__(self, "stamps", tuple(times))
        object.__setattr__(self, "released", tuple(ready))

    def as_of(self, deadline, *, lag=0, max_age=None) -> int | None:
        """Last visible zero-based index strictly before deadline minus lag.

        Age uses the original stamp of the visible state. A stale state
        yields None, without falling back to a superseded update.
        """
        deadline, lag = _seconds(deadline), _seconds(lag)
        if lag < 0 or (max_age is not None and _seconds(max_age) < 0):
            raise ValueError("negative lag or age")
        i = bisect_left(self.released, deadline - lag) - 1
        if i < 0 or (max_age is not None and deadline - self.stamps[i] > max_age):
            return None
        return i
