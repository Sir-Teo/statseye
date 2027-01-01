# American football confidence and team history

## Decision rule

Use the [NFL benchmark](nfl_history.md) with v32. Develop on the
pinned regular seasons from 1999 through 2014 and evaluate the fixed
rule on 2015–25. Require strictly lower game-weighted half Brier and
natural log loss with season restarts, two-season blocks starting in
2015, 2017 and so on, and continuous history from 1999. Score after
20 earlier games in two-season blocks and two in the other histories.
Require a prior win and use only results through the previous date.
Report the partial 2026 sample through December 10 separately.

Keep automatic draws, every draw probability, all favorites including
ties, both input models, rating updates, first games each season and all
other sports unchanged. Keep the rule fixed after development. The
evaluation games have been used in earlier studies, including the prior
season-margin comparison. They cannot establish prospective performance.

## Calculation and development

The [earlier trial](nfl_history.md) showed a weakness early in restarted
histories. Its weight on Quick grew with the total number of league
results, even for teams playing their first season. This trial gives
Quick weight only to the extent both teams have earlier seasons on
record. It also cuts the adjustment when either team has few games this
season and skips it when the proposed target favors the opposite team.

Let M be the home team's point differential divided by its games plus
four, minus the same quantity for the away team. Use this season only.
Let S be Adaptive's running root mean square margin. Let g be the
smaller of the teams' current-season game counts and b the smaller
of their counts from earlier seasons. Use decisive home win log odds
q from Quick and z from v32, bounding Quick's conditional probability
to 0.005–0.995.

```text
season = 2M/S + (0.30 at home or zero on neutral ground)
target = (16 × season + b × q)/(16 + b)
shift = clip(0.15 × g/(g + 4) × (target − z), −0.30, +0.30) × min(1, |z|/0.40)
```

Add the shift to z only if g is positive, the draw probability is less
than one third and target and z have the same nonzero sign. Preserve
the probability of a draw. The shift is at most three quarters of the
absolute value of z, so the favorite cannot change.

We explored weights on Quick, Adaptive, opponent-adjusted margins and
this season's score differences, several ways to discount short
histories and whether to require agreement. The chosen rule lowered
both losses in 1999–2006 and in 2007–14 under all three histories.
Across both periods half Brier fell from 0.220370 to 0.220263 with
restarts, from 0.218884 to 0.218757 in two-season blocks and from
0.218236 to 0.218166 with continuous history. Selection among rules
makes these gains optimistic.

## Evaluation

**Adopt v33 for experimental American football Blend.** Half Brier
and log loss fell in all three 2015–25 comparisons. Every favorite
and draw probability stayed the same. These are small improvements
to confidence, with uncertain effects on future predictions.

| History | Games | Changed | Half Brier, v32 → v33 | Log loss, v32 → v33 | Correct |
|---|---:|---:|---:|---:|---:|
| Restart | 2,763 | 2,477 | 0.228411 → 0.228330 | 0.663486 → 0.663274 | 61.56% |
| Two seasons | 2,712 | 2,421 | 0.227009 → 0.226894 | 0.663531 → 0.663280 | 62.72% |
| Continuous | 2,895 | 2,649 | 0.224834 → 0.224813 | 0.658725 → 0.658667 | 63.87% |

The same games recur across histories. Out of 11 seasons, half Brier
fell in seven with restarts, ten with two-season blocks and seven
with continuous history. The 95% intervals from 20,000 paired resamples
of whole seasons included zero for both losses in all three comparisons.

| History | Half Brier change, 95% interval | Log loss change, 95% interval |
|---|---:|---:|
| Restart | −0.000191 to +0.000047 | −0.000461 to +0.000081 |
| Two seasons | −0.000214 to +0.000012 | −0.000500 to +0.000044 |
| Continuous | −0.000050 to +0.000008 | −0.000126 to +0.000011 |

As a sensitivity check, we omitted each season in turn from the
[annual score totals](nfl_experience.csv) without retraining the
models. Both losses still fell in each of the 33 comparisons. The
smallest reduction in half Brier was 0.000057 with restarts,
0.000095 in two-season blocks and 0.000013 with continuous history.
The season resamples above can repeat some years several times,
so they allow a wider range of results.

### Short histories

The change still gave too much weight to the season margin in some
early fixtures. With restarts both losses rose across the first two
groups. Later gains outweighed these increases. The 448 games with
20–99 earlier results in two-season blocks also lost ground on both
scores. We kept the rule fixed across all windows.

| Earlier league results with restarts | Games | Half Brier, v32 → v33 | Log loss, v32 → v33 |
|---|---:|---:|---:|
| 2–19 | 205 | 0.247443 → 0.247652 | 0.706693 → 0.707156 |
| 20–99 | 822 | 0.242713 → 0.242918 | 0.701295 → 0.701673 |
| 100+ | 1,736 | 0.219392 → 0.219141 | 0.640481 → 0.639910 |

### Partial 2026

With just the pinned 2026 games, half Brier fell from 0.233038
to 0.232768 and log loss from 0.686227 to 0.685484 in 192 games
using the restart cutoff. Starting after 20 results left 163 games.
Half Brier fell from 0.227830 to 0.227444 and log loss from 0.679731
to 0.678712. These games were outside the decision.

## Reproduction

Use the [local setup](sports.md#reproduce). The [independent trial](nfl_experience.py)
and [implementation](../../src/statseye/league_blend.py) are compared
on each scored fixture. The [scores by season and history](nfl_experience.csv)
include [loss derivatives](nfl_history.md#would-a-smaller-adjustment-help)
and the checks retain the earlier NFL controls. The [eight-sport scores](v33.csv)
and [wider archive](archive.md) have different coverage.

```sh
python -m research.league_blend.nfl_experience --development
python -m research.league_blend.nfl_experience --check
python -m research.league_blend.sports --version v33 --check
python -m research.league_blend.sports --version v33 --generic --check
python -m research.league_blend.archive --version v33 --check
```

See the [source licenses](../owned/plan.md#licences).
