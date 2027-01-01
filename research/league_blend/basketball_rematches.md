# Basketball rematches within 60 days

## Decision rule

Use the [basketball benchmark](basketball_agreement.md) against [v43](v43.csv).
Develop on NBA seasons ending in 1990–2004 and 2017–22. Fix the rule before
scoring the 2023–26 NBA and the pooled transfer games from the 2005–15 NBA
and 2012–26 WNBA. Compare season restarts and continuous histories from
2017, 1990 and 2012 respectively. Exclude NBA 2026–27. These historical
seasons have appeared in earlier trials. The wider basketball archive
overlaps both development and evaluation.

Require lower half Brier and natural log loss in recent NBA, pooled
transfer and the [wider basketball archive](archive.md) under both
histories. Require more correct picks across recent NBA and transfer
combined under each history and at least as many in each archive replay.
Weight games equally and share credit among tied favorites. Report each
transfer league, games after [swings in form](swing.md) and the two
shorter archive restart windows. Start after two results including a win
or 20 results in the continuous archive. Withhold the whole forecast
date. Preserve Quick, Adaptive, training, draws, debuts and other sports.

## Fixed calculation

A win affects both teams’ records and ratings. If they play again
soon, these changes may give too much weight to that result.
When Quick and Adaptive both favor the same side over the other,
take the last date these teams played each other this season.
If it falls in the previous 60 days, subtract 0.05 from the previous
winner’s decisive win log odds. Keep the draw probability fixed.
Skip neutral fixtures. Earlier meetings at any venue count. Average wins (+1),
losses (−1) and draws (0) on the most recent date if there are
several meetings. A split or drawn last date cancels the effect.

## Development

We compared previous scoring totals, margins, margins by venue,
close finishes and repeat opponents. The earlier winner tended
to win less often than v43 predicted in rematches. We compared
the most recent result with cumulative and decaying records,
several windows and shift sizes, venue changes and agreement
between the components. Over 60 days the shift of 0.05 with
agreement gave more correct picks overall under each history.
Larger shifts of 0.08 and 0.10 failed to do so with restarts.

The fixed rule lowered both losses on the older and newer NBA
development blocks with either history. Combined it added four
correct picks with restarts and 16 with continuous history.
Choosing the rule on those seasons makes these estimates optimistic.

## Evaluation

**Keep v43.** The [evaluation](basketball_rematches.csv) failed
both probability comparisons in recent NBA games. Across recent
NBA and pooled transfer combined the trial lost 39 correct picks in
21,377 games with restarts and 20 in 21,471 games with continuous
history. The transfer row includes both preceding leagues.

| Sample | History | Games | Half Brier, v43 → trial | Log loss, v43 → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.2127600 → 0.2128524 | 0.6132295 → 0.6133730 | 50 | −6 |
| NBA 2023–26 | Continuous | 4,920 | 0.2111406 → 0.2112363 | 0.6097749 → 0.6099242 | 53 | +11 |
| NBA 2005–15 | Restart | 13,253 | 0.2067681 → 0.2067081 | 0.5997326 → 0.5995469 | 103 | −25 |
| NBA 2005–15 | Continuous | 13,289 | 0.2045382 → 0.2044955 | 0.5946753 → 0.5945234 | 109 | −15 |
| WNBA 2012–26 | Restart | 3,212 | 0.2135344 → 0.2134998 | 0.6151993 → 0.6151537 | 28 | −8 |
| WNBA 2012–26 | Continuous | 3,262 | 0.2115903 → 0.2114895 | 0.6111748 → 0.6109775 | 32 | −16 |
| Pooled transfer | Restart | 16,465 | 0.2080881 → 0.2080330 | 0.6027498 → 0.6025915 | 131 | −33 |
| Pooled transfer | Continuous | 16,551 | 0.2059281 → 0.2058739 | 0.5979271 → 0.5977663 | 141 | −31 |

After swings in form, both losses rose in the 1,338 recent NBA
games under either history. The change cost two correct picks
with restarts and broke even with continuous history. Across
the 4,142 transfer games after swings, both losses fell but
correct picks fell by 15 and ten respectively.

We resampled league-seasons 20,000 times with both forecasts on
each game kept together. All four paired 95% intervals include
zero for each loss. The recent NBA sample has just four seasons.

| Sample | History | Half Brier change | Log loss change | Accuracy change in percentage points |
|---|---|---:|---:|---:|
| Recent NBA | Restart | −0.000150 to +0.000427 | −0.000337 to +0.000851 | −0.428 to +0.183 |
| Recent NBA | Continuous | −0.000154 to +0.000426 | −0.000344 to +0.000840 | +0.061 to +0.407 |
| Transfer | Restart | −0.000153 to +0.000045 | −0.000391 to +0.000084 | −0.342 to −0.047 |
| Transfer | Continuous | −0.000145 to +0.000028 | −0.000379 to +0.000042 | −0.346 to −0.049 |

## Why the rule failed

The [follow-up replay](rematch_winners.py) independently looked up
the winner and venue on the last meeting date and checked the
direction of every adjustment. These [conditional results](rematch_winners.csv)
describe the same games used for evaluation.

The 2017–22 NBA development sample suggested that v43 was too
confident in the previous winner. In affected games with continuous
history it predicted 57.53% against 55.45% observed. In 2023–26 the
previous winner already won slightly more often than v43 expected.
When the same team hosted both games, the trial moved probabilities
further from the observed win rate. With a change of host, log loss
fell under both histories and half Brier rose slightly with continuous
history. Each replay also had three rematches following a neutral
game, included only in the overall rows below.

| Recent NBA | History | Games | Previous winner chance, v43 → trial | Won again |
|---|---|---:|---:|---:|
| All affected | Restart | 2,224 | 58.34% → 57.29% | 58.45% |
| Same host | Restart | 602 | 59.32% → 58.27% | 62.46% |
| New host | Restart | 1,619 | 57.98% → 56.93% | 57.01% |
| All affected | Continuous | 2,249 | 58.39% → 57.34% | 58.51% |
| Same host | Continuous | 608 | 59.01% → 57.95% | 61.68% |
| New host | Continuous | 1,638 | 58.16% → 57.11% | 57.39% |

Reducing the weight cannot rescue this rule in the recent NBA.
Log loss is convex in a multiplier on the change to decisive log odds
with fixed draws. Its mean derivative at zero was +0.000024780
with restarts and +0.000029277 with continuous history. Both losses
also had positive initial derivatives for a straight interpolation
between the probability vectors. No smaller positive fraction on
either path passes the benchmark.

In the transfer sample, lowering the previous winner’s probability
helped in aggregate but hurt where the pick changed. With restarts
the previous winner won 82 of the 131 changed picks. With continuous
history it won 86 of 141, including 24 of 32 in the WNBA. The
[transfer scores](basketball_rematches.csv) therefore improved on
both probability losses while accuracy fell. The venue breakdown
is exploratory. We did not retune the rule on these results.

## Wider basketball archive

The [archive replay](basketball_rematches-archive.csv) and an
[independent count of changed picks](basketball_rematches-switches.csv)
matched on scores and coverage. Over 98 league-seasons, both losses
fell under both histories. In both cases the half Brier reduction
came from games with unchanged favorites. Half Brier rose for the
games with changed favorites.

| History | Games | Half Brier, v43 → trial | Log loss, v43 → trial | Changed picks | Net correct |
|---|---:|---:|---:|---:|---:|
| Restart | 68,029 | 0.2051931 → 0.2050022 | 0.5959905 → 0.5955380 | 654 | −12 |
| Continuous | 68,431 | 0.2029318 → 0.2027521 | 0.5907703 → 0.5903268 | 612 | −28 |

The [early restart windows](basketball_rematches-openings.csv)
showed lower losses with 2–19 earlier results and with 20–99.
In the latter group the trial lost three correct picks, including
six fewer in the WNBA.

| Earlier results | Games | Half Brier, v43 → trial | Log loss, v43 → trial | Net correct |
|---|---:|---:|---:|---:|
| 2–19 | 1,692 | 0.2372933 → 0.2372457 | 0.6670547 → 0.6669688 | +1 |
| 20–99 | 7,821 | 0.2186724 → 0.2185055 | 0.6269394 → 0.6265766 | −3 |

## Reproduction

Use the [local inputs](README.md). The [trial](basketball_rematches.py)
checks basketball scores against [v35](basketball_agreement.csv)
and the [archive snapshot](archive-v42.csv), both unchanged for this
sport in v43. Affected counts use a home win probability change
greater than 1e-12. Scores and favorites use full precision.

```sh
python -m research.league_blend.basketball_rematches --development
python -m research.league_blend.basketball_rematches --check
python -m research.league_blend.basketball_rematches --openings
python -m research.league_blend.rematch_winners --check
```
