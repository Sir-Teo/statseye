# Handball margins at home and away

## Decision rule

Use the [handball benchmark](handball.md) with promotion on and automatic
draws. Develop on the 2010–12 Bundesliga seasons. Compare [v29](v29.csv)
and one fixed rule on 2013–15 with season restarts and with history
from 2010. Season labels refer to start years. Require strictly lower
game-weighted half Brier and log loss and at least as many correct picks
in **each** history. Share credit among tied favorites. Report each
season and all changed forecasts as a group. Resample whole seasons
with both methods together as a diagnostic. Keep the rule fixed after
evaluation. The seasons have appeared in earlier historical comparisons.

Use results through the previous date only, scoring after two earlier
games including a win. Preserve Quick, Adaptive, learning, draw
probabilities, neutral fixtures, first appearances and other sports.

## Calculation

The standard models already use the direction of earlier results. This
trial adds a separate term for the size of the score gap. Use this
season's earlier home fixtures for the host and earlier away fixtures
for the visitor, excluding neutral games. Let S be Adaptive's root mean
square margin over the available history before the forecast date. For
each team compute the following statistic over its selected fixtures.

```text
x = min(2.5, |margin| / S)
M = sum(x² − 1) / (games + 4)
shift = clip(0.25 × (M_host − M_visitor), −0.25, 0.25)
```

Four extra games at the reference scale pull short records toward
zero. A team with no games in the selected role has M equal to zero.
For non-neutral games between returning teams, add the shift to v29's
decisive home win log odds. Divide the remaining probability after
draws using those odds. Each team's schedule and opponents can affect
the size of its margins. The adjustment can even favor a team with
heavy losses, so the direction learned on the development sample may
not transfer.

## Development

We compared signed and unsigned margins, wins and losses separately,
close results, the previous 24 games, the current season and different
splits by venue. We also tried different adjustment sizes, caps and
ways to shrink estimates with few observations. The squared margin
in the same home or away role improved half Brier in every development
season with both histories and gained picks overall. The previous
[win record trial](handball.md) also did well in development.

| History | Games | Half Brier, v29 → trial | Log loss, v29 → trial | Net correct picks |
| --- | ---: | ---: | ---: | ---: |
| Restart | 902 | 0.204853 → 0.203820 | 0.723673 → 0.720865 | +4 |
| Continuous | 913 | 0.197534 → 0.196459 | 0.698094 → 0.695410 | +5 |

The 2011 season accounted for about 74% of the total half Brier
reduction with restarts and 84% with continuous history. In 2012
one pick was lost with restarts and continuous log loss increased.
Selection on these seasons makes the development gains optimistic.

## Evaluation

**Keep v29.** The trial raised both probability losses in both
histories and cost three correct picks with restarts and one with
continuous history. The two histories overlap.

| History | Games | Half Brier, v29 → trial | Log loss, v29 → trial | Picks changed | Correct picks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Restart | 904 | 0.220545 → 0.221142 | 0.770743 → 0.771776 | 18 | 608 → 605 |
| Continuous | 920 | 0.209718 → 0.210105 | 0.731845 → 0.732499 | 7 | 634 → 633 |

The adjustment changed 865 probabilities in each history. Both scores
improved in 2013, then worsened in 2014 and 2015. See the [paired
results by season and for the affected games](handball_margins.csv).
Over 20,000 paired resamples of whole seasons, 95% intervals for the
change in half Brier were −0.000184 to +0.001284 with restarts and
−0.000528 to +0.001009 with continuous history. Three seasons give
little information about future performance.

## Would a smaller weight or a combination help?

We checked four adjustments after the trial. All have the same control
probabilities on the same 920 continuous games. Positive numbers below
mean the loss initially increases when moving away from v29 toward
that trial. The first two columns of numbers use a straight line
between the two sets of probabilities. The last uses a straight line
between decisive log odds with the draw probability fixed.

| Handball adjustment | Half Brier slope | Log loss slope | Log loss slope in log odds |
| --- | ---: | ---: | ---: |
| Home and away margins | +0.000198329 | +0.000029086 | +0.000022928 |
| [Win records](handball.md) | +0.000747358 | +0.001478790 | +0.001499381 |
| [Extra weight on margin ratings](strength.md) | +0.000052433 | +0.000078142 | +0.000077379 |
| [Short records](handball_confidence.md) | +0.000053087 | +0.000117508 | +0.000121093 |

Consider fixed, nonnegative weights for the four trial forecasts and
v29 that sum to one. At v29 the slope toward the mixture is the
weighted sum of the slopes above, with zero for v29 itself. Any
positive weight on the trials gives a positive slope. Both losses
are convex in probabilities. With draw probability fixed, log loss
is also convex in decisive log odds. All observed probabilities stay
above the scoring floor on these paths. The [derivative calculation](paired.py)
uses the same convention as the [NFL comparison](nfl_history.md).

Consequently **no such probability mixture can improve either loss
on the continuous games**. Mixing the log odds also cannot improve
log loss, so it cannot pass the benchmark. This result leaves open
other ways of using scores, weights that vary by match and results
on other seasons. Some slopes are negative with restarts alone.

## Reproduce

Use the [local handball inputs](sports.md#reproduce). The
[replay](handball_margins.py) checks the historical controls, reported
scores, decision and signs of the continuous slopes. It verifies the
season, result and control probabilities for every game before
comparing the four trials.

```sh
python -m research.league_blend.handball_margins --development
python -m research.league_blend.handball_margins --check
python -m research.league_blend.handball --check
python -m research.league_blend.handball_confidence --check
python -m research.league_blend.strength
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
