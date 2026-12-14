# StatsEye replay results · December 13, 2026

**The strongest game model in this experiment uses prior prices and injury reports. It still trails the market.** The player models improve on simple historical averages and miss the market benchmark on the available prop sample. These are development results, with timing and sample limitations. There is no evidence here of an executable betting advantage.

[Detailed scores, intervals and audit IDs](engine-results.json) · [Forecast guide](../docs/forecast.md) · [Historical data rules](../docs/engine.md) · [Earlier research](decisions.md)

## Game probabilities

We trained on the NBA seasons ending 2022–2024 to forecast 2024–25, then added that season and refit for 2025–26. Game state advances after prior observations become usable. Each row below includes 2,460 regular-season decisions. Lower mean natural log loss is better. Reports count games with at least one saved report, without asserting both teams were complete.

| Time before tip | Reports | Results, form and rest | Add injury context | Also add prior prices |
|---|---:|---:|---:|---:|
| 24 hours | 1,853 | 0.60012 | 0.59422 | 0.58861 |
| 30 minutes | 2,438 | 0.59946 | 0.59083 | 0.58440 |
| 5 minutes | 2,460 | 0.59946 | 0.58878 | 0.58261 |

At 30 minutes, adding injury context reduced log loss by 0.00863. The paired 95% interval for the change was −0.01334 to −0.00381. Adding prior prices reduced it by 0.00642, with interval −0.01136 to −0.00126. Each paired comparison resamples the same UTC calendar weeks 4,000 times. The pooled sample contains 51 weeks. The intervals condition on the fitted models and do not adjust for model selection or repeated experiments. The team results change slightly at longer leads because a prior game may still be inside the result delay.

For 973 games in 2025–26 with usable two-sided provider 100 moneylines, the 30-minute prior-price model scored **0.58158** versus **0.57098** for the margin-adjusted close. The gap was +0.01060 [0.00465, 0.01702]. The closing prices have no verified pregame receipt timestamps and may have had later information. We used them only as retrospective references for those games.

## Player forecasts

At 30 minutes, 51,195 of 52,952 positive-minute appearances had a candidate on the correct team (96.68%). This coverage is lower at the beginning of the season and can suffer after trades. We scored those players even with a short history. Each MAE compares against a mean of up to ten previous appearances. RPS sums squared CDF errors across integer thresholds. Its Poisson comparator uses the same fitted regression mean. Smaller values are better within a stat.

| Conditional on playing | Recent mean MAE | Model MAE | Poisson RPS | Empirical RPS |
|---|---:|---:|---:|---:|
| Points | 4.6975 | 4.5098 | 3.3740 | 3.1480 |
| Rebounds | 1.9511 | 1.8845 | 1.3211 | 1.3076 |
| Assists | 1.3727 | 1.3320 | 0.9112 | 0.9061 |
| Three-pointers made | 0.9058 | 0.8915 | 0.5879 | 0.5858 |
| Points + rebounds + assists | 6.1994 | 5.8806 | 4.4273 | 4.1324 |

Among all 73,525 inferred player-game candidates, a nonappearance counts as zero minutes for that team. Minutes MAE improved from 7.12 to 4.13 in 2024–25 and from 7.20 to 4.52 in 2025–26. This comparison uses up to ten prior team games including absences. The model's appearance Brier scores were 0.07185 and 0.08030. A recent player can be predicted for a team they have since left.

Seven raw positive-minute appearances across the two seasons were labeled Out in the most recent 30-minute reports. Six were in the inferred candidate set. The model allows a small learned chance of playing after such a report. A forced Out scenario remains zero. We explored 40 and 80 empirical groups, neighboring-group interpolation and exponential reweighting on these development seasons. The implementation uses simple interpolation over 40 groups. This choice needs fresh evaluation.

## Early-season stress test

A separate copy of the ledger included a local 2026–27 archive snapshot through **December 13 at 05:00 UTC**. We verified 363 decisions and graded 355. Eight were still waiting for results under the 12-hour release convention. The 30-minute log losses were 0.63730 from results, 0.64371 with injury context and 0.62837 including prior prices. Injury context alone was worse here. Prior spreads came from provider 100 because consensus was unavailable. Conditional points MAE was 4.4766 across 7,328 covered appearances out of 7,843. The paired sample spans eight weeks. It is small and has already been used in our research.

### Player prop market comparison

The [minmaxxxer Pinnacle sample](https://huggingface.co/datasets/minmaxxxer/pinnacle-player-props-results-nba-nhl) supplies opening and closing observations. Source credit goes to minmaxxxer under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We restricted it to NBA, matched names, teams, opponents and dates for scoring, checked the published outcomes against player logs and used the latest complete supplied observation timestamped at or before the 30-minute decision. The model had no quote features. Each side was evaluated at the same half-point line, with market probabilities normalized from reciprocal decimal prices.

Of 2,278 records, five lacked a complete eligible quote and three were outside the rotation. Seven raw statistical values differed across sources. No eligible grade flipped at its selected threshold. Across 2,270 quotes from 57 games, StatsEye scored **0.25596 Brier** and the market **0.24725**. The paired difference interval was +0.00305 to +0.01430, resampling whole games 4,000 times. The sample is selected, excludes voids, and has incomplete price histories. Opening offers can be stale. We cannot establish quote availability, execution, profitability or precise market alignment. The [previous study](decisions.md) used different participation screens and quote times.

## Reproduction

Use the [setup](../README.md) and [forecast commands](../docs/forecast.md). All commands below assume a fresh output directory and an existing verified `.data/nba.sqlite` with the five completed seasons. The usual completed-season tests work offline once the 25 files are cached.

```sh
set -e
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
db=.data/nba.sqlite
dir=$(mktemp -d .data/models.XXXXXX)
for lead in 1440 30 5; do
  statseye --db "$db" nba-backtest 2026 --first 2022 --test-from 2025 --mode historical \
    --lead "$lead" --output "$dir/backtest-$lead.jsonl"
done
for season in 2025 2026 2027; do
  statseye --db "$db" nba-train "$season" --first 2022 --mode historical \
    --output "$dir/nba-$season.json"
done
for season in 2025 2026; do
  end="${season}-07-01T00:00:00Z"
  statseye --db "$db" nba-predict "$season" --model "$dir/nba-$season.json" \
    --mode historical --until "$end" --output "$dir/season-$season.jsonl"
  statseye --db "$db" nba-audit "$season" --model "$dir/nba-$season.json" \
    --mode historical --until "$end" --as-of "$end" --predictions "$dir/season-$season.jsonl" \
    --output "$dir/audit-$season.json"
done
```

The following additional steps require the exact local 2027 Parquet vintage and `props.csv` in `.data/nba` matching [the research manifest](trials.sha256). They are cached in the original workspace. Upstream files can change and the Git repository excludes the source data. For the [NBA archive](https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md), the time of a saved report is an approximation to availability. The schedule and final result clocks are estimated. Identities and statistics can contain retrospective corrections.

```sh
snapshot="$dir/dec13.sqlite"
end=2026-12-13T05:00:00Z
statseye --db "$db" backup "$snapshot"
statseye --db "$snapshot" nba-import 2027 --manifest research/trials.sha256 --partial-through "$end"
statseye --db "$snapshot" nba-predict 2027 --model "$dir/nba-2027.json" --mode historical \
  --until "$end" --output "$dir/season-2027-to-dec12.jsonl"
statseye --db "$snapshot" nba-audit 2027 --model "$dir/nba-2027.json" --mode historical \
  --predictions "$dir/season-2027-to-dec12.jsonl" --until "$end" --as-of "$end" \
  --output "$dir/audit-2027.json"
python examples/validate_replay.py --models "$dir" --db "$snapshot"
```

The validation script replays every stored baseline, checks the saved audits, compares the portable predictions to the batch evaluation and produces the combined report. The standalone prop check is `python examples/grade_props.py --models "$dir"`. The original workspace uses `.data/models` and `.data/dec13.sqlite` by default.

The 30-minute walk-forward command took 13.6 seconds and about 335 MiB maximum resident memory on the development machine with one BLAS thread. Inference from a saved model and frame needs no external packages. Import, grading and data downloads are separate costs. The CPU measurements are local observations.

## Additional checks

The portable and NumPy paths agreed on the completed-season scores within numerical tolerance. The full report reproduced byte for byte on the same system. All 2,823 baseline rows across the three target seasons were checked for unique game IDs within season, content digests, training boundaries, 30-minute cutoffs, report eligibility, unique player membership and regulation minute budgets. The last check covered 83,754 candidate rows, including those for the eight ungraded games.

For the Denver example, 40 warm calls on the development machine gave a median of 1.95 ms for a single forecast and 5.56 ms for the three branches with a points threshold. These timings include input hash checks and exclude ledger traversal, file loading and rendering. Production latency will depend on the deployment and feed workload. The [football replay](../docs/engine.md#portability-check-with-american-football) provides a second sport check with 5,613 historical deadlines.
