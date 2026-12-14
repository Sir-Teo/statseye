# W312–315 implementation choices

The first 22 summaries included out-of-order timestamps. Freeze before
grading. Use feed order and the running maximum reported timestamp, so
a late play blocks the rest of the sequence. If a play lacks wallclock,
stop there. At a minute endpoint consume only the longest contiguous
prefix with timestamps strictly before endpoint minus assumed lag.
Compare results for lags 0/5/15/30 real seconds. Reject a state older
than 60 seconds, incomplete periods and finished regulation. Never skip
the first observed state in a clock window because of missing prices.
Also flag decisions already past the reported end of regulation in a
separate ex-post audit. Grade without that exclusion, and disallow paper
matches at or beyond the reported end. No time dilation assumptions.

A defensive rebound identifies the other side as previous offense.
A turnover or made field goal identifies the acting team. A made final
free throw counts as a change, earlier attempts do not. Use unknown
during unresolved free throws, pending rebounds or jump balls.
No clock extrapolation between plays. Prior-offense reconstruction is
approximate. Use the most recent ESPN comparator tied to the last play
itself, if present. Never include it in model inputs.

Use a structural normal approximation at 1.9 points standard deviation
per square root of 30 seconds and 50% ties, then penalized logistic
models for the eventual winner. Use earlier W301 histories observed
every five game seconds through the last two minutes. Give each game
one unit of training weight. Include a score and clock fit and a
second fit adding team strength from W66 and prior offense.
Keep symmetries by using signed inputs. Update on Monday UTC before
the game, after 12 hours from scheduled tip. Compare against home
midpoint and forecast revisions of midpoint toward the second fit,
also toward the complementary away quote. Primary result is the first
120-second state with five seconds added feed lag. Use exact minutes
and one contract. All lines and one-cent subsets, other lags and
clock windows are diagnostics. Do not add overlapping returns.
