# W289–300 · Joint forecasts and simulated games

December 14, 2026 · [API and scenario guide](../../docs/paths.md) · [Original study](plan.md) · [Follow-up](followup.md) · [Three sports](sports.md)

**Keep the existing game and player forecasts.** Use the simulator to
inspect scenarios and test interactions. Use a simple estimate of how two
events move together as the first benchmark whenever both probabilities
are already available. No simulation-based price adjustment passed.
All studies here are retrospective and use previously explored archives.

## W299–300 · What carries across sports?

For each game, ask whether the home team wins and whether it reaches a
pregame scoring threshold. Choose the threshold closest to a 50% chance,
with a minimum of two so a home win below the threshold is possible.
A draw counts as a nonwin. Compare the probability assigned to the observed
one of four outcomes. Lower log loss is better. Every model keeps both
individual probabilities fixed.

| Sport | Games | Independent | Pooled correlation | Constant log odds | Score grid | Scaled grid |
|---|---:|---:|---:|---:|---:|---:|
| NBA | 8,289 | 1.298191 | 1.223063 | 1.220928 | 1.220814 | 1.220833 |
| NFL | 1,359 | 1.331278 | 1.209870 | 1.209397 | 1.208754 | 1.208887 |
| Soccer | 5,255 | 1.265366 | 1.119023 | 1.116697 | 1.117152 | 1.117153 |

The home team's score contributes directly to whether it wins. This
makes independence a weak benchmark. The constant model beat it in
each of 15 season splits, also with another 48 hours of feedback delay.
The simultaneous 95% weekly intervals for that difference were
[−.08790, −.06663], [−.15145, −.09240] and [−.16926, −.12780].
The score grid's differences against the constant model were much smaller.
All three weekly intervals included zero. Neither grid method qualified
against all three references.

[Code](sports.py) · [Season results and uncertainty](sports.json).
NBA and NFL use the [W66 score model](../joint/README.md) for seasons
ending 2020–26 and NFL seasons 2021–25 respectively. Soccer uses
[W205](../teamplay/README.md) from 2023–24 through 2025–26. Each sport
has separate state. The constant model averages 21 candidate log odds
ratios from 0 to 5. The scaled model averages 21 multipliers from 0 to 2
on the grid's log odds ratio. Each Monday UTC, update weights by likelihood
using newly released scores. Start with uniform weights and warm up on
earlier years. This tests a shared calculation and sport-specific inputs.
It does not measure a new sport's accuracy before collecting its own data.

## W289–292 · Can simulated games replace the NBA forecasts?

[Inputs](data.json) · [Kernel](path.cpp) · [Replay statistics](engine.json) · [Scores](score.json)

Match 1,214 games in 2025–26 and 339 in partial 2026–27 with both
sides available. This gives 46,596 candidate player rows. For W289
use W70 game forecasts at T−30, W9 availability at T−15, W218 starter
probabilities if playing, W212 and W280 production forecasts and
[opening substitutions](../replacements/README.md) learned from
4,846 and 7,276 prior team observations. The latest rotation history
was available at least 9.75 hours before the decision. The native sampler
receives only a game seed and pregame arrays. Labels live in a separate
file. Results use historical release assumptions, including 12 hours
after tip for final boxes. Real provider latency may differ.

W290 generated 256 draws per game for each of four variants, or
1,590,272 games on one CPU thread. The history variant uses W212 and
historical opening pairs. Fixed and linked use W280 and balanced
opening pairs. Fixed turns off the rotation strength effect on scoring.
History and linked differ in multiple inputs. Repeat uses a second
seed for linked. The reported simulated column combines linked and
repeat for 512 draws per game.

| Metric | 2025–26 reference | Simulated | 2026–27 reference | Simulated |
|---|---:|---:|---:|---:|
| Winner log loss, W70 | .579631 | .586870 | .617386 | .619974 |
| Margin RPS, W70 | 7.86483 | 7.96486 | 7.86755 | 7.99061 |
| Total RPS, W70 | 10.64841 | 10.67541 | 10.49102 | 10.49488 |
| Minutes MSE, W280 | 31.02359 | 31.10982 | 27.38651 | 27.41040 |
| Points RPS, W202 | 2.276632 | 2.318835 | 2.284166 | 2.329848 |

RPS sums squared cumulative probability errors across integer thresholds.
Absences contribute zero to points and minutes. Simulated win fractions
use half a pseudocount per side. The report includes a simulation variance
correction for squared errors and a second analytic player benchmark,
W219. A bounded weekly blend learned on earlier released residuals
scored 2.275951 and 2.284292 on points. Its small first-season gain
did not repeat. Giving it another 48 hours of delay did not establish a
consistent win.

### What happens inside a path

- Sample appearances and candidate minutes. Allow five distinct unnamed
  reserves to cover missing roster mass. Perturb minutes with five-minute
  standard deviation, project to 240 team minutes bounded by 1 and 48
  per active player, then round with a shared random offset. Rank starters
  with perturbed conditional odds. Try an eligible first substitution at
  minute 4–7. Remaining minute budgets take priority.
- Choose five different players each minute. Use a common pace around
  100 possessions per side, adjusted by projected total. Fit the two-point
  event rate to each team's target after accounting for extra chances.
  The linked model adds 0.35 times the difference between sampled and
  pre-override scoring strength to expected team points. Credit shots,
  free throws, assists and rebounds to eligible players. Offensive rebounds
  can extend a possession to four chances.
- Resolve ties in five-minute overtime periods with the closing five,
  raising after 16 extra periods. Verify minutes, appearance counts,
  rebounds, shot identities, scores and overtime. Reordered games and
  longer simulations reproduce the same initial paths. Separate streams
  govern the two rotations and scoring.
- Linked averaged 100.28 regulation possessions per side, 229.47 total
  points, 10.72 active players and 20.32 regulation substitutions per
  side including breaks. The simulation uses hand-set rates, equal
  possession counts and a one-minute clock. It omits foul trouble,
  missed free throws, endgame tactics and score-driven coaching changes.

### One injury scenario

For Utah at home against Los Angeles on October 25, 2026, change Luka
Dončić's appearance probability from 99.59% to zero. With seed 290 and
16,384 paired draws, Utah's win estimate rose from 34.48% to 46.82%.
Mean scores changed from 114.4–121.0 to 114.4–115.7. Sampling error for
the difference was 0.44 percentage points. The model keeps the other
listed players' participation inputs, skill estimates and original game
environment fixed. This measures sensitivity under those assumptions.
The demonstration does not validate an injury effect. The
[command](../../docs/paths.md#inspecting-a-historical-rotation) produces
a standalone report with player workloads and a minute-by-minute trace.

## W293–294 and W297–298 · Team win and player scoring

[Association results](pairs.json) · [Role and contract results](transfer.json)

Keep W70 team win and W202 player scoring probabilities fixed. For players
with at least 70% projected participation choose the scoring threshold
nearest 50% with minimum one. Simulated tables add half a count per
cell. Transfer the resulting log odds ratio at full or half strength.
The pooled model estimates correlation from released residuals with
25 prior units in its denominator.

| Four-outcome log loss | 2025–26, 23,300 rows | Partial 2026–27, 6,646 rows |
|---|---:|---:|
| Independent | 1.272412 | 1.309984 |
| Pooled correlation | 1.270453 | 1.306308 |
| Simulated | 1.270744 | 1.306299 |
| Half strength | 1.270370 | 1.306861 |
| Weekly role regression | 1.270120 | 1.305819 |
| Role plus simulation | 1.270163 | 1.305810 |

The first three alternatives beat independence under both game and
week resampling in both periods. The simulation failed the stronger
test against pooled correlation. Adding projected role, production,
availability, starting chance and team win imbalance gave small gains
with inconclusive intervals. On 5,798 T−14 points contracts, replace
the player probability with the quoted midpoint and use fractional
settlement as a soft outcome. Loss was 1.188542 for independence,
1.185179 for pooled, 1.184669 for role and 1.184580 for role plus
simulation. The same ordering held for 5,788 played, binary outcomes.
There is no quoted joint price in this comparison.

## W295 · Test the one-cent market after fees

[Paper results](market.json) · [Execution rules](../lateprops/execution.py)

On 5,813 T−14 points contracts in 339 games, adjust midpoint by the
difference between simulated and W202 tails conditional on playing.
Try quarter and full strength, each capped at eight cents. Leave three
prices unchanged when there are no simulated appearances. Payout MSE
worsened from .189046 to .189808 and .192186. Both game and week
intervals excluded zero in the unfavorable direction.

| Change | Signals | 1 min matched / net | 3 min matched / net | 5 min matched / net |
|---|---:|---:|---:|---:|
| Quarter | 508 | 103 / −9.55 | 110 / +0.06 | 113 / −3.71 |
| Full | 3,388 | 424 / −13.37 | 453 / +2.49 | 494 / +2.40 |

Each column is an alternative delay for the same decisions. Require a
later bar price no worse than the original limit and positive reported
volume. Deduct fees on one contract per match. Removing the best game
turns both three-minute results negative. Bars cannot confirm fills,
depth or queue position. Neither rule qualifies. No orders were sent.

## W296 · Repair overtime frequency

[Reweighting results](overtime.json). Raw overtime frequencies of
2.07% and 2.14% were well below observed 4.20% and 4.42%. Reweight
whole paths to W70's 4.92% and 5.01% estimates, then also impose its
margin bands split at −15, −7, 0, 7 and 15. All games had support.
Median effective sample sizes were 468 and 470 of 512. Margin RPS
improved to 7.88325 and 7.89465, still worse than W70. Winner forecasts
match W70 by construction. Player point scores barely moved.

## Reproduce

Use the [research environment](../decisions.md#6-reproduce-and-audit)
and a C++17 compiler available as `c++` or `CXX`. The historical replay
requires the pinned caches for [teamplay](../teamplay/README.md),
[teammates](../teammates/README.md), [replacements](../replacements/README.md),
[late props](../lateprops/README.md), [joint scores](../joint/README.md)
and [soccer](../soccer.sha256). Run at the repository root.

```sh
research/paths/replay.sh
python -m pytest -q research
STATSEYE_NBA_CACHE="$PWD/.data/nba" python -m pytest -q tests
```

The offline script rebuilds eight outputs in `.data/paths` and compares
each to the pinned JSON here. Native floating point and archive bytes
can vary by platform. The synthetic tests run without historical archives.
Run the two suites separately because some test filenames overlap.

Paired intervals use 20,000 bootstrap draws, clustered separately by
game and week, with simultaneous 95% coverage targeted within each
comparison family. Adjustments do not cover all prior research. Partial
NBA data has only eight weekly clusters. Future-label mutation checks
keep the earlier predictions fixed while changing later fits. Delay
tests apply to newly learned components with upstream forecasts frozen.
Fresh observations with recorded receipt times remain the next test.
