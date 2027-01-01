# Close baseball forecasts

## Decision rule

Use the [baseball benchmark](records.md) against v18, whose baseball
forecast dates to v4. Develop on MLB 2004–13 and 2020–22. Score 2014–19
and 2023–25 separately. Continuous history begins with the corresponding
development period. Also restart each season. Require lower game-weighted
half Brier and log loss in all four comparisons and review changes in
correct picks, including those [after a swing in form](swing.md).
Require no net loss of correct picks either overall or after a swing
across the two evaluation periods for each history. Share credit among
tied favorites. Keep the rule fixed on evaluation games. These are
reused historical scores, including games in the broader archive that
motivated the question.

## Development and calculation

Use only earlier dates and start scoring after at least two earlier
results including a win. Hold the whole date together, including
doubleheaders. For games where both teams already had 15 results that
season, we checked changes in wins, margins, previous venue and earlier
expectations. A winning streak alone did not consistently predict a
miss in one direction. We compared giving more weight to Quick, Adaptive
or the margin rating in close games. We tried several caps and cutoffs.
Gains on these development games may be optimistic.

When both teams have 15 or more previous results this season, let z
be v18 decisive home win log odds and q the corresponding log odds
from Quick with the conditional win probability bounded to 0.005–0.995.
Add the following amount to z.

```
0.40 × max(0, 1 − |z|/0.10) × clip(q − z, −0.125, +0.125)
```

The shift cannot exceed 0.05 log odds. At fixed q the adjusted log
odds increase with z, since the slope is at least 1 − 0.40 − 0.50.
The adjustment fades to zero at about 52.5% for the favored team
conditional on a decisive result. Keep draw chances, controls and
training unchanged. The label for a swing is for reporting only.

## Results

**Keep the current baseball forecast.** The trial passed three of four
probability checks. In 2014–19 with season restarts it increased both
losses and cost 27 correct picks. Over both evaluation periods it lost
28 correct picks in 21,809 games with restarts and gained 30 in 21,866
games with continuous history.

The table shows trial minus v18. Negative loss changes mean better
probabilities. Changed picks count games where the set of favorites
changed. The swing rows are subsets of the totals above them.

| MLB period | History | Games | Half Brier change | Log loss change | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2023–25 | Restart | 7,270 | −0.000021160 | −0.000042340 | 215 | −1 |
| After a swing | Restart | 2,365 | −0.000047149 | −0.000094402 | 94 | −6 |
| 2023–25 | Continuous | 7,289 | −0.000031813 | −0.000063633 | 200 | +28 |
| After a swing | Continuous | 2,365 | −0.000064917 | −0.000129861 | 63 | +17 |
| 2014–19 | Restart | 14,539 | +0.000019005 | +0.000038025 | 367 | −27 |
| After a swing | Restart | 4,742 | −0.000018329 | −0.000036655 | 139 | −3 |
| 2014–19 | Continuous | 14,577 | −0.000001749 | −0.000003522 | 292 | +2 |
| After a swing | Continuous | 4,742 | −0.000032472 | −0.000064982 | 115 | +17 |

After a swing both losses fell in every comparison. Across those 7,107
games, the trial lost nine correct picks with restarts and gained 34
with continuous history. On the two development periods combined, it had
gained 32 and 28 respectively. Development gains overall were six and
39 correct picks. Both losses rose after swings in 2020–22.

With restarts in 2014–19, only two of six seasons improved on each loss.
The paired 95% interval for the half Brier change was +0.00000181 to
+0.00004146. With continuous history in 2023–25 all three seasons improved
and the interval was −0.00004830 to −0.00001924. These intervals describe
20,000 resamples of whole seasons with few seasons available. Selecting
only continuous history now would change the decision rule after scoring.

## Reproduction

Use the [pinned files](records.md#reproduction). The [replay](close.py)
checks baseline coverage and scores against the [rematch trial](rematches.md)
and verifies the [paired scores](close.csv).

```sh
python -m research.league_blend.close --development --workers 4
python -m research.league_blend.close --check --workers 4
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
