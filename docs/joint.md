# Joint probability forecasts

Use the `fit` extra. Both APIs run on CPU. They answer different questions. [ScoreGrid](../src/statseye/joint.py) enumerates feasible integer score pairs. [RankCopula](../src/statseye/copula.py) estimates statistical dependence between two ordered quantities while preserving their individual probabilities.

## Model a game

```python
from statseye.margin import MarginLaw
from statseye.joint import ScoreGrid

law = MarginLaw(scale=13, bound=100, weights=(0, 1))
p = law.pmf(4.5)
grid = ScoreGrid(margin_bound=100, total_bound=400)
regular = grid.normal(p, location=222, scale=17)
extra = grid.normal(p, location=244, scale=20)
game = regular.mix(extra, chance=0.05)

print(game.probability(lambda home, away: (home > away) & (home + away > 229.5)))
print(game.exact(117, 110))
print(game.pmf("total")[230:].sum())
```

These parameters illustrate the API. Reuse the grid across games. A row contains one possible signed margin, and a column gives the smaller team score. Each cell implies exactly one home score, away score and total. The grid rejects totals beyond the bound, negative scores and margin/total combinations with inconsistent parity. It does not know the scoring rules of every sport. For example, a score of one point can carry mass in the football study.

Supply margin probabilities in increasing order starting at `-margin_bound`. Team and total distributions start at zero. A normal conditional distribution uses a scalar or one location and scale per margin. It is renormalized on legal totals. Truncation, discreteness and parity can shift the expected total from the location parameter. Set the draw probability to zero in sports that rule it out.

* `grid.product(home, away)` multiplies two discrete team distributions, then conditions on the configured bounds. Tight bounds can change the input marginals.
* `game.with_margin(p)` preserves conditional score probabilities within each supported margin. Giving positive mass to an unsupported margin raises an error.
* `game.tilt_scores(w)` reweights both teams' scores and renormalizes within margin. Supply one weight per possible team score, including zero.
* `regular.mix(extra, chance)` requires both forecasts on the same grid with the same margin probabilities. The mixing probability may be scalar or a vector conditional on each hypothetical margin. Learn that vector from prior releases. Never pass the realized margin as a forecast input.

## Link two player forecasts

```python
from statseye.copula import RankCopula, ranks, BinaryJoint

model = RankCopula()
# Each historical outcome spans a CDF interval, starting just below
# the observed count and extending by its original predicted mass.
left = ranks([0.10, 0.70], [0.25, 0.15])
right = ranks([0.00, 0.65], [0.30, 0.20])
model.learn(left, right)
table = model.joint([0.3, 0.4, 0.3], [0.6, 0.4])
print(table.sum(axis=1), table.sum(axis=0))
print(model.both(0.3, 0.4), table[-1, -1])

# Three made threes imply at least nine points.
pair = BinaryJoint.implication(0.40, 0.65)
assert pair.probability(True, False) == 0
```

The default model has 36 counts and 500 uniform prior observations. At release, split each observation fractionally over its original predicted rank intervals. Use the same bin count for `ranks` and `RankCopula`. Keep a consistent left/right order. The caller owns IDs, timestamps, corrections and deduplication. Release a pair only when both labels are available. The [W72 replay](../research/joint/players.py) shows grouping, delay tests and resampling.

For a player who must appear for the prop to be graded, predict conditional on appearance and skip feedback on nonparticipation. Joint predictions over pairs do not guarantee consistency across three or more variables. Dependence alone cannot enforce an implication. Use `BinaryJoint.implication` for known logical relationships. It rejects a larger left probability by default. Explicit `repair=True` replaces conflicting probabilities by their arithmetic mean and removes mass from the left-only outcome. Track such corrections separately.

[Backtests and limitations](../research/joint/README.md) · [Frozen paper trial](../research/joint/pilot.md)
