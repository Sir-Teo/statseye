# Ice hockey draw probabilities after the first tie

## Decision rule

Use the [NHL draw benchmark](hockey.md) against v26. Develop on regular
seasons starting in 1950–69, 1980–91 and 2005–09. Keep the rule fixed
during evaluation. These historical games have appeared in other trials.

Require lower game-weighted half Brier, natural log loss and squared
draw error in 1992–98 and in the pooled 1970–79 and 1999–2003 transfer
sample. Require identical forecasts in 2010–15, where there were no
draws. Report 1917–49 as a stress test. Apply each requirement with
season restarts and with continuous history. Start continuous history
in 1980 for 1992–98, in 2005 for 2010–15 and from the first season
of each other block. Withhold each date until all forecasts for that
date are issued. Start scoring after two earlier results including a win.

Keep all favorites including ties, conditional winner odds, Quick,
Adaptive, rating updates, debuts, explicit draw settings, predictions up
to and including the first draw date and all other sports unchanged.

## Calculation

For two returning teams with automatic draws after at least one tie,
let p be the final conditional home win probability, D the original
draw probability, t the prior tie count and n the earlier game count.
Skip games with D at least one third.

```text
target = 0.16 × (1 − 0.65 × (2p − 1)²)
weight = 0.40 × min(1, 10t/n) × 400/(400 + n)
new draw = D + weight × (target − D)
```

Use p and 1 − p to divide the remaining probability.

This reuses Blend’s existing factor for how evenly matched the teams
are. It uses the odds after adjusting for scoring margins and rest.
The 16% starting rate is for evenly matched teams. The weight tapers
when draws are rare and halves after 400 results. The target stays
below one third, so it cannot turn a draw into a favorite.

## Development

We compared fixed rates, estimates based on the spread of margins,
pooling with observed ties, and several strengths and durations of
the matchup adjustment. With a constant weight, the tie estimates
could be too low for long histories in the 1950s and 1960s. The
selected rule lowered all three losses in both histories for 1950–69
and 1980–91. It made no changes in 2005–09. Selecting among alternatives
on these games makes development gains optimistic.

| NHL seasons | History | Games | Half Brier, v26 → trial | Log loss, v26 → trial |
|---|---|---:|---:|---:|
| 1950–69 | Restart | 4,876 | 0.295888 → 0.295584 | 0.992236 → 0.990853 |
| 1950–69 | Continuous | 4,924 | 0.291522 → 0.291497 | 0.978548 → 0.978497 |
| 1980–91 | Restart | 10,039 | 0.283266 → 0.283226 | 0.943065 → 0.942743 |
| 1980–91 | Continuous | 10,115 | 0.280901 → 0.280891 | 0.936812 → 0.936755 |

## Evaluation

**Adopt v27 for experimental ice hockey Blend with automatic draws.**
All three losses fell in both main comparisons under each history.
Every favorite stayed the same. No forecast changed in the 6,838
restart games or 6,870 continuous games in 2010–15.

| NHL sample | History | Games | Half Brier, v26 → v27 | Log loss, v26 → v27 | Squared draw error, v26 → v27 |
|---|---|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | 0.2897598 → 0.2896922 | 0.9604009 → 0.9599991 | 0.1136420 → 0.1135567 |
| 1992–98 | Continuous | 7,029 | 0.2878426 → 0.2878408 | 0.9554079 → 0.9553996 | 0.1139198 → 0.1139182 |
| Transfer | Restart | 12,738 | 0.2817164 → 0.2816072 | 0.9449774 → 0.9444027 | 0.1245345 → 0.1244057 |
| Transfer | Continuous | 12,801 | 0.2783996 → 0.2783695 | 0.9354615 → 0.9352837 | 0.1244588 → 0.1244210 |
| 1917–49 | Restart | 4,974 | 0.2847199 → 0.2845151 | 0.9502613 → 0.9489597 | 0.1213203 → 0.1210160 |
| 1917–49 | Continuous | 5,055 | 0.2827828 → 0.2826737 | 0.9465742 → 0.9453849 | 0.1217878 → 0.1216404 |

The [separate transfer results](hockey_odds.csv) show that all three
losses fell in both 1970–79 and 1999–2003 under each history. Half
Brier fell in all 15 transfer seasons with restarts and in 11 with
continuous history. In 1992–98 it fell in six of seven seasons with
restarts and five with continuous history.

### How much do the seasons matter?

The middle 95% of 20,000 paired whole-season resamples gave the
following ranges for the change in half Brier. The small continuous
gain in 1992–98 is uncertain. The two histories overlap, and repeated
use of these seasons limits what we can conclude about future games.

| NHL sample | Restart | Continuous |
|---|---:|---:|
| 1992–98 | −0.0000948 to −0.0000230 | −0.0000064 to +0.0000042 |
| Transfer | −0.0001449 to −0.0000820 | −0.0000660 to −0.0000042 |

### Total draws

Better game-level scores can come with a worse estimate of the total
number of draws. Across 1992–98 with restarts, the sum of the draw
probabilities rose from 915.3 to 945.0 against 913 actual draws. With
continuous history the estimate moved closer, from 914.8 to 916.6
against 923. The pooled transfer totals also moved closer under each
history, although v27 underestimated draws in 1970–79 and overestimated
them in 1999–2003 by more than v26 did.

To see why the scores improved despite the overestimate, subtract the
draw indicator from each forecast draw probability. The mean squared
error equals the square of the mean error plus the variance of those
errors. In the 1992–98 restart games, the first term rose by 0.00002096.
The variance fell by 0.00010632, more than offsetting that increase.

## Reproduce

Use the [local NHL inputs](sports.md#reproduce) and [source registry](../owned/plan.md#licences).
The [replay](hockey_odds.py) checks the implementation against a separate
adjustment to v26 on each outcome to within 10⁻¹². It verifies coverage
and baseline scores against the [previous hockey results](hockey_split.csv).
The [eight-sport comparison](v27.csv) uses 1992–98. The
[wider archive](archive.md#what-changed-in-v27) includes development
seasons.

```sh
python -m research.league_blend.hockey_odds --development --workers 4
python -m research.league_blend.hockey_odds --check --workers 4
python -m research.league_blend.sports --version v27 --check --workers 4
python -m research.league_blend.sports --version v27 --generic --check --workers 4
```
