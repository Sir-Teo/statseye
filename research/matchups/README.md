# W19 · How much does a matchup depend on the player's role?

December 14, 2026 · [Plan](plan.md) · [Data checks](state.json) · [Forecast scores](replay.json) · [Controls](isolation.json) · [One-cent replay](market.json) · [Prospective trial](pilot.md)

**Test the full matchup correction alongside [W17](../possessions/README.md) for player distributions.** Across 51,195 appearances it improved mean relative ranked probability score (RPS) by 0.10035% over W17. The largest reduction was for players projected to play at least 30 minutes. At quoted one-cent lines it slightly worsened pooled probability error. Simulated gains remained sensitive to execution assumptions.

## What the model learns

The same opponent can have different effects on a high-volume scorer and a low-volume player. Test this by correcting W17's forecasts at 30 minutes before tip. Use W17's out-of-time distributions throughout, including the 2023–24 warm-up. All subsequent evidence here comes from previously studied NBA archives.

1. Describe each player by projected points, rebounds, assists and made threes per 36 minutes. Add six neutral minutes to stabilize sparse projections and cap the standardized rates at ±3. Interact the player's style with the opposing rotation's four defensive ratings. Interact forecast volume with pace and both offensive and defensive ratings.
2. For each released appearance, measure the signed difference from W17 in forecast standard deviations. Also estimate what remains after allowing for the difference between actual and projected minutes. Actual minutes are used only for released results. Clip both errors at ±4.
3. At each new decision, summarize earlier errors over the player's team, the opposing team's concessions, opponents faced by that same player, and players of similar style facing that opponent. Similarity is a Gaussian weight on the four rates. Count released appearances with a 60-day half-life. Shrink the team, similar-role and same-player estimates toward zero using 100, 25 and two neutral appearances respectively.
4. After 5,000 released appearances, refit a weekly ridge regression on Mondays UTC. It learns a location shift for each cumulative distribution across all integer thresholds. Reuse W13's eight-percentage-point cap and enforce monotonicity. Preserve W17 as a fixed benchmark. The delayed sensitivity adds 48 hours to the new history and regression clocks.
5. Release historical results at tip plus 12 hours, an assumption in the absence of original receipt times. Changing pending and future counts and participation on January 12, 2026 UTC left earlier histories and corrections unchanged to numerical tolerance across 90,300 candidates, including 178 pending results. For each stat the correction changed for 29,827 later candidates. This test holds upstream W17 inputs fixed.

## Forecast comparison

Positive numbers are percentage reductions in RPS. Each stat has equal weight in the mean of relative changes. These percentages measure error reduction across a distribution.

| Sample | Appearances | Improvement over W17 |
| --- | ---: | ---: |
| 2024–25 | 25,420 | 0.06886% |
| 2025–26 | 25,775 | 0.13162% |
| Two complete seasons | 51,195 | **0.10035%** |
| Availability changes within the two seasons | 10,950 | 0.08520% |
| Partial 2026–27 | 7,328 | 0.02917% |

The primary comparison used 4,000 paired resamples of 51 whole weeks within seasons. The simultaneous 95% interval adjusted across nine variants was 0.05897% to 0.14100%. The point estimate narrowly passed the planned 0.1% threshold. The interval allows a smaller improvement. Partial-season uncertainty includes zero. The two full seasons together showed gains of 0.12165% in points, 0.04774% in rebounds, 0.10558% in assists, 0.11945% in made threes and 0.10730% in combined points, rebounds and assists. Relative to the [earlier W13 distributions](../dispersion/README.md), comparing the five mean scores directly gives 0.21267% improvement.

| Features added to W17 | RPS reduction |
| --- | ---: |
| Intercept | 0.00177% |
| Projected volume × opponent ratings and pace | 0.03702% |
| Volume and style interactions | 0.05228% |
| Team and opposing team histories | 0.01869% |
| Team histories plus similar roles against the opponent | 0.07209% |
| Player's own meetings with opponent | 0.00428% |
| Full | **0.10035%** |
| Full with additional release delay | 0.09473% |
| Full with roles rotated among teammates | 0.03347% |

The [follow-up](control.md) used a quadratic model of projected volume and style alone. Its RPS worsened by 0.00586%. Using similar players from the whole league in place of the opponent-specific similarity estimate, while retaining the other matchup features, gave a 0.07137% improvement over W17. This version scored 0.02901% worse than full W19 with a simultaneous interval of 0.01508% to 0.04304%. The comparison changes both pool size and identity. The underlying samples overlap earlier development.

W19 improved RPS by 0.05711% below 15 projected minutes, 0.07520% from 15 to under 30 and 0.15772% in 13,274 appearances projected at 30 or more. All five stats improved Brier when evaluating every integer threshold with W17 probability between 25% and 75%. Multiple thresholds for the same player are dependent and most have no corresponding tradeable quote.

## One-cent player lines

Use [the two price archives and cost rules](../possessions/README.md#what-happened-at-actual-lines) on the original selection of contracts. [Market results](market.json) verify each baseline contract, cutoff and forecast before evaluation. The earlier archive has different selection rules and a different mix of stats. Each archive trains an expanding price adjustment separately.

| Brier score, lower is better | Earlier 1,209 | Recent 5,209 | Combined 6,418 |
| --- | ---: | ---: | ---: |
| Midpoint | 0.243460 | 0.239168 | 0.239976 |
| W17 with prices | 0.242825 | 0.238550 | 0.239355 |
| W19 with prices | 0.243030 | 0.238526 | 0.239375 |

Without prices the pooled score worsened from 0.241958 to 0.242070. For W19 with prices minus midpoint, simultaneous 95% intervals ran from −0.001463 to +0.000256 by game and −0.001084 to +0.000217 by week. Both include zero.

Retain 48 more settlement outcomes for nonparticipants in the cost test. Fix side and ask limit before the delay. Simulate one contract per signal with an assumed fee of 0.07 × price × (1 − price) and require at least a cent of expected surplus. Net results in dollars are separate scenarios on overlapping contracts.

| W19 with prices | 1 minute | 3 minutes | 5 minutes |
| --- | ---: | ---: | ---: |
| Whole-cent debit rounding, 1,100 signals | +$14.93 | −$0.48 | +$1.85 |
| Also require positive bar volume | −$2.12 | −$0.04 | +$0.61 |
| Only 264 matched at every delay | −$1.79 | −$1.72 | −$1.41 |
| $0.0001 rounding, 1,376 signals | +$22.75 | −$0.06 | +$5.01 |
| Also require positive bar volume | +$0.76 | +$0.61 | +$2.85 |
| Only 324 matched at every delay | −$4.51 | −$4.40 | −$4.07 |

The whole-cent one-minute total came from −$2.87 in the earlier archive and +$17.80 in the recent one. The simultaneous week interval was −$25.38 to +$40.81. A bar with volume cannot establish execution. The common sample is observable only in hindsight. No orders were submitted.

## How player and threshold selection affect the comparison

The [selection check](selection.md) holds the contracts fixed and compares independent sports forecasts. For each of 6,418 graded quotes in 629 games, we also score every eligible appearance for the same game and stat. This weights games with more quoted contracts more heavily than the main player test. RPS here is an absolute average over the observed stat mix. Central Brier averages first over thresholds at which W17 assigned 25% to 75% probability, then over contracts. Four selected distributions had no central threshold and used the nearest one to 50%.

| [Score](selection.json) | W17 | W19 |
| --- | ---: | ---: |
| RPS across appearances with the same game and stat weights | 1.822352 | 1.822763 |
| RPS on the quoted players | 2.244104 | 2.246267 |
| Central Brier across appearances with the same game and stat weights | 0.223146 | 0.223088 |
| Central Brier on the quoted players | 0.229875 | 0.230083 |
| Brier at the threshold nearest 50% on the quoted players | 0.246400 | 0.246668 |
| Brier at actual quotes | 0.241958 | 0.242070 |

The central Brier difference worsened by 0.000266 when limiting the calculation to quoted players. Moving to actual strikes narrowed that difference by 0.000096. Only 3,007 strikes were nearest to 50% under W17. Each change has a simultaneous 95% interval including zero in 20,000 paired resamples by game and by week. These exploratory comparisons suggest the game and player mix matters and leave the cause uncertain.

## Local forward test

The [export](export.json) freezes 84,027 released appearances and weekly coefficients at December 14 00:00 UTC, with the latest training result released December 11 15:30 UTC. Its query implementation reproduces 9,987 histories and 49,935 distributions on the partial season. [Archived handoffs](check.json) cover 179 candidates in six games using the frozen version for integration checks only. They never enter the prospective ledger.

The [recorder](pilot.py) reads W17 and its upstream W11 and E1 ledgers. It pairs immutable decisions by hash, checks roster, watermark and pregame clocks and records the additional forecast in a separate append-only database. Grading waits for 12 hours after tip and box receipt. A missing or mismatched final handoff stays missed. Results are conditional on playing and include a separate comparison at eligible quoted thresholds without market inputs. See `.data/matchups/status.json`, `.data/matchups/grade.json` and `.data/matchups/dec14.sqlite`. The local worker needs the computer awake, the user logged in and upstream workers running. It ends by 2 p.m. Eastern December 15. One slate cannot demonstrate persistence.

## Reproduction

Run after the [W17 replay](../possessions/README.md#local-forward-test-and-reproduction) with the original snapshots and archives. The offline single-threaded CPU replay checks eight reports byte for byte. The first seven steps took 115 seconds on this machine before adding the selection check. Local artifacts remain in the ignored data directory.

```sh
source .data/arena-env/bin/activate
bash research/matchups/replay.sh
python -m pytest -q research/test_matchups.py
# Verify local model and parent IDs without starting another recorder
python -m research.matchups.pilot
```
