# Rare draws in Australian football

## Decision rule

Use the [Australian football comparison](strength.md) and the AFL
seasons in the [eight-sport benchmark](sports.md). Develop on 2008–17
and score 2018–24 against v19. Use automatic draws and no promotion.
Start after two earlier results including a win. Score the whole date
before learning any games from it. Compare season restarts and
continuous history from 2008 separately.

Require lower game-weighted half Brier, log loss and squared error for
draws under both histories. Keep the top picks unchanged and preserve
both input forecasts and the conditional winner odds. Report seasons
and games before the first draw separately, including the first draw
itself if it occurs on an eligible date. Keep v19 if any required
comparison fails. The seasons overlap earlier studies. Do not tune on
the evaluation results.

## Development

With restarts there were 17 draws across 1,875 scored games in ten
seasons. In the 1,177 games without a previous draw that season, v19
expected 4.23 draws and nine occurred. After a draw it expected 10.76
and eight occurred. A 1% prior with the weight of 32 games represents
only 0.32 draws. A single draw can dominate that estimate.

On development seasons we compared the existing prior with weights of
100, 200, 400 and 800 games, and checked whether to keep blending in
the input models' draw probabilities. Higher weights also helped with
continuous history. We chose 400 to allow for four draws while retaining
more sensitivity to earlier results than the largest weight. This led
to 9.37 expected draws before the first tie and 7.65 afterwards with
restarts. Larger prior weights did not consistently improve the
development comparisons for handball or American football. Only
Australian football goes to evaluation.

## Calculation

Let n be the number of earlier results in the history and d the number
of draws. In the initial rate calculation only, replace (d + 0.32) /
(n + 32) with (d + 4) / (n + 400). Retain the existing adjustment for
the strength gap, its 32 starting matchups and the weight given to
Quick and Adaptive as draws accumulate. Leave explicit no-draw games
unchanged. No later draws, season length or future matchups enter
the estimate.

## Evaluation

**Keep v19.** The heavier prior improved all three losses with season
restarts. With continuous history, half Brier rose by 0.000000267.
Neither replay changed any top picks.

| History | Games | Draws | Model | Half Brier | Log loss | Draw squared error |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Restart | 1,345 | 11 | v19 | 0.216760544 | 0.657017554 | 0.008183615 |
| Restart | 1,345 | 11 | Trial | 0.216724199 | 0.654029651 | 0.008120829 |
| Continuous | 1,359 | 12 | v19 | 0.211549828 | 0.643699374 | 0.008750525 |
| Continuous | 1,359 | 12 | Trial | 0.211550095 | 0.643688761 | 0.008750384 |

With restarts, five draws occurred in the 559 games with no previous
draw that season. Expected draws rose from 2.21 to 4.60. In the next
786 games with a previous draw, six draws occurred and the estimate
fell from 10.39 to 8.23. With continuous history, every scored game
had a previous draw and expected draws went from 11.87 to 12.03.

The [two parts of half Brier](error_parts.md) explain the continuous
result. The draw term fell by 0.000000105217. Changing the probability
left for decisive results also changed the gap between home and away
win probabilities. That term rose by 0.000000371933.

Half Brier fell in five of seven seasons with restarts and three with
continuous history. Across 20,000 paired season resamples, the middle
95% of trial minus v19 differences ranged from −0.00006956 to −0.00000652
and from −0.000000844 to +0.000001359 respectively. The small continuous
difference fails the decision rule even though its sign is uncertain.

The [later v26 comparison](afl_draw_odds.md) also used the final
win probabilities and left first appearances unchanged.

## Reproduce

Use the [local setup](sports.md#reproduce) to run the [replay](rare_draws.py)
and verify the [paired scores by season and prior draw history](rare_draws.csv).

```sh
python -m research.league_blend.rare_draws --development
python -m research.league_blend.rare_draws --check
```

See the [source licenses](../owned/plan.md#licences).
