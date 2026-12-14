# W278–288 · Predicting the first substitution and full-game workload

December 14, 2026 · [API and example](../../docs/substitutions.md) · [Player protocol](plan.md) · [Opening change protocol](opening.md) · [Balancing follow-up](balance.md)

**Coaches' previous substitutions improved forecasts of the first
change, minutes and shot attempts.** They gave a much smaller improvement
in full-game stat distributions. All three price adjustments made payout
forecasts worse. Keep the rotation model for further forward testing.
There is no evidence here to deploy an order strategy.

## W278–279 · Conditional replacement

[Source audit](data.json) · [Entrant scores](links.json) · [W12 source and timing](../stints/README.md)

Use 10,514 valid team games across seasons ending 2023 through partial
2027. The archived clock and box checks rejected 36 team games from
rotation history. Keep them in player evaluation. Reconcile intervals
on each side to five players through regulation. Remove continuing
players and exclude period boundaries and overtime. Across 180,773
change events there were 256,041 departing players, including 123,255
one-for-one changes. When two players depart together, credit each
arrival with half a replacement for each departure.

At 15 minutes before tip build one distribution for every possible
departing candidate. Use each team's last 30 valid released games
within the season with an eight-game half-life. Smooth previous entry
frequency, add four prior entries to each outgoing player's historical
replacement counts and weight choices by W9 participation with a 2%
floor for known candidates. Include unlisted arrivals as one option.
Exclude the outgoing player's own identity.

For scoring only, select the distribution for the actual departure.
In the three evaluation seasons 770 one-for-one changes on teams with
forecasts had an unknown departing player and were skipped. The
wrong-player control in the later tests shifts the projected effects
by one row within each roster.

| Season | Single changes scored | Unlisted entries | Team frequency accuracy | Directed pair accuracy | Log loss change and adjusted week interval |
|---|---:|---:|---:|---:|---:|
| 2024–25 | 27,417 | 355 | 14.48% | 31.29% | −.235 [−.252, −.219] |
| 2025–26 | 29,278 | 450 | 14.09% | 30.96% | −.236 [−.251, −.220] |
| Partial 2026–27 | 8,477 | 97 | 14.09% | 32.38% | −.251 [−.292, −.217] |

A symmetric model averages how often two players replaced each other.
It had slightly lower log loss than the directed model in all three
seasons. With a further 48 hours of delay, directed accuracy remained
between 29.7% and 30.2%. This conditional task allows choices who
may already be on court. No actual lineup enters the model.

## W280–283 · Minutes, shots and contracts

[Weekly replay](players.json) · [Ranking and execution](impact.json)

Start with [W212 personal](../memory/README.md) forecasts. Compute
workload changes relative to average minutes and shots over the last
ten valid team games including absences. Minutes here use regulation
time and shots use full box totals. Route those changes to possible
replacements using pooled entry frequency. The paired alternatives
add the difference from this pooled forecast and interactions with
projected minutes. The same ridge updates each Monday on previously
released appearances and reconciles the expected minute budget.

| Lower is better | W212 | Pooled correction | Directed pairs | Symmetric pairs |
|---|---:|---:|---:|---:|
| Minute MSE including absences | 31.3357 | 31.3662 | 31.1983 | 31.1904 |
| Attempt MSE among appearances | 11.5673 | 11.5563 | 11.5419 | 11.5401 |
| Minute MSE with a missing regular | 39.0173 | 39.0388 | 38.5723 | 38.5578 |
| Attempt MSE with a missing regular | 13.0507 | 13.0352 | 12.9842 | 12.9794 |

The two complete seasons include 73,525 candidates and 51,195
appearances. The missing-regular subset includes 18,008 candidates,
12,794 of whom played. At least one other player had averaged 25
or more regulation minutes and was projected below 10% participation.
Eligibility does not depend on whether that player actually sat.

Both paired models cleared both controls on minutes and shots. The
directed comparison with the pooled correction reduced minutes MSE
by 0.168 [0.093, 0.241] and shots MSE by 0.0144 [0.0002, 0.0288].
The incorrect assignments performed worse than the directed ones.
A further 48-hour delay to new history and corrections preserved both
primary wins. In partial 2026–27 the directed model reduced shot MSE
from 10.600 to 10.560 versus W212. The minute MSE improvement from
27.449 to 27.345 still had an interval including zero.

Full conditional count distributions used the earlier W11 annual
threshold calibration. The average relative ranked probability score
reduction versus W212 was 0.042% for directed pairs, below the 0.1%
screen. In the missing-regular subset it reached 0.124%, with an
uncertain 0.173% in the partial season. We also chose one beneficiary
per team game by largest predicted increase in minutes or attempts.
Among 1,252 eligible team games, the directed model changed the
pooled pick 106 and 82 times respectively. The resulting realized
gains versus W212 were only 0.095 minutes and 0.007 attempts, both
uncertain. Workload associations do not establish injury causation.

The [W170 cost test](../lateprops/README.md) uses 19,961 one-cent
contracts on known candidates across 341 games at T−14. Apply the
[W273 mapping](../ripple/plan.md) to the change in conditional means.
The blend uses half the directed difference versus W212. The other
two use the full difference versus the pooled correction. The
midpoint had payout MSE .195218. Dollar totals below are separate
delay scenarios using the modeled fee, original limit, and positive
minute volume. Bars cannot prove a fill.

| Policy | Payout MSE | Signals | Net at 1 min | Net at 3 min | Net at 5 min |
|---|---:|---:|---:|---:|---:|
| Directed | .195408 | 213 | −$0.62 | −$2.50 | −$5.67 |
| Symmetric | .195402 | 211 | −$1.04 | +$0.77 | −$3.84 |
| Blend | .195315 | 26 | $0.00 | −$0.70 | −$0.79 |

## W284–287 · First move without knowing who leaves

[Seasonal fits](opening.json) · [Balancing comparison](balance.json)

Predict both sides of the first within-quarter regulation change
before tip. Fit conditional logit models on prior seasons starting
in 2023–24, using W212 minutes and attempts and W218 projected starts
conditional on playing. Add historical first-change and all-game
frequencies. Multiply the two forecasts, remove named self-pairs,
then learn a further correction for specific pairs from prior
seasons. Score each team once, giving equal weight to each departing
and arriving player when several change at once. A group of two out
and two in puts a quarter of the target weight on each of four pairs.

The direct pair correction improved joint log loss against both
controls by game and by week in every season. It worsened the entrant
and departure marginal log losses. After seeing that result, we used
[iterative proportional fitting](../../docs/evidence.md) to restore
the individual forecasts while keeping the association between players.
The maximum marginal discrepancy was below 1e−12 in the main replay.

| Joint log loss | Team games | Role only | Add individual history | Add pair history | Restore marginals |
|---|---:|---:|---:|---:|---:|
| 2024–25 | 2,424 | 3.6113 | 3.3325 | 3.2721 | 3.2370 |
| 2025–26 | 2,430 | 3.7146 | 3.4365 | 3.3912 | 3.3497 |
| Partial 2026–27 | 666 | 3.6510 | 3.3780 | 3.2917 | 3.2793 |

In partial 2026–27, the balanced table improved by .0987 over
individual history, adjusted week interval [.0833, .1183]. The
extra .0124 improvement over the raw pair table was uncertain, with
an interval [−.0339, .0451]. The strict two-control follow-up
therefore remains inconclusive. Both original pair comparisons
held with an additional 48-hour history delay.

Timing gives the clearest answer for single changes. In 2025–26
on 1,341 single changes, history alone scored 3.3270, pairs 3.2277
and balanced pairs 3.1872. For simultaneous changes these scores
were 3.5712, 3.5925 and 3.5498. The joint score evaluates a selected
departure and arrival, without forecasting the size or time of the
batch. The next test should measure a completely new slate from
timely, confirmed lineups and subsequent play records.

## W288 · CPU snapshot and verification

[Export report](export.json) · [Usage](../../docs/substitutions.md) · [Offline replay](replay.sh)

The local snapshot covers 30 teams and uses 588,025 bytes. Its last
label release was December 11 at 15:30 UTC, before the December 14
00:00 UTC freeze. Independent one-team reconstruction with the proper
seasonal coefficients and cutoff-specific state matched all 666
partial-season cases within 3.4e−16. The final model was never run
backward. It requires external pregame inputs and fresh rotation
history for continued use. No live workers were modified.

Removing later rotations preserved all earlier W279 features to
1e−10. Changing unreleased responses left 127,159 earlier workload
forecasts identical, including 233 pending player outcomes. Removing
later history and swapping later opening targets preserved earlier
joint scores for 3,640 team games to 1e−9. The checks keep prior
pipeline inputs fixed. Historical release times are approximations
and archived records may contain later revisions.

Player comparisons use 4,000 weekly resamples stratified by season.
The other tests use 20,000 paired game and week resamples. Reported
95% simultaneous intervals adjust within each comparison family.
They cannot correct for repeated study of the same data.

To reproduce, activate the local research environment and run
`research/replacements/replay.sh` from the repository root. This
requires the pinned local rotation, box, W212, W218 and W170 caches.
The script recreates the snapshot and checks seven reports byte for
byte. The raw sources and generated arrays stay in ignored local
storage.
