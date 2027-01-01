# A week of close basketball games

## Decision rule

Use the [basketball record benchmark](records.md) and the same inputs as
the [form comparison](form.md). The control is v15, whose basketball
forecasts date to v7. Develop on NBA seasons ending in 1990–2004 and
2017–22. Evaluate on NBA 2023–26 and separately on NBA 2005–15 combined
with WNBA 2012–26. Run both with restarts and continuous histories.
Continuous history begins in 1990, 2017 and 2012 for the three sources.
No 2026–27 games enter the study.

Require lower game-weighted half Brier and log loss in each of the four
comparisons. Review changes in correct picks, splitting credit among tied
favorites, and report the transfer leagues separately. Retain the current
forecast if either loss fails a comparison. These are reused historical
data. Keep the rule fixed when scoring the evaluation games.

## Fixed calculation

Use only results from earlier dates. Start scoring after at least two
results including a win. If either team has no earlier game in the last
seven days of the current season, leave the forecast alone. Otherwise
count games in that window for each team, weighting closer games more.

For absolute margin m and the league's [earlier margin scale](../../src/statseye/adaptive.py)
s at forecast time, the weight is (2 − m/s) / 1.5 clipped to [0, 1].
A game within half the scale counts fully. A margin at least twice the
scale contributes zero. The measure describes final scores. The data
cannot tell us how hard a team played or how long its starters played.

Add 0.03 times the away count minus 0.03 times the home count to decisive
home win log odds, clipped to ±0.15. Keep Quick, Adaptive, draws, debuts,
the consecutive-day adjustment and all training unchanged. Keep every
game on a date behind the same cutoff. Do not use upcoming fixtures to
calculate earlier workloads.

## Development

We explored game counts over several windows, recent venues, gaps between
games, close finishes, weighting by margin and rates of decay. Plain game
counts gave mixed results. The seven-day rule reduced both losses on
both development blocks with both histories. For 1990–2004, correct picks
increased by seven with restarts and 20 with continuous history. For
2017–22, each history gained two. The selection process makes these
development gains optimistic.

## Results

**Adopt v16 for basketball.** Half Brier and log loss fell in all four
required comparisons. Both losses fell in each of the four recent NBA
seasons under both histories. With restarts, 48 favorites changed with
no net gain. With continuous history, 45 changed and seven more picks
were correct.

| Sample | History | Games | Half Brier, v15 → v16 | Log loss, v15 → v16 | Change in correct picks |
|---|---|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.213606 → 0.213389 | 0.615168 → 0.614719 | 0 |
| NBA 2023–26 | Continuous | 4,920 | 0.211862 → 0.211645 | 0.611507 → 0.611065 | +7 |
| NBA 2005–15 | Restart | 13,253 | 0.207311 → 0.207271 | 0.600853 → 0.600765 | +14 |
| NBA 2005–15 | Continuous | 13,289 | 0.205039 → 0.205001 | 0.595708 → 0.595629 | −1 |
| WNBA 2012–26 | Restart | 3,212 | 0.213779 → 0.213661 | 0.615764 → 0.615495 | +6 |
| WNBA 2012–26 | Continuous | 3,262 | 0.211859 → 0.211754 | 0.611882 → 0.611636 | +6 |
| Pooled transfer | Restart | 16,465 | 0.208573 → 0.208517 | 0.603762 → 0.603638 | +20 |
| Pooled transfer | Continuous | 16,551 | 0.206383 → 0.206332 | 0.598896 → 0.598783 | +5 |

The transfer rows pool the older NBA and WNBA samples. Under both
histories, half Brier improved in 17 of 26 league-seasons and log loss
improved in 18. The WNBA gained six correct picks either way. The older
NBA lost one correct pick with continuous history.

The [replay](workload.py) resamples whole league-seasons 20,000 times
with forecasts paired. For recent NBA half Brier, the 95% intervals for
v16 minus v15 were −0.000314 to −0.000114 with restarts and −0.000335
to −0.000106 with continuous history. Only four seasons contribute.
Both transfer intervals include zero, as do all four intervals for the
change in correct-pick rate. The histories overlap. These results do
not establish a gain on future games.

## Why the broader archive lost picks with restarts

After scoring the [433-season archive](archive.md#what-changed-in-v16),
we split the basketball results by source and period. On the pre-1990
NBA and ABA games, v16 increased both probability losses under both
histories. It lost 41 correct picks with restarts. In the three later
blocks it reduced both losses and gained 25 correct picks with restarts.
We kept the rule fixed. This retrospective split cannot establish why
the effect differed across periods.

| Archive block | Restart games | Change in correct picks | Continuous games | Change in correct picks |
|---|---:|---:|---:|---:|
| NBA 1947–89 | 24,931 | −35 | 25,125 | −2 |
| ABA 1968–76 | 3,784 | −6 | 3,790 | −6 |
| NBA 1990–2015 | 29,962 | +21 | 30,146 | +19 |
| WNBA 2012–26 | 3,212 | +6 | 3,246 | +6 |
| NBA 2022–26 | 6,140 | −2 | 6,124 | −3 |
| All basketball | 68,029 | −16 | 68,431 | +14 |

The archive starts continuous scoring at 20 earlier results and starts
its recent NBA history in 2022. The evaluation above carries history
from 2017 and scores from 2023. Even for overlapping seasons the
predictions can differ. To reproduce the split, run the [archive
comparison](archive.py) with v15 and v16 for each basketball history
in the inventory. Subtract the summed v15 correct-pick credit from v16
within each history before pooling the leagues.

## Reproduction

Use the [local inputs and setup](records.md#reproduction). The
[paired scores](workload.csv) include the number of changed favorites
and home probabilities. The [eight-sport check](v16.csv) and
[433-season archive](archive.md) also cover other sports.

```sh
python -m research.league_blend.workload --development --workers 4
python -m research.league_blend.workload --check --workers 4
python -m research.league_blend.sports --version v16 --check --workers 4
python -m research.league_blend.sports --version v16 --generic --check --workers 4
```

See the [source licenses](../owned/plan.md#licences).
