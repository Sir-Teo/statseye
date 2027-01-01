# Tennis confidence and former opponents’ later results

## Decision rule

Use the [tennis confidence benchmark](tour_balance.md) against
[v47](v47.csv). Develop on ATP and WTA in 2025. Fix one calculation
before scoring 2026 with a restart and separately with history from
2025. Require strictly lower match-weighted half Brier and natural log
loss across the two tours together in each history. Keep every favorite
including ties, Quick, Adaptive, draws, debuts, non-neutral forecasts,
earlier learning and other sports unchanged. These historical seasons
have informed earlier studies. Keep the rule fixed after evaluation.

Use only results available before the current UTC date. Score after two
earlier results including a win. Report both tours, paired resampling
of whole weeks, a three-day reporting delay, matches excluding
retirements and the first 60 days separately from later dates.

## Calculation

For each of a player's matches in the preceding 90 days, including
day 90, look up the opponent's results **after that match date and
before today's date**. Use only results already reported. Compute
(wins − losses) / (matches + 8) over that interval. Count draws as
matches. Include rematches. Sum the values and divide by the player's
match count in the window plus two.

In neutral fixtures between returning players, add both players'
values together. Multiply by 0.40 and clip to ±0.15. Multiply this
adjustment by the current log odds of a decisive win for player one
divided by 0.30, clipped to ±1. Add the result to the same log odds.
This changes the distance to even odds by at most half near a tie.
Keep the draw probability fixed. Skip draws at or above one third
and differences between the two win probabilities no larger than
1e−15. This change affects confidence only.

## Development

The [match spacing study](tour_spacing.md) tested a separate change
to winner picks. Here we asked whether both players' previous
opponents could tell us something about confidence. We compared
opponents' subsequent activity, wins, next results and net records.
We tried separating earlier wins and losses, comparing the players'
rates, and adding them together. For net records we compared
windows from 45 to 120 days, one to 16 extra games at zero net wins
and multipliers of 0.20, 0.40 and 0.60.

The 90-day calculation with eight extra games and a multiplier of
0.40 reduced both losses in all 15 [development comparisons](tour_follow_development.csv).
These include each tour before and after July, plus fresh starts in
March, May, July and September. At 0.60 one loss rose in one of
these comparisons. Across 5,865 games using the full 2025 season,
half Brier fell from 0.222697 to 0.222580 and log loss from 0.635560
to 0.635272. These comparisons overlap and informed the choice,
so the apparent gains may be optimistic.

## 2026 decision

**Adopt the confidence adjustment in experimental Blend v48.**
The [paired replay](tour_follow.csv) lowered both losses on ATP
and WTA together in each required comparison. Every favorite
stayed the same. Accuracy remained 63.40% with restarts and
65.40% with 2025 history. The small pooled gain with continuous
history came from WTA. Both losses rose slightly on ATP.

| Tour | History | Matches | Half Brier, v47 → v48 | Log loss, v47 → v48 | Adjusted |
|---|---|---:|---:|---:|---:|
| ATP | Restart | 2,808 | 0.225667 → 0.225622 | 0.642480 → 0.642373 | 2,403 |
| WTA | Restart | 2,702 | 0.217216 → 0.217071 | 0.622115 → 0.621809 | 2,304 |
| Both | Restart | 5,510 | 0.221523 → 0.221429 | 0.632493 → 0.632289 | 4,707 |
| ATP | Carry 2025 | 2,810 | 0.219219 → 0.219249 | 0.628736 → 0.628796 | 2,606 |
| WTA | Carry 2025 | 2,705 | 0.212026 → 0.211861 | 0.610600 → 0.610266 | 2,520 |
| Both | Carry 2025 | 5,515 | 0.215691 → 0.215626 | 0.619841 → 0.619707 | 5,126 |

We resampled 49 Monday–Sunday weeks in pairs 20,000 times, keeping
both tours and both forecasts together. The 95% intervals for v48
minus v47 included zero for both losses under both histories.

| History | Half Brier change | Log loss change |
|---|---:|---:|
| Restart | −0.000189 to +0.000004 | −0.000418 to +0.000019 |
| Carry 2025 | −0.000196 to +0.000076 | −0.000449 to +0.000202 |

The [timing split](tour_follow_timing.csv) shows that the gain
with 2025 history came from the first 60 days. In the following
4,337 matches half Brier rose from 0.2159950 to 0.2159954 and
log loss from 0.619928 to 0.619963. With a restart, both losses
fell in each period. Neither the repeated use of these seasons
nor the uncertainty intervals support a claim of a future advantage.

### Checks

* Delaying results by three days left every favorite unchanged.
  Across 5,484 restart matches, half Brier fell from 0.222680 to
  0.222612 and log loss from 0.635091 to 0.634943. With 2025
  history on 5,515 matches the corresponding changes were 0.216552
  to 0.216483 and 0.621461 to 0.621317.
* Excluding retirements from scoring, half Brier fell from 0.219793
  to 0.219690 with a restart and from 0.213503 to 0.213420 with
  continuous history. Log loss fell from 0.628635 to 0.628406 on
  5,370 matches and from 0.614740 to 0.614563 on 5,375 matches.
  Both losses also fell when combining this exclusion with the delay.
* The other seven sports in the [eight-sport replay](v48.csv) kept
  identical forecasts. Over 33,720 games with restarts, half Brier
  fell from 0.2490899 to 0.2490746 and log loss from 0.7597973
  to 0.7597640. With continuous history on 34,043 games, half Brier
  fell from 0.2457169 to 0.2457064 and log loss from 0.7519554 to
  0.7519338. The [433-season archive](archive.md) excludes tennis.

## Reproduce

Use the [local tennis inputs](../universal/tennis.md) and
[benchmark setup](sports.md#reproduce). The [study](tour_follow.py)
counts subsequent results directly. The [implementation](../../src/statseye/league_blend.py)
subtracts each opponent's cumulative record at the end of the
meeting date from its latest record. The checks compare these
calculations on each fixture and verify the [v47 control](tour_runs.csv).

```sh
python -m research.league_blend.tour_follow --development --check --workers 6
python -m research.league_blend.tour_follow --check --workers 6
python -m research.league_blend.sports --version v48 --check --workers 5
python -m research.league_blend.sports --version v48 --generic --check --workers 5
python -m research.league_blend.archive --version v48 --check --workers 5
```
