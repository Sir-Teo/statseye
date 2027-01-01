# Basketball home advantage when Quick and Adaptive agree

## Decision rule

Compare one change against [v34](basketball_standings.md) using the
[previous trial’s benchmark](basketball_venue.md). Development uses NBA
seasons ending in 1990–2004 and 2017–22. Freeze the calculation before
scoring NBA 2023–26 and the pooled transfer sample of NBA 2005–15 and
WNBA 2012–26. Separately restart each season and carry continuous histories
from 2017, 1990 and 2012 respectively. Exclude the 2026–27 NBA. These
historical results have informed earlier work, including the decision to
investigate changes in favorites. The [archive](archive.md) overlaps the
development and evaluation samples.

Require lower game-weighted half Brier and log loss on recent NBA, pooled
transfer and the wider basketball archive under each history. Also require
more correct picks across recent NBA and transfer games combined under
each history and no net loss of picks in either wider archive history.
Share credit for ties among most likely outcomes. Report the transfer
leagues and [swings in form](swing.md) separately. Score after two earlier
results including a win, with the archive's usual minimum of 20 for
continuous history. Withhold the entire date. Preserve Quick, Adaptive,
draw probabilities, first appearances, all training and other sports.

## Calculation

Start with the [20-game margin rule](basketball_venue.md). For each team,
average its signed margins in the last 20 games this season, scaled by
the league root mean square margin before today and clipped individually
to ±2. Include four extra zeros in the average. Share a split date equally
among its games. Require both teams to have played this season and skip
neutral fixtures.

Add 0.15 times the sum of the two averages to the home win log odds given
a decisive result, capped at ±0.15. **Skip the adjustment if Quick and
Adaptive already both favor the side it would help.** Compare the home
and away probabilities in each component separately. A tie between them
does not count as support. The sign of the adjustment determines which
side it helps. The calculation uses only estimates available in the
chosen history.

## Development

The prior trial's [matched fixtures](venue_picks.csv) showed that the
difference in picks came from games where the trial switched favorites
under one history only. We investigated whether agreement between the
existing forecasts might identify adjustments that repeat information
already available to Blend.

We explored agreement with each component, their average, the margin
rating, schedule adjustments and several ways of reducing the effect.
When both components favored the team receiving the boost, the previous
trial's changed favorites won 46 of 104 games with restarts and 62 of
136 with continuous history. That cost 12 correct picks under each
history. Skipping the boost in these cases gave 20 more correct picks
than v34 with restarts and 16 more with continuous history. The gains
remained positive when dropping any one development season. Half Brier
fell in 12 of 21 seasons under each history. Selection makes these gains
optimistic.

## Evaluation

**Adopt the rule in experimental Blend v35.** Half Brier and log loss
fell in all six required comparisons. Across the evaluation games, v35
gained 27 correct picks in 21,377 games with restarts and two in 21,471
games with continuous history. The gain in continuous history was small.
Both histories lost three correct picks in the 2023–26 NBA.

| Sample | History | Games | Half Brier, v34 → v35 | Log loss, v34 → v35 | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.2129464 → 0.2127600 | 0.6136459 → 0.6132295 | 89 | −3 |
| NBA 2023–26 | Continuous | 4,920 | 0.2112976 → 0.2111406 | 0.6101358 → 0.6097749 | 85 | −3 |
| NBA 2005–15 | Restart | 13,253 | 0.2069710 → 0.2067681 | 0.6001669 → 0.5997326 | 226 | +18 |
| NBA 2005–15 | Continuous | 13,289 | 0.2047275 → 0.2045382 | 0.5951109 → 0.5946753 | 200 | +2 |
| WNBA 2012–26 | Restart | 3,212 | 0.2135468 → 0.2135344 | 0.6152057 → 0.6151993 | 64 | +12 |
| WNBA 2012–26 | Continuous | 3,262 | 0.2116080 → 0.2115903 | 0.6112214 → 0.6111748 | 59 | +3 |
| Pooled transfer | Restart | 16,465 | 0.2082538 → 0.2080881 | 0.6031006 → 0.6027498 | 290 | +30 |
| Pooled transfer | Continuous | 16,551 | 0.2060835 → 0.2059281 | 0.5982861 → 0.5979271 | 259 | +5 |

Pooled transfer combines the 2005–15 NBA and the WNBA. In both
histories, each transfer league improved on both losses and correct
picks. In the recent NBA, half Brier and log loss fell in three of four
seasons with either history. Transfer half Brier fell in 15 of 26
league-seasons with restarts and 13 with continuous history.

The intervals below resample whole league-seasons 20,000 times. A
negative change means a lower loss. The recent NBA sample has only
four seasons. Its intervals include zero for both losses under both
histories. Repeated model selection on historical data adds uncertainty
that these intervals cannot measure.

| Sample | History | Paired 95% interval for half Brier change | Paired 95% interval for log loss change |
|---|---|---:|---:|
| NBA 2023–26 | Restart | −0.000447 to +0.000074 | −0.001034 to +0.000201 |
| NBA 2023–26 | Continuous | −0.000497 to +0.000223 | −0.001113 to +0.000437 |
| Pooled transfer | Restart | −0.000316 to −0.000003 | −0.000679 to +0.000002 |
| Pooled transfer | Continuous | −0.000291 to −0.000010 | −0.000654 to −0.000039 |

### Eight-sport comparison

The [eight-sport benchmark](v35.csv) uses only the 2023–26 NBA for
basketball. Other sports kept identical forecasts. As a result, the
eight-sport sample lost the same three correct picks under each history.

| History | Games | Half Brier, v34 → v35 | Log loss, v34 → v35 | Net correct |
|---|---:|---:|---:|---:|
| Restart | 33,720 | 0.2494132 → 0.2493860 | 0.7605554 → 0.7604947 | −3 |
| Continuous | 34,043 | 0.2458813 → 0.2458586 | 0.7523286 → 0.7522764 | −3 |

### Where the rule changed favorites

Of the 21,377 games scored in both histories, v35 changed the favorite
in 112 games under both histories. Those changes gained eight correct
picks in each replay. No favorites changed in the 94 additional games
scored with continuous history.

| Where the favorite changed | Games | Net correct with restarts | Net correct with continuous history |
|---|---:|---:|---:|
| Both histories | 112 | +8 | +8 |
| Restarts only | 267 | +19 | 0 |
| Continuous only | 232 | 0 | −6 |

The [earlier trial](basketball_venue.md) gained 38 correct picks with
restarts and lost seven with continuous history. Skipping a boost for
teams already favored by both components cost 11 of the restart gains
but recovered nine continuous picks. The [matched fixtures](venue_picks-agreement.csv)
show that games where only continuous history changes the favorite
remain a weak point. The match across histories is for diagnosis only.
A forecast uses a single history.

### After swings in form

Across the 1,338 recent NBA games after a large swing, v35 lowered
both losses with each history. It lost two correct picks with restarts
and gained three with continuous history. Across 4,142 transfer games
after a swing, both losses also fell, with two fewer correct picks
under restarts and four fewer with continuous history. In the WNBA
alone, both losses rose with continuous history despite six extra
correct picks. These games overlap the [evaluation results](basketball_agreement.csv).

## Wider basketball archive

| History | Games | Half Brier, v34 → v35 | Log loss, v34 → v35 | Net correct |
|---|---:|---:|---:|---:|
| Restart | 68,029 | 0.2052491 → 0.2051931 | 0.5961043 → 0.5959905 | +24 |
| Continuous | 68,431 | 0.2029961 → 0.2029318 | 0.5909354 → 0.5907703 | +42 |

Across 98 league-seasons v35 got 553 of 1,082 [changed favorites](basketball_agreement-switches.csv)
right with restarts and 511 of 980 right with continuous history.
Paired 95% intervals for the accuracy change spanned −0.059 to +0.128
percentage points and −0.023 to +0.146 respectively. Most of the half
Brier gain came from fixtures where the favorite stayed the same.

In the [older groups](basketball_agreement-archive.csv), both losses
rose in the ABA under each history. In the 1947–89 NBA both rose with
restarts and fell with continuous history. The wider archive begins
the recent NBA history in 2022 and requires 20 earlier league results
for continuous scoring. Its rows differ from the evaluation sample.

## Reproduction

Use the [local study inputs](README.md) and run from the project root.

```sh
python -m research.league_blend.basketball_agreement --development
python -m research.league_blend.basketball_agreement --check
python -m research.league_blend.venue_picks --agreement --check
python -m research.league_blend.sports --version v35 --check
python -m research.league_blend.sports --version v35 --generic --check
python -m research.league_blend.archive --version v35 --check
```

The [basketball replay](basketball_agreement.py) verifies the implementation
against the separate trial calculation on each scored game. It checks
the prior forecasts against the v34 results and reproduces all three
basketball score files. The affected count ignores differences in home
probability of 1e-12 or less. All scores and picks use full precision.
The [matched replay](venue_picks.py) checks scores before pairing fixtures
by season, date, position within the ordered date and both team names.
