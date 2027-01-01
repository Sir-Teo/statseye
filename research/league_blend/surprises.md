# How often basketball teams beat expectations

## Decision rule

Compare one basketball adjustment to v18 on the [workload benchmark](workload.md).
Develop on NBA seasons ending in 1990–2004 and 2017–22. Score 2023–26
separately from the pooled transfer sample of NBA 2005–15 and WNBA
2012–26. Run both with season restarts and continuous histories beginning
in 2017, 1990 and 2012 respectively. Score after at least two earlier
results including a win. The 2026–27 NBA season is excluded.

Require lower game-weighted half Brier and log loss in each of the
four comparisons. Report changes in correct picks with shared credit
for tied favorites and inspect results [after a swing in form](swing.md).
Do not use these subsets to override a failed comparison. Preserve
draws, Quick, Adaptive and all earlier model updates. Keep the rule
fixed on the evaluation games. The seasons overlap earlier studies.

## Fixed calculation

Compare the signed score margin at home to the [earlier root mean
square margin](../../src/statseye/adaptive.py) of the league. Divide by
half this scale and clip to [−1, 1]. Subtract the v18 home win probability
minus its away win probability, including the schedule effects. Record
this difference for the host and its negative for the visitor. A narrow
win can fall short of expectations for a heavy favorite. Increasing the
margin beyond half the scale gives no further credit.

Start each team at zero every season. Keep 97.5% of the running total
per game and add the new difference. Give all games on the same date
the same pregame history. For multiple appearances that day, decay the
old total once per game and add the sum of the differences together.
Only games with enough earlier results to issue a forecast contribute.

When both teams have previous results, add 0.01 times the home total
minus 0.01 times the away total to decisive home win log odds. Cap
the shift at ±0.20. Use the unadjusted v18 forecast when updating the
totals, even for games where the new forecast differs.

We explored changes to the influence of the two controls, venue,
decay rates, margins, wins and estimates of expected performance on
development games. Short windows gave inconsistent results. A longer
memory with capped margins improved both losses overall and half Brier
after swings in both development periods with both histories. Selection
on those games makes the development gains optimistic.

## Results

**Adopt v19 for experimental basketball Blend.** Both probability
losses fell in all four required comparisons, including in each transfer
league separately. Picking the most likely outcome gave mixed results.
In recent NBA games the model lost six correct picks with restarts and
seven with continuous history. The WNBA lost nine with restarts.

| Sample | History | Games | Half Brier, v18 → v19 | Log loss, v18 → v19 | Favorites changed | Net correct picks |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.2133895 → 0.2133003 | 0.6147195 → 0.6144849 | 46 | −6 |
| NBA 2023–26 | Continuous | 4,920 | 0.2116452 → 0.2116042 | 0.6110653 → 0.6108838 | 67 | −7 |
| NBA 2005–15 | Restart | 13,253 | 0.2072707 → 0.2071676 | 0.6007645 → 0.6005523 | 155 | +1 |
| NBA 2005–15 | Continuous | 13,289 | 0.2050007 → 0.2049028 | 0.5956285 → 0.5954413 | 164 | +18 |
| WNBA 2012–26 | Restart | 3,212 | 0.2136608 → 0.2136090 | 0.6154949 → 0.6153757 | 31 | −9 |
| WNBA 2012–26 | Continuous | 3,262 | 0.2117539 → 0.2116476 | 0.6116361 → 0.6113573 | 35 | +1 |
| Pooled transfer | Restart | 16,465 | 0.2085173 → 0.2084242 | 0.6036381 → 0.6034441 | 186 | −8 |
| Pooled transfer | Continuous | 16,551 | 0.2063317 → 0.2062321 | 0.5987834 → 0.5985782 | 199 | +19 |

In recent NBA seasons, half Brier fell in three of four seasons with
restarts and two of four with continuous history. The paired 95%
intervals for the change were −0.000148 to −0.000024 and −0.000241
to +0.000159 respectively. For the transfer sample they were −0.000228
to +0.000032 and −0.000247 to +0.000036. All four intervals for the
change in pick accuracy included zero. These intervals resample whole
league-seasons 20,000 times with forecasts paired. The two histories
overlap. The differences may not persist on future games.

### After a swing in form

The [paired scores](surprises.csv) include each subset. For 1,338 recent
NBA games, both losses fell but correct picks fell by two with restarts
and three with continuous history. In the 4,142 transfer games, half
Brier fell under both histories. With restarts log loss rose and correct
picks increased by four. With continuous history log loss fell and
correct picks decreased by one. In the WNBA subset of 607 games,
both losses rose under both histories.

The [breakdown of changed favorites](switches.md) separates the
probability gains from the pick changes in the larger archive. A
[follow-up trial on strong favorites](favorites.md) failed the
recent NBA comparison. The [home team’s previous week](home_week.md)
improved recent NBA picks but lost four with continuous history in the
wider archive.

## Broader archive

The [433-season replay](archive.md#what-changed-in-v19) includes older
NBA and ABA games where both losses increased. The NBA before 1990
accounted for 22 of the net 31 lost picks with restarts. Both losses
decreased in each of the other three blocks starting in 1990 or later.
No date cutoff was added to the model.

| Block | Restart games | Half Brier change | Net picks | Continuous games | Half Brier change | Net picks |
|---|---:|---:|---:|---:|---:|---:|
| NBA 1947–89 | 24,931 | +0.0001493 | −22 | 25,125 | +0.0000552 | −13 |
| ABA 1968–76 | 3,784 | +0.0001345 | +1 | 3,790 | +0.0000865 | −2 |
| NBA 1990–2015 | 29,962 | −0.0001175 | +1 | 30,146 | −0.0000667 | +25 |
| WNBA 2012–26 | 3,212 | −0.0000518 | −9 | 3,246 | −0.0001021 | +1 |
| NBA 2022–26 | 6,140 | −0.0001101 | −2 | 6,124 | −0.0000670 | +3 |
| All basketball | 68,029 | −0.0000019 | −31 | 68,431 | −0.0000152 | +14 |

Here negative changes mean lower losses. Continuous scoring in this
archive starts after 20 earlier results, with the recent NBA history
beginning in 2022. The primary comparison uses 2017–22 as prior history
for 2023–26. These differences affect the forecasts and game counts.

## Reproduction

Use the [basketball inputs](records.md#reproduction) for the [paired
replay](surprises.py) and the [archive setup](archive.md#reproduce-the-comparison)
for the wider comparison. The replay checks v18 against the saved v16
basketball scores. The [eight-sport check](v19.csv) compares input
forecasts and verifies that other sports retain identical probabilities.

```sh
python -m research.league_blend.surprises --development --workers 4
python -m research.league_blend.surprises --check --workers 4
python -m research.league_blend.surprises --archive --workers 4
python -m research.league_blend.sports --version v19 --check --workers 4
python -m research.league_blend.sports --version v19 --generic --check --workers 4
```

See the [source licenses](../owned/plan.md#licences).
