# Forecast a count during play

[Python implementation](../src/statseye/remainder.py) · [Tests](../tests/test_remainder.py) · [NBA and NFL results](../research/intermission/README.md)

A scorekeeper has credited a player with two assists. How likely is
the player to finish with at least four? A game feed supplies the
observed count. The component below estimates the rest of the game,
then adds what has already happened. It needs NumPy and works on CPU.

## Start with a distribution over the full game

```python
from statseye.remainder import partial_count

# Each column is a possible final count from zero through six.
prior = [[.04, .11, .19, .25, .19, .14, .08]]
forecast = partial_count(prior, [2], 0.5)
chance_four_or_more = forecast[0, 4:].sum()
```

The last column absorbs higher totals. Use a wide enough support for
the questions you intend to ask. For a quoted line of 3.5 sum columns
4 and above. With elapsed fraction f, this model retains each event
in an independent draw from the original distribution with probability
1 − f. It treats remaining production as independent of current production.

Pass `condition=True` for a different assumption. Given total n, the
observed count follows a binomial distribution with n trials and
probability f. Update the original total probabilities by this likelihood.
An impossible observation raises an error. Both methods accept a scalar
or one fraction strictly between zero and one per row. Half of regulation
can be a poor proxy for a player's share of expected playing time.

## Learn from released results

```python
from statseye.remainder import Remainder, replay_remainder

live = Remainder(size=8)
# Two past cases in the same group. One stat was corrected down.
live.update([[4], [4]], observed=[3, 2], final=[2, 5])
p = live.predict([[4]], observed=[2])
assert p[0, 1] == p[0, 5] == .5

# At time 10 only the first outcome has been released.
p = replay_remainder(
    [[4], [4], [4]], [3, 2, 2], [2, 5, 6], size=8,
    decision=[1, 2, 10], released=[4, 12, 19],
    evaluate=[False, False, True],
)
assert p[0, 1] == 1
```

Use one integer ID per row and partition. A partition could identify
a rotation pattern, possession state or leaf in a previously fitted
tree. Keep its definition fixed. Each group stores a histogram of
final minus observed, including negative corrections. At prediction,
average the normalized distributions across nonempty partitions with
equal weights. Underflow goes to zero. Empty histories require an
explicit fallback distribution. In replay the fallback has one row per
evaluated example in original input order. Outputs have the same order.

The replay accepts signed integer timestamps in one unit. A result
must arrive strictly after its own decision. It joins the history when
its release is at or before a later decision. Give an entire batch the
same decision time to freeze learning through that batch. A batch's
feature snapshots may come later. Build them independently using the
[feed clock](feedclock.md). In the halftime examples the decision for
training is Monday UTC and the features use only the first half.

**Caller responsibilities** include unique example IDs, causal
partitions, correct eligibility and label timing. A replay cannot undo
leakage from fitting trees on later results, selecting players by final
minutes or using postgame corrections as live features. The streaming
API is additive. Deduplicate receipts before updating and rebuild
from the ledger if a released label changes. Memory for the tables is
proportional to occupied groups times support width. Select bounded
counts or discretize continuous quantities before use.
