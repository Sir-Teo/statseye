# Season margins and longer histories in American football

## Decision rule

Compare one fixed adjustment with v27 on the [NFL benchmark](nfl_form.md).
Use the pinned regular seasons from 1999–2014 for development. Evaluate
2015–25 with season restarts, two-season blocks beginning in 2015, 2017
and so on, and continuous history from 1999. Start scoring after 20 earlier
results for two-season blocks and two for the other histories. Require
a previous win and withhold each whole date until all its forecasts
are issued. Use automatic draws. Report partial 2026 separately with
the same cutoffs as the earlier comparison. The seasons have been
studied before. Keep the rule fixed once evaluation begins.

Require strictly lower game-weighted half Brier and natural log loss in
all three evaluation histories. Keep draw estimates, all favorites
including ties, Quick, Adaptive, rating updates, first appearances each
season and other sports unchanged. Use only completed scores from
earlier dates.

## Calculation

For each team divide its total point differential this season by its
games this season plus four. Let M be the home rate minus the away
rate and S be Adaptive's running root mean square margin. Let q and z
denote the log odds of a home win given a decisive result from Quick
and v27 respectively. Bound Quick’s conditional probability to
0.005–0.995. Let n count all earlier results in the available history.

```text
season = 2M/S + (0.30 at home or 0 on neutral ground)
target = (400 × season + n × q) / (400 + n)
new log odds = z + clip(0.15 × (target − z), −0.30, +0.30) × min(1, |z| / 0.40)
```

Apply only when both teams have played this season and the original
draw chance is below one third. The adjustment can change the log
odds by at most three quarters of their original magnitude.

## Development

We compared schedules, season wins and margins, disagreement between
Quick and Adaptive, and different rates for increasing the weight on
Quick. Larger differences between Quick and Adaptive sometimes indicated
that Blend was too cautious. The combination of season margins and Quick
gave larger gains and lowered both losses in each half of development
(1999–2006 and 2007–14) under each history. Moving freely across even
odds had cost correct picks in trials using season margins alone. That
motivated limiting the change for close matchups. Selecting the rule
from these comparisons can overstate development gains.

| 1999–2014 history | Games | Half Brier, v27 → trial | Log loss, v27 → trial |
|---|---:|---:|---:|
| Restart | 3,857 | 0.220370 → 0.220209 | 0.638769 → 0.638375 |
| Two seasons | 3,830 | 0.218884 → 0.218710 | 0.635505 → 0.635083 |
| Continuous | 4,058 | 0.218236 → 0.218117 | 0.633072 → 0.632811 |

## Evaluation

**Keep v27.** Both probability losses fell with two-season blocks
and continuous history but rose with restarts. Every favorite stayed
the same. The continuous trial still trailed [Quick](error_parts.csv)
on half Brier (0.224650 for Quick) and log loss (0.658335).

| 2015–25 history | Games | Half Brier, v27 → trial | Log loss, v27 → trial | Paired 95% interval for half Brier change |
|---|---:|---:|---:|---:|
| Restart | 2,763 | 0.228411 → 0.228491 | 0.663486 → 0.663632 | −0.000140 to +0.000308 |
| Two seasons | 2,712 | 0.227009 → 0.226942 | 0.663531 → 0.663376 | −0.000205 to +0.000102 |
| Continuous | 2,895 | 0.224834 → 0.224806 | 0.658725 → 0.658645 | −0.000080 to +0.000026 |

Half Brier fell in four of 11 seasons with restarts, seven with
two-season blocks and six with continuous histories. The intervals
resample 11 whole seasons 20,000 times with both forecasts paired.
They all include zero. The three histories largely overlap.

The separate partial 2026 season through December 10 had lower half
Brier after two prior results (0.233038 → 0.232771 in 192 games)
and after 20 (0.227830 → 0.227203 in 163 games). Log loss also fell
at both cutoffs. These games were outside the decision rule.

### Where restarts lost ground

| Earlier results | Games | Half Brier, v27 → trial | Log loss, v27 → trial |
|---|---:|---:|---:|
| 2–19 | 205 | 0.247443 → 0.248217 | 0.706693 → 0.708490 |
| 20–99 | 822 | 0.242713 → 0.243217 | 0.701295 → 0.702326 |
| 100+ | 1,736 | 0.219392 → 0.219189 | 0.640481 → 0.640014 |

The first 1,027 forecasts across the restarted seasons outweighed
the gains later on. The development sample had improved in all
three ranges. The 20–99 group also regressed in the two-season
comparison, but there it accounted for only 448 of 2,712 games.

### Would a smaller adjustment help?

On the restart benchmark, **every positive fixed share of the trial
probabilities mixed with v27 raises both losses**. We checked this
after scoring. It rules out a uniform reduction in weight on these
games. It makes no claim about a different model or a future season.

Let P be the three v27 probabilities, D the trial probabilities
minus P, and Y the outcome vector with a one for the actual result
and zeros elsewhere. For forecasts P + wD, the slope of half Brier
at w = 0 is (P − Y) · D. The slope of natural log loss is −Dᵢ / Pᵢ
for observed outcome i. Both losses are convex over 0 ≤ w ≤ 1.
All observed probabilities stayed above the scoring floor throughout
that interval. A positive mean slope at zero therefore rules out any
improvement from a positive weight.

| Restart group | Half Brier slope | Log loss slope |
|---|---:|---:|
| 2–19 | +0.00059715 | +0.00135894 |
| 20–99 | +0.00040911 | +0.00080860 |
| 100+ | −0.00022891 | −0.00052688 |
| All | +0.00002219 | +0.00001035 |

Scaling the final log-odds change by w is a different operation.
Draws stay fixed. For a decisive game the log loss slope is the
conditional home win probability minus the home win indicator, times
the final change in log odds. Draws contribute zero. This loss is also
convex in w. Its mean slope was +0.00000976, so shrinking the final
log-odds change cannot pass the log loss requirement either.

The [earlier form trial](nfl_form.md) also had a positive restart
half Brier slope (+0.00001524) against the same forecasts. The slope
for a mixture of the two trials is the weighted average of their
slopes. No fixed mixture of their probabilities with v27 can improve
restart half Brier on this sample.

## Reproduce

Use the [local setup](sports.md#reproduce). The [replay](nfl_history.py)
checks the [paired scores and slopes](nfl_history.csv) against the
[earlier NFL baseline](nfl_form.csv) by season and history. The v19
NFL forecasts remained unchanged through v27. The last command below
computes the earlier form trial’s slopes on the same restart sample.

```sh
python -m research.league_blend.nfl_history --development
python -m research.league_blend.nfl_history --check
python -m research.league_blend.nfl_form --check
python - <<'PY'
from research.league_blend.nfl_form import evaluate

*_, slopes = evaluate(("restart", False, False), slopes=True)
print(slopes.mean(axis=0))
PY
```

See the [source licenses](../owned/plan.md#licences).
