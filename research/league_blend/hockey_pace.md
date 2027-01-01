# Can earlier goal totals improve hockey draw forecasts?

## Decision rule

Apply the [NHL draw benchmark](hockey_odds.md) against [v41](v41.csv).
Develop on regular seasons starting in 1950–69, 1980–91 and 2005–09.
Fix one rule before scoring 1992–98 and the pooled transfer sample
of 1970–79 and 1999–2003. Require strictly lower game-weighted half
Brier, natural log loss and squared draw error on **each** sample,
with season restarts and with continuous history. Require identical
forecasts in 2010–15, where there were no draws. Report 1917–49
separately as a stress test. Continuous histories begin in 1980 for
1992–98, in 2005 for 2010–15 and in each period's first year otherwise.

Start scoring after two earlier results including a win. Withhold each
date until all forecasts on that date have been issued. Preserve Quick,
Adaptive, conditional winner odds, favorites including ties, debuts,
rating updates, explicit draw settings, other sports and forecasts
through the date of the first draw. These historical games have informed
previous studies. Leave the rule fixed throughout evaluation.

## Calculation

In automatic mode after the first draw, use earlier games with both
scores available. Count this season at full weight and the preceding
observed season at half weight. Call the weighted number of games N,
total goals G and unweighted count this season C. For each team,
compare the average total in its games with G/N, adding 20 games at
the league average to its record first. Let R be the geometric mean
of the two ratios.

For an even matchup at six goals per game, use a starting tie chance
of 16%. The estimate varies inversely with the square root of expected
goals. Add ten games at six goals to stabilize the league rate.
Use the difference between the two conditional win probabilities
to reduce the target for mismatched opponents.

```text
gap = (home − away) / (home + away)
target = 0.16 × sqrt(6 × (N + 10) / ((G + 60) × R)) × (1 − 0.30 × gap²)
change = 0.25 × 400 / (400 + C) × (target − draw)
```

Cap the change at ±0.025 and any increase at half the remaining
distance to one third. Scale home and away probabilities in proportion.
Skip draws already at or above one third, equal win chances within
1e-15, missing scoring history and fixtures with a first appearance
in the available history.

## Development

Adjusting only for team scoring helped in 1950–69 but hurt in 1980–91.
We also explored league scoring rates, season and full-history draw
counts, different penalties for uneven matchups and several weights
for the scoring adjustment. The fixed rule reduced all three losses
in both periods with draws under both histories. It left the 2005–09
forecasts unchanged. Selection among rules makes these gains optimistic.

| NHL seasons | History | Games | Half Brier, v41 → trial | Log loss, v41 → trial | Draw error, v41 → trial |
|---|---|---:|---:|---:|---:|
| 1950–69 | Restart | 4,876 | 0.295564 → 0.295411 | 0.990793 → 0.990000 | 0.147893 → 0.147701 |
| 1950–69 | Continuous | 4,924 | 0.291476 → 0.291452 | 0.978454 → 0.978400 | 0.146634 → 0.146624 |
| 1980–91 | Restart | 10,039 | 0.283212 → 0.283207 | 0.942701 → 0.942660 | 0.112985 → 0.112981 |
| 1980–91 | Continuous | 10,115 | 0.280869 → 0.280845 | 0.936706 → 0.936584 | 0.113253 → 0.113221 |

## Evaluation

**Adopt v42 for automatic ice hockey draws.** All three losses fell
in the primary and pooled transfer comparisons under each history.
Every favorite stayed the same, including joint favorites. All 6,838
restart and 6,870 continuous forecasts in 2010–15 stayed identical.
The two histories overlap.

| NHL seasons | History | Games | Half Brier, v41 → v42 | Log loss, v41 → v42 | Draw error, v41 → v42 |
|---|---|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | 0.289662 → 0.289648 | 0.959935 → 0.959889 | 0.113557 → 0.113544 |
| 1992–98 | Continuous | 7,029 | 0.287822 → 0.287795 | 0.955352 → 0.955215 | 0.113918 → 0.113889 |
| Transfer | Restart | 12,738 | 0.281573 → 0.281544 | 0.944311 → 0.944141 | 0.124406 → 0.124371 |
| Transfer | Continuous | 12,801 | 0.278355 → 0.278322 | 0.935256 → 0.935079 | 0.124421 → 0.124382 |
| 1917–49 | Restart | 4,974 | 0.284528 → 0.284455 | 0.948994 → 0.948478 | 0.121016 → 0.120892 |
| 1917–49 | Continuous | 5,055 | 0.282704 → 0.282344 | 0.945470 → 0.942557 | 0.121640 → 0.121168 |

The [paired scores](hockey_pace.csv) separate the two transfer periods.
Both improved on half Brier and log loss under either history. Draw
error rose from 0.1111347 to 0.1111363 in 1999–2003 with restarts.
The 1970–79 improvement more than offset that increase.

### Draw counts and uncertainty

On the primary games, the lower squared draw error came from less
variation in the errors. The average draw forecast moved farther from
the observed rate. With restarts, expected draws rose from 945 to 963
against 913 observed. With continuous history the estimate moved from
917 to 938 against 923 observed. In transfer games, both estimates
moved closer to the actual counts. They rose from 1,846 to 1,860
against 1,860 observed with restarts and from 1,864 to 1,873 against
1,875 observed with continuous history.

The intervals below use 20,000 paired resamples of whole seasons.
Negative differences favor v42. The primary intervals include zero.
The gains are small and might not persist in future competitions.

| Sample | History | Seasons with lower half Brier | 95% interval for half Brier change | 95% interval for log loss change |
|---|---|---:|---:|---:|
| Primary | Restart | 5 of 7 | −0.000042 to +0.000024 | −0.000180 to +0.000139 |
| Primary | Continuous | 5 of 7 | −0.000071 to +0.000029 | −0.000349 to +0.000151 |
| Transfer | Restart | 9 of 15 | −0.000060 to −0.000004 | −0.000381 to −0.000009 |
| Transfer | Continuous | 12 of 15 | −0.000063 to −0.000005 | −0.000384 to +0.000010 |

## Reproduce

Use the [local archives](sports.md#reproduce). The [replay](hockey_pace.py)
compares Blend with the independently implemented trial on each scored
fixture and checks both component forecasts, conditional winner odds,
favorites, coverage, the [previous outcome scores](hockey_losses.csv)
and [previous draw scores](hockey_odds.csv). The [wider replay](archive.md)
includes development and evaluation seasons.

```sh
python -m research.league_blend.hockey_pace --development --workers 4
python -m research.league_blend.hockey_pace --check --workers 4
python -m research.league_blend.sports --version v42 --check --workers 4
```
