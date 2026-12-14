# W310–315 · Can the last-minute improvement survive delay?

December 14, 2026. Retrospective, exploratory, no live changes or orders.
The W307 possession archive has game clocks only. The W7 bars stop
before tip. Acquire a separate wall-time archive from ESPN summaries
and Kalshi minute candles for the same 355 W7 games of 2026–27,
October 20 through December 10 Eastern. One game was inspected for
schema. Pin raw responses and retain coverage, identity and clock audits.

- W310. Join fixtures by date and both teams. Report tip mismatches
  and play timestamp problems. Confirm final score and payout. Collect
  both winner contracts from scheduled tip through four hours later.
  Do not use published win probabilities for fitting.
- W311. Repeat W307 with 0, 1, 3, 5, 10 and 15 seconds of lost game
  clock. Train only on observations released by Monday UTC. Grade
  the same final regulation margin on the same games with synchronized
  lead and previous offense, stale lead and previous offense, and stale
  previous offense paired with a fresh lead. Train for each information
  set. Compare to a current lead-only forecast. Changing later plays
  cannot change features. This is a game-clock stress test only.
- W312. At each one-minute wall-time endpoint choose the latest
  available ESPN state, assuming 0, 5, 15 or 30 seconds additional
  delay. Require monotone prefixes, use no future event to infer
  whether the clock runs. Score the first observed fourth-quarter
  state in (0, 120], (0, 60] and (0, 30] separately. Exclude
  quarter-end states. Match only simultaneous quotes, keep missingness.
  ESPN win probability is a retrospective comparator, with unknown
  availability and corrections. Report one-cent lines separately.
- W313. Fit a CPU model of eventual winner from score, clock, pregame
  strength and previous offense inferred from completed plays. Use a
  structural lead-only control, a learned score and clock model and
  the current home winner midpoint. Update weekly with released games
  only. Report Brier and log loss. Audit pending labels and clock cuts.
- W314. Apply restrained revisions to matched home midpoints. Compare
  zero, quarter and full strength, capped at eight cents, with the
  W170 one-cent surplus and fees. At 1/3/5 minutes require same limit,
  positive volume and a fresh observed still-live clock. Report missed
  and late opportunities, net, removing the best game and worst delay.
- W315. Test paired contract information using the complement of the
  away midpoint as a separate estimate. Observe mismatches and width.
  Require improvement versus the home midpoint at game and week
  simultaneous 95% intervals and positive returns at every delay after
  removing the best game before a promotion. Never infer fills or
  receipt timing from wallclock or bars.
