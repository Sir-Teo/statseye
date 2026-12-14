# Inferring relationships between binary forecasts

[Related outcome API](events.md) · [Implementation](../src/statseye/dependence.py) · [NBA evaluation](../research/combinations/README.md)

Use these functions with the `fit` extra. A forecast has between one and twelve yes/no questions. Each edge is a triple of two zero-based indices and the probability that both events happen. You can derive pair probabilities from a [rank model](joint.md) or another estimator trained on earlier observations. All forecasts and constraints must refer to the same sample space and information time.

For example, consider a home win, two or more home goals, and zero away goals. These illustrative probabilities are inputs to both models.

```python
from statseye.events import patterns
from statseye.dependence import information_forest, pairwise_space

p = [0.60, 0.40, 0.30]
edges = [(0, 1, 0.30), (0, 2, 0.24), (1, 2, 0.12)]
win, scored_two, clean_sheet = patterns(3).T
legal = ~(scored_two & clean_sheet & ~win)

forest, used = information_forest(p, edges)
joint = forest.restrict(legal)
soft = pairwise_space(p, edges, support=legal)
assert len(used) == 2
assert joint.mass[6] == soft.mass[6] == 0
```

The first method scores each edge using mutual information and keeps an acyclic subset with maximum total weight. This follows the [Chow–Liu construction](https://cs.nyu.edu/home/people/in_memoriam/roweis/csc2515-2006/readings/chowliu.pdf). Supply all pairs for a complete candidate graph. Disconnected components are independent before conditioning. Inspect the returned edge list and the effect of restricting the distribution on `joint.marginal()`.

The second starts with the independent probabilities conditioned on the legal states. It applies an exponential tilt to match single probabilities and centered second moments. The target for pair i,j is the both-hit probability minus the product of the two original probabilities. A damped Newton solve minimizes the log normalizer of the centered features plus separate quadratic penalties. See [Wainwright and Jordan](https://statistics.berkeley.edu/tech-reports/649) for the exponential-family framework.

The default penalties are .001 on singles and .01 on pairs. A larger penalty allows more discrepancy from that group of targets. Individually valid pair targets may conflict jointly. This model compromises on the targets but never places mass outside the supplied support. Inspect the final probabilities before downstream use. With twelve questions and every pair, the fit works on up to 4,096 states and 78 features. Prefer smaller groups on a limited CPU.
