# Wins on Fridays in the AFL and Mondays in the NFL

## Decision rules

Compare each sport independently with Blend v51. Freeze the rule below before
replaying evaluation seasons. These are retrospective tests on seasons used
in earlier studies. Forecast all games on a UTC date before learning any of
them. Use automatic draws without promotion. Preserve Quick, Adaptive, the
chance of a draw, each team's season debut, model updates and all other sports.

* Apply the [AFL winner benchmark](afl_shared.md) in 2018–24 with annual
  restarts and continuous history from 2008. Require lower game-weighted
  half Brier and natural log loss and at least as much correct-pick credit
  in both histories. Split credit among tied favorites.
* Apply the [NFL confidence benchmark](nfl_breaks.md) in 2015–25. Require lower
  half Brier and log loss with annual restarts, two-season blocks starting
  in 2015 and continuous history from 1999. Preserve every favorite. Report
  postseason games and the partial 2026 regular season separately.

Start scoring after two results including a win, or 20 results in two-season
blocks. For partial 2026, start fresh and report both minimums.

## Development and fixed calculation

In 2008–17 AFL schedules, Friday accounted for 223 single-game dates,
more than any other weekday. In 1999–2014 NFL schedules, Monday led with
244. We screened calendar features including game counts on earlier
dates, weekdays, weekends, venues and results over several windows.
We compared windows from one to 25 games and weights from 0.025 to
0.15 for wins on the selected day. Three games at 0.05 improved both
losses in each half of development under all five histories and gained
one AFL pick in each history. The search makes those gains optimistic.

Count wins on the selected weekday among each team's last three games
this season, including dates with multiple games and all venues. Draws,
losses and wins on other days use a slot but contribute zero. If a date
straddles the cutoff, prorate its wins by the share of games retained.
Require at least one earlier appearance per team. Add 0.05 times home
minus visiting wins to the final home log odds conditional on a decisive
result. The absolute adjustment is at most 0.15.

In the NFL only, multiply by the smaller of one and the absolute original
log odds divided by 0.40. Skip draws of probability at least one third
and home and away probabilities within 1e-15 of each other. This protects
the original favorite. The fixed weekdays may reflect league scheduling
choices and may have little relevance for other competitions.

## Decision

**Use the NFL adjustment in experimental Blend v52. Keep the AFL forecasts
unchanged.** All three NFL regular-season comparisons passed. The AFL trial
lost two correct picks with continuous history, despite lower probability
losses. We did not change either calculation after evaluation.

| League and history | Games | Affected | Half Brier, v51 → trial | Log loss, v51 → trial | Net correct picks |
|---|---:|---:|---:|---:|---:|
| NFL restart | 2,763 | 520 | 0.228330 → 0.228199 | 0.663274 → 0.663002 | 0 |
| NFL two-season | 2,712 | 511 | 0.226894 → 0.226775 | 0.663280 → 0.663035 | 0 |
| NFL continuous | 2,895 | 520 | 0.224813 → 0.224742 | 0.658667 → 0.658531 | 0 |
| AFL restart | 1,345 | 386 | 0.216384 → 0.216242 | 0.653338 → 0.652995 | +2 |
| AFL continuous | 1,359 | 386 | 0.211274 → 0.211240 | 0.643083 → 0.642929 | −2 |

The table below gives paired 95% intervals for trial minus v51 using
20,000 resamples of whole seasons. Each interval includes zero. The
histories overlap and should not be counted as independent replications.

| History | Seasons with lower half Brier / log loss | Half Brier change | Log loss change |
|---|---:|---:|---:|
| NFL restart | 7 / 7 of 11 | −0.000288 to +0.000024 | −0.000618 to +0.000077 |
| NFL two-season | 7 / 7 of 11 | −0.000262 to +0.000025 | −0.000573 to +0.000084 |
| NFL continuous | 5 / 4 of 11 | −0.000213 to +0.000058 | −0.000452 to +0.000159 |
| AFL restart | 4 / 4 of 7 | −0.000438 to +0.000144 | −0.000982 to +0.000257 |
| AFL continuous | 3 / 3 of 7 | −0.000323 to +0.000232 | −0.000799 to +0.000429 |

## NFL checks

Every NFL favorite stayed the same, including ties. With continuous history
only four seasons improved on log loss. Both pooled losses still fell under
each history when omitting any one season from scoring. This check retains
the original training history.

| Earlier results | History | Games | Half Brier change | Log loss change |
|---|---|---:|---:|---:|
| 2–19 | Restart | 205 | +0.000116 | +0.000240 |
| 20–99 | Restart | 822 | −0.000184 | −0.000451 |
| 100+ | Restart | 1,736 | −0.000136 | −0.000248 |
| 20–99 | Two-season | 448 | −0.000092 | −0.000270 |
| 100+ | Two-season | 2,264 | −0.000124 | −0.000240 |

The earliest restarted games worsened. Just 17 of the 205 forecasts
changed. The continuous evaluation starts with over 100 earlier results.

In the [playoff check](nfl_weekday_postseason.csv), 28 of 133 games
changed and both scores worsened under every history. With continuous
history, half Brier rose from 0.217033 to 0.217284 and log loss rose
from 0.625024 to 0.625644. The model has no playoff indicator.
The partial 2026 regular season through December 10 improved from
0.232768 to 0.232610 in half Brier and 0.685484 to 0.685158 in log loss
after two results (192 games). Both scores also fell after 20 (163 games).
Neither check determined the choice.

## AFL checks

With restarts the trial reinforced 269 favorites and opposed 117.
It flipped eight picks, five from wrong to right. With continuous history
it reinforced 278 and opposed 108. It flipped six picks, just two from
wrong to right. The net loss came from 2022. Omitting 2024 from scoring
would also reverse both continuous probability gains. The paired 95%
interval for the accuracy change spans −0.29 to +0.62 percentage points
with restarts and −0.44 to 0.00 with continuous history.

## Reproduction

The [NFL](nfl_weekday.csv) and [AFL](afl_weekday.csv) tables include
annual scores. Development tables cover [1999–2014](nfl_weekday_development.csv)
and [2008–17](afl_weekday_development.csv). The NFL checks compare the
[implementation](../../src/statseye/league_blend.py) with an
[independent calculation](football_weekday.py) on each scored game.
The [eight-sport replay](v52.csv) checks for changes in other sports.
In the [433-season archive](archive.md#what-changed-in-v52), regular-season
NFL forecasts also improved overall and worsened after swings in form.

```sh
python -m research.league_blend.afl_weekday --development --check
python -m research.league_blend.afl_weekday --check
python -m research.league_blend.nfl_weekday --development
python -m research.league_blend.nfl_weekday --check
python -m research.league_blend.nfl_postseason --weekday --check
python -m research.league_blend.sports --version v52 --check
python -m research.league_blend.sports --version v52 --generic --check
python -m research.league_blend.archive --version v52 --check
```
