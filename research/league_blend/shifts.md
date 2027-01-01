# How much to trust recent changes in scoring margins

**Use the fixed adjustment in experimental Blend for Other.** It improved
both probability losses and picked nine more winners with season restarts
and five more with continuous history. The historical gains are small and
uncertain. In the additional simulations it picked ten more winners just
after a shift but lost 68 picks in stable leagues. Extra weight after a
run of surprising scores failed the restart and stable-league tests.

## Question and decision rule

[Blend v10](unknown.md) improved draw estimates on average but lost ground
in the first five games after simulated changes in strength. Test whether
the existing Quick and Adaptive forecasts can improve decisive odds in
**Other**. Keep the v10 draw estimate, Quick, Adaptive and the original
learning updates fixed. Skip any contest involving a team making its
first appearance.

First test a fixed adjustment, then test whether extra weight following
repeated surprises adds anything. For each step require lower game-weighted
half Brier and log loss on each of the following samples.

* The [eight sports with labels withheld](sports.md#when-the-sport-is-unspecified),
  without promotion, with automatic draws, scored independently with season
  restarts and with continuous history. Use the same two-game minimum
  including a win. Reproduce the [v10 snapshot](v10-generic.csv) by sport.
* Simulated leagues on evaluation seeds 600–647 and 1200–1391 pooled by
  game. Check the entire sample, stable leagues and the first five games
  after a known strength change separately.
* Repeat the three simulation checks on 384 additional seeds 4800–5183
  from the same [generator](../adaptive/simulation.py), reserved for
  this comparison. Begin scoring at 20 prior games including a win.
  Exclude the first 48 development seeds from both comparisons.

Compare the fixed adjustment with v10. Only if that step passes, consider
the extra weight against the fixed adjustment. Retain all comparisons,
including separate results by sport and seed range. Report changes in
top picks, splitting credit for ties. These are descriptive checks on
reused historical games and simulations from one generator. No tuning
on the evaluation scores. Use only results from completed earlier dates.
Keep all simulation labels outside the model.

## Development

On seeds 0–47, putting more weight directly on a team's recent unexpected
margins improved predictions after shifts and hurt stable leagues.
Greater weight on Adaptive helped both groups but gave up ground on
baseball and hockey in the historical development seasons. We compared
a common blend, the current mixture weight, previous calibration scores
and several ways to vary the adjustment with the size of recent surprises.
The selected rule gives Adaptive more weight where earlier forecasts
have successfully separated the two sides. Development used the seasons
preceding the cutoff for each competition in [the standard split](sports.py).

## Fixed calculation

Use the existing calibration sums for the league. Let S be the discounted
sum of p(1 − p)z² and R the discounted sum of (y − p)z, where z is the
decisive home log odds before the league calibration, p the corresponding
probability and y the home win indicator. Both sums use only earlier
decisive games and halve every 2,000 such results. Approximate the
effective count N by summing the same geometric weights over all earlier
decisive results including the warm-up. S + R measures the information
in the forecast plus its slope correction. Regularize with 60 games
contributing 4 units of information.

    signal = (S + R + 4) / (N + 60)
    share = clip((signal − 0.03) / 0.09, 0, 1)
    target = (1 − share) × Quick log odds + share × Adaptive log odds

Use conditional winner probabilities clipped to [0.005, 0.995] in the
target. Move the final v10 decisive log odds 20% toward that target,
limiting the shift to ±0.25. The second step replaces 20% with
20% + 10% × min(1, |trend|), using Blend's existing difference in
recent margin surprises above the threshold. A single surprise from a
standing start cannot trigger the extra weight. Neither step changes the
probability of a draw.

## Historical results with the sport withheld

Both histories use many of the same games. The application uses the
adjustment under all three draw modes. We measured performance with
automatic draws. The named sport settings stay unchanged.

| History | Games | Half Brier, v10 → v11 | Log loss, v10 → v11 | Change in correct picks |
|---|---:|---:|---:|---:|
| Restart | 33,720 | 0.2506144 → 0.2506049 | 0.7649608 → 0.7649389 | +9 |
| Continuous | 34,043 | 0.2464901 → 0.2464816 | 0.7537139 → 0.7536853 | +5 |

The change improved both scores in three of eight sports with restarts
and five with continuous history. The paired 95% intervals for the
half Brier change were −0.000068 to +0.000063 with restarts and
−0.000039 to +0.000026 with continuous history. Both include zero.
The balance of sports matters. Ice hockey alone gained 12 picks in
each history, while baseball lost 11 with continuous history.

The table gives changes in losses multiplied by one million, with
positive numbers indicating higher error. The pick columns show
changes in correct picks. See [v10](v10-generic.csv) and
[v11](v11-generic.csv) for the sport scores and game counts.

| Sport | Restart Δ Brier | Δ log loss | Δ picks | Continuous Δ Brier | Δ log loss | Δ picks |
|---|---:|---:|---:|---:|---:|---:|
| American football | +161.6 | +386.0 | +5 | +46.0 | +47.4 | −1 |
| Australian football | +131.0 | +260.8 | −3 | −78.9 | −213.5 | −1 |
| Baseball | −107.8 | −225.4 | +3 | +13.1 | +28.4 | −11 |
| Basketball | +12.6 | +43.6 | −4 | −40.7 | −84.6 | −3 |
| Handball | −82.9 | −828.2 | 0 | −120.0 | −478.1 | +2 |
| Ice hockey | +30.8 | +103.1 | +12 | −33.6 | −105.3 | +12 |
| Soccer | +55.0 | +126.0 | −2 | +81.5 | +232.6 | +2 |
| Tennis | −105.7 | −219.2 | −2 | −36.1 | −70.6 | +5 |

## Simulated changes in strength

The first two evaluation ranges form the pooled comparison. The
additional range was kept separate. Stable leagues have no midseason
shift. A game involving two changed teams counts once. Subgroups
overlap the totals.

| Seeds and group | Games | Half Brier, v10 → v11 | Log loss, v10 → v11 | Change in correct picks |
|---|---:|---:|---:|---:|
| 0–47, development, all | 16,128 | 0.2790518 → 0.2788340 | 0.9455966 → 0.9447708 | −3 |
| 0–47, development, stable | 8,064 | 0.2801771 → 0.2800399 | 0.9487671 → 0.9481300 | −7 |
| 0–47, development, first five after a shift | 427 | 0.2759731 → 0.2749867 | 0.9363170 → 0.9338913 | +1 |
| 600–647, all | 16,128 | 0.2793172 → 0.2791529 | 0.9471950 → 0.9465001 | −2 |
| 600–647, stable | 8,064 | 0.2826954 → 0.2826187 | 0.9566045 → 0.9562338 | −5 |
| 600–647, first five after a shift | 431 | 0.2842267 → 0.2842149 | 0.9633191 → 0.9639381 | −1 |
| 1200–1391, all | 64,512 | 0.2804438 → 0.2803025 | 0.9495891 → 0.9489716 | +3 |
| 1200–1391, stable | 32,256 | 0.2844676 → 0.2844219 | 0.9611125 → 0.9608289 | −14 |
| 1200–1391, first five after a shift | 1,726 | 0.2717786 → 0.2711697 | 0.9240255 → 0.9221592 | +1 |
| Pooled evaluation, all | 80,640 | 0.2802185 → 0.2800726 | 0.9491103 → 0.9484773 | +1 |
| Pooled evaluation, stable | 40,320 | 0.2841132 → 0.2840613 | 0.9602109 → 0.9599099 | −19 |
| Pooled evaluation, first five after a shift | 2,157 | 0.2742659 → 0.2737763 | 0.9318769 → 0.9305072 | 0 |
| 4800–5183, all | 129,024 | 0.2788179 → 0.2786858 | 0.9449001 → 0.9442615 | −59 |
| 4800–5183, stable | 64,512 | 0.2835682 → 0.2835320 | 0.9587511 → 0.9584455 | −68 |
| 4800–5183, first five after a shift | 3,463 | 0.2705570 → 0.2697776 | 0.9198577 → 0.9176654 | +10 |

In the smaller 600–647 range, log loss increased after shifts. Both
losses improved in the pooled comparison and separately on the additional
seeds. Across the 384 additional leagues the paired 95% interval for
the half Brier change after a shift was −0.000959 to −0.000602. In
stable leagues, half Brier fell slightly, but accuracy dropped from
55.69% to 55.58%. Its paired interval for the change was −0.160 to
−0.051 percentage points. Across all 129,024 games, accuracy declined
from 56.59% to 56.54%.

### When did the forecasts improve?

This diagnostic separates the first game after the change from the
next four. The model sees no direct signal before the first game. The
gain appeared only after results from the new conditions were available.

| Sample | Games | Half Brier, v10 → v11 | Log loss, v10 → v11 | Change in correct picks |
|---|---:|---:|---:|---:|
| Pooled evaluation, game 1 | 424 | 0.2902657 → 0.2907588 | 0.9766136 → 0.9780718 | −2 |
| Pooled evaluation, games 2–5 | 1,733 | 0.2703514 → 0.2696213 | 0.9209315 → 0.9188700 | +2 |
| Additional, game 1 | 693 | 0.2928183 → 0.2929014 | 0.9856125 → 0.9864105 | −2 |
| Additional, games 2–5 | 2,770 | 0.2649876 → 0.2639925 | 0.9034072 → 0.9004667 | +12 |

## Rejected extra weight

The second rule moved further toward the same target after repeated
unexpected margins. The table compares the implemented fixed adjustment
with the extra weight. Both probability losses increased with historical
restarts and in both stable simulation groups. Keep the fixed adjustment.

| Sample | Half Brier, fixed → extra | Log loss, fixed → extra | Change in correct picks |
|---|---:|---:|---:|
| Restart | 0.2506049 → 0.2506054 | 0.7649389 → 0.7649403 | +3 |
| Continuous | 0.2464816 → 0.2464816 | 0.7536853 → 0.7536851 | +4 |
| Pooled evaluation | 0.2800726 → 0.2800675 | 0.9484773 → 0.9484565 | −1 |
| Pooled evaluation, stable | 0.2840613 → 0.2840648 | 0.9599099 → 0.9599211 | 0 |
| Pooled evaluation, shifted | 0.2737763 → 0.2737182 | 0.9305072 → 0.9302985 | −2 |
| Additional | 0.2786858 → 0.2786824 | 0.9442615 → 0.9442466 | +1 |
| Additional, stable | 0.2835320 → 0.2835360 | 0.9584455 → 0.9584546 | +1 |
| Additional, shifted | 0.2697776 → 0.2696816 | 0.9176654 → 0.9173606 | +1 |

## Reproduce

Use the [local archive setup](sports.md#reproduce) and compiled filters.
The [comparison](shifts.py) fits v10 and v11 independently and checks
the implemented change against a calculation from the v10 probabilities.
It verifies both input forecasts, draw probabilities and debut forecasts.
Each date is withheld until every game on that date has been scored.
Intervals resample complete sports or simulation seeds with replacement
20,000 times. Simulated performance depends on the generator's assumptions.

```sh
python -m research.league_blend.shifts --check --workers 4
python -m research.league_blend.sports --generic --version v11 --check --by-league --workers 4
python -m research.league_blend.sports --version v11 --check --workers 4
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
