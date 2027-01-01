# Can winning margins help estimate the chance of a draw?

**Use the revised estimate for Other with automatic draws.** The
probability gains came mainly in the first 100 results of a league.
None of the top picks changed in either historical benchmark. The
improvement with continuous history was negligible. Keep using a named
sport and explicit draw rule when known.

## Decision rule

Compare one change to **Other** with automatic draws against [v11](shifts.md).
Use the [draw benchmark](unknown.md) with the same eight sports, no promotion
and at least two prior games including a win. Require lower game-weighted half
Brier, log loss and squared draw error and no loss in correct picks, separately
on season restarts and continuous histories. Share pick credit for ties.
Reproduce the [v11 control](v11-generic.csv) by sport. Check that Quick,
Adaptive and conditional winner odds stay the same. Every first draw
must still have positive probability. Keep explicit draw rules and all
named sports unchanged.

Also require lower half Brier and log loss separately on seeds 600–647,
1200–1391 and a new set of 384 simulated leagues, seeds 7200–7583.
Use the [same generator](../adaptive/simulation.py) and a minimum of
20 earlier results including a win. Report stable games, games just
after known changes, opening windows and first draws. The shift labels
are for evaluation only. All forecasts use only results on earlier dates.
Do not tune further on these evaluation games. The historical comparisons
are retrospective and overlap one another.

## Development and fixed calculation

A one-point gap is common in some leagues and tiny relative to typical
winning margins in others. Files that encode just the winner can have
the same gap for every result. Neither pattern proves whether a draw
is possible. On the seasons before the [evaluation cutoffs](sports.py)
and simulated seeds 0–47 we compared weighting the existing three rates,
adding a new rate proportional to the relative margin, discounting long
runs without ties and allowing for uniform winning margins. Retain the
three rates and adjust their weights. Directly adding a fourth rate
raised the historical losses.

Let n count earlier games and d the draws. Divide the smallest earlier
winning margin by Adaptive's running root mean square margin and multiply
by √((n − d) / n). This expresses the smallest gap relative to the
typical decisive margin, using Adaptive's existing cap on large scores.
Call the ratio r. Clip each of the following to [0, 1].

    strength = (n − d) / 10
    uniform = (r − 0.85) / 0.15
    spacing = clip((r − 0.10) / 0.40, 0, 1) × (1 − uniform)

Use the [same three beta components](unknown.md) with rates 0.5%, 10%
and 25%. Multiply their evidence by the following factors, respectively.

    1
    1 + strength × (6 × spacing × (1 − spacing) − 0.8)
    1 + strength × (4 × spacing² − 0.8)

Before any draw, multiply the resulting rate by
1 − 0.75 × strength × uniform. This discount ends at the first draw.
Leave all subsequent matchup adjustments and the handoff to Quick
and Adaptive unchanged. These weights are a heuristic based on earlier
margins. The count-based beta calculation alone does not imply them.

## Eight sports with the labels withheld

| History | Games | Half Brier, v11 → v12 | Log loss, v11 → v12 | Draw Brier, v11 → v12 | Correct in both |
|---|---:|---:|---:|---:|---:|
| Restart | 33,720 | 0.250604907 → 0.250576200 | 0.764938940 → 0.764511836 | 0.048617388 → 0.048582183 | 58.03% |
| Continuous | 34,043 | 0.246481627 → 0.246481606 | 0.753685256 → 0.753674055 | 0.048433633 → 0.048433632 | 59.26% |

Five sports improved on half Brier with restarts. Baseball and ice
hockey lost ground on all three probability scores. Basketball improved
on log loss alone. With continuous history the small log loss gain
came almost entirely from winner-only tennis files. Handball slipped
slightly. See the [v11](v11-generic.csv) and [v12](v12-generic.csv)
scores for each sport. With the sport supplied the [v9 scores](v9.csv)
still apply.

The paired 95% interval for the restart half Brier change was −0.000093
to +0.000009. The interval for restart log loss was −0.000954 to
−0.000089. Both continuous intervals included zero. These intervals
resample the eight sports 20,000 times. They do not establish how the
change will perform on a new sport.

| Earlier games, restart | Games | Half Brier, v11 → v12 | Log loss, v11 → v12 |
|---|---:|---:|---:|
| 2–19 | 905 | 0.272983 → 0.272753 | 0.856355 → 0.851158 |
| 20–99 | 3,823 | 0.263346 → 0.263176 | 0.826727 → 0.824906 |
| 100+ | 28,992 | 0.248226 → 0.248222 | 0.753938 → 0.753843 |

Across the 19,667 restart games without an earlier tie, log loss fell
from 0.657113 to 0.656881. The 20 actual first draws had mean log loss
4.164 → 4.163. They remained difficult to predict. This subset is
selected by the outcome. There were no first draws in the continuous
evaluation. Both histories include many of the same games.

## Simulations

| Seeds and sample | Games | Half Brier, v11 → v12 | Log loss, v11 → v12 |
|---|---:|---:|---:|
| 600–647 | 16,128 | 0.279153 → 0.278954 | 0.946500 → 0.945405 |
| Stable | 8,064 | 0.282619 → 0.282391 | 0.956234 → 0.954967 |
| First five after a change | 431 | 0.284215 → 0.284154 | 0.963938 → 0.963719 |
| 1200–1391 | 64,512 | 0.280303 → 0.280121 | 0.948972 → 0.947918 |
| Stable | 32,256 | 0.284422 → 0.284256 | 0.960829 → 0.959876 |
| First five after a change | 1,726 | 0.271170 → 0.271121 | 0.922159 → 0.921856 |
| 7200–7583 | 129,024 | 0.279881 → 0.279681 | 0.947977 → 0.946844 |
| Stable | 64,512 | 0.285789 → 0.285589 | 0.964902 → 0.963776 |
| First five after a change | 3,477 | 0.268385 → 0.268445 | 0.915889 → 0.916159 |

The last set of 384 leagues was new. Half Brier improved in 335 leagues
and log loss in 366. Both losses increased just after changes in strength,
as they had in development. In the first 20–99 window of the new leagues
half Brier fell from 0.294622 to 0.293960 over 30,720 games. Only one
first draw occurred in scored games across these three sets, in seeds
600–647. Its log loss rose from 4.394 to 4.852. No simulation top picks
changed. All simulations rely on the same scoring and scheduling assumptions.

## Additional check on 213 seasons

Use the [original archive](plan.md) with sport labels and promotion
withheld. The first two rows restart every season. The other two start
scoring after 20 earlier games. The samples overlap and include
development seasons. Every top pick stayed the same.

| History | Games | Half Brier, v11 → v12 | Log loss, v11 → v12 | Draw Brier, v11 → v12 |
|---|---:|---:|---:|---:|
| 2–19 prior games | 3,562 | 0.274377 → 0.273937 | 0.862825 → 0.858198 | 0.072216 → 0.071624 |
| 20–99 prior games | 16,822 | 0.265798 → 0.265610 | 0.832137 → 0.830869 | 0.081665 → 0.081431 |
| Two seasons | 150,712 | 0.248345 → 0.248330 | 0.755870 → 0.755785 | 0.051570 → 0.051552 |
| Continuous | 153,053 | 0.247059 → 0.247056 | 0.752500 → 0.752488 | 0.051698 → 0.051695 |

In the two opening windows combined, half Brier fell in nine of 13
competitions. The paired 95% interval for the pooled change was
−0.000491 to −0.000055. The 45 first draws in these windows had
lower mean log loss, 3.581 → 3.476. The five first draws scored with
continuous history had higher mean log loss, 6.085 → 6.144, as did
the 20 in two-season blocks, 6.400 → 6.463.

## Reproduce

Use the [eight-sport setup](sports.md#reproduce), [213-season archives](README.md#reproduce-the-comparison)
and compiled filters. The [paired replay](unknown.py) fits both versions
independently and checks all three outcomes for positive probability.
The [standard comparison](sports.py) also checks the named sports.

```sh
python -m research.league_blend.unknown --version v12 --check --workers 4
python -m research.league_blend.unknown --version v12 --archive --workers 4
python -m research.league_blend.sports --version v12 --generic --check --workers 4
python -m research.league_blend.sports --version v12 --check --workers 4
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
