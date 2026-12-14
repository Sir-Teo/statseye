# W192–198 · Consistent player counts and a forward trial

December 14, 2026 · [Count API](../../docs/counts.md) · [Plan](plan.md) · [Historical scores](replay.json) · [Prospective protocol](pilot.md)

**A better joint model improved the probability of the observed box
score. Its main benefit was predicting which outcomes occur together.**
The earlier, simpler tree remained competitive for predicting a
player's combined points, rebounds and assists (PRA). No trading rule
cleared the historical cost and delay gates.

## W192–193 · Fit the pairs and respect the arithmetic

Start with the [W24 conditional distributions](../universal/README.md).
Use six rank bins for each count and all three previously released
[W72 pair densities](../joint/README.md). Fit 216 probabilities to the
three pair tables. Split each possible count across bins, then sum
over bin combinations without Monte Carlo error. The W189 tree only
couples rebounds and assists through points. The new model additionally
matches their own pair density.

Score each player's observed points, rebounds, assists and made threes
jointly. Add threes conditional on points, excluding cells in which
three times made threes exceeds points. The tree and fitted model
use the same constrained W72 threes conditional. The legal independence
control conditions an independent threes distribution on feasible values.

| Mean four-count log loss | Appearances | Independent | Legal independence | Tree | Fitted |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2025–26 sports only | 25,775 | 8.0862 | 7.8931 | 7.7016 | 7.6881 |
| Partial 2026–27 sports only | 7,328 | 7.9943 | 7.7860 | 7.5940 | 7.5780 |
| Same partial season, T−14 component quotes | 7,328 | 7.9744 | 7.7698 | 7.5790 | 7.5630 |

Lower is better. Without market inputs the fitted model improved on
the tree in the earlier season with simultaneous game bounds
[−0.01592, −0.01115] and week bounds [−0.01556, −0.01130].
With recent component prices, the change was −0.01601 with game bounds
[−0.02036, −0.01165] and week bounds [−0.01859, −0.01246].
Each appearance counts once. The two recent rows cover identical games.

For PRA alone, we never used its own price. On the 1,640
appearances with component prices and no eligible PRA quote, ranked
probability score (RPS) was 4.15492 for W24, 4.06871 for the tree
and 4.06952 for the fitted model. Across all recent appearances with
prices withheld, W24 even beat both sums. The total and three-count
vector represent different forecasting problems.

## W196 · Fixing an unwanted change in made threes

[Design](balance.md) · [Scores](balance.json)

With T−14 component prices, independent forecasts assigned 14.97% of
their probability to impossible points and threes pairs on average.
Rank dependence reduced that to 8.29%. Removing those cells and
renormalizing within each points row reduced it to zero but degraded
the threes RPS from 0.57061 to 0.57956.

The new allocation retains the points distribution and caps each
threes tail at 99.9% of its available points tail. It allocates
high three counts first, with odds proportional to one plus points.
This preserves the threes marginal to an average total variation
distance of 0.00059 in the recent priced sample. A few players
required large changes, up to 0.141. The new RPS was 0.57060.

| Points and threes log loss | Truncated rank | Feasible uniform allocation | Feasible weighted allocation |
| --- | ---: | ---: | ---: |
| 2025–26 sports only | 3.89535 | 3.90809 | 3.86727 |
| Partial 2026–27 sports only | 3.82972 | 3.85735 | 3.81598 |
| Partial 2026–27 T−14 | 3.82419 | 3.85101 | 3.80981 |

The weighted improvement over truncated rank at T−14 was −0.01438
with game bounds [−0.02758, −0.00103] and week bounds
[−0.02644, −0.00235]. The partial sports-only game interval included zero.
The weighting was tested after observing the initial marginal damage.

## W194 and W197–198 · Market checks

[PRA payout replay](payout.json) · [Transfer plan](transport.md) · [Transfer scores](transport.json)

Each column below is a separate one-unit paper simulation, requiring
a qualifying one-cent expected surplus after modeled fees, the
original limit and positive reported volume in that minute.
See [W191](../conditional/README.md) for the matching population.
Actual execution and market depth cannot be verified from these bars.

| Fitted PRA | Decisions | Midpoint payout MSE | Model MSE | Net 1 min | Net 3 min | Net 5 min |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| T−14 | 1,634 | 0.221203 | 0.220138 | +$2.53 | +$3.61 | −$0.43 |
| T−12 | 1,680 | 0.222320 | 0.222113 | $0.00 | −$1.97 | +$0.17 |
| T−10 | 1,562 | 0.215445 | 0.215682 | −$0.97 | −$1.91 | −$0.57 |

We also replaced one marginal of the W196 joint distribution using
only prices from that statistic. We preserved the conditional law of
the other count and predicted its entire distribution. Changing all
hidden prices and their precisions left predictions unchanged.

| Forecast from related market | Appearances | W24 RPS | Weighted RPS |
| --- | ---: | ---: | ---: |
| Points from threes | 3,743 | 3.61322 | 3.59982 |
| Of those, naturally missing points | 79 | 2.81210 | 2.76316 |
| Threes from points | 4,403 | 0.68510 | 0.68255 |
| Of those, naturally missing threes | 739 | 0.26674 | 0.26682 |

Neither naturally missing subset showed a reliable improvement.
Using all other stats for points did better overall at 3.58351.
On tight threes lines at T−14 the adaptive blend scored 0.197999
versus 0.198396 for the midpoint. For tight points lines it scored
0.190058 versus 0.190035. Weights only use previously released
settlements. We also added 48 hours to feedback and changed future
payouts to test for information leakage.

## W195 · One-slate forward measurement

[Protocol](pilot.md) · [Frozen version](pilot.json) · [Handoff checks](check.json)

The local listener reads existing forecasts and recorded books,
never sends orders and stops December 15 at 19:00 UTC. It attempts
one forecast per scheduled regular-season game on the December 14
Eastern slate. It freezes prices 15 seconds before the T−14 deadline
and requires a completed T−30 chain. The final second is reserved for
storage. Keep the login session active and the machine awake.
The worker stores a separate hash-chained journal and checks every
entry on restart. The ledger is local and has no external timestamp.

Six earlier games exercised the interface in memory, with 179
candidates, 120 positive-minute appearances and 94 tight PRA
questions. These are integration fixtures only. Live results require
official box receipt and at least 12 hours after scheduled tip.
Read current coverage in `.data/coherent/status.json` and use
`python -m research.coherent.pilot` to verify the saved journal
read-only. The reported combined-stat score separates missing,
quoted and absent component coverage. One slate cannot establish
generalization.

## Reproduction and limitations

Historical scores reuse development archives and assume reconstructed
release clocks. Each test family uses 20,000 paired resamples clustered
by game and UTC week separately with Bonferroni-adjusted 95% intervals.
The comparisons do not adjust for prior experiments or model selection.
The recent sample has eight weeks. Keep both the tree and direct
forecasts as controls. Team-wide score and playing-time constraints
remain outside this per-player model.

Use the [W189 caches](../conditional/README.md) and the original
recorded local inputs from the W19 and W121 handoff checks. The first
three steps and transport run with archived model data. The check
step also needs the earlier six games in the read-only local ledger.
Reports and checksums are stored separately from raw data.

```sh
source .data/arena-env/bin/activate
./research/coherent/replay.sh
python -m pytest -q research/test_coherent.py
.venv/bin/python -m pytest -q tests/test_counts.py
```
