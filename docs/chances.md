# Predict chances and successes together

[Cross-sport results](../research/conversion/README.md) · [Model](../src/statseye/chances.py) · [Conversion math](../src/statseye/conversion.py) · [Command tests](../tests/test_chances.py)

Use this model for questions like “How likely is this player to take
at least four more threes and make at least two?” It returns one
probability for every possible pair. It assigns zero probability to
five makes on four attempts. A chance can produce at most one success.

| Sport | Chance | Success | Time |
|---|---|---|---|
| Basketball | Three-point shot | Made three | Remaining after halftime |
| American football | Pass attempt flag including sacks | Completion | Remaining after halftime |
| Soccer | Shot | Shot on target | Full match |
| Tennis | Break point faced | Break point saved | Full match |

## Run a small example

Training requires NumPy and scikit-learn. Serving a saved model requires
NumPy only. Install from the repository root with
`python -m pip install '.[fit]' scikit-learn` or use the existing
`.data/arena-env` research environment.

```sh
mkdir -p .data
demo=$(mktemp -d .data/chances-demo.XXXXXX)
pin=$(python -m statseye.chances freeze examples/chances.jsonl "$demo/model.npz" \
  --size 8 --fit-through 2 --through 6)
python -m statseye.chances predict examples/chances-query.jsonl "$demo/model.npz" \
  --sha256 "$pin" --joint > "$demo/forecast.jsonl"
python -m statseye.chances replay examples/chances.jsonl \
  --size 8 --fit-through 2 --first 6 --joint > "$demo/replay.jsonl"
head -1 "$demo/replay.jsonl" | cmp - "$demo/forecast.jsonl"
```

The [synthetic history](../examples/chances.jsonl) includes two teams
with releases at time 2. The second event has a late report at time 9.
At time 6 it cannot affect the forecast for the third event. At time 9
the learner has received all three results. The example is too small
for a tree to split. The live query needs [only features](../examples/chances-query.jsonl).

The output includes `chances` and `successes` vectors indexed from zero.
With `--joint`, cell [i][j] holds the probability of i chances and j
successes. The example uses a wide enough grid for each recorded result.
In your project, allow headroom above plausible counts. Inputs outside
the declared support are rejected.

## Connect another sport

Supply one JSON object per entity and event. Scope IDs to a single
measurement and competition pool. Use a stable identity across games.

* `at` is the model update cutoff. `released` is the earliest usable
  label time. Both are integer ticks in one time system. Label release
  must follow the row's cutoff. A release exactly at a later cutoff
  enters that batch. A frozen model rejects requests before its cutoff
  and keeps the same history for all later queries.
* `event`, `entity` and optional `opponent` are nonempty strings. Include
  an opponent on every row if you want opponent summaries. A training
  event and entity pair must be unique. Resolve revisions upstream.
* `context` is a map with the same finite numeric fields on every row.
  Use an empty object if only history is available. For missing features
  use an explicit presence flag and an imputation rule learned on earlier
  data. Keep final scores, future lineups and late injury reports out.
* `chances` and `successes` are nonnegative integer training labels.
  Live questions omit them. Use separate models for incompatible targets.

In the research replay, `at` is the start of the decision week UTC.
Each row's context can include information that arrives later that
week up to the actual decision, such as a halftime score. Build these
features using a [point-in-time snapshot](engine.md). The trainer
enforces the release clock for its derived histories. It cannot detect
future information embedded in supplied features.

The partitions are learned once from labels released by
`--fit-through`. The default experiment uses 48 trees with at least
80 rows per leaf. Later batches refresh the leaf histograms and
conversion rates. Freeze once for many queries. A replay rebuilds a
snapshot at each distinct evaluation cutoff. Group large replays by
the chosen refit schedule. For serving, retain the expected digest
separately with the verified input version and cutoff.

## Supply your own opportunity forecast

```python
from statseye.conversion import ConversionHistory

history = ConversionHistory(
    ["p", "q", "p"], chances=[5, 6, 3], successes=[2, 3, 2],
    released=[1, 4, 7],
)
table = history.predict([[.1, .2, .3, .3, .1]], ["p"], at=[5])[0]
at_least_two_on_four = table[4:, 2:].sum()
given_four = table[4, 2:].sum() / table[4].sum()
```

The rate uses the last 15 released rows and 100 pseudo-attempts
at the pooled rate. Equal release times preserve input order. For an
unseen entity the pooled rate applies, defaulting to .5 if nobody has
any released opportunities. Conditional on the rate the model uses
independent conversions. Set `concentration=40` for the tested
beta-binomial alternative. The joint array costs eight bytes times
rows times squared support width. Process large grids in batches.

An attempt count can change with performance. The conditional calculation
does not establish what would happen if a coach forced more attempts.
The [Minutes lab](../research/workload/scenario.html) addresses uncertain
remaining playing time, where workload and production use different units.
