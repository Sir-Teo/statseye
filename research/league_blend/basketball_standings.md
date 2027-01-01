# Basketball forecasts as season records grow

[Experimental Blend v34](../../src/statseye/league_blend.py) lowered both
probability losses in every required comparison against v33. It picked
more winners across the combined evaluation games, with fewer correct
picks in both the recent NBA and the WNBA.

## Decision rule

Use [the previous basketball benchmark](basketball_gaps.md) with
[v33](v33.csv) as the control. Develop on NBA seasons ending in
1990–2004 and 2017–22. Freeze one rule for the NBA 2023–26 evaluation
and the pooled NBA 2005–15 and WNBA 2012–26 transfer sample. Restart
each season and separately carry results from 2017, 1990 and 2012
respectively. Exclude the 2026–27 NBA. These historical games have
been used before. Do not retune on evaluation games.

Require lower game-weighted half Brier and natural log loss on recent
NBA, pooled transfer and [the wider basketball archive](archive.md)
under each history. Require more correct picks in recent NBA and
transfer games combined under each history and no net loss of correct
picks in either archive history. Share credit for joint favorites.
Report each transfer league and [swings in form](swing.md) separately.
The wider archive includes development and evaluation games.

Score after two earlier results including a win, with a 20-game minimum
for the archive's continuous comparison. Withhold the full date. Preserve
Quick, Adaptive, draw probabilities, first appearances, earlier learning
and all other sports.

## Calculation

For each team count games and wins in the current season, giving half
a win for a tie. Let n be that game count and p the fraction won.
Require both teams to have played this season. For each, calculate

```text
near_even = max(0, 1 − |p − 0.50| / 0.15)
near_low  = max(0, 1 − |p − 0.30| / 0.15)
weight    = clip((n − 30) / 40, 0, 1)
value     = weight × (near_even − near_low)
```

Add 0.10 times the home value minus 0.10 times the away value to the
final decisive home win log odds. At 70 games the largest shift is
0.20, for an even record against a team that won 30% of its games.
This moves a 50% chance in a game without draws to about 55%. The
shift starts after 30 games and is small in shorter leagues. It uses
no future schedule, final standings, team names as predictors or
playoff information.

## Development

After at least 50 games, teams winning 25% to under 35% of their games
won less often than Blend expected. In the 1990–2004 restarts, when
exactly one team met that description it won 400 of 1,553 games against
447.6 expected. In 2017–22 it won 135 of 574 against 160.4 expected.
Teams winning 45% to under 55% won more often than expected in both
periods. These scores cannot explain the cause.

We compared season stage, different win-rate ranges, distance from
an even record, weights, earlier scoring margins and schedule features.
Gains on these games reflect that selection. The fixed rule lowered
half Brier in 15 of 21 development seasons under each history.
It gained 26 correct picks with restarts and 27 with continuous history.

## Evaluation

**Adopt the fixed rule in experimental Blend v34.** It passed all six
probability comparisons and both pick requirements. The gain in picks
was small and concentrated in the older NBA games. Across the evaluation
samples it gained one correct pick in 21,377 games with season restarts
and four in 21,471 with continuous history. The two histories overlap.

| Sample | History | Games | Half Brier, v33 → v34 | Log loss, v33 → v34 | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.2131619 → 0.2129464 | 0.6141930 → 0.6136459 | 40 | −6 |
| NBA 2023–26 | Continuous | 4,920 | 0.2114875 → 0.2112976 | 0.6106233 → 0.6101358 | 25 | −9 |
| NBA 2005–15 | Restart | 13,253 | 0.2070826 → 0.2069710 | 0.6003544 → 0.6001669 | 108 | +10 |
| NBA 2005–15 | Continuous | 13,289 | 0.2048432 → 0.2047275 | 0.5953109 → 0.5951109 | 96 | +14 |
| WNBA 2012–26 | Restart | 3,212 | 0.2135635 → 0.2135468 | 0.6152582 → 0.6152057 | 3 | −3 |
| WNBA 2012–26 | Continuous | 3,262 | 0.2116251 → 0.2116080 | 0.6112739 → 0.6112214 | 1 | −1 |
| Pooled transfer | Restart | 16,465 | 0.2083469 → 0.2082538 | 0.6032618 → 0.6031006 | 111 | +7 |
| Pooled transfer | Continuous | 16,551 | 0.2061798 → 0.2060835 | 0.5984570 → 0.5982861 | 97 | +13 |

In the [recent NBA breakdown](standings_picks.md), all the new favorites
had less than a 53.5% chance. Both probability losses fell on games
where the favorite stayed the same and rose on those where it changed.

The pooled transfer rows combine the older NBA and WNBA. In each
history, half Brier fell in three of four recent NBA seasons and
17 of 26 transfer seasons. In the WNBA only 449 forecasts changed
and every changed favorite lost.

Paired 95% intervals resampled whole league-seasons 20,000 times. For
recent NBA half Brier, the intervals for v34 minus v33 spanned −0.000364
to +0.000003 with restarts and −0.000343 to +0.000037 with continuous
history. With only four seasons these estimates are imprecise. For the
pooled transfer sample the intervals were −0.000180 to −0.000002
and −0.000192 to +0.000004. All four log loss intervals included zero.

### Eight-sport comparison

Only the 2023–26 NBA games enter the [eight-sport benchmark](v34.csv)
for basketball. This explains why the eight-sport pick totals fell
while the broader basketball totals rose. Forecasts for all seven other
sports stayed unchanged.

| History | Games | Half Brier, v33 → v34 | Log loss, v33 → v34 | Net correct |
|---|---:|---:|---:|---:|
| Restart | 33,720 | 0.2494446 → 0.2494132 | 0.7606351 → 0.7605554 | −6 |
| Continuous | 34,043 | 0.2459088 → 0.2458813 | 0.7523990 → 0.7523286 | −9 |

### After a large swing in form

In the 1,338 recent NBA games after a swing, both losses fell under
both histories. In the 4,142 transfer games both rose. With restarts,
transfer half Brier rose from 0.2110065 to 0.2111816 and log loss
from 0.6094559 to 0.6099564. With continuous history half Brier rose
from 0.2104614 to 0.2106345 and log loss from 0.6085199 to 0.6090090.
Across both samples v34 lost six correct picks with restarts and one
with continuous history. These games are included in the table above.

## Wider basketball archive

Both losses fell in each of the five [archive groups](basketball_standings-archive.csv)
under each history. The two older NBA groups and the ABA account for
all the net gains in picks. The archive starts the recent NBA history
in 2022 and requires 20 earlier league results for continuous scoring.

| History | Games | Half Brier, v33 → v34 | Log loss, v33 → v34 | Net correct |
|---|---:|---:|---:|---:|
| Restart | 68,029 | 0.2053357 → 0.2052491 | 0.5963083 → 0.5961043 | +58 |
| Continuous | 68,431 | 0.2030883 → 0.2029961 | 0.5911447 → 0.5909354 | +43 |

Across 98 league-seasons v34 got 316 of 574 [changed favorites](basketball_standings-switches.csv)
right with restarts and 258 of 473 with continuous history. The paired
95% intervals for the accuracy change were +0.013 to +0.157 percentage
points and 0.000 to +0.127 respectively. Roughly three quarters of the
half Brier improvement came from games with the same favorite.
Resampling does not account for repeated model selection. The historical
results leave future gains uncertain.

## Reproduction

Use the [local inputs](README.md) and run from the project root.

```sh
python -m research.league_blend.basketball_standings --development
python -m research.league_blend.basketball_standings --check
python -m research.league_blend.sports --version v34 --check
python -m research.league_blend.sports --version v34 --generic --check
python -m research.league_blend.archive --version v34 --check
```

The [basketball replay](basketball_standings.py) compares the implementation
with an independent calculation for each scored fixture. The two calculations
apply the shifts in slightly different arithmetic order. The `affected`
column counts absolute changes in home win probability above 1e-12,
the same precision used to compare the implementations. This excludes
rounding noise from the count. All probabilities enter the loss and
favorite calculations at full precision. The replay checks the
[evaluation results](basketball_standings.csv), the wider basketball
archive and the changes in favorites. The [eight-sport scores](v34.csv)
include only the recent NBA sample for basketball.
