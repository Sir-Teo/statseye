# Basketball forecasts after one day off

## Decision rule

Use the [basketball benchmark](basketball_margin_size.md) with Blend v55.
Develop on NBA seasons ending in 1990–2004 and 2017–22. Fix one rule
before scoring NBA 2023–26 and the pooled transfer sample of NBA
2005–15 and WNBA 2012–26. Restart each season and separately carry
records from 2017, 1990 and 2012 respectively. Exclude NBA 2026–27.
These historical seasons have appeared in other trials. Do not retune
on evaluation games.

Require lower game-weighted half Brier and natural log loss in the
recent NBA, pooled transfer and the [wider basketball archive](archive.md)
under each history. Require more correct picks across recent NBA and
transfer combined and no loss of correct picks in the wider archive,
separately for each history. Split credit among tied favorites. Report
the transfer leagues, [swings in form](swing.md), changed favorites
and the two shorter archive restart windows. The wider archive overlaps
both development and evaluation.

Score after at least two earlier results including a win, or 20 results
in the continuous archive. Withhold each whole UTC date. Preserve Quick,
Adaptive, draw probabilities, rating updates, season debuts, neutral
forecasts and other sports.

## Calculation

For each team take earlier games this season, including neutral games,
where it had last played exactly two days before. A win counts as +1,
a loss as −1 and a draw as zero. Subtract the team's v55 probability
of winning minus its probability of losing, using the pregame forecast
before any result on that date. Use zero for that expectation before
forecasts start. Divide the sum of these errors by the number of such
games plus ten to give short records less weight.

For a non-neutral fixture between teams with earlier games this season,
use each team's value only if it last played yesterday or three to
nine days ago. Otherwise give it zero. Add 0.20 times the host's
value minus 0.20 times the visitor's value to final home win log odds
given a decisive outcome. Cap the shift at ±0.15. Never feed it back
into the earlier forecasts. This tests whether results after one day
off help when a team faces a different schedule today. The dates alone
cannot establish how much rest players actually had.

## Development

We considered differences in rest, earlier back-to-back games for
each side, earlier results and margins by rest, and errors relative
to the pregame forecast. We checked recent windows and full seasons,
whether past and present gaps matched, and agreement between Quick
and Adaptive. Penalizing teams that had faced more opponents on short
rest helped the older NBA but hurt in 2017–22.

We chose errors from games after one day off, applied when the team
has a different gap today. We tried weights from 0.05 to 0.40 and
added five to twenty games with zero error. With a weight of 0.20,
adding eight, ten or twelve such games gave lower losses in both
periods and more correct picks overall under both histories. We chose
ten and excluded gaps longer than nine days as in the existing rest
adjustment. Exploring alternatives on these games favors the chosen
rule.

The [development comparison](basketball_day_off_development.csv)
gained four correct picks with restarts and five with continuous
history. The gains came from 1990–2004. The trial lost one and two
picks respectively in 2017–22. Both losses fell overall in both
periods and histories, but half Brier rose after swings in each.

## Evaluation

Keep v55. Half Brier and log loss rose in all six required comparisons.
The table shows trial minus v55. Positive loss changes mean worse forecasts.

| Sample | History | Games | Half Brier change | Log loss change | Correct picks gained |
| --- | --- | ---: | ---: | ---: | ---: |
| NBA 2023–26 | Restart | 4,912 | +0.000065 | +0.000166 | −3 |
| NBA 2023–26 | Continuous | 4,920 | +0.000052 | +0.000118 | +6 |
| Transfer | Restart | 16,465 | +0.000033 | +0.000084 | −2 |
| Transfer | Continuous | 16,551 | +0.000034 | +0.000094 | −2 |
| Archive | Restart | 68,029 | +0.000053 | +0.000119 | +32 |
| Archive | Continuous | 68,431 | +0.000045 | +0.000110 | +12 |

Across the [recent NBA and transfer games](basketball_day_off.csv),
the trial lost five correct picks in 137 changes with restarts and gained
four in 148 changes with continuous history. In transfer, it gained
five and two in the WNBA but lost seven and four in the NBA. Both
losses rose in each transfer league. After swings both losses rose
in every evaluation sample. Recent NBA picks after swings improved
by one and two, while transfer picks fell by nine and three.

With 20,000 paired season resamples, the recent NBA restart 95% intervals
were +0.000005 to +0.000126 for half Brier and +0.000044 to +0.000246
for log loss. Only four seasons contribute. With continuous history,
both intervals included zero. So did both intervals for each transfer
comparison across 26 league seasons. The decision uses the observed
scores and does not establish that the adjustment will hurt in future
seasons.

In the [wider archive](basketball_day_off-archive.csv) the entire net
gain in correct picks came from the NBA through 1989 (+22 and +10)
and the ABA (+10 and +2). Among [changed favorites](basketball_day_off-switches.csv)
the trial got 257 of 482 right with restarts and 235 of 458 with
continuous history. Both losses rose after swings in every archive
segment. They also rose in both [early restart windows](basketball_day_off-openings.csv).
The trial lost one correct pick in 1,692 games with 2–19 earlier results
and three in 7,821 games with 20–99.

## Can smaller adjustments work?

After the decision we split every [changed forecast](basketball_day_off_gaps.csv)
into three groups. Only the back-to-back condition applied in 1,153
recent NBA and 3,985 transfer games. Only the three-to-nine-day condition
applied in 1,210 and 4,932 games. The two teams met different conditions
in the remaining 301 and 1,457 games. Counts matched across histories.

With back-to-backs alone both losses rose in the recent NBA and fell in
transfer. Longer gaps alone showed the reverse. When both conditions
applied, log loss rose in both samples.

Even giving each group its own weight from zero to one cannot improve
both samples if each group's weight is shared across samples. To check
this, start at v55 and move toward the trial by that weight. For each
group, multiply its mean loss slope in the CSV by its game count in
each sample. Add 2.25 times the recent NBA total to the transfer total.
We selected 2.25 after evaluation to demonstrate the conflict. It has
no role in forecasting or scoring the benchmark.

All six group and history combinations have positive weighted slopes
at zero for both losses when mixing probabilities. The smallest is
+0.01313 for half Brier and +0.08111 for log loss. Both losses are
convex along this path. Any nonzero combination therefore raises the
weighted total, which rules out lowering both samples together.
Scaling the final capped changes in log odds gives the same conclusion
for log loss alone, with a minimum slope of +0.08535. This check covers
only these fixed forecasts and groups.

## Reproduction

Use the [local data](README.md). The [trial](basketball_day_off.py)
checks the control against the [last basketball change](basketball_agreement.md)
and the [v55 archive](archive-v55.csv). The [schedule check](basketball_day_off_gaps.py)
replays both histories, verifies that all omitted probabilities are unchanged
and prints the three weighted slopes for each group.

```sh
python -m research.league_blend.basketball_day_off --development
python -m research.league_blend.basketball_day_off --check
python -m research.league_blend.basketball_day_off --openings
python -m research.league_blend.basketball_day_off_gaps --check
```
