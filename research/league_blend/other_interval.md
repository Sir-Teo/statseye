# Time between games and winner forecasts without sport labels

## Decision rule

Use the [Other winner benchmark](other_schedule.md) against v54.
Use Other with automatic draws and promotion disabled. Keep Quick,
Adaptive, draws, training, debuts, neutral fixtures, explicit draw
modes and named sports unchanged. Predict whole UTC dates together.
Require a previous win and share credit among joint favorites.

* In the [eight sports](sports.md#when-the-sport-is-unspecified),
  require lower game-weighted half Brier and natural log loss and at
  least as much correct-pick credit with season restarts and separately
  with continuous history. Score after two earlier results. Reproduce
  [v50](v50-generic.csv), the latest change to Other.
* In [simulated leagues](../adaptive/simulation.py), require lower
  losses overall, in stable leagues and in the first five games after
  a strength change. Require more correct picks in stable leagues.
  Apply each test separately on seeds 600–647 and 1200–1391 pooled,
  4800–5183, 6000–6383, 22200–22583 and 384 additional leagues on
  25200–25583. Report the first two ranges separately as well.
  Score after 20 earlier results.
* Report the continuous 213-season archive from 20 earlier results
  separately. It overlaps the other historical games. Resample whole
  sports or simulated leagues in pairs 20,000 times.

Freeze the calculation through evaluation. The model receives no
sport labels, simulation seeds or dates of strength changes. Earlier
research used these historical games. All simulations come from one
generator with a two-week schedule, which limits what they can tell
us about other competitions.

## Calculation

Use the [schedule rating](other_schedule.md) with a different scale
and more weight on recent surprises. For each team count all games N,
sum its signed margins M and subtract away appearances from home
appearances to get V. Include earlier seasons if available. Let S be
the current league root mean square margin and X the team's decayed
[recent surprise](width.md). Count each opponent once per meeting.

    total = 3 × M / S − 0.40 × V
    initial = total / (4 + N)
    excess = sign(X) × max(0, |X| − 1.25)
    rating = (total + sum of opponents' initial ratings) / (4 + N) + 0.60 × excess
    target = 0.40 + home rating − away rating

Require a non-neutral fixture, positive S and an earlier appearance
this season by each side. Let G be the smaller gap in days since the
teams' last games this season. Skip nonpositive gaps. Let C be the
smaller count of earlier games this season, B the smaller count over
all history, n the earlier league game count and Z the final v54 log
odds of a home win given a decisive result.

    D = min(1, G / 14)
    weight = 100 / (400 + n) × D × min(1, B / 5) × min(1, C / 3)
    shift = weight × (0.30 × (1 − D) + 1.50 × D × (target − Z))

Limit the shift to ±0.25 and add it to Z. Further limit the magnitude
to half the absolute value of Z unless C is at least three, G is at
least seven days and both teams average at least ten days between
games. Measure the average from the team's first match this season to
today, dividing by its earlier match count this season. Preserve the
draw probability. This cap protects the order of the two teams on
busy schedules. If a draw is close to being the most likely result,
it can still move into or out of first place.

## Development

We used only historical seasons before the evaluation cutoffs, plus
simulations 0–47 and 12600–12791. We compared ratings based on past
margins and outcomes, Quick and Adaptive, home advantage, several
thresholds for recent surprises, and changes in confidence. We varied
the adjustment by time between matches, prior experience and league
history. We compared limits on changes of favorite based on agreement
between forecasts, time since the last game and average fixture spacing.

The long record alone helped stable leagues but cost probability
accuracy after changes. Reacting sooner to recent surprises improved
the latter. Requiring a longer average gap protected historical picks
when the latest gap alone was unusual. These comparisons favor the
selected rule. The schedule condition allows more changes of favorite
in the simulator than in the historical leagues.

The [development replay](other_interval_development.csv) lowered
half Brier from 0.250698 to 0.250640 over 41,366 games with restarts
and from 0.247779 to 0.247767 over 41,821 games with continuous
history. Log loss fell overall under each history. Correct-pick totals
were unchanged in each sport. With continuous history, both losses rose
in American football and log loss rose slightly in basketball.

Across 240 development simulations, both losses fell overall, in
stable leagues and after changes. Stable leagues gained 40 correct
picks in 40,320 games. The first five games after changes gained
14 in 2,164 games.

## Evaluation

**Keep v54.** The [fixed comparison](other_interval.csv) improved
both probability scores in both histories and all 15 required
simulation comparisons. It lost two historical picks with restarts
and 25 correct picks in the first pooled group of stable simulations.
Both results fail the decision rule.

| Eight sports | Games | Half Brier, v54 → trial | Log loss, v54 → trial | Net correct |
|---|---:|---:|---:|---:|
| Restart | 33,720 | 0.250464 → 0.250435 | 0.764182 → 0.764097 | −2 |
| Continuous | 34,043 | 0.246467 → 0.246464 | 0.753620 → 0.753614 | 0 |

Both scores improved in five sports under each history. American
football and ice hockey lost ground with restarts. Australian football
and ice hockey lost ground with continuous history. Tennis was
unchanged. The paired 95% intervals for half Brier change were
−0.000101 to +0.000001 with restarts and −0.000013 to +0.000007
with history. Both log loss intervals also included zero.

### Simulated leagues

Stable and post-change games are subsets of each row's total. The
last three columns count changes in correct picks. Each set of 384
leagues contains 64,512 stable games.

| Seeds | All games | Half Brier, v54 → trial | Log loss, v54 → trial | All | Stable | After changes |
|---|---:|---:|---:|---:|---:|---:|
| 600–647 and 1200–1391 | 80,640 | 0.279108 → 0.278619 | 0.945005 → 0.943071 | −53 | −25 | −2 |
| 4800–5183 | 129,024 | 0.277755 → 0.277277 | 0.940858 → 0.938898 | +53 | +20 | +10 |
| 6000–6383 | 129,024 | 0.279269 → 0.278811 | 0.945214 → 0.943399 | +78 | +53 | +28 |
| 22200–22583 | 129,024 | 0.278824 → 0.278334 | 0.944113 → 0.942172 | +74 | +2 | +2 |
| 25200–25583 | 129,024 | 0.279050 → 0.278636 | 0.944507 → 0.942832 | +22 | +13 | +15 |

The first pooled group combines a gain of two stable picks in
600–647 with a loss of 27 in 1200–1391. Its paired 95% interval for
stable accuracy change ran from −0.171 to +0.047 percentage points.
Only the stable accuracy interval for 6000–6383 excluded zero.
The seeds 0–47 in the evaluation file are repeated development
results. In these 48 leagues and separately on 600–647, the trial
raised log loss after changes. The two required losses fell on
600–647 and 1200–1391 pooled after changes.

### Additional archive check

Across 153,053 games in 213 league-seasons with continuous history,
half Brier fell from 0.24703608 to 0.24703551 and log loss from
0.75241595 to 0.75240552. Both scores improved in nine of 13
competitions and worsened in the third and fourth English divisions,
the NFL and the WNBA. The sole net gain of one correct pick came
from the Dutch soccer league. Paired 95% intervals across competitions
included zero for all three metrics.

### Changed favorites

A [separate replay](other_interval_picks.csv) checked the two failed
comparisons. Only two favorites changed in the historical restarts,
both in Australian football. Both original picks were correct. In
the 40,320 stable games in the first pooled group, the set of top
choices changed 699 times, including 173 games that ended level.
The control earned 276 correct-pick credits on those games and
the trial earned 251. Among those 699 games a draw was a top pick
six times for v54 and once for the trial. Its probability stayed
fixed while the two win probabilities moved. Both losses rose where favorites changed
and fell on the remaining games. This pattern held separately
on 600–647 and 1200–1391. Improving confidence without switching
picks could help probability quality, but would still miss the
requirement for more correct picks in stable leagues.

## Reproduction

Use the [local data](README.md). The [study](other_interval.py) uses
the [same runner as v49](other_schedule.py). The [pick replay](other_interval_picks.py)
checks coverage and aggregate scores against the full comparison
before attributing losses to the two groups of games.

```sh
python -m research.league_blend.other_interval --development --check
python -m research.league_blend.other_interval --check
python -m research.league_blend.other_interval --archive
python -m research.league_blend.other_interval_picks --check
```
