# Draws in ice hockey

## Protocol

Use only the pinned regular-season NHL scores and season start years. Compare
with [v7](records.md) on the same earlier dates. Do not change either input
model, the conditional odds of a home win given a decisive outcome or the
rest adjustment. Test the following two changes separately. They apply to
disjoint fixtures. Use the existing automatic draw setting for evaluation.

1. After the first draw, estimate the league rate from earlier results with a
   half-life of 400 games, plus the equivalent of 150 games with a 14% draw
   rate. Discount earlier totals as each complete date arrives. Adjust for
   how evenly matched the teams are with half the usual draw adjustment
   around the mean. Cap the target at 0.99. Move v7 toward this target by
   60% times the smaller of one and twelve times the observed draw frequency.
   This limits the change if ties are rare.
2. When no result has yet been level after 60 games, gradually reduce the
   automatic draw forecast. Multiply it by 0.1 + 0.9 × 0.5^((games − 60)/10).
   Even an unexpected first tie retains positive probability. Leave the
   explicit allowed and never settings alone in these games.

Development used 1950–69, 1980–91 and 2005–09. We explored several prior
rates, early shrinkage, recency, strength, rest and team draw records. The
teams' individual tie frequencies added noise. In 1980–91 the full-history
draw rate could be slow to catch up. In 2005–09, v7 continued to assign
probability to draws despite thousands of decisive results. These are
retrospective checks on previously studied data.

Score half Brier, log loss and the squared error for a draw, weighting
games equally. Inspect tied-credit top picks and any affected first ties.
Require the first rule to reduce all three losses in the main 1992–98
benchmark (continuous from 1980) and the pooled transfer blocks 1970–79
and 1999–2003. Require the second rule to reduce all three in 2010–15
(continuous from 2005), without worsening any in the main or pooled
transfer samples. Apply each requirement both with restarts and continuous
history. Report 1917–49 separately as an additional historical stress test.
Start each block with no history unless specified above. Keep failed rules
out of the model. No further tuning on these evaluation games.

## Results

**Neither rule passed.** Both stay in research. No top picks changed.
In the main continuous sample, pooling after the first tie improved half
Brier but increased log loss by 0.0000013. In the continuous transfer sample
it also increased log loss and squared draw error. The increase in log loss
came from the 1970s. The 1999–2003 block improved on all three measures.

| Pooling after a draw | Games | Half Brier, v7 → trial | Log loss, v7 → trial | Draw Brier, v7 → trial |
|---|---:|---:|---:|---:|
| 1992–98 restart | 6,982 | 0.289760 → 0.289723 | 0.960401 → 0.960231 | 0.113642 → 0.113592 |
| 1992–98 continuous | 7,029 | 0.287843 → 0.287841 | 0.955408 → 0.955409 | 0.113920 → 0.113914 |
| Transfer restart | 12,738 | 0.281716 → 0.281654 | 0.944977 → 0.944636 | 0.124535 → 0.124455 |
| Transfer continuous | 12,801 | 0.278400 → 0.278393 | 0.935462 → 0.935500 | 0.124459 → 0.124459 |
| 1917–49 restart | 4,974 | 0.284720 → 0.284567 | 0.950261 → 0.949221 | 0.121320 → 0.121081 |
| 1917–49 continuous | 5,055 | 0.282789 → 0.282595 | 0.946589 → 0.944686 | 0.121796 → 0.121534 |

Reducing the automatic draw probability improved log loss when every game
was decided, but continuous half Brier rose slightly in the modern sample.
Moving probability away from a draw also increases the probability assigned
to a favorite that may already be overestimated. The change applied to
6,488 games with restarts and all 6,870 continuous games. It never triggered
in the main or pooled transfer sample. In the earliest continuous block it
affected 132 games, including one actual draw. It did not affect any games
with restarts in that block. The first rule never triggered in 2010–15.

| Before the first draw | Games | Half Brier, v7 → trial | Log loss, v7 → trial | Draw Brier, v7 → trial |
|---|---:|---:|---:|---:|
| 2010–15 restart | 6,838 | 0.244504 → 0.244457 | 0.693659 → 0.686346 | 0.000375 → 0.000258 |
| 2010–15 continuous | 6,870 | 0.24224754 → 0.24224768 | 0.677733 → 0.677355 | 0.000000184 → 0.000000002 |
| 1917–49 continuous | 5,055 | 0.282789 → 0.282778 | 0.946589 → 0.946557 | 0.121796 → 0.121788 |

If the outcome rule is known to require a winner, the existing
[`--draws never` setting](../../docs/gui.md#adaptive-league) explicitly
assigns zero probability to draws. An incomplete score file may omit ties
even when the competition permits them.

## Reproduction

Follow the [archive setup](sports.md#reproduce). Run from the repository
root with the project environment and the registered NHLData file.
The [replay](hockey.py) uses separate fits, keeps the conditional odds
fixed and reports each rule over every scored game, including unchanged
forecasts. Intervals and future performance cannot be inferred from tiny
differences in repeated historical checks.

```sh
python -m research.league_blend.hockey --development --workers 4
python -m research.league_blend.hockey --workers 4
```
