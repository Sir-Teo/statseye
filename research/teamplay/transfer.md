# W205 · Can the same aggregate constraint help outside basketball?

Use the 35 W20 soccer files under the existing hash manifest. Warm up for
four seasons and grade the last three in all five leagues. Every fixture
uses only earlier results within the same league, with a conservative
two-calendar-day delay from the match date. Pool neither teams nor
ratings across leagues. No prices. Predict both halves before kickoff.

For each side, learn league half rates by venue with 20 prior fixtures
centered at 0.65 goals per team per half, and venue-neutral club attack
and opponent concessions as ratios to expected goals by venue. Discount
past matches by elapsed days with a one-year half-life. Multiply
the league rate by both ratios. For each half add five prior goals to
the numerator and denominator of each ratio. For the full game use
ten. Compare three forecasts of the two halves.

1. Independent Poisson halves using their own estimated rates.
2. The same halves with their sum constrained by the full-game Poisson
   forecast, using the shared SumBridge. Retain goals zero to 20.
3. Split the full-game estimate by the league's historical first-half
   share for that venue. Ignore team-specific half preferences.

Primary metric is mean per-team log loss of the ordered pair of halves.
Also grade mean half RPS and log loss of full-time exact team goals.
Require improvement on both controls in overall pair loss with paired
week-bootstrap simultaneous 95% intervals, and favorable point estimates
in each league, before recommending the constraint. Average both sides
of a game first. Use 20,000 resamples. Report leagues, seasons, delays
of two further days and a future-outcome mutation control. Compare
the updated means against analytic Poisson splitting. Reused archives,
exploratory evidence only.

Archive completeness check before fitting found one match with no
half-time score (Union Berlin–Bochum, 14 December 2024). Exclude that
fixture from all updates and comparisons. Truncate the full-game count
to 20 for all three forecasts, including the independent halves.
