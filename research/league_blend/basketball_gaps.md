# Basketball teams and earlier mismatches

## Benchmark and decision rule

Compare one adjustment to v29 using the [previous basketball study](home_week.md)
and its joint requirements for probability scores and correct picks. Use NBA
seasons ending in 1990–2004 and 2017–22 for development. Keep the calculation
fixed on NBA 2023–26 and on the pooled transfer sample of NBA 2005–15 and
WNBA 2012–26. Use season restarts and continuous histories beginning in
1990, 2017 and 2012 for the corresponding sources. Exclude the 2026–27 NBA.

Require both game-weighted half Brier and log loss to fall in each sample
under both histories, and also in the [wider basketball archive](archive.md)
under both histories. Require more correct picks on recent NBA and transfer
games combined for each history, with no net loss in the wider archive for
either history. Split credit among tied favorites. Report transfer leagues
and [swings in form](swing.md) separately. These are retrospective comparisons.
The wider archive overlaps both evaluation and development games.

Score after two earlier results including a win, with the archive's usual
20-game minimum for continuous history there. Use the same prior dates for
all forecasts. Preserve Quick, Adaptive, draws, debuts and all earlier updates.

## Development and fixed rule

We explored earlier results by venue, favorite status and size of the
predicted advantage. We also tried separating close wins from blowouts and
giving less weight to older games. In both development periods, the model
tended to overrate teams with a history of more uneven matchups. That pattern
also appeared after swings in form. The gap alone cannot distinguish strong
favorites from frequent underdogs. Selection on these seasons makes the
development gains optimistic.

For every game with a pregame v29 forecast, add the absolute difference
between its home and away win probabilities to each team's season total.
Include neutral games. Once both teams have a recorded forecast this season,
add 0.01 times the visitor's total minus 0.01 times the host's total to
decisive home win log odds, capped at ±0.15. Use every game on a date
before updating either total. The new forecasts never feed back into the
totals.

Both losses fell on each development block under each history, including
after swings. Picks were mixed. In 1990–2004 the rule gained 17 correct
picks with restarts and five with continuous history. In 2017–22 it lost
ten with restarts and gained six with continuous history.

## Evaluation

**Adopt v30 for experimental basketball Blend.** Both losses fell in all
six comparisons. Across recent NBA and pooled transfer games, the trial
gained 34 correct picks over 21,377 games with restarts and 30 over
21,471 with continuous history. The WNBA gained three with restarts and
broke even with continuous history.

| Sample | History | Games | Half Brier, v29 → trial | Log loss, v29 → trial | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.2133003 → 0.2131619 | 0.6144849 → 0.6141930 | 51 | +13 |
| NBA 2023–26 | Continuous | 4,920 | 0.2116042 → 0.2114875 | 0.6108838 → 0.6106233 | 48 | +6 |
| NBA 2005–15 | Restart | 13,253 | 0.2071676 → 0.2070826 | 0.6005523 → 0.6003544 | 106 | +18 |
| NBA 2005–15 | Continuous | 13,289 | 0.2049028 → 0.2048432 | 0.5954413 → 0.5953109 | 112 | +24 |
| WNBA 2012–26 | Restart | 3,212 | 0.2136090 → 0.2135635 | 0.6153757 → 0.6152582 | 11 | +3 |
| WNBA 2012–26 | Continuous | 3,262 | 0.2116476 → 0.2116251 | 0.6113573 → 0.6112739 | 10 | 0 |
| Pooled transfer | Restart | 16,465 | 0.2084242 → 0.2083469 | 0.6034441 → 0.6032618 | 117 | +21 |
| Pooled transfer | Continuous | 16,551 | 0.2062321 → 0.2061798 | 0.5985782 → 0.5984570 | 122 | +24 |

With 20,000 paired resamples of whole league-seasons, the 95% intervals
for the half Brier change included zero in each of the four recent NBA
and pooled transfer comparisons. In the recent NBA they ranged from
−0.000344 to +0.000007 with restarts and −0.000343 to +0.000063 with
continuous history. In the transfer sample the intervals were −0.000156
to +0.000008 and −0.000144 to +0.000043. The corresponding intervals for
the change in pick accuracy, in percentage points, were +0.081 to +0.468,
−0.081 to +0.285, −0.007 to +0.269 and +0.054 to +0.233.

### After a swing in form

Across the two evaluation samples, 5,480 games followed a swing. The
trial gained 11 correct picks with restarts and four with continuous
history. These games are also included in the table above.

| Sample | History | Games | Half Brier, v29 → trial | Log loss, v29 → trial | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 1,338 | 0.2084848 → 0.2080852 | 0.6045956 → 0.6037655 | 21 | +5 |
| NBA 2023–26 | Continuous | 1,338 | 0.2077443 → 0.2073150 | 0.6031717 → 0.6023016 | 15 | +1 |
| NBA 2005–15 | Restart | 3,535 | 0.2109607 → 0.2109339 | 0.6094138 → 0.6093600 | 42 | +6 |
| NBA 2005–15 | Continuous | 3,535 | 0.2106038 → 0.2105454 | 0.6087298 → 0.6086104 | 34 | +2 |
| WNBA 2012–26 | Restart | 607 | 0.2115590 → 0.2114289 | 0.6104134 → 0.6100143 | 2 | 0 |
| WNBA 2012–26 | Continuous | 607 | 0.2101319 → 0.2099724 | 0.6083887 → 0.6079930 | 5 | +1 |
| Pooled transfer | Restart | 4,142 | 0.2110484 → 0.2110065 | 0.6095603 → 0.6094559 | 44 | +6 |
| Pooled transfer | Continuous | 4,142 | 0.2105346 → 0.2104614 | 0.6086798 → 0.6085199 | 39 | +3 |

## Wider basketball archive

Across 98 league-seasons, v30 picked 296 of 517 changed favorites correctly
with restarts and 284 of 543 with continuous history. The paired 95%
intervals for the change in accuracy were +0.046 to +0.176 percentage
points and −0.025 to +0.097 respectively. Most of the half Brier gain
came from games where the favorite stayed the same.

| History | Games | Half Brier, v29 → v30 | Log loss, v29 → v30 | Net correct |
|---|---:|---:|---:|---:|
| Restart | 68,029 | 0.2053970 → 0.2053357 | 0.5964483 → 0.5963083 | +75 |
| Continuous | 68,431 | 0.2031224 → 0.2030883 | 0.5912230 → 0.5911447 | +25 |

The older results were weaker. In the NBA from 1947–89, half Brier rose
under both histories. Log loss rose with continuous history, where v30
lost ten correct picks. In the ABA from 1968–76, both losses rose with
continuous history and v30 lost one pick. The season resampling does
not account for model selection across repeated studies. Future gains
remain uncertain.

### The first 100 results

We checked the [two shorter archive windows](basketball_gaps-openings.csv)
after seeing the [full replay](archive.md#what-changed-in-v30). Both
losses rose slightly. The windows count earlier league results on
completed dates with season restarts.

| Earlier results | Basketball games | Forecasts changed | Largest change in win probability | Half Brier, v29 → v30 | Log loss, v29 → v30 |
|---|---:|---:|---:|---:|---:|
| 2–19 | 1,692 | 600 | 0.33 percentage points | 0.2373038 → 0.2373062 | 0.6670634 → 0.6670704 |
| 20–99 | 7,821 | 7,715 | 1.31 percentage points | 0.2185292 → 0.2185356 | 0.6266022 → 0.6266178 |

No favorites changed in the first window. In the second, 22 changed
and each version got 11 of those right. All 75 extra correct picks
with restarts came after at least 100 league results. These are
descriptive checks. We kept the rule fixed across both windows.

## Reproduction

Use the [local study inputs](README.md) and run from the project root.

```sh
python -m research.league_blend.basketball_gaps --development
python -m research.league_blend.basketball_gaps --check
python -m research.league_blend.basketball_gaps --openings
python -m research.league_blend.sports --version v30 --check
python -m research.league_blend.sports --version v30 --generic --check
python -m research.league_blend.archive --version v30 --check
```

The [basketball replay](basketball_gaps.py) compares the implementation
to a separate calculation on each scored fixture. It checks the
[evaluation results](basketball_gaps.csv), [archive by source](basketball_gaps-archive.csv)
and [changes in favorites](basketball_gaps-switches.csv). The archive starts
the recent NBA history in 2022 and uses its 20-result continuous cutoff,
so those rows differ from the evaluation study.
