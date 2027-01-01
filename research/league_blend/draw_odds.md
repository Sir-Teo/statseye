# Soccer draws and final winner probabilities

## Decision rule

Use [the existing soccer draw benchmark](draw_edge.md). Develop on the
English and German top divisions starting in 2010–18. Fix the calculation
before scoring the 2019–24 starts in those divisions. Check transfer
separately on all available seasons from the other 20 divisions. These
archives have appeared in earlier studies. Keep the rule fixed after
scoring them.

Require strictly lower game-weighted half Brier, natural log loss and
squared error on the draw indicator in both samples with season restarts
and with continuous histories. Also require all three losses to fall
in the pooled 2–99 range in each history. Check every favorite including
ties, and preserve Quick, Adaptive, conditional winner odds and learning.
Skip first appearances, neutral matches, matches before any previous draw
and fixtures with draw probability at least one third. Other sports and
the explicit no-draw setting stay unchanged.

Use automatic draws and promotion. Start scoring after two earlier results
including a win. Forecast the whole date before learning any of its scores.
Report 2–19 and 20–99 separately. Resample whole divisions together as
in [the balance study](balance.md).

## Calculation

The v21 soccer forecast uses the [v15 draw rule](draw_edge.md). It estimates
match balance before adjusting the winner odds for opponent strength and
scoring margins. This trial uses the final odds as a second estimate.

Let p be the probability of a home win conditional on a decisive result
and d the existing probability of a draw. Let x be the absolute difference
between the two conditional win probabilities.

```text
x = |2p − 1|
target = 0.30 × (1 − x²)
weight = 0.15 × min(1, x / 0.20)
new draw = d + clip(weight × (target − d), −0.025, 0.025)
```

The target falls from 30% for equally matched teams to zero at the extremes.
The weight falls near even odds where the difference in team strength
says little about draws. Divide the remaining probability between home
and away in the same proportions as before. With d below one third and
a target at most 30%, the draw cannot become the favorite.

## Development

We examined each team's prior draw rate, frequency of one-goal results,
squared margins, errors relative to pregame expectations and league
scoring margins. Squared margins helped across full histories but raised
draw error in short histories. We then compared several target curves,
weights and rates of tapering near even odds. This selection can inflate
the development gains.

After a previous draw and with two returning teams, favorites with at
least 90% of the decisive probability had fewer draws than expected.
With restarts, 190 such games averaged 12.7% predicted and 8.9% observed.
With continuous history the figures were 13.1% and 9.4% over 319 games.
The 90% threshold is descriptive. The calculation uses no such cutoff.

All three losses fell in each division and in seven of nine pooled
development seasons with either history. Here and below, draw Brier is
the mean squared error of draw probability against the draw indicator.

| History | Matches | Half Brier, v21 → v22 | Log loss, v21 → v22 | Draw Brier, v21 → v22 |
| --- | ---: | ---: | ---: | ---: |
| Restart | 6,047 | 0.298721 → 0.298641 | 1.000998 → 1.000740 | 0.183257 → 0.183174 |
| Continuous | 6,159 | 0.292996 → 0.292889 | 0.984571 → 0.984186 | 0.182273 → 0.182154 |

## Results

**Adopt v22 for Soccer with automatic or allowed draws in experimental
Blend.** All 18 required comparisons improved. No favorite changed,
including ties, across 40,963 restart forecasts and 41,529 continuous
forecasts. Across all 22 divisions, correct picks stayed at 48.69% with
restarts and 49.41% with continuous history. The two histories overlap.
The pooled rows weight each division by its game count.

| Divisions | History | Games | Half Brier, v21 → v22 | Log loss, v21 → v22 | Draw Brier, v21 → v22 |
| --- | --- | ---: | ---: | ---: | ---: |
| England and Germany | Restart | 4,034 | 0.300525 → 0.300513 | 1.005288 → 1.005248 | 0.181708 → 0.181697 |
| England and Germany | Continuous | 4,116 | 0.293591 → 0.293588 | 0.985854 → 0.985822 | 0.180156 → 0.180142 |
| Other 20 divisions | Restart | 36,929 | 0.308307 → 0.308262 | 1.027433 → 1.027286 | 0.192577 → 0.192520 |
| Other 20 divisions | Continuous | 37,413 | 0.305019 → 0.304993 | 1.017944 → 1.017861 | 0.192090 → 0.192059 |
| **All 22 divisions** | Restart | **40,963** | **0.307540 → 0.307498** | **1.025252 → 1.025116** | **0.191507 → 0.191454** |
| **All 22 divisions** | Continuous | **41,529** | **0.303886 → 0.303863** | **1.014764 → 1.014685** | **0.190907 → 0.190878** |

England improved on all three measures, while Germany worsened on
all three with both histories. With continuous history Germany's half
Brier rose from 0.298041 to 0.298047. Half Brier fell in 17 of the 20
transfer divisions with restarts and 15 with continuous history.
Resampling those 20 divisions 20,000 times, keeping all games and both
forecasts together, gave middle 95% intervals of −0.000063 to −0.000028
and −0.000044 to −0.000007 for the change in half Brier. The intervals
describe this set of divisions. They omit uncertainty from earlier
studies of the same historical data.

### Short histories

| History | Earlier games | Matches | Half Brier, v21 → v22 | Log loss, v21 → v22 | Draw Brier, v21 → v22 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Restart | 2–19 | 1,852 | 0.321118 → 0.321162 | 1.062961 → 1.063089 | 0.187305 → 0.187351 |
| Restart | 20–99 | 9,476 | 0.314878 → 0.314790 | 1.046320 → 1.046018 | 0.195456 → 0.195338 |
| Restart | **2–99** | **11,328** | 0.315898 → 0.315832 | 1.049040 → 1.048809 | 0.194123 → 0.194032 |
| Continuous | 2–19 | 315 | 0.320495 → 0.320481 | 1.061846 → 1.061813 | 0.178883 → 0.178870 |
| Continuous | 20–99 | 1,610 | 0.321160 → 0.321095 | 1.063487 → 1.063241 | 0.203131 → 0.203040 |
| Continuous | **2–99** | **1,925** | 0.321052 → 0.320994 | 1.063218 → 1.063007 | 0.199163 → 0.199085 |

With restarts, gains at 20–99 more than offset losses at 2–19.
In the pooled 2–99 range the half Brier interval was −0.000101 to
−0.000031 with restarts and −0.000129 to +0.000007 with continuous
history. Only transfer divisions contributed to the latter range.

### Eight-sport comparison

Across 33,720 restart forecasts, half Brier fell from 0.2495624 to
0.2495609 and log loss from 0.7610722 to 0.7610674. Across 34,043
continuous forecasts, half Brier fell from 0.2459949 to 0.2459945
and log loss from 0.7525961 to 0.7525922. Only soccer changed.
The soccer sample here is the same English and German evaluation
sample reported above.

## Reproduce

Use the [pinned soccer inputs](../entrants/README.md#reproduce) and the
[primary seasons](sports.md#reproduce). The [paired replay](draw_odds.py)
checks the [results](draw_odds.csv), coverage, every division and the
earlier-history ranges against the [v15 scores](draw_edge.csv). Soccer
forecasts were unchanged between v15 and v21. It also checks the new
calculation against an independent adjustment of v21 probabilities,
within 10⁻¹² on each outcome.

```sh
python -m research.league_blend.draw_odds --development --workers 4
python -m research.league_blend.draw_odds --check --workers 4
python -m research.league_blend.sports --version v22 --check --workers 4
python -m research.league_blend.sports --version v22 --generic --check --workers 4
```

See the [eight-sport scores](v22.csv) and the [433-season comparison](archive.md).
The separate Debut estimate remains unchanged on qualifying first
appearances. For other fixtures it continues to return Blend. Saved rounds
use a new forecast version when draws are enabled. See the [round guide](../../docs/gui.md#adaptive-league).
