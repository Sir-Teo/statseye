# Soccer draws and the favorite’s scoring record

## Decision rule

Follow the [soccer draw benchmark](soccer_spread.md) against v50,
whose soccer estimates date to v44. Develop on 2010–18 season starts
in England and Germany. Fix one rule before testing 2019–24 starts
there and all available seasons in 20 other divisions. These matches
have informed earlier studies.

Require lower match-weighted half Brier, natural log loss and mean
squared draw error on the two primary divisions, the 20 transfer
divisions and the combined group with 2–99 earlier results. Require
all three gains in each group under season restarts and continuous
history. Report 2–19 and 20–99 separately. Preserve Quick, Adaptive,
conditional winner odds, all favorites including ties, training and
other sports.

Enable automatic draws and promotion. Begin scoring after at least
two earlier results including a win. Withhold each complete date
before learning its results.

## Fixed rule

Count goals scored by each team, with full weight for this season and
half weight for the preceding season in the history. Let L be total
league goals divided by twice the match count. For a team that scored
S goals in n matches, estimate its scoring rate relative to L, adding
20 appearances at the league mean.

```text
relative scoring = (S / L + 20) / (n + 20)
W = home chance / (home chance + away chance)
R = W × home relative scoring + (1 − W) × away relative scoring
shift = 0.02 × (1 − R)
```

Add the shift to the v50 draw chance D, limiting it to ±0.025 and
±D/4. Cap increases at half the distance to one third. Divide the
remaining probability in the original winner proportions. Use complete
scores only. Skip games without positive league scoring, neutral games,
first appearances, disabled draws, dates through the first draw,
D ≥ 1/3 and winner probabilities within 1e-15 of each other.

## Development

We compared how often each team scored or allowed the same number
of goals as its opponent, how common those scores were in the league,
low and high score counts, average goals and goal differences. We tried
carrying previous seasons with different weights and adding 10, 20 or
40 appearances at league-average rates. Average goals scored gave
consistent gains across both divisions. Weighting each team by its
chance to win a decisive match gave more weight to the favorite.
We chose 0.02 over 0.03 for the multiplier because the gains held
up in more seasons. These choices make the development results optimistic.

All three losses fell in both divisions under both histories. The
[development scores](soccer_scoring_development.csv) include opening
matches and later games separately.

| History | Games | Half Brier, v50 → trial | Log loss, v50 → trial | Draw error, v50 → trial |
|---|---:|---:|---:|---:|
| Restart | 6,047 | 0.298355 → 0.298301 | 0.999837 → 0.999717 | 0.183031 → 0.182995 |
| Continuous | 6,159 | 0.292712 → 0.292641 | 0.983599 → 0.983402 | 0.182037 → 0.181977 |

## Evaluation

**Keep v50.** The trial passed 15 of 18 comparisons. All three
losses fell in England and Germany and in the other divisions pooled.
All three rose with continuous history at 2–99 earlier results. The
[division results](soccer_scoring.csv) cover 40,963 games with restarts
and 41,529 with continuous history. Every favorite stayed the same.

Changes are trial minus v50 in millionths per match. Negative values
favor the trial. The two division groups are disjoint within each
history. Opening groups overlap them and the two histories share games.

| Sample | History | Games | Half Brier | Log loss | Draw error |
|---|---|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | −40.8 | −118.9 | −33.4 |
| England and Germany | Continuous | 4,116 | −18.6 | −72.7 | −25.5 |
| Other 20 divisions | Restart | 36,929 | −16.0 | −4.4 | −10.3 |
| Other 20 divisions | Continuous | 37,413 | −20.6 | −16.6 | −17.6 |
| 2–99 earlier | Restart | 11,328 | −16.3 | −39.5 | −17.2 |
| 2–99 earlier | Continuous | 1,925 | +7.6 | +36.2 | +7.9 |
| 2–19 earlier | Restart | 1,852 | +13.6 | +51.1 | +18.0 |
| 2–19 earlier | Continuous | 315 | +10.9 | +53.9 | +20.6 |
| 20–99 earlier | Restart | 9,476 | −22.2 | −57.2 | −24.1 |
| 20–99 earlier | Continuous | 1,610 | +7.0 | +32.7 | +5.4 |

Only 11 of the other 20 divisions improved half Brier in each history.
The paired 95% intervals below use 20,000 whole-division resamples.
All span zero. The comparisons reuse historical data and cannot
establish a future benefit.

| Sample | History | Half Brier | Log loss | Draw error |
|---|---|---:|---:|---:|
| Other 20 divisions | Restart | −40.5 to +6.9 | −86.1 to +70.8 | −37.3 to +15.5 |
| Other 20 divisions | Continuous | −45.0 to +2.9 | −107.2 to +69.6 | −46.9 to +10.2 |
| 2–99 earlier | Restart | −42.0 to +7.7 | −129.0 to +41.2 | −46.2 to +9.7 |
| 2–99 earlier | Continuous | −45.4 to +60.9 | −149.5 to +217.8 | −55.2 to +70.2 |

## Why did the early results disagree?

The 1,925 early games under continuous history came from the first
season of each transfer division. The [replay](soccer_scoring.py)
checks that both sets of probabilities, outcomes and earlier game
counts match the corresponding restart games exactly. The restart
sample also contains 9,403 other early games. On those games the
trial reduced half Brier by 21.2 millionths, log loss by 55.0 and
draw error by 22.3. The difference between early samples comes
from which matches were included.

In the shared openings, 27.22% of matches ended level. The trial
lowered the average draw forecast from 25.26% to 25.23%. All three
losses improved in the 485 matches favoring the visitor and worsened
in the other 1,440. Removing the two largest favorites with a
conditional win chance of at least 90% still leaves all three losses
higher. See the [matchup breakdown](soccer_scoring_breakdown.csv).

### Could a gradual increase in weight fix the failure?

After evaluation, we checked whether the score changes were too
large early on. Consider any blend of the two probability vectors
whose trial weight w(n) lies between zero and one, depends only
on the number n of earlier league results, and has nonnegative,
nonincreasing increments. This includes a fixed weight, a linear
increase to a cap, and n / (n + k) for positive k.

For a game with probability p for the observed outcome under v50
and q under the trial, its log loss change is bounded below by
w(n) × (p − q) / p. This is the tangent at zero weight. The
[scoring checks](paired.py) verify that both probabilities exceed
the scoring floor, so the whole segment does too.

On 0 through 99, write each increment as b(j) = w(j) − w(j−1)
and set b(100) = 0. Then

```text
w(n) = w(0) + sum over j = 1,…,99 of
       j × (b(j) − b(j+1)) × min(1, n/j).
```

Every coefficient is nonnegative. For each of the 99 functions
min(1, n/j), the mean tangent bound on the 1,925 matches was
positive, ranging from +0.93 to +29.13 millionths. The j = 1 case
also covers constant weights because every n is at least two.
So every nonzero weighting of this form raises log loss on these
games. A zero adjustment would tie v50 and still miss the required
improvement. This calculation concerns these two probability
forecasts and this sample only.

## Reproduce

Use the [local archive setup](soccer_spread.md#reproduce). The
comparison checks each division against the [v44 scores](soccer_spread.csv),
preserves the two input forecasts, checks conditional winner odds
and fails if any favorite changes.

```sh
python -m research.league_blend.soccer_scoring --development
python -m research.league_blend.soccer_scoring --check
python -m research.league_blend.soccer_scoring --breakdown
```
