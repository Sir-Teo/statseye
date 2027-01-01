# Current Blend across 433 league-seasons

[Original release](release.md) · [Scores for each sport and model](archive-v56.csv) · [Soccer draw probabilities](soccer_spread.md)

[Blend v45](other_pace.md), [v49](other_schedule.md) and [v50](other_history.md) change only Other with automatic draws.
[Blend v46](tour_frequency.md), [v47](tour_runs.md), [v48](tour_follow.md) and [v51](tour_exits.md) change only tennis.
Those versions left the archive unchanged. [Blend v52](football_weekday.md)
changed only American football. [Blend v53](hockey_confidence.md) changes
only ice hockey with automatic draws. [Blend v54](college_gaps.md) changes
only college football with automatic draws. College football falls outside
these 433 league-seasons, so the [v53 scores](archive-v53.csv) also
apply to v54. [Blend v55](afl_balance.md) changes only Australian
football with automatic draws. [Blend v56](baseball_confidence.md) changes
only baseball with automatic draws.

**Blend v56 lowered half Brier and log loss against the 0.2.0 release
in all 30 competitions with both season restarts and continuous history.**
Blend made 588 more correct picks with restarts and 257 more with continuous
history. Against the release, the paired 95% intervals for the change in
accuracy span +0.162 to +0.359 percentage points with restarts and +0.004
to +0.189 with continuous history.

| History | Games | Half Brier, release → v56 | Log loss, release → v56 | Correct picks, release → v56 |
|---|---:|---:|---:|---:|
| Restart | 244,030 | 0.255557 → 0.254482 | 0.7891771 → 0.7858470 | 57.36% → 57.60% |
| Continuous | 245,707 | 0.252574 → 0.252028 | 0.7809483 → 0.7793909 | 58.16% → 58.26% |

Lower half Brier and log loss mean better probability estimates. A correct
pick means the actual outcome had the largest forecast probability, with
credit split across tied favorites. The table below gives half Brier and
a paired 95% interval for the difference between v56 and Quick. The final
column counts the change in correct picks against Quick.

| Earlier results | Games | Quick | Adaptive | Release | v56 | Interval vs Quick | Picks |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2–19 | 7,284 | 0.288232 | 0.284721 | 0.280419 | 0.279228 | −0.013637 to −0.005732 | +146 |
| 20–99 | 34,053 | 0.276085 | 0.275998 | 0.274266 | 0.272813 | −0.004158 to −0.002407 | +185 |
| 100+ | 202,693 | 0.251499 | 0.252732 | 0.251520 | 0.250513 | −0.001273 to −0.000757 | +413 |
| All restarts | 244,030 | 0.256026 | 0.256933 | 0.255557 | 0.254482 | −0.002217 to −0.001323 | +744 |
| Both teams below five appearances | 17,381 | 0.284269 | 0.282133 | 0.279038 | 0.277708 | −0.009004 to −0.004501 | +207 |
| Large swing in form | 53,342 | 0.245419 | 0.246897 | 0.245639 | 0.244626 | −0.001041 to −0.000544 | +12 |
| Continuous | 245,707 | 0.252674 | 0.254175 | 0.252574 | 0.252028 | −0.000848 to −0.000431 | +411 |

The first three groups partition the restarts. The two team-history groups
overlap them. After a swing in form, Blend finished 12 correct picks ahead of Quick.
The 95% interval for the change in accuracy against Quick spans −0.069
to +0.489 percentage points. The [CSV](archive-v56.csv) lists all seven
sports, including each control.

## What changed in v56

The [baseball confidence adjustment](baseball_confidence.md) uses
the runs allowed five, ten and fifteen games ago. Relative to
[v55](archive-v55.csv), both losses fell with restarts and continuous
history. Every favorite and draw probability stayed the same.

| MLB history | Games | Half Brier, v55 → v56 | Log loss, v55 → v56 |
|---|---:|---:|---:|
| Restart | 51,751 | 0.2445297 → 0.2444708 | 0.6825138 → 0.6823968 |
| Continuous | 51,896 | 0.2436368 → 0.2435831 | 0.6806934 → 0.6805866 |

In the [baseball breakdown](baseball_confidence_archive.csv), the
improvement came from games with at least 100 earlier league results.
Both losses also fell after swings in form. In the 1,763 games with
20–99 earlier results, half Brier rose from 0.2504966 to 0.2505103 and
log loss rose from 0.6945486 to 0.6945757. Forecasts stayed the same
with 2–19 earlier results or when both teams had fewer than five games.

## What changed in v55

The [Australian football confidence adjustment](afl_balance.md) uses
earlier home and away counts. Both losses fell in every restart range,
when both teams had fewer than five appearances and with continuous
history. Every favorite and draw chance stayed the same. These results
include the 2008–17 development games. Gains in the 2018–24 evaluation
alone were smaller.

| Australian football history | Games | Half Brier, v54 → v55 | Log loss, v54 → v55 |
|---|---:|---:|---:|
| Restart | 3,220 | 0.2083919 → 0.2082787 | 0.6355013 → 0.6352306 |
| Continuous | 3,240 | 0.2021025 → 0.2020336 | 0.6209425 → 0.6207271 |

In the [329 Australian football games after large swings in form](afl_balance_archive.csv),
half Brier rose from 0.1996405 to 0.1996471 and log loss rose from
0.6220793 to 0.6221446. Across all 53,342 games in this group the
half Brier increase rounds to zero at seven decimal places and log
loss rose from 0.7344281 to 0.7344286.

## What changed in v53

The [ice hockey confidence adjustment](hockey_confidence.md) compares
the two teams’ scoring rates this season. Only ice hockey with automatic
draws changed from [v52](archive-v52.csv). Half Brier and log loss fell
in all three restart ranges, after swings, when both teams had fewer
than five appearances and with continuous history.

| NHL history | Games | Half Brier, v52 → v53 | Log loss, v52 → v53 |
|---|---:|---:|---:|
| Restart | 52,571 | 0.2751366 → 0.2750744 | 0.8865922 → 0.8864526 |
| Continuous | 52,874 | 0.2726302 → 0.2725726 | 0.8792100 → 0.8790851 |
| Restart, 2–19 earlier results | 1,758 | 0.2891600 → 0.2889946 | 0.9510086 → 0.9506282 |
| Restart, 20–99 earlier results | 7,428 | 0.2859708 → 0.2858816 | 0.9399749 → 0.9398036 |
| Restart, 100+ earlier results | 43,385 | 0.2727135 → 0.2726601 | 0.8748423 → 0.8747179 |
| Restart, after a swing in form | 11,031 | 0.2696868 → 0.2695780 | 0.8582740 → 0.8580360 |

A separate paired replay checked each NHL forecast against the independent
trial. Every favorite and draw chance stayed the same. This archive
includes development games and does not provide a fresh test.

## What changed in v52

The [Monday wins adjustment](football_weekday.md) changed 1,250 NFL
forecasts with restarts and 1,248 with continuous history. The paired
NFL replay matched the independent calculation game by game. Every
favorite and draw probability stayed the same. The [previous archive
scores](archive-v44.csv) apply through v51.

| NFL history | Games | Half Brier, v51 → v52 | Log loss, v51 → v52 |
|---|---:|---:|---:|
| Restart | 6,812 | 0.223888 → 0.223806 | 0.649883 → 0.649702 |
| Continuous | 7,101 | 0.221025 → 0.220976 | 0.644343 → 0.644239 |
| Restart, 2–19 earlier results | 506 | 0.244724 → 0.244801 | 0.691975 → 0.692129 |
| Restart, after a swing in form | 174 | 0.201144 → 0.201465 | 0.589538 → 0.590373 |

The two smaller groups above worsened. Across the archive both losses
fell overall, in the 20–99 and 100+ ranges and when both teams had
fewer than five appearances. The archive includes the NFL development
seasons and the partial 2026 regular season.

## What changed in v44

The [soccer draw adjustment](soccer_spread.md) compares each team’s
earlier squared margins with its league average. A favorite with
larger margins than its opponent gets a lower chance of a draw.
The [eight-sport check](v44.csv) and this archive showed changes
only in soccer. Both include historical games used in earlier studies.

Against [v43](archive-v42.csv), the full archive improved on both
probability scores across all three restart ranges, after swings in
form and with continuous history. Pick counts stayed the same.

| Soccer history | Games | Half Brier, v43 → v44 | Log loss, v43 → v44 |
|---|---:|---:|---:|
| Restart | 59,841 | 0.308346 → 0.308322 | 1.027588 → 1.027531 |
| Continuous | 60,350 | 0.304778 → 0.304756 | 1.017294 → 1.017234 |

A separate paired replay checked all 59,841 restart forecasts and
60,350 continuous soccer forecasts against the independent trial.
The relative winner odds and favorites were unchanged. For the
6,691 soccer matches after a swing in form, restart half Brier fell
from 0.310699 to 0.310657. These matches overlap the table.

## What changed in v43

[v43](tour_balance.md) adjusts tennis probabilities using both players’
records over the previous year. Only tennis changed in the
[eight-sport replay](v43.csv). The 433-season archive excludes tennis,
so v43 uses the same [scores as v42](archive-v42.csv).

## What changed in v42

The [automatic hockey draw adjustment](hockey_pace.md) uses earlier
goal totals once the league has recorded a tie. Relative to
[v41](archive-v41.csv), half Brier and log loss fell in all three
restart ranges and with continuous history. The [eight-sport replay](v42.csv)
and the wider archive both showed changes only in ice hockey. The
archive includes development seasons and the early historical stress test.

| Ice hockey history | Games | Half Brier, v41 → v42 | Log loss, v41 → v42 |
|---|---:|---:|---:|
| 2–19 | 1,758 | 0.289303 → 0.289160 | 0.951898 → 0.951009 |
| 20–99 | 7,428 | 0.286119 → 0.285971 | 0.940837 → 0.939975 |
| 100+ | 43,385 | 0.272720 → 0.272713 | 0.874874 → 0.874842 |
| All restarts | 52,571 | 0.275168 → 0.275137 | 0.886770 → 0.886592 |
| Continuous | 52,874 | 0.272682 → 0.272630 | 0.879573 → 0.879210 |

A separate paired replay compared v41 and v42 on every archived hockey
game eligible for scoring. The implementation matched the independent
trial and preserved conditional winner odds and every favorite. Watch
for overestimation of draws in 1992–98. Despite lower game-level errors,
v42 predicted more draws than occurred under both histories.

## What changed in v41

The [new soccer adjustment](soccer_roles.md) uses each team's venues
this season and the experience count in its margin rating. The separate
[eight-sport replay](v41.csv) includes the English and German top
divisions. This archive also includes development seasons and the
20 other soccer divisions.

Compared with [v40](archive-v40.csv), both probability losses fell in
the full archive under both histories. Blend gained 15 correct picks
with restarts, all in the 2–19 range, and four with continuous history.
Across the 7,284 restart games with 2–19 earlier results, half Brier
fell from 0.279412 to 0.279304 and log loss from 0.876899 to 0.876631.
The 100+ restart group stayed unchanged at the precision reported.

Within the 2,501 soccer matches in that early group, correct picks rose
from 43.94% to 44.54% and half Brier fell from 0.320719 to 0.320404.
A separate replay paired v40 and v41 on every archived soccer match
and checked v41 against the independent trial. The 59,841 restart
forecasts and 60,350 continuous forecasts reproduced the scores for
both versions. These samples include earlier development games.

## What changed in v40

[Soccer draws](soccer_pace.md) now depend on goals in each team’s
previous matches relative to its league. Against [v39](archive-v37.csv),
soccer half Brier fell from 0.308428 to 0.308360 with restarts and
from 0.304826 to 0.304782 with continuous history. Log loss fell in
both cases. Across all sports, the 2–19 group worsened on both losses,
while the 20–99 and 100+ groups improved. Correct picks stayed unchanged.
The separate [eight-sport replay](v40.csv) also includes tennis.

## What changed in v39

The [four-day activity adjustment](tour_activity.md) applies only to
tennis. The [eight-sport replay](v39.csv) includes tennis. The archive
excludes it, so the [v37 scores](archive-v37.csv) still apply.

## What changed in v38

Only [tennis](tour_breaks.md) changed. This archive excludes tennis,
so v38 uses the [same scores as v37](archive-v37.csv). The separate
[eight-sport replay](v38.csv) includes the ATP and WTA tours.

## What changed in v37

Only [ice hockey](hockey_losses.md) changed from [v36](archive-v36.csv).
Blend reduces the win odds of the team with a higher rate of heavy
defeats this season. The draw estimate stays fixed. The archive
includes seasons used to develop and evaluate this adjustment.

| Ice hockey history | Games | Half Brier, v36 → v37 | Log loss, v36 → v37 | Net correct |
|---|---:|---:|---:|---:|
| Restart | 52,571 | 0.2751858 → 0.2751676 | 0.8868152 → 0.8867696 | +6 |
| Continuous | 52,874 | 0.2727003 → 0.2726822 | 0.8796101 → 0.8795731 | +4 |

Both losses fell in all seven groups above. With restarts, Blend
gained one correct pick with 2–19 earlier results and seven with
20–99 but lost two with 100 or more. It gained 13 after large swings
in form and lost seven in the remaining games.

## What changed in v36

Only [baseball](baseball_schedule.md) changed from [v35](archive-v35.csv).
Blend now uses earlier opponents' season records and scoring margins
to refine the chance of a win. Both losses fell across the baseball
archive with each history. Every favorite stayed the same. These games
overlap both the development and the evaluation periods.

| Baseball history | Games | Half Brier, v35 → v36 | Log loss, v35 → v36 |
|---|---:|---:|---:|
| Restart | 51,751 | 0.2445488 → 0.2445297 | 0.6825541 → 0.6825138 |
| Continuous | 51,896 | 0.2436497 → 0.2436368 | 0.6807213 → 0.6806934 |

Both losses fell in all seven groups in the table above. In the
20–99 group, the reduction in half Brier from 0.2729402 to 0.2729395
was too small to show at six decimal places. After swings in form,
the pooled archive also improved, although both scores worsened
in the 2014–19 MLB evaluation games after swings.

## What changed in v35

Only [basketball](basketball_agreement.md) changed from [v34](archive-v34.csv).
Blend now adjusts home advantage using both teams’ recent scoring margins,
except when both component forecasts already favor the team receiving
the boost. Both losses fell in the pooled basketball archive. They rose
in the ABA under both histories and in the 1947–89 NBA with restarts.

| Basketball history | Games | Half Brier, v34 → v35 | Log loss, v34 → v35 | Net correct picks |
|---|---:|---:|---:|---:|
| Restart | 68,029 | 0.2052491 → 0.2051931 | 0.5961043 → 0.5959905 | +24 |
| Continuous | 68,431 | 0.2029961 → 0.2029318 | 0.5909354 → 0.5907703 | +42 |

Across the seven sports with restarts, Blend lost one pick with 2–19
earlier league results and broke even with 20–99. It gained 25 with
at least 100 earlier results. In that group half Brier fell from
0.2505944 to 0.2505704 and log loss from 0.7692661 to 0.7692156.
In the 20–99 group half Brier rose from 0.2729088 to 0.2729402 and log
loss from 0.8667050 to 0.8667788. Both losses also rose when both
teams had fewer than five appearances. After swings in form both losses
fell, with two fewer correct picks. The archive includes development
and evaluation games.

## What changed in v34

Only [basketball](basketball_standings.md) changed from [v33](archive-v33.csv).
Both losses fell across each of the five basketball groups. The older NBA
and ABA games accounted for the gains in correct picks. The recent NBA
and WNBA lost picks under both histories. The archive includes development
and evaluation seasons.

| Basketball history | Games | Half Brier, v33 → v34 | Log loss, v33 → v34 | Net correct picks |
|---|---:|---:|---:|---:|
| Restart | 68,029 | 0.2053357 → 0.2052491 | 0.5963083 → 0.5961043 | +58 |
| Continuous | 68,431 | 0.2030883 → 0.2029961 | 0.5911447 → 0.5909354 | +43 |

With restarts, all 58 additional correct picks came after at least 100
earlier league results. Across sports in that group, half Brier fell
from 0.2506235 to 0.2505944 and log loss from 0.7693345 to 0.7692661.
Both shorter windows were unchanged. After a large swing in form,
Blend lost nine picks, half Brier rose from 0.2447385 to 0.2447400
and log loss rose from 0.7346540 to 0.7346617.

## What changed in v33

Only [American football](nfl_experience.md) changed. The [v31 tennis](tour_losses.md)
and [v32 college football](college_home.md) changes fall outside this archive,
so the [v30 scores](archive-v30.csv) also apply to v32. The archive includes
NFL development, evaluation and partial 2026 games. All favorites and draw
probabilities were unchanged.

| NFL history | Games | Half Brier, v32 → v33 | Log loss, v32 → v33 |
|---|---:|---:|---:|
| Restart | 6,812 | 0.2239886 → 0.2238875 | 0.6501321 → 0.6498830 |
| Continuous | 7,101 | 0.2210824 → 0.2210252 | 0.6444765 → 0.6443425 |

Across the seven sports with restarts, both losses fell with 100 or
more earlier results. Half Brier fell from 0.2506275 to 0.2506235
and log loss from 0.7693437 to 0.7693345. Both rose slightly with
2–19 and 20–99 earlier results and when both teams had fewer than
five appearances. After swings in form, half Brier fell from 0.2447395
to 0.2447385 and log loss fell from 0.7346566 to 0.7346540.

## What changed in v30

Only [basketball](basketball_gaps.md) changed. The matchup adjustment
lowered both losses in the pooled basketball archive under both histories,
although both losses rose in the oldest NBA and ABA seasons with continuous
history. The archive includes development and evaluation games.

| Basketball history | Games | Half Brier, v29 → v30 | Log loss, v29 → v30 | Net correct picks |
|---|---:|---:|---:|---:|
| Restart | 68,029 | 0.2053970 → 0.2053357 | 0.5964483 → 0.5963083 | +75 |
| Continuous | 68,431 | 0.2031224 → 0.2030883 | 0.5912230 → 0.5911447 | +25 |

Across sports, all 75 extra correct picks with restarts came after at
least 100 earlier results. In this group half Brier fell from 0.2506484
to 0.2506275 and log loss from 0.7693914 to 0.7693437. In each shorter
window, the number of correct picks stayed flat and both losses rose
slightly. With 2–19 earlier results, half Brier rose from 0.2793975 to
0.2793981 and log loss from 0.8768369 to 0.8768385. With 20–99 earlier
results, half Brier rose from 0.2729040 to 0.2729055 and log loss from
0.8666980 to 0.8667015.

## What changed in v29

Only [Australian football](afl_month.md) changed in this archive.
The [v27 snapshot](archive-v27.csv) also applies to v28 because the
[tennis update](tour_field.md) falls outside these competitions.
The archive includes both development and evaluation seasons of the AFL.

| Australian football history | Games | Half Brier, v28 → v29 | Log loss, v28 → v29 | Net correct picks |
|---|---:|---:|---:|---:|
| Restart | 3,220 | 0.2088594 → 0.2083919 | 0.6364816 → 0.6355013 | +10 |
| Continuous | 3,240 | 0.2025137 → 0.2021025 | 0.6218047 → 0.6209425 | +9 |

Across sports, both losses fell and correct picks increased in six of
the seven groups above. The exception was 2–19 earlier results, where
half Brier rose from 0.2793955 to 0.2793975 and log loss from 0.8768330
to 0.8768369. Blend lost one correct pick in this group. The
[AFL breakdown](afl_month.md#how-often-did-the-schedule-matter-at-the-start)
shows that only seven forecasts changed there. Blend gained five picks
with 20–99 earlier results and six with 100 or more. Among the overlapping
groups it gained two when both teams had fewer than five appearances and
three after a large swing in form.

## What changed in v27

The [automatic ice hockey adjustment after a tie](hockey_odds.md)
lowered both losses against [v26](archive-v26.csv) under each history.
Across sports, both scores improved in all seven rows above, including
the two short-history groups that lost ground in v26. Those two gains
came from hockey. All other sports, including Australian football,
kept the same forecasts. Correct pick totals stayed the same. The archive
includes development games and overlaps the NHL evaluation.

| Ice hockey history | Games | Half Brier, v26 → v27 | Log loss, v26 → v27 |
|---|---:|---:|---:|
| Restart | 52,571 | 0.2752764 → 0.2751858 | 0.8873207 → 0.8868152 |
| Continuous | 52,874 | 0.2727185 → 0.2727003 | 0.8797688 → 0.8796101 |

## What changed in v26

The [automatic draw adjustment for Australian football](afl_draw_odds.md)
lowered half Brier and log loss overall against [v25](archive-v25.csv)
in both histories. No other sport changed and correct pick counts
stayed the same. The archive includes all AFL development seasons and
overlaps the evaluation games.

| Australian football history | Games | Half Brier, v25 → v26 | Log loss, v25 → v26 |
|---|---:|---:|---:|
| Restart | 3,220 | 0.2089027 → 0.2088594 | 0.6398180 → 0.6364816 |
| Continuous | 3,240 | 0.2025216 → 0.2025137 | 0.6222985 → 0.6218047 |

Across sports, both losses rose slightly with 2–19 earlier results
and when both teams had fewer than five appearances. In the first
group, half Brier rose from 0.2794501 to 0.2794535 and log loss
from 0.8771318 to 0.8772000. In the second, half Brier rose from
0.2779357 to 0.2779369 and log loss from 0.8683725 to 0.8683923.
Both losses fell in the other five rows of the table.

Of the 333 AFL games with 2–19 earlier results, 222 forecasts changed.
Two of those games ended in draws. When both teams had fewer than five
appearances, 591 of 702 AFL forecasts changed, including five draws.
The two groups overlap.

## What changed in v25

The [baseball season record adjustment](baseball_records.md) lowered
half Brier and log loss compared with [v24](archive-v24.csv) in all
seven groups above. No other sport changed and correct pick counts
stayed the same. The archive includes development games and overlaps
the MLB evaluation periods.

| Baseball history | Games | Half Brier, v24 → v25 | Log loss, v24 → v25 |
|---|---:|---:|---:|
| Restart | 51,751 | 0.2446244 → 0.2445488 | 0.6827152 → 0.6825541 |
| Continuous | 51,896 | 0.2437432 → 0.2436497 | 0.6809219 → 0.6807213 |

The restart average after a large swing in form improved across the
archive. The [separate MLB evaluation](baseball_records.md#after-a-swing-in-form)
showed higher probability error after swings in 2014–19.

## What changed in v24

The [automatic draw adjustment for ice hockey](hockey_split.md)
lowered both probability losses compared with [v23](archive-v23.csv).
No other sport changed. Correct pick counts stayed the same in every
group. Forecasts with 2–19 earlier results were unchanged because
the rule starts after 60 games.

| Ice hockey history | Games | Half Brier, v23 → v24 | Log loss, v23 → v24 |
|---|---:|---:|---:|
| Restart | 52,571 | 0.2752973 → 0.2752764 | 0.8891097 → 0.8873207 |
| Continuous | 52,874 | 0.2727212 → 0.2727185 | 0.8800867 → 0.8797688 |

The archive includes 2005–15, overlapping the development and
evaluation games. With no draws in that period, continuous history
already assigned little probability to a tie after the first season.
Restarting each season gave the adjustment more room to help.

## What changed in v23

The [soccer winner adjustment](soccer_history.md) lowered both losses
and gained correct picks compared with [v22](archive-v22.csv) in each
history. Only soccer changed. This archive overlaps the 22-division
evaluation and includes the development seasons.

| Soccer history | Games | Half Brier, v22 → v23 | Log loss, v22 → v23 | Correct picks gained |
|---|---:|---:|---:|---:|
| Restart | 59,841 | 0.3084492 → 0.3084278 | 1.0279052 → 1.0278383 | 21 |
| Continuous | 60,350 | 0.3048521 → 0.3048257 | 1.0175244 → 1.0174430 | 18 |

Across the archive, the three restart ranges gained three, seven and
eleven correct picks respectively. In the overlapping group following
a large swing in form, v23 had two fewer correct picks than v22 despite
lower half Brier and log loss.

## What changed in v22

The [soccer draw adjustment](draw_odds.md) changed only soccer forecasts
in this archive. The [v20](opponent_gaps.md) and [v21](tour_records.md)
changes affected tennis, which is outside the archive. Compared with
[v19](archive-v19.csv), correct pick counts stayed the same in every group.

| Soccer history | Games | Half Brier, v19 → v22 | Log loss, v19 → v22 |
|---|---:|---:|---:|
| Restart | 59,841 | 0.3084939 → 0.3084492 | 1.0280521 → 1.0279052 |
| Continuous | 60,350 | 0.3048813 → 0.3048521 | 1.0176253 → 1.0175244 |

Across all seven sports, both losses fell in the 20–99 and 100+ ranges
after a restart. At 2–19 earlier results half Brier rose from 0.2794973
to 0.2795042 and log loss rose from 0.8772530 to 0.8772771.
These seasons overlap the soccer study.

## What changed in v19

Only basketball changed on this archive. The two intervening rounds
changed college football, which is outside the archive. Compared with
[v16](archive-v16.csv), tracking [earlier forecast errors](surprises.md)
lowered both probability losses overall. Correct picks fell with restarts
and increased with continuous history.

| Basketball history | Games | Half Brier, v16 → v19 | Log loss, v16 → v19 | Correct picks gained |
|---|---:|---:|---:|---:|
| Restart | 68,029 | 0.2053990 → 0.2053970 | 0.5964546 → 0.5964483 | −31 |
| Continuous | 68,431 | 0.2031376 → 0.2031224 | 0.5912408 → 0.5912230 | +14 |

Across sports, both losses rose with 2–19 and 20–99 earlier results and
fell with 100 or more. In the [earlier analysis of swings in form](swing.md),
Blend made 30 fewer correct picks than Quick. The new rule recovered four
of those picks, but half Brier rose from 0.2448200 to 0.2448303 and log
loss from 0.7352623 to 0.7353001. The paired 95% interval for the v19
pick difference against Quick spans −0.122 to +0.315 percentage points.

## What changed in v16

Only basketball changed. Compared with [v15](archive-v15.csv), accounting
for [close games over the previous week](workload.md) reduced both
probability losses overall with either history. The full archive includes
seasons outside the basketball evaluation. Correct picks increased with
continuous history and decreased with restarts. The [breakdown by period](workload.md#why-the-broader-archive-lost-picks-with-restarts) shows that both losses increased on pre-1990 NBA and ABA games.

| Basketball history | Games | Half Brier, v15 → v16 | Log loss, v15 → v16 | Correct picks gained |
|---|---:|---:|---:|---:|
| Restart | 68,029 | 0.2054355 → 0.2053990 | 0.5965290 → 0.5964546 | −16 |
| Continuous | 68,431 | 0.2031705 → 0.2031376 | 0.5913044 → 0.5912408 | +14 |

Across sports, with 2–19 prior results half Brier rose from 0.2794836
to 0.2794840 and log loss also rose slightly. Correct picks increased
by seven. Both losses also rose when both teams had fewer than five
appearances. With 20–99 and 100+ results, both losses fell but correct
picks decreased by 16 and seven respectively.

## What changed in v15

The [starting soccer draw estimate](draw_edge.md) now accounts for home
advantage after a draw has occurred. Compared with [v14](archive-v14.csv),
both probability losses fell in every history range in the table above.
Quick, Adaptive, release scores and all other sports stayed unchanged.
In Italy’s second division with season restarts, half Brier fell from
0.322254 to 0.322092, below the release score of 0.322193.

| Soccer history | Games | Half Brier, v14 → v15 | Log loss, v14 → v15 | Correct picks gained |
|---|---:|---:|---:|---:|
| Restart | 59,841 | 0.3085390 → 0.3084939 | 1.0282027 → 1.0280521 | 0 |
| Continuous | 60,350 | 0.3048916 → 0.3048813 | 1.0176599 → 1.0176253 | 0 |

## What changed in v14

Only [soccer draw probabilities](balance.md) changed. The [v9 snapshot](archive.csv)
also covers v10 through v13 here because those updates applied only to
Other. This archive uses named sports.

| Soccer history | Games | Half Brier, v13 → v14 | Log loss, v13 → v14 | Correct picks gained |
|---|---:|---:|---:|---:|
| Restart | 59,841 | 0.3085638 → 0.3085390 | 1.0283144 → 1.0282027 | 0 |
| Continuous | 60,350 | 0.3049259 → 0.3048916 | 1.0177865 → 1.0176599 | +3 |

Across all sports, both losses fell overall and after 100 earlier results.
Both rose in the 2–19 and 20–99 groups. When both teams had fewer than
five appearances, half Brier rose from 0.2780081 to 0.2780378 and log loss
rose from 0.8686965 to 0.8687698. Correct picks were unchanged in each of
these restart groups.

## What changed in v9

Only [American football](openings.md) changed in this archive. The
[previous snapshot](archive-v7.csv) covers both v7 and v8 because tennis
is absent. The comparison includes the development seasons and partial
2026. It overlaps the 2015–25 evaluation, which lost three correct picks
with season restarts and had identical predictions with continuous history.

| NFL history | Games | Half Brier, v8 → v9 | Log loss, v8 → v9 | Correct picks gained |
|---|---:|---:|---:|---:|
| Restart | 6,812 | 0.2242073 → 0.2239886 | 0.6506388 → 0.6501321 | +10 |
| Continuous | 7,101 | 0.2210906 → 0.2210824 | 0.6445026 → 0.6444765 | −3 |

Across all sports, half Brier rose from 0.2794864 to 0.2794891 in the first
window and from 0.2448328 to 0.2448338 after a swing. Both groups also
had higher log loss. With both teams below five appearances, half Brier
fell slightly but log loss rose from 0.8686924 to 0.8686965.

## What changed in v7

Only [basketball](records.md) changed in these Blend forecasts. The separate
[soccer Debut change](../entrants/promotion.md) affects the challenger.

| Basketball history | Games | Half Brier, v6 → v7 | Log loss, v6 → v7 | Correct picks gained |
|---|---:|---:|---:|---:|
| Restart | 68,029 | 0.205490 → 0.205436 | 0.596679 → 0.596529 | +25 |
| Continuous | 68,431 | 0.203252 → 0.203171 | 0.591486 → 0.591304 | −42 |

Several overlapping subsets lost ground against v6 across the full archive.
For games with both teams below five appearances, half Brier rose from
0.2779774 to 0.2780085 and v7 lost 22 correct picks. Half Brier also rose
from 0.2730228 to 0.2730599 with 20–99 earlier results and from 0.2448259
to 0.2448328 after a form swing. These are useful checks for future changes.

## Reproduce the comparison

Use the [pinned release sources](release.md#what-the-data-cover) and
[local archive setup](../entrants/README.md#reproduce). Run from the
repository root in the project environment with compiled filters.

```sh
python -m research.league_blend.archive --version v6 --workers 4
python -m research.league_blend.archive --version v7 --check --workers 4
python -m research.league_blend.archive --version v9 --check --workers 4
python -m research.league_blend.archive --version v14 --check --workers 4
python -m research.league_blend.archive --version v15 --check --workers 4
python -m research.league_blend.archive --version v16 --check --workers 4
python -m research.league_blend.archive --version v19 --check --workers 4
python -m research.league_blend.archive --version v22 --check --workers 4
python -m research.league_blend.archive --version v23 --check --workers 4
python -m research.league_blend.archive --version v24 --check --workers 4
python -m research.league_blend.archive --version v25 --check --workers 4
python -m research.league_blend.archive --version v26 --check --workers 4
python -m research.league_blend.archive --version v27 --check --workers 4
python -m research.league_blend.archive --version v29 --check --workers 4
python -m research.league_blend.archive --version v30 --check --workers 4
python -m research.league_blend.archive --version v32 --check --workers 5
python -m research.league_blend.archive --version v33 --check --workers 5
python -m research.league_blend.archive --version v34 --check --workers 5
python -m research.league_blend.archive --version v35 --check --workers 5
python -m research.league_blend.archive --version v36 --check --workers 5
python -m research.league_blend.archive --version v37 --check --workers 5
python -m research.league_blend.archive --version v38 --check --workers 4
python -m research.league_blend.archive --version v39 --check --workers 4
python -m research.league_blend.archive --version v40 --check --workers 6
python -m research.league_blend.archive --version v41 --check --workers 4
python -m research.league_blend.archive --version v42 --check --workers 4
python -m research.league_blend.archive --version v43 --check --workers 4
python -m research.league_blend.archive --version v44 --check --workers 4
python -m research.league_blend.archive --version v45 --check --workers 5
python -m research.league_blend.archive --version v46 --check --workers 5
python -m research.league_blend.archive --version v48 --check --workers 5
python -m research.league_blend.archive --version v51 --check --workers 5
python -m research.league_blend.archive --version v49 --check --workers 5
python -m research.league_blend.archive --version v52 --check --workers 5
python -m research.league_blend.archive --version v53 --check --workers 5
python -m research.league_blend.archive --version v54 --check --workers 5
python -m research.league_blend.archive --version v55 --check --workers 6
python -m research.league_blend.archive --version v56 --check --workers 6
```

The [replay](archive.py) checks the 246,598 source games, excludes duplicate
league-seasons, fits each Blend version independently and requires identical
Quick and Adaptive inputs. It verifies the seven published sample sizes and
control scores. Commands with `--check` also verify coverage and all three
metrics for each model and sport at seven decimal places.

Restart scoring begins after at least two earlier results including a win.
Continuous histories begin scoring at 20 earlier results including a win and
reset at gaps and source changes. Only earlier dates enter the forecasts.
The [form label](release.md#when-did-blend-help) uses the most recent five
games and the preceding ten. Each game gets equal weight. Log loss uses
natural logarithms and floors the observed probability at 1e-9. Intervals
resample 30 whole competitions 20,000 times with all forecasts paired.
These histories overlap and include development games. They cannot establish
performance on future games. The archive excludes tennis and college football.

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
