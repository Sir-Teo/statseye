# Replaying a stream at a decision time

Use [FeedClock](../src/statseye/feedclock.py) for an ordered chain of
dependent updates such as a play log, point-by-point tennis score or a
race timing feed. Every update depends on the preceding prefix. Use
separate clocks for independent streams, for example the scoreboard
and each venue's price feed. Index a fixed snapshot once, then query
it in any order. The index uses only the Python standard library.

```python
from statseye.feedclock import FeedClock

# Seconds from the same origin. The correction is third in stream order.
scores = ["1-0", "2-0", "1-0", "1-1"]
clock = FeedClock([20, 25, 23, None])
assert clock.as_of(25) == 0
assert clock.as_of(26, lag=1) == 0
i = clock.as_of(26, max_age=3)
assert i == 2 and scores[i] == "1-0"
assert clock.as_of(27, max_age=3) is None
```

The effective release of each row is the latest timestamp anywhere
in its prefix. At 25 the second row is still excluded by the strict
cutoff. At 26 the third row is visible and three seconds old according
to its own timestamp. At 27 it is stale. The missing timestamp blocks
row four and every dependent row after it. A stale record never revives
an earlier superseded state. Check for `None` explicitly since zero
is a valid index. Construction takes linear time and space. Each lookup
takes logarithmic time.

For a prospective study, append immutable revisions with their actual
times of receipt. Record source timestamps separately. If some streams
lack trustworthy receipt times, label them as simulations. Source times
alone cannot establish what a subscriber saw before a correction.
Use seconds on one common wall clock. A countdown clock that stops
during play belongs in the state, never in this index.

[Example with NBA play logs, timeouts and minute prices](../research/realtime/README.md)
