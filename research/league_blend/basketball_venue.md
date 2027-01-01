# Basketball home advantage and both teams’ recent margins

## Decision rule

Compare one adjustment with [v34](basketball_standings.md). Use the
same development seasons, NBA 1990–2004 and 2017–22. Freeze the rule
before the recent NBA evaluation (2023–26), pooled transfer comparison
(NBA 2005–15 and WNBA 2012–26) and [basketball archive](archive.md).
Restart each season and separately carry results from 2017, 1990 and
2012 respectively. Exclude the 2026–27 NBA. The archive overlaps the
other samples and these games have appeared in earlier studies.

Require lower half Brier and natural log loss on each of the three
samples under each history. Also require more correct picks across
recent NBA and transfer games combined under each history, with no
net loss in either wider archive history. Give equal weight to games
and share credit among joint favorites. Report each transfer league
and [swings in form](swing.md) separately.

Use only earlier completed dates. Score after two earlier games
including a win, with the usual 20-game minimum for continuous
archive scoring. Keep Quick, Adaptive, draws, first appearances,
learning updates and other sports unchanged.

## Development and fixed calculation

The existing forecast uses the difference between teams’ margin
ratings to estimate relative strength. We looked for evidence that
home advantage might also vary with the **sum** of the two teams’
recent margins. For example, when both teams have been outscoring
opponents, the host might win more often than expected even if both
teams look equally strong.

For each team, use up to its last 20 games in this season at any venue.
Divide each signed margin from that team's perspective by the league's
root mean square margin before today. Clip each ratio to ±2. Sum the
ratios and divide by the number of games used plus four. If the cutoff
splits a date, give all games on that date equal fractional weight.
Skip neutral fixtures and require a result for each team this season.

Add 0.15 times the sum of the two values to decisive home win log odds,
capped at ±0.15. A 50% home chance in a game without draws can move
to at most 53.74% or at least 46.26%. The two values can cancel when
one team has been winning by the same amount the other has been losing.

We examined different windows, weights, results relative to expectations,
wins, margin variability, earlier venues and separate home and away
effects. On the development replays the fixed rule lowered both pooled
losses in each period under each history. Half Brier fell in only 10 of
21 individual seasons under each history. Smaller weights sometimes
lost picks. Selection makes the development gains optimistic.

For example, on the 2017–22 restarts the home team won 786 of the
1,483 games where the fixed rule reduced its log odds by more than
0.05. Blend expected 838.5 wins and the trial expected 811.5. In
the 1,542 games with a boost above 0.05, hosts won 905 against 883.0
expected by Blend and 911.1 by the trial. The trial gained eight
correct picks in development with restarts and four with continuous
history across both periods.

## Evaluation

**Keep v34.** Both losses fell in all six required comparisons. The
trial gained 38 correct picks in 21,377 evaluation games with restarts
but lost seven in 21,471 with continuous history. The wider archive
gained picks under each history. Those overlapping games cannot
substitute for the separate evaluation requirement.

| Sample | History | Games | Half Brier, v34 → trial | Log loss, v34 → trial | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.2129464 → 0.2127750 | 0.6136459 → 0.6133280 | 113 | +1 |
| NBA 2023–26 | Continuous | 4,920 | 0.2112976 → 0.2111340 | 0.6101358 → 0.6098330 | 119 | −1 |
| NBA 2005–15 | Restart | 13,253 | 0.2069710 → 0.2068852 | 0.6001669 → 0.6000169 | 288 | +22 |
| NBA 2005–15 | Continuous | 13,289 | 0.2047275 → 0.2046566 | 0.5951109 → 0.5949674 | 241 | −3 |
| WNBA 2012–26 | Restart | 3,212 | 0.2135468 → 0.2135656 | 0.6152057 → 0.6152597 | 81 | +15 |
| WNBA 2012–26 | Continuous | 3,262 | 0.2116080 → 0.2115884 | 0.6112214 → 0.6112037 | 71 | −3 |
| Pooled transfer | Restart | 16,465 | 0.2082538 → 0.2081884 | 0.6031006 → 0.6029905 | 369 | +37 |
| Pooled transfer | Continuous | 16,551 | 0.2060835 → 0.2060227 | 0.5982861 → 0.5981674 | 312 | −6 |

The pooled transfer rows combine the older NBA and WNBA. In the WNBA
the probability and pick results went in opposite directions under
both histories. Half Brier fell in two of four recent NBA seasons
under both histories, and in 14 of 26 transfer seasons with restarts
and 13 with continuous history.

Paired 95% intervals for the change in half Brier spanned −0.000474
to +0.000131 and −0.000460 to +0.000132 in the recent NBA, with restarts
and continuous history respectively. The transfer intervals spanned
−0.000273 to +0.000157 and −0.000251 to +0.000144. All four log loss
intervals also included zero. These intervals resample whole league-seasons
20,000 times and do not account for model selection.

### Why the pick totals differed

The [matched comparison](venue_picks.csv) pairs fixtures by season,
date, position within the ordered date and both team names. All
21,377 restart fixtures also appeared in continuous history. The trial
changed no favorites in the 94 extra games scored with continuous history.

| Where the trial changed the favorite | Games | Net correct with restarts | Net correct with continuous history |
|---|---:|---:|---:|
| Both histories | 134 | +10 | +10 |
| Restarts only | 348 | +28 | 0 |
| Continuous only | 297 | 0 | −17 |

The full 45-pick difference came from games where the change in favorite
depended on the history. In the older NBA these games contributed +19 with
restarts and −6 with continuous history. In the WNBA they contributed +9
and −9 respectively. In the recent NBA they contributed zero and −2.
These groups describe the replays after scoring. They were never used
to choose a favorite.

### After a swing in form

In 1,338 recent NBA games after a swing, both losses fell and the
trial gained one correct pick with restarts and three with continuous
history. Across 4,142 transfer games after a swing, both losses fell
but the trial lost two and seven correct picks respectively. The WNBA
alone had higher losses in both histories. See the [full scores](basketball_venue.csv).

## Wider basketball archive

| History | Games | Half Brier, v34 → trial | Log loss, v34 → trial | Net correct |
|---|---:|---:|---:|---:|
| Restart | 68,029 | 0.2052491 → 0.2052077 | 0.5961043 → 0.5960512 | +31 |
| Continuous | 68,431 | 0.2029961 → 0.2029752 | 0.5909354 → 0.5909122 | +35 |

Across 98 league-seasons, the trial picked 696 of 1,361 [changed
favorites](basketball_venue-switches.csv) correctly with restarts
and 645 of 1,255 with continuous history. Paired 95% intervals for the
accuracy change were −0.058 to +0.153 percentage points and −0.049 to
+0.154 respectively. In the [ABA](basketball_venue-archive.csv) both
losses rose under each history. In the 1947–89 NBA, log loss rose
under both histories and half Brier rose with continuous history.

## Reproduction

Use the [local inputs](README.md) from the project root.

```sh
python -m research.league_blend.basketball_venue --development
python -m research.league_blend.basketball_venue --check
python -m research.league_blend.venue_picks --check
```

The [trial](basketball_venue.py) checks the evaluation scores against
the prior [v34 replay](basketball_standings.csv), verifies the wider
archive and changes in favorites, and checks the joint decision.
The [fixture comparison](venue_picks.py) separately verifies game totals,
the three metrics for both models and the number of changed favorites
before matching results across histories.
