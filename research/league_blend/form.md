# What the last ten basketball games add

## Decision rule

Compare one change to basketball Blend against v11, which uses the
[basketball forecasts from v7](records.md). Use that study's existing
split. Develop on NBA seasons ending in 1990–2004 and 2017–22. Evaluate
on the NBA in 2023–26 and separately on the pooled NBA 2005–15 and
WNBA 2012–26 transfer sample. Use equal game weights. Require both
half Brier and log loss to fall in each sample under both season
restarts and continuous history. Report changes in correct picks,
splitting credit among tied favorites. Keep the old model if either
loss misses a comparison. No tuning on evaluation results.

Continuous history starts in 2017, 1990 and 2012 respectively. Start
scoring with two earlier results including a win. Withhold the entire
date when making predictions. Preserve Quick, Adaptive, draw forecasts,
debut forecasts and the existing adjustment for consecutive days.
The histories overlap those in previous studies.

## Calculation

For each team, take wins minus losses over the last ten games divided
by the number of those games plus five. Reuse the 60-game history,
including earlier seasons. Draws count as zero. If the window cuts a
date in two, use the same mean result for each game of that date.

Let d be the home rate minus the away rate, z the decisive home log
odds after the 60-game adjustment and before rest, and v the starting
venue effect of 0.40 at home or zero on neutral ground. Add
0.10 × (d − 0.20 × (z − v)) to z, capped at ±0.15. The subtraction
allows for the difference in team strength already in the forecast.
Skip the change if either team has no earlier results.

Development explored recent wins, capped margins, venue imbalance,
rest, earlier opponents and differences from longer records. Recent
wins after accounting for the existing strength estimate reduced both
losses in both development periods and both histories. Pick changes
were mixed. These comparisons are retrospective.

## Results

**Keep the existing basketball forecast.** In the NBA seasons ending
in 2023–26, the adjustment increased both losses in three of four
seasons under both histories. On the transfer sample it improved both
probability scores and gained correct picks. These gains do not meet
the requirement to improve in the recent NBA sample too.

| Sample | History | Games | Half Brier, v11 → trial | Log loss, v11 → trial | Change in correct picks |
|---|---|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.213606 → 0.213699 | 0.615168 → 0.615325 | −7 |
| NBA 2023–26 | Continuous | 4,920 | 0.211862 → 0.211964 | 0.611507 → 0.611682 | −1 |
| NBA 2005–15 | Restart | 13,253 | 0.207311 → 0.207241 | 0.600853 → 0.600683 | +15 |
| NBA 2005–15 | Continuous | 13,289 | 0.205039 → 0.204987 | 0.595708 → 0.595601 | +11 |
| WNBA 2012–26 | Restart | 3,212 | 0.213779 → 0.213723 | 0.615764 → 0.615620 | +3 |
| WNBA 2012–26 | Continuous | 3,262 | 0.211859 → 0.211754 | 0.611882 → 0.611638 | +6 |
| Pooled transfer | Restart | 16,465 | 0.208573 → 0.208505 | 0.603762 → 0.603597 | +18 |
| Pooled transfer | Continuous | 16,551 | 0.206383 → 0.206321 | 0.598896 → 0.598762 | +17 |

The paired 95% intervals for the change in recent NBA half Brier were
−0.000005 to +0.000176 with restarts and −0.000016 to +0.000232 with
continuous history. Four seasons provide little precision. The [full scores](form.csv) show the results by league and history. The [replay](form.py)
resamples whole league-seasons 20,000 times. Use the [local setup](records.md#reproduction).

```sh
python -m research.league_blend.form --development --workers 4
python -m research.league_blend.form --check --workers 4
```

See the [source licenses](../owned/plan.md#licences).
