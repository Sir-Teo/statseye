# W364–378 · What if a player has limited minutes left?

December 14, 2026 · [Open the Minutes lab](scenario.html) · [API](../../docs/exposure.md) · [First plan](plan.md) · [Predictive follow-up](predict.md)

**We can model how the distribution of a player's stats changes with
remaining minutes.** The next challenge is knowing how many minutes
the player will actually get. Improved minute predictions gave much
smaller changes in player totals.

The [offline lab](scenario.html) covers 6,637 appearances in 338 games.
Search for a player, select a game and compare the halftime forecast
with a specific number of rounded minutes, a maximum or an additional
chance of an immediate exit. A hard stop keeps the current count fixed.
The recorded outcome stays hidden until requested. The scenario
adjusts only the selected player. It represents a conditional forecast
under explicit assumptions, with no claim to identify an injury's
causal effect. The lab uses the original W350 workload forecast and
W340 role forecast so the baseline preserves both distributions.

## How informative are minutes?

The [calendar](calendar.json) includes 12,652 earlier and 6,637 recent
first-half appearances, with 962 at two or fewer rounded minutes left.
Group quarter-minute predictions to the nearest whole minute with ties
up. Bin 36 includes longer returns. The model links remaining minutes
with each final total while preserving the original probability
distribution of both. It allows scorer corrections and anomalous rows.

| Test | Earlier 663 games | Recent 338 games |
|---|---:|---:|
| Mean improvement in joint log loss over independence | .14356 | .14285 |
| Reduction in count RPS given actual remaining minutes | 13.64% | 13.46% |
| 95% interval for that reduction by game | 12.80–14.47% | 12.45–14.47% |
| 95% interval by UTC week | 12.65–14.75% | 12.50–14.34% |
| Teammate minute error change after full redistribution | +.0370 | +.0340 |
| Teammate minute error change after half redistribution | +.0142 | +.0147 |

The RPS reduction uses **hindsight**. At halftime the future workload
is unknown. All five statistics improved in that conditional test.
The joint log loss scores both realized counts and minutes under
a distribution issued before either is known. [Full results](study.json)
include gentler association, partial rank matching and low-minutes
subgroups. We preselected the highest expected remaining minutes on
each team and tested redistributing that player's eventual shortfall
or excess to teammates while conserving the team's expected total.
This worsened teammate minute error and failed the count tests.

## How well can we forecast workload at halftime?

The [timing inputs](timing.json) add substitution times, other players'
roles and at most 15 previously released appearances for the same
club and season. The primary challenger averages the original forecast
with a new one tilted toward a boosted regression estimate. Each Monday
uses released data through that cutoff. Changing pending labels leaves
prior histories unchanged. We also delayed training updates two days.

| Metric | Earlier baseline → challenger | Recent baseline → challenger |
|---|---:|---:|
| Absolute error in rounded minutes | 3.3435 → 3.3008 | 3.1419 → 3.1187 |
| Minute distribution RPS | 2.3460 → 2.3187 | 2.1938 → 2.1824 |
| Minute distribution log loss | 2.7820 → 2.7717 | 2.7152 → 2.7084 |
| Brier for two minutes or fewer | .03586 → .03556 | .04192 → .04172 |

The first three [minute metrics](predict.json) improved on both
calendars. The rare short-return test was inconclusive on recent
games. Updating [count forecasts](counts.json) from predicted
minutes reduced average relative RPS by .154% earlier but only
.00089% recently. The recent game interval for reduction was
[−.0894%, +.0955%] and exact log loss worsened by .000035.
The original halftime model stays in the pilot.

## Verification

[Scenario build](scenario.json) · [Numerical audit](verify.json) · [Market comparison](recent-market.json)

The browser implementation agreed with Python to within .000032
percentage points on 16,770 threshold-distribution scenarios for 86
players. This includes all minute bins, a four-minute limit with 35%
additional exit risk and a hard stop. Run
`sh research/replication/replay.sh sports` with the original caches
and Node on the path. Every comparison uses 20,000 paired resamples
by game and separately by week with adjustment inside each loss family.
Earlier games were used in subsequent training. Treat these as
sequential replications on two calendars from the same data source.

The updated quarter revision failed to add a reliable improvement over
the original quarter revision in both the [earlier](earlier-market.json)
and [recent](recent-market.json) price tests. Neither economic test
passed. Keep the workload model available for conditional analysis.
