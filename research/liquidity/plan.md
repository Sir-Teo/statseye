# W116–120 · Can a posted bid capture a small forecast?

Exploratory after W103–114. The price, settlement and aggregate volume
data have already been examined. Largest absolute price + sports move
1.22¢, 6,827 moves at least 0.1¢. Lock before acquiring the trade tape.
No accounts, order submission or claim of actual execution.

## W116 · Cost hurdle

Take W103's issued sports, price, ladder and combined midpoint forecasts.
On all 21,116 W102 issues reproduce W82, including the cent surplus rule,
at delays one and three minutes. Also report perfect instantaneous
entry and exit with the same spread and the model's exact midpoint,
fractional and whole-cent rounding and fee-free sensitivity. Break down
the predicted move, observed mark and settlement by direction. Separate
0.1¢ or larger sports signals from weaker ones. Zero shifts abstain.

## W117 · Reconstruct the trades

On all W102 questions with a valid bid at either delay (an exact two-sided
book with positive spread up to one cent), fetch W16 public trades for
every ticker with any positive reported volume in minutes two to five.
Check 128 inactive tickers by lowest SHA256 of the ticker. Verify integer
volume by minute, trade IDs, times, direction and prices. Retain missing
quotes and missing volume flags. Zero reported activity or absent bars
give no matching evidence. If the negative control contradicts this
assumption, collect all remaining eligible tickers before scoring.
Use fixed clocks and prices. Archive longer trade windows for later
analysis but exclude trades at or outside the matching boundaries.

## W118 · Direction, queue and adverse selection

At issue freeze the side of W103 sports relative to midpoint. Use all
nonzero shifts and separately those of at least 0.1¢. Join the bid after
one or three minutes if eligible and leave it until the fifth minute.
W16 assumptions, one unit, include fractional payouts, use quote
complements for NO. Require 100 ahead as primary. Also first, 1000 ahead
and through only. Repeat with five seconds extra latency. Charge W16
maker fee, gross and cent-rounded sensitivity. Measure unconditional
net at settlement and the difference against choosing the opposite
side under the same rule. Zero for no entry. Eight primary contrasts
(two groups, two delays, two comparisons). Require positive lower
bounds at both delays and no negative stress result for promotion.
Report fifth-minute marked returns on matched observations where marks
exist, exit at opposite ask with a taker fee else hold, and missed marks.
Restrict to fully reconciled volume for sensitivity.

## W119 · Information versus selection

For primary queues compare the same side's fifth-minute price move
from the delayed midpoint among matched and unmatched eligible bids,
and determine whether the selected side outperforms the other side
in marked value including missed trades at zero, using only opportunities
where an exact fifth-minute price exists. Four simultaneous tests (two
groups and two delays). Missing-as-flat, strict and additional lag are
diagnostics. A midpoint mark alone is never a promotion criterion.

## W120 · Earlier forecasts and realistic costs

Use W86's settlement model W24 instead, oriented to whichever side has
higher model surplus after bid and maker fee. Freeze that side at T−30
and require at least 1¢ surplus after repricing at the delayed bid, no
switching. Same W118 simulation, four primary comparisons (settlement
and opposite per delay). Include the original issue hurdle separately
as a sensitivity. Do not mix payout and movement models based on scores.

Use 20,000 paired Eastern game-date bootstrap draws with family-wise
Bonferroni percentile intervals per wave. Keep every date represented
even on days without a signal. Dates and events overlap earlier tests.
