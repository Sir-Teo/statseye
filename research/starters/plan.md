# W49–51 · Pregame player roles under incomplete information

Written before scoring. Existing W12 data and outcomes have been studied
repeatedly. The current motivation is a missing lineup feed and 10,227 of
73,525 W12 forecasts whose adjusted start probability exceeds the original
participation forecast. W12 estimates the two quantities separately.

## W49 · Receipt audit

Replay December 13, 2026 from immutable raw lineup responses. A response
becomes eligible only when its poll finishes and within 150 seconds of
receipt, with an HTTP clock no more than 150 seconds behind receipt.
Check both teams against the NBA catalog and ESPN schedule. Compare valid
responses under the collector then in service to re-parsing all saved
responses with today's duplicate-row handling. Never fill live ledgers.
At 90, 60, 45, 30, 20, 15, 10 and 5 minutes before scheduled tip count
complete expected and confirmed fives, plus their agreement with final ESPN
starters. Verify final players by team and unique name resolution. Only
position-bearing active players count. Distinguish a confirmed roster from
a confirmed starting five. Measure first eligible confirmations and revisions.

## W50 · Roster probabilities

Freeze W12 inputs at T−30 and retain every candidate. Compare three
alternatives. First, condition mutually exclusive starting, playing off the
bench and nonparticipation probabilities on exactly five starters. This
keeps W12 starting marginals while changing participation. Second, hold
participation fixed and shift conditional starter logits by a common team
intercept until the expected number of starters is five. Third, recalibrate
starter logits from earlier seasons' released W12 predictions and then use
the same constrained shift. Include five anonymous candidates with 2% start
priors for incomplete lists in each approach. Score starter Brier and
binary log loss for the latter two against W12. Score play Brier and log
loss against W9 for the first. Six comparisons, paired bootstrap weeks
within seasons, 10,000 draws and simultaneous 95% intervals. Include
independent estimates and W12 in all reports. Inspect joint three-state
log loss on coherent models. Stress unavailable feedback and permutations.
No actual starter flags at prediction time.

## W51 · Downstream effects

Run W12's weekly adjustments with the two new conditional probabilities.
Keep the same candidate list, W9 participation, W11 base, training delays
and W12 conditional distributions pipeline. Check exact W12 parity. Test
unconditional minutes MAE and mean relative change in RPS over the five
count stats on appearances for both approaches against W12. Four paired
comparisons. Score seasons ending 2025 and 2026, show partial 2027 apart.
Do not alter the live lineup trial or claim that improved roster estimates
establish a trading advantage.
