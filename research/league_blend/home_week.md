# Basketball home teams and the previous week

## Decision rule

Compare one change with v25, whose basketball estimates are unchanged
since [v19](surprises.md). Use the [basketball benchmark](workload.md)
and the [wider archive](favorites.md). Develop on NBA seasons ending
in 1990–2004 and 2017–22. Evaluate on NBA 2023–26 and separately on the
pooled NBA 2005–15 and WNBA 2012–26 transfer sample. Start continuous
history in 2017, 1990 and 2012 respectively. Also restart each season.
These are reused historical games. Exclude the 2026–27 NBA season.
Keep the rule fixed once evaluation begins.

Require lower game-weighted half Brier and log loss under each history
for recent NBA, pooled transfer and the wider basketball archive. Also
require a net gain in correct picks across recent NBA and pooled transfer
combined under each history, with no net loss in the wider archive under
either history. Share credit across tied favorites. Report the two
transfer leagues separately and also show the results after a
[swing in form](swing.md). Keep Quick, Adaptive, draws, debuts, all
training updates and other sports unchanged.

Score after two earlier games including a win. Follow the wider archive's
20-game minimum for continuous history there. Forecast each complete date
before using its results. The wider archive overlaps the two evaluation
blocks and includes development games.

## Development and calculation

We explored rest, earlier venues, repeated opponents, team records and
margins over several windows. The schedule records reveal home and away
games but give no distance traveled. Increasing the penalty for visitors
who played at home the day before often reduced the number of correct
picks. The host's margins over the preceding week gave more consistent
gains. We explored several weights and whether to include the visitor's
margins too. The choice used development scores and picks, so the gains on
those games are optimistic.

For a non-neutral fixture take the host's results at any venue over the
previous seven days in this season. Divide each signed margin from the
host's perspective by the league root mean square margin before today,
clipping each ratio to ±2. Add 0.01 times their sum to the existing
decisive home win log odds, limited to ±0.10. Skip the adjustment if the
visitor has no recorded game in the previous nine days of this season.
This uses the same maximum gap as the consecutive-day comparison.

## Evaluation

**Keep v25.** The adjustment improved half Brier and log loss in all
six required comparisons. It gained 18 correct picks in 21,377 games
with restarts and four in 21,471 with continuous history across the
two evaluation samples. The wider archive gained 32 picks with restarts
but **lost four with continuous history**, failing the last condition.

| Sample | History | Games | Half Brier, v25 → trial | Log loss, v25 → trial | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.213300 → 0.213238 | 0.614485 → 0.614364 | 32 | +4 |
| NBA 2023–26 | Continuous | 4,920 | 0.211604 → 0.211555 | 0.610884 → 0.610791 | 32 | +4 |
| NBA 2005–15 | Restart | 13,253 | 0.207168 → 0.207101 | 0.600552 → 0.600421 | 71 | +15 |
| NBA 2005–15 | Continuous | 13,289 | 0.204903 → 0.204843 | 0.595441 → 0.595330 | 62 | 0 |
| WNBA 2012–26 | Restart | 3,212 | 0.213609 → 0.213603 | 0.615376 → 0.615359 | 15 | −1 |
| WNBA 2012–26 | Continuous | 3,262 | 0.211648 → 0.211651 | 0.611357 → 0.611359 | 8 | 0 |
| Pooled transfer | Restart | 16,465 | 0.208424 → 0.208369 | 0.603444 → 0.603335 | 86 | +14 |
| Pooled transfer | Continuous | 16,551 | 0.206232 → 0.206185 | 0.598578 → 0.598489 | 70 | 0 |

The transfer rows combine the older NBA and WNBA games. Both losses
rose slightly for the WNBA with continuous history. In development,
the two NBA periods together gained 13 correct picks with restarts
and eight with continuous history. Both losses fell in each period
under each history.

In the recent NBA, both losses fell in each of the four seasons
under both histories. The middle 95% of 20,000 paired whole-season
resamples put the half Brier change between −0.000082 and −0.000050
with restarts and −0.000065 and −0.000033 with continuous history.
The pooled transfer intervals were −0.000113 to +0.000006 and
−0.000107 to +0.000016 respectively. All four intervals for the
change in correct-pick rate included zero. The histories overlap.

### After a swing in form

In the [1,338 recent NBA and 4,142 transfer games](home_week.csv)
after a swing, the two samples combined gained one correct pick with
restarts and lost five with continuous history. Half Brier and log loss
fell for both samples in each history. The 607 WNBA games in this
subset had higher error on both measures with either history and
unchanged correct-pick counts.

### Why the archive matters

The [wider basketball archive](home_week-archive.csv) scores continuous
history after 20 earlier games. Its recent NBA history starts in 2022.
The archive includes earlier NBA and ABA results outside the main
comparison.

| Archive block | Restart games | Net correct | Continuous games | Net correct |
|---|---:|---:|---:|---:|
| NBA 1947–89 | 24,931 | +13 | 25,125 | −11 |
| ABA 1968–76 | 3,784 | −6 | 3,790 | −3 |
| NBA 1990–2015 | 29,962 | +21 | 30,146 | +1 |
| WNBA 2012–26 | 3,212 | −1 | 3,246 | 0 |
| NBA 2022–26 | 6,140 | +5 | 6,124 | +9 |
| All basketball | 68,029 | +32 | 68,431 | −4 |

With restarts, half Brier fell from 0.205397 to 0.205371 and log
loss from 0.596448 to 0.596403. With continuous history half Brier
fell from 0.203122 to 0.203099 and log loss from 0.591223 to 0.591190.
The pre-1990 NBA and ABA blocks together cost 14 correct picks with
continuous history, outweighing gains elsewhere. Removing these blocks
after evaluation would change the benchmark.

### How much did changing picks contribute?

A [second replay](home_week-switches.csv) counted the games where the
two models favored different outcomes. With season restarts, the trial
got 203 of 374 changes right, up from 171. With continuous history it
got 167 of 338 right, down from 171. Across the 98 league-seasons,
the paired 95% interval for the change in overall accuracy was −0.003
to +0.097 percentage points with restarts and −0.063 to +0.047 with
continuous history. Neither difference clearly establishes a change
in future accuracy.

The new picks were close calls. Across the changed games the mean
probability advantage assigned by the trial to its new favorite was
about 0.54 percentage points in both histories. Using that estimate
would suggest only about two extra correct picks per history.
The [calculation](switches.md#how-close-were-the-calls) relies on
the trial's own probabilities. Games where the favorite stayed the
same accounted for 93% of the reduction in half Brier with restarts
and 99% with continuous history.

## Reproduction

Use the [local basketball inputs](records.md#reproduction) and
[archive setup](archive.md#reproduce-the-comparison). The
[comparison](home_week.py) verifies the control against the earlier
[basketball replay](surprises.csv) and [v25 archive](archive-v25.csv).
The two wider replays group the source games independently and must
agree on coverage, losses and pick counts for each block and history.

```sh
python -m research.league_blend.home_week --development --workers 4
python -m research.league_blend.home_week --check --workers 4
```

See the [source licenses](../owned/plan.md#licences).
