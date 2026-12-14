# W301–309 · How much does the end of the game matter?

December 14, 2026 · [Portable tools](../../docs/finish.md) · [Plan](plan.md) · [Possession protocol](context.md) · [Soccer protocol](soccer.md)

**The lead helps predict remaining points. The last completed possession
helps predict the margin.** The effect was clearest in the final minute.
Pregame integration repaired much of the overtime frequency error, but
no pregame challenger cleared the promotion criteria. Neither revised
player pricing rule passed. Live systems remain unchanged.

## W301–302 · What was observable?

The [W17 archive](../possessions/README.md) contains 6,505 NBA games
from 2021–22 through partial 2026–27. Its exact score and lineup checks
admit 5,324. Check every extra period against team-minute duration and
verify that regulation ends tied exactly when additional time follows.
All 5,324 pass. The remaining games are excluded only from the main
possession history and in-game test. All 1,553 [W289](../paths/README.md)
games stay in the pregame assessments. [Audit](data.json)

The archive's running scores can disagree with possession points.
Use each completed possession's points at its end time. Events at the
decision timestamp are still ahead. This convention can differ from
the actual visible scoreboard during a free-throw sequence. W301
reconstructs a lead from final score less overtime and remaining points.
W306 independently sums completed possessions from the opening tip.
The resulting leads agree at every clock in the exact sample. Removing
every later play before deriving W306 inputs leaves all leads and prior
offenses unchanged across the full archive. The source is retrospective
and can contain corrections. Filtering by final consistency can select
easier games, so W307 repeats the comparison using every game and
internally recorded possession scores.

On Monday UTC use only games released by the boundary, with a modeled
12-hour lag after tip. Repeat with another 48 hours. Train through the
first three seasons before evaluating. Each clock has its own empirical
joint distribution of the two teams' remaining regulation points,
with 48 points of support per team. Pool reflected games, cap the
conditioning lead at 12, and shrink each cell toward pooled history
with 20 prior games. The observed lead still determines the final score
difference. The baseline ignores the lead when forecasting increments.
Future outcome mutations must affect later fits and leave earlier
outputs unchanged.

## W306–307 · The last completed possession

[Clock results](clock.json) · [Possession comparisons](context.json)

RPS sums squared errors across the cumulative probability distribution
of the remaining total or margin change. Lower is better. The bands
control groups signed leads by zero, 1–3, 4–6, 7–9 and 10 or more.
The previous-offense model conditions on lead from the last attacking
team's perspective. It adds 40 prior games from the lead model, falling
back to it on ambiguous last teams. This uses no information about
the next play or an unfinished possession.

| Seconds left | Season end | Games | Total RPS ignoring lead | Total with lead | Margin by bands | Margin with lead | Margin with last offense |
|---:|---|---:|---:|---:|---:|---:|---:|
| 120 | 2025 | 1,017 | 2.68732 | 2.58592 | 1.96764 | 1.97380 | 1.95116 |
| 120 | 2026 | 993 | 2.51497 | 2.42185 | 1.99896 | 1.99986 | 1.96338 |
| 120 | 2027 partial | 292 | 2.84397 | 2.77490 | 2.06306 | 2.06476 | 2.05037 |
| 60 | 2025 | 1,017 | 2.18259 | 1.97111 | 1.45381 | 1.45171 | 1.42350 |
| 60 | 2026 | 993 | 2.05936 | 1.84382 | 1.43312 | 1.42963 | 1.38870 |
| 60 | 2027 partial | 292 | 2.20793 | 2.01527 | 1.53395 | 1.52955 | 1.49319 |
| 30 | 2025 | 1,017 | 1.68042 | 1.40844 | .95028 | .94909 | .91897 |
| 30 | 2026 | 993 | 1.59369 | 1.27226 | .95207 | .95251 | .91110 |
| 30 | 2027 partial | 292 | 1.69644 | 1.45313 | .94271 | .94353 | .91886 |

At 30 seconds, lead conditioning reduced total RPS by 16.2%, 20.2%
and 14.3%. Simple bands captured much of it. Adding the last offense
reduced margin RPS relative to lead alone by 3.17%, 4.35% and 2.61%.
At 60 and 30 seconds it beat both margin controls under both game
and week resampling in both full seasons, including at the longer
delay and on the all-game diagnostic. Partial-season intervals included
zero. At 120 seconds the comparisons were mixed. Three-state log loss
for who finishes regulation ahead or tied did not improve consistently.

## W303–304 · Can we anticipate this before tip?

[Pregame results](pregame.json) · [Integration](pregame.py)

Estimate the two-minute lead with a discrete normal centered at
46/48 of the projected final margin. The scale uses earlier residuals
with 50 prior observations at 14 points. Integrate the transition from
every possible lead to regulation, retaining margins within ±100.
Resolve ties with the empirical overtime margin law from earlier
overtime games, reflected and smoothed with 20 prior observations
at scale six. A separate test retains W70 final margin probabilities
and uses the resulting overtime probability conditional on each
possible margin to mix W70's two total distributions.

| Overtime | Observed | W290 paths | No lead effect | Lead effect | W70 |
|---|---:|---:|---:|---:|---:|
| 2025–26 | 4.20% | 2.07% | 2.41% | 4.27% | 4.92% |
| Partial 2026–27 | 4.42% | 2.14% | 2.46% | 4.34% | 5.01% |

The lead model's overtime Brier scores were .040208 and .042416
against W70's .040267 and .042480. Matching the aggregate rate
does not establish better discrimination. Winner log loss was
.581513 and .616810 against .579631 and .617386. Holding W70 margins
fixed, paired exact score loss was 7.706669 and 7.683232 against
7.706717 and 7.682776. No comparison passed in both periods.
For the W290 exact margin diagnostic only, add half a pseudocount
per nonzero margin to avoid zero-probability observations. The initial
implementation reversed the direction of score change. The corrected
calculation uses ending margin minus starting margin and has an
[independent tie-probability test](../test_endgame.py).

## W305 · Substitute entire two-minute finishes

[Sampler](sampler.json) · [Native implementation](finish.cpp) · [Player and market results](score.json)

Replay 512 matched seeds per game, 795,136 draws in total. Leave the
first 46 minutes alone. Draw an earlier sequence from the simulated
lead group or pooled history using the same 20-game shrinkage.
Each weekly bank held 4,039–5,305 games. Resolve ties using W290
extra periods. Reuse the original team rotations and on-court
player weights. Credit points from the recorded sequences. Shot type,
assists and rebounds are approximate because a possession may include
multiple events. Neither team strength nor the current roster changes
the sampled sequence after the lead is chosen.

With replacement disabled, 2,048 control draws reproduced W290 game
and player arrays. Every revised path passes the W290 accounting checks.
Rotation summaries agree across all draws. The revised simulator
estimates overtime at 3.76% and 3.82%, below the analytic integration
above. Its player point RPS improved from 2.318835 to 2.317361 and
from 2.329848 to 2.328140. Both paired game and week intervals exclude
zero against W290. The W202 analytic reference still wins with 2.276632
and 2.284166. Winner log loss and total RPS worsened versus W290 in
both periods. The mean total rose from about 229.4 to 231.45.

At the [same 5,813 one-cent contracts](../paths/README.md#w295--test-the-one-cent-market-after-fees),
midpoint payout MSE was .189046. Quarter and full adjustments worsened
it to .189790 and .192142. With the original price limit, positive
bar volume and fees, quarter-strength simulated net at 1, 3 and 5
minutes was −7.83, −3.84 and −5.81. Full strength gave −12.83,
+3.53 and −0.13. Delays overlap. Bar prices cannot demonstrate fills.
No orders were issued.

## W308 · Halftime in five soccer leagues

[Score tables and controls](soccer.json). Across 5,255 matches in
2023–24 through 2025–26, conditioning a historical home/away score table
on halftime lead raised second-half exact log loss from 2.35693 to
2.36932. The [team-specific W205 model](../teamplay/README.md)
scored 2.28311. Correcting its rates by earlier observed versus
expected goals in each halftime lead group improved the mean to
2.28130. The weekly interval for the difference was [−.00448, +.00089].
Germany, Italy and Spain improved. England and France did not.
The four-day release check gave a similar result. Keep venue and team
strength in this model. The basketball effects do not automatically
transfer to soccer.

## W309 · Offline calculator

[Export manifest](explorer.json) · [Usage](../../docs/finish.md).
Use all 5,324 exact games released by December 14 at 00:00 UTC.
The latest modeled release is December 11 at 15:30 UTC. For Team A
up two with 60 seconds left, the estimated chance of finishing
regulation ahead is 59.2% if Team A just finished a possession,
67.4% if Team B did and 64.2% with no possession information.
These are pooled historical estimates. They omit timeouts, personal
fouls, the shot clock, specific teams and players.

## Replay

Use the [W289 environment and caches](../paths/README.md#reproduce)
plus [W17 possession data](../possessions/README.md). The replay
requires NumPy, DuckDB, the existing research dependencies and C++17.
It works offline with a single CPU thread. Run from the repository root.

```sh
research/endgame/replay.sh
python -m pytest -q research
STATSEYE_NBA_CACHE="$PWD/.data/nba" python -m pytest -q tests
```

The script regenerates and checks eight JSON outputs. The HTML
calculator digest is included in the export manifest. Comparisons use
20,000 paired bootstrap draws, simultaneous 95% intervals within each
metric family and separate clustering by game and week. The many
earlier studies on these archives are outside that adjustment. Future
testing requires timestamped observations before the clock boundaries
and separately captured prices for any economic comparison.
