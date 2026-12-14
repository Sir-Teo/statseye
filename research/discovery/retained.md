# W420–425 · Separate disappearance of liquidity from a revised probability

The recent third week accounted for 101 of 163 threshold-level signals
from the W413 role model. In several large moves one side of a quote
hardly moved and the other side moved tens of cents on zero volume.
A midpoint forecast can profit in squared error by learning when an
offer disappears. W413 did worse than carrying the quote on the
6,657 lines still tight at five minutes. Freeze this follow-up.

* W420. Measure exactly how much of the original prediction gain is
  attributable to later widths of at most one cent, one to five cents,
  over five cents and missing prices. Split by endpoint volume, by
  week and by statistic. Report the results including all weeks and
  leaving out the third recent week. No revised eligibility.
* W421. Begin with every tight line, even if it vanishes. Primary
  observable movement is the five-minute midpoint change if still
  tight and before Q3, zero otherwise. Also check a one-cent endpoint
  with at least one contract of volume, a tight endpoint at one and
  three minutes, and each of the three W412 five-minute targets.
  Aim to identify genuine price discovery, not to infer trades.
* W422. Learn on earlier tight lines only in time order, borrowing
  older-season records when available. Fit deliberately low-dimensional
  no-intercept ridge corrections with the existing residual_replay.
  Use raw probability units, penalty 1 for all columns, 1-cent cap
  on predicted change. Clip target changes to ±5 cents only during
  fit, always score raw changes. Current price features are centered
  price, cube, one-minute and three-minute changes clipped to ±5 cents
  (zero for missing), current neighboring interpolation gap and mean
  change of other strikes clipped similarly. Compare a single signed
  role-minus-market gap clipped to ±10 cents, quotes alone, quotes
  plus that role gap, quotes plus a half-rate gap instead, and quotes
  plus pregame gap instead. Train separately for every target, release
  one minute after observation and repeat with another 48 hours of
  lag. Perturb future observations. Check recent cold.
* W423. Test combined role against zero, quotes, half-rate and pregame,
  solo role against zero and quotes against zero. Primary family of
  six contrasts for five-minute retained targets. Report same
  simultaneous adjustment across all seven targets as a sensitivity.
  Require both chronological halves and both game and week intervals
  favorable and improvement under extra delay, cold, dropping the best
  game and omitting week three. Report descriptive results for earlier
  data and for quotes retaining width, one near-even threshold per
  player, unresolved central thresholds, active and quiet subsets.
* W424–425. Compare frozen direction to subsequent payout and to the
  cost of immediate entry, including zero changes and unavailable
  endpoints. Report how many predictions actually cross W345 asks and
  fees. Include direction hit rate excluding flat labels, predicted
  magnitude and effect of restricting to one row per participant.
  Never use volume, width or presence at the endpoint for selection.
  No refit to realize a profit, no orders, no deployment.
