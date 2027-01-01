# Soccer teams missing from the previous season

## Decision rule

Compare one rule with [v31](v31.csv) on the [soccer season carry
benchmark](carry.md). Develop on the English and German top divisions
in seasons starting in 2010–18. Score 2019–24 starts there and test
transfer separately on all available seasons from the other 20 divisions.
These historical scores have appeared in earlier studies. Fix the rule
before running either evaluation.

With continuous history require lower game-weighted half Brier and
natural log loss on both samples and no net loss of correct picks
across all 22 divisions. Split credit for joint favorites. With season
restarts require identical forecasts. Keep first appearances, draws,
Quick, Adaptive and model updates unchanged. Report results by division,
including changes to favorites. Use automatic draws and promotion.
Score after two earlier results including a win. Withhold each complete
date before learning its results.

## Development and fixed calculation

A team missing from the previous recorded season may have moved up
or down a division, changed its name or simply lack coverage. Even a
team with older records can be absent for a season. The existing
[entry adjustment](README.md) learns about teams new to the file.
We tested whether it misses a pattern early in a team's first season
back or after a debut.

Use only soccer with promotion enabled. Require an earlier season in
the same file and at least one result for each team this season. When
exactly one team was absent from the immediately preceding season
and has played one to four games this season, add 0.20 to that team's
log odds of winning conditional on a decisive result. Keep the draw
probability fixed. Skip games between two entrants. No information
from the future schedule or other divisions enters the rule.

We compared different appearance windows, teams with older records and
teams new to the file, and several adjustment sizes. In development the
eligible teams won 25 of 87 games in England and 23 of 64 in Germany.
Blend expected 21.5 and 19.0 wins respectively. The selected adjustment
gained three correct picks in England and two in Germany and lowered both
probability losses in each division. The development gains reflect
selection on a small sample.

## Results

**Keep v31.** In evaluation the trial raised both probability losses
in the two main divisions and in the pooled transfer sample. It changed
127 favorites and lost six correct picks. All 40,963 season restart
predictions were identical to v31. The continuous histories below
include games where the rule made no change.

| Continuous history | Games | Affected | Half Brier, v31 → trial | Log loss, v31 → trial | Net correct picks |
|---|---:|---:|---:|---:|---:|
| England | 2,280 | 66 | 0.290004 → 0.290206 | 0.975808 → 0.976417 | −1 |
| Germany | 1,836 | 52 | 0.298025 → 0.298178 | 0.998190 → 0.998644 | 0 |
| Both main divisions | 4,116 | 118 | 0.293582 → 0.293762 | 0.985792 → 0.986332 | −1 |
| Other 20 divisions | 37,413 | 1,078 | 0.304964 → 0.305003 | 1.017775 → 1.017872 | −5 |

Half Brier fell in nine of the [20 transfer divisions](soccer_entry.csv).
Resampling whole divisions 20,000 times gave paired 95% intervals
of −0.000012 to +0.000096 for the transfer half Brier change and
−0.000052 to +0.000270 for log loss. Divisions can share teams and
countries, so these intervals describe sensitivity to the mix of leagues.

### How much did older records matter?

In development the returning teams won six more games than v31 expected.
In evaluation they won about eight fewer than expected in each sample.
Teams new to the file also had higher losses under the trial in both
samples. This breakdown is descriptive. The rule used the same adjustment
for both groups.

| Affected games | Earlier record | Games | Expected wins, v31 → trial | Actual wins |
|---|---|---:|---:|---:|
| Development | First recorded season | 88 | 22.2 → 25.0 | 24 |
| Development | Returning | 63 | 18.3 → 20.3 | 24 |
| Main | First recorded season | 42 | 11.0 → 12.3 | 8 |
| Main | Returning | 76 | 18.9 → 21.3 | 11 |
| Transfer | First recorded season | 736 | 229.6 → 253.3 | 233 |
| Transfer | Returning | 342 | 109.3 → 120.2 | 101 |

A smaller uniform increase cannot fix the result. With draws fixed,
log loss is convex in the size of the log-odds shift. The [mean
derivative](paired.py) at zero for a multiplier on the trial shift
was positive in both samples (+0.000456 and +0.00000515). All observed
outcomes stayed above the log loss floor.

## Reproduction

Use the [existing soccer archives](draws.md#reproduce) and run from the
project root. The [replay](soccer_entry.py) checks coverage and controls
against the [last soccer revision](soccer_history.csv), reproduces
[division scores](soccer_entry.csv) and prints both entry groups.

```sh
python -m research.league_blend.soccer_entry --development
python -m research.league_blend.soccer_entry --check
```
