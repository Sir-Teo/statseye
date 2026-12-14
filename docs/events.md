# Forecasting related outcomes

[Example research](../research/linked/README.md) · [BinarySpace](../src/statseye/events.py) · [ThresholdHistory](../src/statseye/threshold.py)

## A distribution over related questions

With the `fit` extra installed, a binary outcome space can hold between one and twelve questions. Its cost grows exponentially. Five questions require 32 cells and twelve require 4,096. Forecast one small related group at a time. Use the [score grid](joint.md) when the natural state is an integer score pair.

Suppose a team has a 60% chance of winning, a 40% chance of scoring at least two goals and a 30% chance of doing both. A third forecast covers a clean sheet. The second edge connects winning to that question. The two leaves are conditionally independent given the win outcome. Different forests encode different assumptions.

```python
from statseye.events import BinarySpace, patterns

match = BinarySpace.forest(
    [0.6, 0.4, 0.3],
    [(0, 1, 0.30), (0, 2, 0.24)],
)
won, scored_two, clean_sheet = patterns(match.n).T
joint = match.mass[won & scored_two & clean_sheet].sum()
assert abs(joint - 0.12) < 1e-12

# A team that scored twice and conceded nothing must have won.
legal = match.restrict(~(scored_two & clean_sheet & ~won))
assert legal.mass[6] == 0
```

Each edge gives the probability that both questions resolve true. The constructor rejects cycles, incompatible pair probabilities and non-interior single probabilities. Construct `BinarySpace(mass)` directly for a complete normalized vector with arbitrary dependencies. Column zero is the least significant bit. For example, state 6 means false, true, true.

Conditioning on the legal states generally changes the marginals. Inspect `legal.marginal()` before using them. A soft update can move marginals toward additional observations without putting probability on an impossible state.

```python
updated = legal.project([0.62, None, 0.29], penalty=0.01)
assert updated.mass[6] == 0
held_out = legal.leave_one_out([0.62, 0.4, 0.29])
assert abs(held_out[1] - updated.marginal()[1]) < 1e-9
```

For a prior mass p over feasible states, the updated mass is proportional to p times exp(Xβ), where X contains the observed binary columns. The solver minimizes the log normalizer minus the target dot β plus half the penalty times the squared norm of β. Missing entries can be None or NaN. This regularization allows conflicting observations. The output of `leave_one_out` contains estimates from different fits. They need not be jointly consistent. A held-out price must also be absent from the original prior and training features for the test to be meaningful.

## NBA counts

```python
from statseye.events import basketball_support

strikes = {"pts": 8, "fg3m": 3, "pra": 12}
space = BinarySpace.forest([0.6, 0.4, 0.7])
possible = space.restrict(basketball_support(strikes))
assert possible.mass[2] == 0  # Three made threes imply at least nine points.
```

Use positive integer thresholds in the same order as the input probabilities. Omitted counts remain unrestricted. The support rule accounts for nonnegative counts, points ≥ 3 × made threes and PRA = points + rebounds + assists. It excludes logical contradictions. It does not model playing time, team totals or every game rule.

## A recency-weighted baseline without NumPy

Keep a separate history per competition, subject and statistic. Supply a numeric release time such as a Unix timestamp. The history stores one weight per distinct observed value and is intended for discrete counts.

```python
from statseye.threshold import ThresholdHistory

shots = ThresholdHistory(half_life=12, prior_weight=4)
shots.update(released_at=100, value=3)
assert shots.probability(as_of=100, threshold=3, prior=0.5) == 0.6
```

Weights halve every twelve observations in this example. The prior contributes four equivalent observations. The caller decides whether a nonappearance is a zero, a withdrawal or a separate outcome. Releases must be strictly increasing for a given series. The class rejects forecasts before its latest update. Rebuild from the [replay ledger](engine.md) for historical queries or corrections.
