# Basketball home advantage and the size of earlier margins

## Decision rule

Compare with v54 using the [basketball benchmark](basketball_road.md).
Develop on NBA seasons ending in 1990–2004 and 2017–22. Fix the rule
before evaluating the NBA in 2023–26 and pooled transfer games from the
2005–15 NBA and 2012–26 WNBA. Exclude NBA 2026–27. Restart each season
and separately carry history from 2017, 1990 and 2012 respectively.
Previous studies have used these seasons. Keep the rule fixed after
evaluation.

Require lower game-weighted half Brier and natural log loss for the
recent NBA, pooled transfer and [wider basketball archive](archive.md)
with each history. Require more correct picks across recent NBA and
transfer combined and no net loss of picks in the archive, separately
for each history. Share credit among joint favorites. Report each
transfer league, games after [swings in form](swing.md) and the two
shorter archive restart windows. The archive overlaps the other samples.

Score after two earlier results including a win, or 20 results for
the continuous archive. Withhold each entire UTC match date. Preserve
Quick, Adaptive, draw probabilities, season debuts, neutral fixtures,
rating updates and all other sports.

## Fixed calculation

Use every earlier non-neutral game, carrying records across seasons
when available. Separately average the absolute final point margin of
a team's home and away games. Give the two roles equal weight. Divide
this average by the current league root mean square margin S. Call
the result M. With H home and A away games, set N = 4HA / (H + A).
The team's estimate is

    (M − 0.80) × N / (60 + N)

Use zero if either role is missing. Both a large win and a large loss
raise M. The reference of 0.80 approximates the ratio of the mean
absolute value to the root mean square for a centered normal variable.

In a non-neutral game with positive S and both teams returning this
season, sum their estimates. Multiply by 0.60 and clip to ±0.15.
Add this to the host's log odds of winning given a decisive outcome
only if Quick and Adaptive both strictly favor the side whose chance
would decrease. With large margins the adjustment helps the host,
with small margins the visitor. Earlier neutral games count only
toward appearances and the league scale in this calculation.

## Development

The [Australian football trial](afl_venue.md) suggested testing whether
past home advantage would persist in basketball. Applying its formula
to returning teams in the development games lost 26 correct picks with
restarts and 15 with continuous history, including losses of nine and
six where Quick and Adaptive disagreed.

We compared margins, outcomes, absolute margins, forecasts and errors
by venue, varying the window and whether both components had to agree.
The absolute margin comparison with equal weight for home and away
was promising when both components favored the other side. We checked
centering from 0.75 to 0.85, different amounts of shrinkage and
multipliers from 0.40 to 1.20. With 60 games of shrinkage and a
multiplier of 0.60, both probability scores fell in both periods and
both histories at centers from 0.775 to 0.825 that we tried. The
number of comparisons favors the selected rule.

The [development replay](basketball_margin_size_development.csv)
gained five correct picks in each period with restarts. With continuous
history it gained four in the older NBA and five in the recent NBA.
Both losses fell in all four comparisons, including after swings, but
the older NBA lost three picks after swings with continuous history.

## Evaluation

**Keep v54.** The [trial](basketball_margin_size.csv) improved both
probability scores in the 2023–26 NBA. Half Brier rose in pooled
transfer under both histories. Across the two evaluation samples
combined, the trial lost 22 correct picks in 21,377 games with
restarts and one in 21,471 games with continuous history.

Changes below are trial minus v54. Negative values favor the trial
for both losses. Pooled transfer combines the older NBA and WNBA.

| Sample | History | Games | Half Brier change | Log loss change | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | −0.000044 | −0.000070 | 33 | −3 |
| NBA 2023–26 | Continuous | 4,920 | −0.000057 | −0.000125 | 39 | +9 |
| NBA 2005–15 | Restart | 13,253 | +0.000037 | +0.000053 | 54 | −14 |
| NBA 2005–15 | Continuous | 13,289 | −0.000008 | −0.000036 | 55 | −9 |
| WNBA 2012–26 | Restart | 3,212 | +0.0000001 | +0.000002 | 15 | −5 |
| WNBA 2012–26 | Continuous | 3,262 | +0.000059 | +0.000129 | 15 | −1 |
| Pooled transfer | Restart | 16,465 | +0.000030 | +0.000043 | 69 | −19 |
| Pooled transfer | Continuous | 16,551 | +0.000005 | −0.000004 | 70 | −10 |

With 20,000 paired resamples of whole seasons, 95% intervals for
the change in half Brier were −0.000194 to +0.000106 with restarts
and −0.000155 to +0.000041 with continuous history in four recent NBA
seasons. The intervals for 26 transfer seasons were −0.000038 to
+0.000095 and −0.000038 to +0.000054. In transfer with restarts the
accuracy interval was entirely negative at −0.196 to −0.041 percentage
points. It included zero in the other three comparisons.

After swings in form the trial cost two picks in the recent NBA with
restarts and gained one with history. Both probability losses rose
with restarts and fell with history. In pooled transfer after swings,
half Brier rose under both histories, with seven fewer correct picks
with restarts and two fewer with history.

## Wider archive

In the [98 league-seasons](basketball_margin_size-archive.csv) both
losses rose with restarts and fell with continuous history. The
[independent replay](basketball_margin_size-switches.csv) found 321
changed favorites with restarts, with 148 correct for the trial and
173 for v54. Games with unchanged picks accounted for 89% of the
increase in half Brier. With continuous history each forecast got
149 of the 298 changed picks right. The improvement in half Brier
came entirely from games with unchanged picks.

Both probability scores worsened in both [early restart windows](basketball_margin_size-openings.csv).
At 2–19 earlier results, 227 of 1,692 forecasts changed and the only
new favorite lost. At 20–99 earlier results, 3,566 of 7,821 forecasts
changed with two fewer correct picks among 14 changes.

## Where the losses occurred

In the [pick comparison](basketball_margin_picks.csv) every new
favorite had a probability below 52.2%. In the recent NBA the
trial got 15 of 33 changed picks right with restarts and 24 of
39 with history. Half Brier and log loss fell among the remaining
games under both histories.

In pooled transfer with restarts the trial got 25 of 69 changed
picks right. Of the 0.00002991 increase in half Brier, 0.00001035
came from games with a changed favorite and 0.00001956 from the rest.
Keeping v54 whenever the adjustment would change a favorite would
still raise both probability losses in this sample. With continuous
history it got 30 of 70 changed picks right. Half Brier rose on
changed picks and fell slightly on the remaining games.

A fixed probability average of this trial and v54 also fails the
restart requirement. At zero weight on the trial, the derivative
of pooled transfer half Brier was +0.00001010. The loss is quadratic
and convex along this path, so it rises for every positive weight.
This conclusion concerns averaging final probabilities. It does
not cover a different rule for the log odds.

## Reproduction

Use the [local data](README.md) and the [study runner](basketball_margin_size.py).
The last basketball change was [v35](basketball_agreement.md). Check
the archive against [v53](archive-v53.csv), which has the same basketball
forecasts as v54. The [pick audit](basketball_margin_picks.py) checks
the original game counts, losses, accuracy and changes of favorite
before reporting the contributions and slopes.

```sh
python -m research.league_blend.basketball_margin_size --development
python -m research.league_blend.basketball_margin_size --check
python -m research.league_blend.basketball_margin_size --openings
python -m research.league_blend.basketball_margin_picks --check
```
