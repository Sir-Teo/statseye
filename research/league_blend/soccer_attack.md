# Soccer winner odds and scoring patterns

## Decision rule

Use the [soccer winner benchmark](soccer_history.md) against
[v44](soccer_spread.md). Develop on 2010–18 season starts in the
top English and German divisions. Freeze one rule before evaluating
2019–24 starts there and all available seasons in the other 20
divisions. Do not tune on evaluation results. Earlier studies have
used these historical games.

Require strictly lower match-weighted half Brier and natural log
loss in each of the primary divisions combined, transfer divisions
combined and the pooled 2–99 range of earlier league results.
Require no net loss of correct picks across all 22 divisions,
sharing credit for tied favorites. Apply each requirement with
season restarts and continuous history. Report 2–19 and 20–99
separately and resample whole divisions in pairs 20,000 times.

Use automatic draws and promotion. Score after at least two results
including a win. Forecast a whole date before learning its results.
Preserve Quick, Adaptive, draw probabilities, rating updates, season
debuts, neutral fixtures and other sports.

## Calculation

For completed matches this season with usable scores, let L be
the league mean total goals per game. For each team take its N
matches, the total goals by both sides S and its signed goal
difference D. Shrink both measures toward ten league-average games
with zero goal difference.

    T = (S / L − N) / (N + 10)
    M = (D / L) / (N + 10)
    G = (home − away) / (home + away)
    shift = 0.25 × (T_home − T_away + G × (M_home + M_away))

Use v44 probabilities for G. Clip the shift to ±0.10 and add it to
log(home / away), preserving the probability of a draw. Skip when
either team lacks a score this season, L is zero or the fixture is
neutral. Earlier neutral results still count.

The first term favors the team whose matches saw more goals.
The second increases confidence in the favorite when the teams'
combined adjusted goal difference is positive and reduces it when
negative. The rule is symmetric under a swap of the sides.

## Development

We screened results, scoring, margins, prior forecast errors and
venue history over several trailing windows. We compared using
only the current season with carrying earlier games, then checked
shrinkage of 6, 10 or 20 matches and weights from 0.10 to 0.40.
We chose moderate shrinkage and a weight of 0.25. The combination
improved both probability scores in each division under both
histories and helped picks overall. Many nearby settings also
lowered the losses but the pick gains were sensitive to the choice.

The [development replay](soccer_attack_development.csv) gained seven
correct picks in 6,047 games with restarts and two in 6,159 with
continuous history. Both losses fell in all nine season starts when
pooling England and Germany. In the 185 games with 2–99 earlier
results and continuous history, log loss rose from 1.043299 to
1.043397. That sample covers the initial part of one season per
division.

## Evaluation and decision

**Keep v44.** Across all divisions, the trial lost 46 correct picks
out of 474 changes with restarts and 44 out of 497 changes with
continuous history. Every change occurred when the favorite had
less than a 55% chance conditional on a decisive result.

The [full replay](soccer_attack.csv) gives absolute scores by
division and history. Changes below are trial minus v44. Negative
loss changes and positive pick changes favor the trial.

| History | Games | Sample | Half Brier | Log loss | Net correct |
|---|---:|---|---:|---:|---:|
| Restart | 4,034 | England and Germany | −0.000110 | −0.000230 | −6 |
| Restart | 36,929 | Transfer | −0.000083 | −0.000248 | −40 |
| Restart | 40,963 | All | −0.000086 | −0.000246 | −46 |
| Restart | 1,852 | 2–19 earlier | −0.000044 | −0.000164 | −6 |
| Restart | 9,476 | 20–99 earlier | −0.000143 | −0.000333 | −3 |
| Restart | 11,328 | 2–99 earlier | −0.000127 | −0.000305 | −9 |
| Continuous | 4,116 | England and Germany | +0.000059 | +0.000309 | 0 |
| Continuous | 37,413 | Transfer | −0.000038 | −0.000098 | −44 |
| Continuous | 41,529 | All | −0.000028 | −0.000058 | −44 |
| Continuous | 315 | 2–19 earlier | +0.000166 | +0.000383 | −3 |
| Continuous | 1,610 | 20–99 earlier | −0.000282 | −0.000674 | +2 |
| Continuous | 1,925 | 2–99 earlier | −0.000209 | −0.000501 | −1 |

Correct picks fell in 14 of 22 divisions under each history.
Two divisions (en.3 and E1) accounted for 31 of the 44 net losses
with continuous history. Even omitting both leaves 13 fewer
correct picks. With restarts no division lost more than seven.

Half Brier fell in 18 of 22 divisions with restarts and 16 with
continuous history. Paired 95% intervals across all divisions
were −0.000148 to −0.000024 and −0.000074 to +0.000019,
respectively. The corresponding log loss intervals were −0.000428
to −0.000065 and −0.000193 to +0.000084. For the change in
accuracy in percentage points they were −0.175 to −0.050 and
−0.223 to 0.000. These samples overlap and repeated development
on the historical archive adds uncertainty.

In transfer games with conditional favorite probabilities below
55%, the change raised both losses under both histories. At 55%
and above it lowered both. In the continuous primary sample the
increase in England outweighed a small gain in Germany. The
initial log loss slope in that combined sample was positive for
both a probability average (+0.000165) and scaling the final
clipped shift (+0.000169). Log loss is convex along either path
here, so a smaller positive fraction of this correction cannot
pass that comparison.

## Reproduction

Run the [paired trial](soccer_attack.py) with the historical
files used in the [previous replay](soccer_spread.md).

```sh
python -m research.league_blend.soccer_attack --development --check
python -m research.league_blend.soccer_attack --check
python -m pytest -q research/test_league_blend_study.py -k soccer_attack
```

Both replay checks verify saved scores and the expected failed
comparisons. Omit `--check` to print the CSV rows.
