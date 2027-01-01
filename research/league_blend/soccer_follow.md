# Soccer winner odds and opponents' later results

## Decision rule

Compare with [v48](v48.csv) using the [soccer winner benchmark](soccer_history.md).
Develop on 2010–18 season starts in the English and German top
divisions. Freeze the calculation before testing 2019–24 starts there
and all available seasons of the other 20 historical divisions.
These games have appeared in earlier studies. Keep the rule fixed
after seeing the evaluation.

Require lower match-weighted half Brier and natural log loss in
each of the two primary divisions combined, the 20 transfer divisions
combined and the pooled range of 2–99 earlier league results. Require
at least as many correct picks across all 22 divisions, splitting credit
among tied favorites. Apply all checks with season restarts and with
continuous history. Report 2–19 and 20–99 separately and resample
whole divisions in pairs 20,000 times.

Use automatic draws and promotion. Score after at least two results
including a win. Forecast the entire date before learning any of its
scores. Preserve Quick, Adaptive, draws, rating updates, first
appearances each season, neutral fixtures and other sports.

## Calculation

Use only completed dates this season. For each past meeting take the
opponent's wins minus losses in later matches against other teams,
divided by six plus the number of those later matches. Exclude the
whole date of the meeting and every rematch. Multiply this fraction
by +1 for a win in the meeting, −1 for a loss or zero for a draw.

Sum these products for each team, multiply by two and divide by 30
plus the team's matches this season. Subtract the visitor's value
from the host's and clip to ±0.10. Add this shift to the final v48
log(home / away) and divide the non-draw probability accordingly.
Skip neutral games and games where either team has yet to play this
season.

The signed product rewards a win against an opponent that went on
to win more than it lost. It also rewards a loss against an opponent
that subsequently struggled. This tests whether a team that produced
unexpected results tends to beat its existing forecast. It is a
different question from estimating the difficulty of its schedule.

## Development

We compared opponent records from before the meeting, after it or
both, excluding games against the team. We tried wins minus losses,
goal differences, venue adjustments, subsets by result, several
amounts of shrinkage and adjustments to confidence in the favorite.
We selected the signed win record after the meeting for its
consistency in both divisions and both histories. The six and 30
match constants also appear in the existing soccer margin rating.
The gains on the [development games](soccer_follow_development.csv)
reflect selection on these games.

| History | Matches | Half Brier, v48 → trial | Log loss, v48 → trial | Changed picks | Net correct | Seasons improving both losses |
|---|---:|---:|---:|---:|---:|---:|
| Restart | 6,047 | 0.298355 → 0.298250 | 0.999837 → 0.999521 | 63 | +13 | 8 of 9 |
| Continuous | 6,159 | 0.292712 → 0.292595 | 0.983599 → 0.983251 | 64 | +10 | 9 of 9 |

## Results

**Reject the change and keep v48.** Both losses fell in England
and Germany individually, but rose across the transfer divisions
and in short continuous histories. Across all divisions the trial
lost 35 correct picks in each replay. These samples overlap.
See the [paired scores by division](soccer_follow.csv).

| Sample | History | Matches | Half Brier, v48 → trial | Log loss, v48 → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | 0.300300 → 0.300207 | 1.004587 → 1.004348 | 47 | −6 |
| Other 20 divisions | Restart | 36,929 | 0.308146 → 0.308194 | 1.026956 → 1.027101 | 425 | −29 |
| All divisions | Restart | 40,963 | 0.307373 → 0.307407 | 1.024753 → 1.024860 | 472 | −35 |
| England and Germany | Continuous | 4,116 | 0.293502 → 0.293433 | 0.985528 → 0.985336 | 37 | +1 |
| Other 20 divisions | Continuous | 37,413 | 0.304897 → 0.304943 | 1.017576 → 1.017710 | 448 | −36 |
| All divisions | Continuous | 41,529 | 0.303768 → 0.303802 | 1.014399 → 1.014501 | 485 | −35 |

| Earlier results | History | Matches | Half Brier, v48 → trial | Log loss, v48 → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2–19 | Restart | 1,852 | 0.321025 → 0.321025 | 1.062831 → 1.062833 | 3 | 0 |
| 20–99 | Restart | 9,476 | 0.314627 → 0.314566 | 1.045462 → 1.045330 | 80 | +8 |
| 2–99 | Restart | 11,328 | 0.315673 → 0.315622 | 1.048302 → 1.048191 | 83 | +8 |
| 2–19 | Continuous | 315 | 0.320281 → 0.320395 | 1.061398 → 1.061703 | 0 | 0 |
| 20–99 | Continuous | 1,610 | 0.320963 → 0.321024 | 1.062762 → 1.063065 | 21 | +3 |
| 2–99 | Continuous | 1,925 | 0.320851 → 0.320921 | 1.062539 → 1.062842 | 21 | +3 |

Half Brier fell in 12 of 22 divisions under each history. The
paired 95% intervals for its pooled change were −0.000019 to
+0.000088 with restarts and −0.000015 to +0.000083 with continuous
history. For log loss they were −0.000047 to +0.000264 and
−0.000041 to +0.000246. The accuracy intervals in percentage
points were −0.161 to −0.018 and −0.167 to −0.005.

In the transfer divisions, even a small step in this direction
had a positive log loss slope under both histories. This holds
for a probability average and for scaling the final log odds
shift. Log loss is convex along both paths, so reducing the
weight on the fixed correction cannot rescue that comparison.
No further tuning used these evaluation games.

## Reproduction

Use the local historical files from the [soccer draw study](soccer_spread.md).
The [paired replay](soccer_follow.py) verifies the stored table
and the exact set of failed checks for each run.

```sh
python -m research.league_blend.soccer_follow --development --check
python -m research.league_blend.soccer_follow --check
python -m pytest -q research/test_league_blend_study.py -k soccer_follow
```
