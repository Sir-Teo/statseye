# Integer score margins

[API implementation](../src/statseye/margin.py) · [Historical evaluation](../research/margins/README.md)

Use a single distribution to answer related questions about the difference between two scores. Choose an orientation and keep it fixed. Here positive means the home team leads at settlement. Include overtime only when the target does. Teams, time rules, training cutoffs and settlement definitions belong to the adapter.

## Fit and serve with standard Python

```python
from math import fsum
from statseye.margin import MarginHistory, MarginLaw

# Toy data for a competition that permits tied final scores.
history = MarginHistory(MarginLaw(scale=14, bound=100))
for issued_location, released_margin in [(2.5, 3), (-3, -7), (1, 10), (2, 0)]:
    history.observe(issued_location, released_margin)

law = history.freeze()
# A separate outcome model supplies away, draw and home probabilities.
p = law.reconcile(2.5, (0.43, 0.01, 0.56))
i = law.bound + 3
below, push, above = fsum(p[:i]), p[i], fsum(p[i + 1:])
print(round(below, 4), round(push, 4), round(above, 4))
# 0.4948 0.033 0.4723
```

A home margin of exactly three points has its own probability. If settlement refunds a tie on the line, the probability of covering conditional on a decision is `above / (1 - push)` when the denominator is positive. A half-point line never pushes on integer scores.

* For an NBA final including overtime, initialize with `MarginLaw(13, 100, (0, 1))` to forbid zero. A soccer goal model could start from `MarginLaw(1.65, 20)`. These are study defaults. The finite support is a modeling choice. Scores outside it are rejected during training. Choose the bound before evaluation.
* `law.pmf(x)` is ordered from negative bound to positive bound, including zero. `law.over(x, threshold)` uses strict greater-than. `law.outcomes(x)` returns away, draw and home probabilities. These methods use the original distribution. After calling `reconcile`, read all derived probabilities from the **returned** vector.
* `law.locate(p_home)` finds a location consistent with an unconditional home-win probability. The function rejects unsupported extremes. In a competition with draws, a two-way price conditional on no draw needs a separate draw estimate first.
* `reconcile` rescales each side separately while preserving the relative weights of margins on that side. It can retain an existing winner forecast exactly. Distinct models can agree on who wins and disagree about the size of the win.

## Training contract

The unnormalized mass at integer `m` is `weight(abs(m)) × exp(−0.5 × ((m − x) / scale)²)`. Location `x` is a point forecast in score units. Its value may differ from the resulting distribution's mean. A fixed base law supplies expected counts. Each absolute-margin bin gets a multiplicative correction equal to (observed + 5) / (expected + 5), clipped to [0.1, 10]. Pool the tail starting at the smaller of the bound and the ceiling of three scales.

Feed each finalized outcome once, only after its release, using its original issued location. Keep a separate history for each competition, base model, scoring rule and horizon. The history stores two fixed-size arrays. Merge disjoint partitions with `history.merge(other)` and snapshot with `freeze()`. The snapshot is immutable. The caller owns event IDs, cutoffs, model versions and correction handling. Use the [online runner](online.md) or an equivalent ledger to rebuild after revisions. If the base scale or slope is re-estimated, recompute expectations for the historical locations. The [W46 replay](../research/margins/condition.py) does this each season.

One update costs linear time in the number of possible margins. No external dependency, GPU or network connection is needed for this API. The research replay uses NumPy, SciPy and DuckDB.
