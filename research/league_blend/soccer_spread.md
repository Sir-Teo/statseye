# Soccer draws and large margins in the favorite's earlier matches

## Decision rule

Apply the [soccer draw benchmark](soccer_pace.md) against [Blend v43](v43.csv).
Use 2010–18 season starts in the top English and German divisions
for development. Freeze this rule before scoring 2019–24 starts in
those two divisions and the other 20 divisions in the historical
archive. The [draw curve trial](soccer_curve.md) used these same
matches. They cannot serve as an independent future test.

Require lower match-weighted half Brier, log loss and squared draw
error for primary divisions, transfer divisions and the pooled 2–99
earlier results group, each with restarts and continuous history.
Keep all favorites including ties, conditional win odds, Quick,
Adaptive, rating updates and other sports unchanged. Report 2–19
and 20–99 separately and resample entire divisions in pairs.

Use automatic draws with promotion. Score after two earlier league
results including a decisive outcome. Withhold all results on a date
until all predictions for it are made. Keep the rule fixed during
evaluation.

## Calculation

Measure the size of previous wins and losses by squaring each goal
difference. Use full weight for this season and half weight for the
immediately preceding season in the available history. Let L be the
league mean squared margin. For each team, let n be its weighted
match count and S the weighted sum of squared margins in its games.
Add 20 games at the league mean before comparing the teams.

```text
team ratio = (S / L + 20) / (n + 20)
change = clip(0.10 × G × (away ratio − home ratio), −0.25, +0.25)
new draw = D + min(clip(D × change, −0.025, +0.025), (1/3 − D) / 2)
```

G is the v43 home chance minus the away chance conditional on a
decisive result. D is the v43 draw chance. Leave the relative odds
of the two teams unchanged. A favorite with larger past margins than
its opponent lowers the chance of a draw. Large losses and large wins
count equally. Use only margins, so complete goal totals are optional.

Skip neutral games, first appearances, disabled draws, histories
without a draw, D at or above one third and missing or zero league
scale. Skip exact or nearly tied winner probabilities within 1e-15.

## Development

We compared past goal totals, margins, one-goal games, clean sheets
and draws in England and Germany. Large squared margins in the
favorite's matches predicted fewer draws relative to the forecast.
The association appeared in both divisions and both histories.
We compared this season alone with adding the previous season at
half weight. Scaling by the league mean lets the calculation work
in different scoring units.

We tested adding 10 or 20 games at the league mean and multipliers
from 0.05 to 0.15. With 20 games and 0.10, each loss improved
in at least eight of nine seasons in each division under each
history. Increasing to 0.15 reduced average errors further but
lost some of that consistency. Selection on these games makes
the [development scores](soccer_spread_development.csv) optimistic.

| History | Games | Half Brier, v43 → trial | Log loss, v43 → trial | Draw error, v43 → trial |
|---|---:|---:|---:|---:|
| Restart | 6,047 | 0.298426 → 0.298355 | 1.000076 → 0.999837 | 0.183099 → 0.183031 |
| Continuous | 6,159 | 0.292781 → 0.292712 | 0.983838 → 0.983599 | 0.182103 → 0.182037 |

## Evaluation

**Adopt the rule in experimental Blend v44.** All 18 required
comparisons improved. The implementation matched the separate
trial within 1e-12 on each forecast. The odds between the two
teams and all favorites stayed the same. Correct picks remained
at 48.72% with restarts and 49.48% with continuous history.

The first two samples are disjoint within each history. The early
samples overlap them. The two histories cover many of the same games.
Lower scores are better in all three columns. Draw error is the mean
squared error of the probability assigned to a draw.

| Sample | History | Games | Half Brier, v43 → v44 | Log loss, v43 → v44 | Draw error, v43 → v44 |
|---|---|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | 0.300372 → 0.300300 | 1.004812 → 1.004587 | 0.181609 → 0.181541 |
| England and Germany | Continuous | 4,116 | 0.293543 → 0.293502 | 0.985678 → 0.985528 | 0.180108 → 0.180063 |
| Other 20 divisions | Restart | 36,929 | 0.308164 → 0.308146 | 1.026992 → 1.026956 | 0.192440 → 0.192425 |
| Other 20 divisions | Continuous | 37,413 | 0.304915 → 0.304897 | 1.017617 → 1.017576 | 0.192001 → 0.191985 |
| 2–99 earlier | Restart | 11,328 | 0.315709 → 0.315673 | 1.048413 → 1.048302 | 0.193929 → 0.193892 |
| 2–99 earlier | Continuous | 1,925 | 0.320864 → 0.320851 | 1.062574 → 1.062539 | 0.198967 → 0.198952 |
| **All 22 divisions** | Restart | **40,963** | 0.307397 → 0.307373 | 1.024808 → 1.024753 | 0.191373 → 0.191353 |
| **All 22 divisions** | Continuous | **41,529** | 0.303788 → 0.303768 | 1.014452 → 1.014399 | 0.190823 → 0.190803 |

All three losses also fell in each of the 2–19 and 20–99 groups.
The [division and history tables](soccer_spread.csv) give the full
breakdown. The 2–99 continuous sample contains only transfer matches.

### Limitations

Both primary divisions improved on all three measures under both
histories. Half Brier fell in 13 of the 20 transfer divisions in
each history. It rose in both histories in B1, F2, SC1, SC2, fr.1
and nl.1. The [matchup breakdown](soccer_spread_breakdown.csv)
also shows that transfer draws remain underpredicted. The average
restart draw estimate fell from 25.06% to 25.04% against 26.21%
observed. With continuous history it fell from 25.58% to 25.55%
against 26.25% observed.

These paired 95% intervals for v44 minus v43 are in millionths per
game. Each of 20,000 resamples kept all matches from a division
together. The intervals describe variation across these divisions.
They omit uncertainty from exploring several rules on related games.

| Sample | History | Half Brier | Log loss | Draw error |
|---|---|---:|---:|---:|
| Transfer | Restart | −35.4 to −2.0 | −98.6 to +26.1 | −33.8 to +3.9 |
| Transfer | Continuous | −34.5 to −2.3 | −103.7 to +18.1 | −34.9 to +1.0 |
| 2–99 earlier | Restart | −61.3 to −10.2 | −202.6 to −17.3 | −66.9 to −7.8 |
| 2–99 earlier | Continuous | −64.2 to +40.4 | −218.9 to +149.2 | −79.5 to +49.0 |

## Reproduce

The [paired replay](soccer_spread.py) uses the same [local inputs](README.md)
as the earlier draw studies. The [eight-sport replay](v44.csv) and
[433-season archive](archive.md) also check other sports. Saved soccer
rounds retain their original probabilities. With draws disabled the
soccer forecast and saved-round version stay at v41.

```sh
python -m research.league_blend.soccer_spread --development
python -m research.league_blend.soccer_spread --check
python -m research.league_blend.sports --version v44 --check
python -m research.league_blend.archive --version v44 --check
```
