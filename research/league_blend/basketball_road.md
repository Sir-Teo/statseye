# Basketball visitors after four consecutive away dates

## Decision rule

Compare one rule with [v47](v47.csv) using the [basketball
benchmark](basketball_variance.md). Develop on NBA seasons ending
in 1990–2004 and 2017–22. Freeze the calculation before evaluating
the 2023–26 NBA and pooled transfer games from the 2005–15 NBA
and 2012–26 WNBA. Restart each season and separately carry history
from 2017, 1990 and 2012 respectively. Exclude NBA 2026–27. Earlier
studies used these games. Keep the rule fixed after evaluation.

Require strictly lower game-weighted half Brier and natural log
loss on recent NBA, pooled transfer and the [wider basketball
archive](archive.md) under each history. Require more correct picks
across recent NBA and transfer combined under each history and no
net loss of correct picks under either archive history. Split credit
among joint favorites. Report each transfer league, games after
[swings](swing.md) and the two shorter archive restart windows.
The archive overlaps both development and evaluation.

Score after two earlier results including a win, or 20 earlier
results in the continuous archive. Learn a whole date together.
Preserve Quick, Adaptive, draw probabilities, training, season
debuts, neutral forecasts and other sports.

## Fixed calculation

For each visitor, look at its last four playing dates this season.
Require all its games on those four dates to be away and the most
recent date to be one to four days ago. Require at least one earlier
game this season for the host. For a non-neutral fixture, if either
Quick or Adaptive rates the visitor above the host, subtract 0.15
from the final home win log odds given a decisive game. This can
change the favorite. The dates and listed venues do not establish
where a team stayed or how far it traveled.

## Development

We explored earlier rest differences, workloads and venue sequences.
When visitors had hosted the previous day, a further penalty often
reduced probability error but cost correct picks. After four away
games the visitors tended to win more often than expected. We checked
whether the two components favored the same team and tested visitor
bonuses of 0.05, 0.10 and 0.15 when at least one supported the visitor.

In the [development replay](basketball_road_development.csv) with
restarts, visitors meeting the rule won 188 of 277 games against
171.6 expected in 1990–2004 and 94 of 141 against 83.4 expected
in 2017–22. With continuous history the figures were 184 of 263
against 168.3 and 92 of 138 against 83.6. At 0.15 both losses
fell in all four comparisons, including after swings. Across
both periods, correct picks increased by four with restarts and
six with continuous history. The smaller bonuses gave fewer gains.
Screening many alternatives on these games makes the results
optimistic.

## Evaluation

**Keep v47.** Both probability scores improved in the recent NBA
and worsened in each transfer league. Across recent NBA and transfer
combined the trial lost seven correct picks in 21,377 games with
restarts and five in 21,471 games with continuous history.

Changes are trial minus v47. Lower losses and more correct picks
are better. Pooled transfer includes both the older NBA and WNBA rows.

| Sample | History | Games | Half Brier change | Log loss change | Picks changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | −0.000029 | −0.000087 | 9 | −3 |
| NBA 2023–26 | Continuous | 4,920 | −0.000028 | −0.000084 | 5 | +3 |
| NBA 2005–15 | Restart | 13,253 | +0.000025 | +0.000051 | 30 | −4 |
| NBA 2005–15 | Continuous | 13,289 | +0.000051 | +0.000101 | 22 | −6 |
| WNBA 2012–26 | Restart | 3,212 | +0.000047 | +0.000075 | 2 | 0 |
| WNBA 2012–26 | Continuous | 3,262 | +0.000035 | +0.000051 | 2 | −2 |
| Pooled transfer | Restart | 16,465 | +0.000030 | +0.000056 | 32 | −4 |
| Pooled transfer | Continuous | 16,551 | +0.000048 | +0.000091 | 24 | −8 |

In 20,000 paired resamples of whole seasons, the 95% intervals for
half Brier change in the four recent NBA seasons were −0.000049
to −0.000013 with restarts and −0.000070 to +0.000013 with
continuous history. In 26 transfer seasons they were −0.000019 to
+0.000079 and +0.000006 to +0.000090 respectively.

The [full results](basketball_road.csv) show a similar split after
swings. Both losses fell in recent NBA games with two and three
more correct picks under restart and continuous history respectively.
Both losses rose in transfer games after swings with one and six
fewer correct picks.

## Wider archive

Across [98 league-seasons](basketball_road-archive.csv), losses rose
slightly with restarts and fell slightly with continuous history.
The [independent pick replay](basketball_road-switches.csv) found
122 changed favorites with restarts, with 66 correct for v47 and
56 for the trial. With continuous history there were 91 changes,
with 51 correct for v47 and 40 for the trial. In both histories
half Brier improved where favorites stayed the same and worsened
where they changed.

In the [opening windows](basketball_road-openings.csv) with restarts,
only one forecast changed in 1,692 games after 2–19 earlier results.
It cost one correct pick. After 20–99 results, 97 forecasts changed
in 7,821 games, with one more correct pick. Both losses rose in
both windows.

## Could a smaller adjustment help?

The [visitor win audit](basketball_road_odds.py) checks the games
selected by the fixed rule. In the recent NBA, v47 underestimated
visitor wins. Both transfer leagues already had fewer visitor
wins than v47 expected.

| Sample | History | Affected | Visitor wins | v47 expected | Trial expected |
|---|---|---:|---:|---:|---:|
| Recent NBA | Restart | 94 | 63 | 58.60 | 61.67 |
| Recent NBA | Continuous | 98 | 66 | 61.63 | 64.80 |
| Transfer | Restart | 267 | 162 | 163.71 | 172.55 |
| Transfer | Continuous | 246 | 148 | 154.02 | 162.03 |

The derivative of summed log loss at zero with respect to the
visitor bonus is v47 expected wins minus actual wins in these games.
The audit verifies that draw chances were zero and no observed
probability needed the log floor. The derivative is negative in
the recent NBA and positive in transfer under each history. Log
loss is convex in the bonus wherever the floor stays inactive.
So any smaller positive bonus still raises transfer log loss.
Reversing the bonus within the same range raises recent NBA log
loss. This concerns a common adjustment on these games only.

## Reproduce

Use the [local inputs](README.md) and run the [trial](basketball_road.py).
The last change to basketball was [v35](basketball_agreement.md).
Versions after [the v44 archive](archive-v44.csv) changed other sports.

```sh
python -m research.league_blend.basketball_road --development
python -m research.league_blend.basketball_road --check
python -m research.league_blend.basketball_road --openings
python -m research.league_blend.basketball_road_odds
```
