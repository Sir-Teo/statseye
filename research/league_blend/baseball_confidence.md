# Baseball confidence from runs allowed at five-game intervals

## Decision rule

Use the [baseball confidence benchmark](baseball_road.md) against
v55. Use MLB 2004–13 and 2020–22 for development. Evaluate 2014–19
and 2023–25 separately, restarting each season and carrying history
from 2004 or 2020. Forecast each UTC date before taking any of its
results, including doubleheaders. Score after two earlier games
including a win. Use automatic draws and no promotion.

Require lower game-weighted half Brier and log loss in all four
comparisons and in the pooled games after [swings in form](swing.md)
under each history. Keep every favorite including ties. Keep draw
probabilities, Quick, Adaptive, rating updates, debuts, neutral
forecasts, explicit draw modes and other sports unchanged. Report
paired 95% intervals resampling whole seasons 20,000 times and
check how much the results depend on each season. Leave swing labels
out of the forecast.

The [winner trial](baseball_prevention.md) lost picks after swings
with restarts. Its evaluation results motivated testing the existing
[v36 safeguard](baseball_schedule.md) on the same data. These are
retrospective comparisons. Keep the calculation fixed throughout.

## Calculation

Use the winner trial's three intervals and weight of 0.04 unchanged.
Count back five, ten and fifteen games for each team this season,
requiring respectively 5–7, 10–14 and 15–21 days since those games.
Count every leg of a doubleheader but omit its score. For each
qualifying game use one minus the runs allowed divided by league
runs per team per game this season, with a minimum of −3. Use zero
for each missing or disqualified observation. Average the three
values. Use only scores available before the forecast date.

Multiply the home minus away difference by 0.04. Add this to the
v55 log odds of a home win given a decisive result, limiting the
change to 0.10 and half the absolute log odds. Preserve the draw
chance. Keep v55 if the set of favorites would change. Skip neutral
games, teams without an earlier game this season and seasons without
any runs yet. Use only automatic draws. Scores alone cannot tell us
who pitched.

## Results

**Adopt v56 in experimental Blend for baseball with automatic draws.**
Both probability losses fell in all six [evaluation comparisons](baseball_confidence.csv).
All favorites, including ties, stayed the same. This improves the
historical probability scores without increasing correct picks.

| MLB games | History | Games | Forecasts adjusted | Half Brier, v55 → v56 | Log loss, v55 → v56 |
|---|---|---:|---:|---:|---:|
| 2014–19 | Restart | 14,539 | 13,792 | 0.244472 → 0.244389 | 0.682663 → 0.682493 |
| 2023–25 | Restart | 7,270 | 6,888 | 0.244653 → 0.244578 | 0.682335 → 0.682182 |
| After swings, both periods | Restart | 7,107 | 6,925 | 0.245325 → 0.245238 | 0.685096 → 0.684924 |
| 2014–19 | Continuous | 14,577 | 13,792 | 0.243577 → 0.243499 | 0.680771 → 0.680610 |
| 2023–25 | Continuous | 7,289 | 6,888 | 0.243480 → 0.243418 | 0.679870 → 0.679744 |
| After swings, both periods | Continuous | 7,107 | 6,925 | 0.244653 → 0.244567 | 0.683592 → 0.683426 |

In 2014–19 both losses fell in five seasons with restarts and three
with continuous history. In the later period they fell in 2024 and
2025 and rose in 2023 under both histories. After swings both losses
fell in five of nine seasons under each history. The games after swings
are a subset of the same games, and the two histories overlap.

[Omitting any one season from scoring](baseball_confidence_omissions.csv)
kept both gains in every required comparison. We kept each game's
original training history. The paired 95% intervals for both loss
changes include zero in all six comparisons. Future gains remain
uncertain, especially because earlier trials used the same games.

Both scores also improved in all six [development comparisons](baseball_confidence_development.csv).
In the [development omissions](baseball_confidence_development_omissions.csv)
the only reversal came from dropping 2022 from the 2020–22 restart
scores. Both losses then rose.

## Wider archive

The [MLB archive](baseball_confidence_archive.csv) combines development
and evaluation and begins continuous scoring at 20 earlier results.
With restarts the first 386 games scored at 2–19 previous results
were unchanged. At 20–99 previous results both losses rose slightly
across 1,763 games. From 100 onward, half Brier fell from 0.244248
to 0.244186 and log loss fell from 0.681944 to 0.681821 across
49,602 games. The [full comparison](archive.md) includes all sports.

## Reproduction

Use the [local input setup](sports.md#reproduce). The [replay](baseball_confidence.py)
compares the implementation against the research calculation for each
scored game. The eight-sport checks cover [named sports](v56.csv) and
the same games under [Other](v50-generic.csv).

```sh
python -m research.league_blend.baseball_confidence --development --check
python -m research.league_blend.baseball_confidence --check
python -m research.league_blend.baseball_confidence --archive --check
python -m research.league_blend.sports --version v56 --check
python -m research.league_blend.sports --version v56 --generic --check
python -m research.league_blend.archive --version v56 --check --workers 6
```
