# Basketball teams that started entirely at home or on the road

## Decision rule

Keep the [v35 benchmark](basketball_agreement.md). Require lower half Brier
and log loss in the 2023–26 NBA, pooled transfer (NBA 2005–15 and WNBA
2012–26) and [wider basketball archive](archive.md), with season restarts
and with continuous history. Require more correct picks across recent NBA
and transfer combined under each history, and at least as many across the
wider archive under each history. Split credit among joint favorites.
Report the two transfer leagues, games after [swings in form](swing.md)
and the archive's first two restart windows separately.

Use only earlier dates, starting with two prior league results including a
win. The continuous archive starts scoring at 20 results. Keep each
component, draws, first appearances, training and other sports unchanged.
Exclude the 2026–27 NBA. The evaluation seasons have informed earlier
decisions and the archive overlaps both development and evaluation.

## Calculation fixed before evaluation

For each team, count earlier games this season. If all were at home,
give the team a bonus of 0.08 after one, 0.06 after two, 0.04 after
three and 0.02 after four. Reverse the sign if all were away. A mixed
record, a neutral appearance or five games ends the adjustment for
that team. Subtract the visitor's bonus from the host's and add this
difference to v35's home win log odds given a decisive result. Skip
neutral fixtures and either team's season debut.

## Development

The archive's restart scores for 20–99 earlier league results worsened
from v34 to v35. Removing v35's margin adjustment when either team had
played fewer than five games raised both losses in the 1990–2004 and
2017–22 NBA with both histories. Instead we checked whether teams with
more home games than their opponents had exceeded their forecasts.

We tried differences in counts and proportions, then restricted the
signal to teams that had played exclusively at home or exclusively away.
We compared several durations. Ending the effect at five games improved
both losses in each period under both histories and gained three correct
picks with restarts and two with continuous history. Both losses still
fell across the pooled development periods after excluding any one
season. The pick gain with continuous history could reverse. Even at
20–99 earlier results with restarts, the older period's losses rose
and the later period's fell. This selection favors the trial.

## Evaluation

**Keep v35.** The schedule rule raised both losses in all four recent
NBA and pooled transfer comparisons. It gained one correct pick in
21,377 games with restarts and lost eight in 21,471 with continuous
history. It changed probabilities in just 451 games under each history.
All [evaluation games](basketball_openers.csv) after a swing in form
kept their original probabilities.

| Sample | History | Games | Half Brier, v35 → trial | Log loss, v35 → trial | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.2127600 → 0.2128340 | 0.6132295 → 0.6133874 | 6 | −2 |
| NBA 2023–26 | Continuous | 4,920 | 0.2111406 → 0.2112172 | 0.6097749 → 0.6099529 | 4 | −4 |
| NBA 2005–15 | Restart | 13,253 | 0.2067681 → 0.2068183 | 0.5997326 → 0.5998368 | 15 | +1 |
| NBA 2005–15 | Continuous | 13,289 | 0.2045382 → 0.2045669 | 0.5946753 → 0.5947323 | 9 | −3 |
| WNBA 2012–26 | Restart | 3,212 | 0.2135344 → 0.2135332 | 0.6151993 → 0.6152096 | 12 | +2 |
| WNBA 2012–26 | Continuous | 3,262 | 0.2115903 → 0.2115905 | 0.6111748 → 0.6111850 | 5 | −1 |
| Pooled transfer | Restart | 16,465 | 0.2080881 → 0.2081282 | 0.6027498 → 0.6028357 | 27 | +3 |
| Pooled transfer | Continuous | 16,551 | 0.2059281 → 0.2059512 | 0.5979271 → 0.5979749 | 14 | −4 |

Both losses rose in each of the four recent NBA seasons with both
histories. Resampling whole league-seasons 20,000 times gave paired 95%
intervals for the half Brier increase of 0.000038 to 0.000119 with
restarts and 0.000036 to 0.000104 with continuous history. Four seasons
give limited evidence. In the 26 transfer league-seasons, half Brier
fell in nine with restarts and ten with continuous history. Both
transfer intervals included zero.

## Wider basketball archive

Across [98 league-seasons](basketball_openers-archive.csv), both losses
rose under each history. The trial picked 48 of 99 [changed favorites](basketball_openers-switches.csv)
correctly with restarts and 25 of 56 with continuous history. Both paired
95% intervals for the accuracy change included zero. Games where the
favorite stayed the same accounted for most of the increase in half Brier.

| History | Games | Half Brier, v35 → trial | Log loss, v35 → trial | Net correct |
|---|---:|---:|---:|---:|
| Restart | 68,029 | 0.2051931 → 0.2052299 | 0.5959905 → 0.5960690 | −3 |
| Continuous | 68,431 | 0.2029318 → 0.2029516 | 0.5907703 → 0.5908109 | −6 |

### Where v35 lost ground early

The [restart replay](basketball_openers-openings.csv) compares v34,
v35 and the trial on the same basketball games. Each window counts
earlier league results before the date, including games by other teams.

| Earlier results | Games | Half Brier, v34 → v35 → trial | Log loss, v34 → v35 → trial | Correct picks, v35 vs v34 | Correct picks, trial vs v35 |
|---|---:|---:|---:|---:|---:|
| 2–19 | 1,692 | 0.2373062 → 0.2372933 → 0.2378475 | 0.6670704 → 0.6670547 → 0.6682515 | −1 | −2 |
| 20–99 | 7,821 | 0.2185356 → 0.2186724 → 0.2188729 | 0.6266178 → 0.6269394 → 0.6273634 | 0 | −1 |

In the second window, v35 changed 144 favorites and broke even. The
1947–89 NBA supplied 3,448 of 7,821 games and about 99.5% of the **net**
increase in half Brier. The other NBA periods also lost ground on both
losses. Gains in the ABA and WNBA nearly canceled those two increases.
The table multiplies each group's mean loss change by its game count
so that the contributions add up before rounding.

| Group | Games | Half Brier contribution, v35 minus v34 | Log loss contribution, v35 minus v34 | Net correct |
|---|---:|---:|---:|---:|
| NBA 1947–89 | 3,448 | +1.064 | +2.578 | −5 |
| NBA 1990–2015 | 2,071 | +0.162 | +0.371 | +6 |
| NBA 2022–26 | 384 | +0.040 | +0.062 | +1 |
| ABA 1968–76 | 717 | −0.130 | −0.305 | −3 |
| WNBA 2012–26 | 1,201 | −0.066 | −0.190 | +1 |
| All | 7,821 | +1.070 | +2.515 | 0 |

Resampling the 98 league-seasons 20,000 times gives a paired 95%
interval of −0.000052 to +0.000329 for v35’s mean half Brier change
at 20–99 earlier results. The corresponding log loss interval also
includes zero. The 99.5% share describes this archive and is sensitive
to small changes in the pooled effect. We examined the eras after
observing the aggregate result.

The trial lowered half Brier in only 30 of those 98 league-seasons.
Its paired 95% intervals were entirely above zero in this window,
from +0.000092 to +0.000312 for half Brier and from +0.000195 to
+0.000659 for log loss. With 2–19 earlier results, both intervals
included zero.

### Would a smaller schedule adjustment help?

For the trial, mean log loss increased even at the start of the move
from v35. The derivatives with respect to the multiplier on the log
odds adjustment were +0.000497 and +0.000361 at zero in the two
windows. With draws fixed, each decisive result contributes a convex
log loss in that multiplier. A draw contributes a constant. A smaller
positive multiplier therefore cannot lower log loss in either window.

The [same calculation](paired.py) for a straight interpolation of the
two probability vectors also gave positive initial derivatives for
both half Brier and log loss in both windows. Both losses are convex
along this path. These results concern the two pooled restart windows
and this specific schedule rule. They do not establish how the next
season will play out.

## Reproduction

Use the [local study inputs](README.md) and run from the repository root.

```sh
python -m research.league_blend.basketball_openers --development
python -m research.league_blend.basketball_openers --check
python -m research.league_blend.basketball_openers --openings
```

The [trial](basketball_openers.py) checks evaluation forecasts against
the v35 scores, compares two independent archive replays and checks
the decision. The last command reproduces the restart windows and
loss derivatives, including the season resampling for each window.
Affected counts ignore home probability differences
of 1e-12 or less. Scores and favorites use full precision.
