# W431–443 · What transfers across sports?

December 14, 2026 · [Use the Python APIs](../../docs/stages.md) · [Offline replay](replay.sh)

Two findings matter for building a shared engine. A model can predict when a quote will still be available while learning very little about which way it will move. A model can also predict attempts and successes together more accurately while doing worse on successes alone. Keep separate benchmarks for each question.

## W431–437 · Will the price still be there?

[Protocol](plan.md) · [Full scores, splits and intervals](study.json) · [Replay implementation](study.py)

Start with an exact two-sided quote at most one cent wide. Five minutes later it can be unavailable at that width, unchanged, down or up. For each initial quote, forecast the chance of remaining tight, the probability of movement given a tight endpoint and the probability of an increase given movement. Each stage learns only from previous releases that reached it. Score every start and decompose total log loss into the three contributions.

The global comparison learns each rate from the sport's history. The own-line model adds three categorical features in order of increasing specificity. It uses whether the probability is in the central 25–75% range, whether the current minute had volume and whether the preceding minute moved by at least half a cent. Only the direction model retains the sign of that move. Each new group borrows 50 observations from its parent.

| Five-minute forecast | Starts | Still tight | Moved | Global log loss | Own line | Reduction | Share from availability |
|---|---:|---:|---:|---:|---:|---:|---:|
| NBA halftime props | 13,697 | 6,657 | 1,929 | 1.08561 | 1.06226 | 2.15% | 40% |
| NBA pregame totals | 15,599 | 7,935 | 958 | .92598 | .89490 | 3.36% | 88% |
| NFL pregame totals | 7,515 | 5,221 | 247 | .77139 | .72233 | 6.36% | 99% |
| NHL pregame totals | 10,946 | 7,249 | 442 | .82712 | .78929 | 4.57% | 92% |

The own-line model passed all four global comparisons. Improvement also appeared descriptively at the first eligible observation per contract. Movement frequency accounted for another 57% of the NBA prop improvement. Direction accounted for just 2.84% there and 0.41% on NBA totals. Its contribution was slightly negative for NFL and NHL totals. The gain from adding related thresholds failed the adjusted test in each panel. Splitting the problem into stages beat a flat four-class model conclusively only on NBA totals with linked inputs.

Across the 34,060 initial game totals, just seven five-minute moves exceeded both spreads and modeled fees under perfect access. Tight NBA props had 192 such moves, including 89 still tight at the endpoint. These counts use hindsight and overlapping observations. There is no evidence here of an executable return.

The [NBA halftime study](../discovery/README.md) supplies earlier training and recent evaluation. [Pregame totals](../crossclock/README.md) reuse the W249 common warmup. Observe exact minutes 75 to 10 minutes before scheduled start in five-minute steps. Auxiliary histories can carry up to two minutes for totals. Release targets six minutes after issue. All three leagues have just five evaluation weeks for totals.

## W438–443 · Does conversion depend on workload?

[Protocol](efficiency.md) · [Full scores, marginal RPS and intervals](efficiency.json) · [Replay implementation](efficiency.py)

We tested 44,105 participant forecasts from [six existing panels](../conversion/README.md). Keep the original distribution of remaining opportunities. The baseline uses one historical conversion rate per participant. The offset adjusts that rate using prior odds and the ratio of forecast success and opportunity means. The workload model also lets the rate vary with the difference between possible and expected attempts.

For example, before the second half we calculate a player's probability of making a three given one remaining attempt, two attempts and so on. Weight every possibility by its forecast probability. The actual number of attempts enters learning only after the game result is released. The relationship is predictive and does not identify what would happen if a coach forced more attempts.

| Joint negative log likelihood, lower is better | Rows | Baseline | Offset | Workload | Passed vs baseline | Passed vs offset |
|---|---:|---:|---:|---:|---|---|
| NBA threes, Jan–Apr | 12,652 | 2.25574 | 2.25576 | 2.25200 | Yes | Yes |
| NBA threes, Oct–Dec | 6,637 | 2.22231 | 2.22204 | 2.21826 | No | No |
| NFL passing | 3,774 | 5.36570 | 5.35866 | 5.35513 | Yes | No |
| Soccer shots on target | 10,510 | 4.90701 | 4.89966 | 4.89103 | Yes | Yes |
| ATP break points saved | 5,378 | 4.25936 | 4.25418 | 4.24086 | Yes | Yes |
| WTA break points saved | 5,154 | 4.56590 | 4.55824 | 4.50190 | Yes | Yes |

The clearest gain was on WTA. The recent NBA joint difference against baseline was −.00405 with an adjusted game interval of [−.00831, +.00032]. The standalone made-threes ranked probability score worsened to .37995 from .37913 for baseline and .37888 for the direct model. The direct success forecast had lower average marginal error than the workload model in five of six panels. Keep the workload model as a joint forecast candidate. Leave standalone live predictions unchanged.

## Checks and limits

* Each panel trains independently. The conversion adjustment refits each Monday UTC only on released out-of-sample examples. Earlier results can influence later predictions. These are historical calendars already studied in other experiments. Original receipt times are unavailable.
* Perturbing unreleased labels left earlier predictions unchanged and affected later ones. Both studies repeat fitting under 48 hours of extra delay. The workload check also delays the upstream forecasts. Constant curves reproduce the original joint probabilities.
* Require improvement in both chronological halves, after delay and after removing the best game. Use 20,000 paired draws separately by game and week with simultaneous 95% intervals adjusted for 13 market contrasts or 18 performance contrasts. These checks do not correct for earlier research on the same archives.
* Run `sh research/stages/replay.sh` in the repository research environment with the pinned W249 totals, W391 and tennis fits and W410 panel available. It regenerates both reports and compares them with the stored versions. No live inputs or network access are required.
