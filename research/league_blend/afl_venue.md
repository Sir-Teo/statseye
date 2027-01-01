# Team differences in Australian football home advantage

## Decision rule

Use the [Australian football winner benchmark](afl_shared.md) against
v54. The last change to these forecasts was [v29](afl_month.md).
Develop on 2008–17 and freeze the rule before scoring 2018–24. Require
lower game-weighted half Brier and natural log loss and at least as much
correct-pick credit, with season restarts and separately with continuous
history from 2008. Split credit among joint favorites.

Use automatic draws without promotion. Score once two earlier results
including a win are available. Withhold each entire UTC date. Preserve
Quick, Adaptive, draws, first appearances, neutral forecasts, all rating
updates and other sports. Report each season, paired intervals resampling
whole seasons, and shifts supporting and opposing the current favorite.
Keep the rule fixed after evaluation. These historical seasons have
informed other studies, so results are retrospective.

## Fixed calculation

For each team's earlier non-neutral games, keep the listed host's
margin and half the log ratio of Quick's home and away probabilities
before that date. Use zero for the latter before scoring starts.
Divide each margin by Adaptive's current root mean square margin
and subtract the stored half log ratio. This approximates how much
better the host did than expected in units of a typical margin.
Keep the host's perspective even in games the team played away.

Let H and A be the team's counts as host and visitor. Average the
residuals separately in each role, then take the mean of those two
averages. Call it M. Weighting both roles equally reduces the effect
of strong teams playing mostly at home. Let N = 4HA / (H + A), which
equals the game count when the schedule is balanced. Give each team
an estimate M × N / (60 + N), or zero if either role is missing.
Use all available seasons. Listed roles cannot establish where the
game was played or how far a team traveled.

For a non-neutral game between returning teams with a positive scale,
add 0.40 times the **sum** of their estimates, clipped to ±0.15, to
the final home win log odds given a decisive result. A team whose
hosts tend to outperform expectations contributes to a higher home
probability in either role.

## Development

We compared margins and outcomes with and without subtracting earlier
expectations from Quick, Adaptive or Blend. We examined both teams
and each separately, earlier head-to-head games, equal weighting of
roles, shorter windows, and several amounts of shrinkage and weights.
We preferred the balanced Quick comparison over all history for its
performance in both halves of 2008–17. The later half barely improved
with restarts. Selection on these data favors the chosen calculation.

In the [development replay](afl_venue_development.csv), half Brier
fell from 0.202659 to 0.202552 and log loss from 0.622706 to 0.622464
in 1,875 games with restarts. Four picks changed and each forecast
got two right. With continuous history the scores fell from 0.195717
to 0.195299 and 0.605324 to 0.604201 in 1,900 games. The trial got
11 of 16 changed picks right. Both losses fell in six seasons with
restarts and eight with continuous history.

## 2018–24 decision

**Keep v54.** With a restart both probability losses rose and two
correct picks were lost. Continuous history improved all three metrics.
The [full comparison](afl_venue.csv) includes results by season.

| History | Games | Half Brier, v54 → trial | Log loss, v54 → trial | Accuracy, v54 → trial | Net correct |
|---|---:|---:|---:|---:|---:|
| Restart | 1,345 | 0.216384 → 0.216500 | 0.653338 → 0.653581 | 65.35% → 65.20% | −2 |
| Continuous | 1,359 | 0.211274 → 0.210772 | 0.643083 → 0.642001 | 66.59% → 66.96% | +5 |

With restarts the trial got three of eight changed picks right. Both
losses fell only in 2018 and 2023. With continuous history it got
13 of 21 changed picks right. Both losses fell in five of seven seasons,
with 2018 and 2022 the exceptions. Four extra correct picks came
from 2023. In both histories the direction of the overall changes in
probability scores held separately when the adjustment backed the
favorite and when it favored the underdog.

The paired 95% intervals below use 20,000 resamples of seven whole
seasons. All include zero. Negative loss changes favor the trial.

| History | Half Brier change | Log loss change | Accuracy change, percentage points |
|---|---:|---:|---:|
| Restart | −0.000102 to +0.000329 | −0.000251 to +0.000732 | −0.562 to +0.219 |
| Continuous | −0.001096 to +0.000155 | −0.002313 to +0.000323 | −0.287 to +1.048 |

Scaling the adjustment down cannot pass the restart log loss test.
At zero weight the derivative of mean log loss was +0.00020010 for
scaling the final shift and +0.00019622 for mixing probabilities.
Log loss is convex along each path with fixed draws, so any positive
weight up to the tested value raises restart log loss.

## Which history mattered?

After the decision, we [crossed the two forecasts and two venue
estimates](afl_venue_history.csv) on the same 1,345 games. The venue
estimate includes its original margin scale and earlier Quick odds.
Each row compares against the given v54 forecast without an adjustment.

| Forecast history | Venue history | Half Brier change | Log loss change | Net correct |
|---|---|---:|---:|---:|
| Restart | Restart | +0.000117 | +0.000242 | −2 |
| Restart | Continuous | −0.000563 | −0.001225 | +4 |
| Continuous | Restart | +0.000112 | +0.000231 | −3 |
| Continuous | Continuous | −0.000521 | −0.001137 | +5 |

The direction followed the history used to estimate venue effects
under either baseline. The 14 additional games with continuous history
had higher losses and no net change in correct picks. A future test
of this effect should distinguish evidence that persists across
seasons from variation within a single season. The mixed rows are
diagnostics only. A restart has no previous seasons from which to
estimate venue effects.

## Reproduction

Use the [local benchmark setup](sports.md#reproduce). The [fixed
trial](afl_venue.py) checks the control against [v29](afl_month.csv).
The [history comparison](afl_venue_history.py) reproduces both trial
totals before checking the common games.

```sh
python -m research.league_blend.afl_venue --development --check
python -m research.league_blend.afl_venue --check
python -m research.league_blend.afl_venue_history --check
```
