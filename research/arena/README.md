# Which architecture should StatsEye use?

December 13, 2026 · [Full scores, timings and hashes](results.json) · [Report timing results](../late-news-results.json) · [Baseline audit](../engine.md)

**Keep the existing replay engine, win model and box-score distributions. Run a two-stage minutes model alongside the current forecasts. Prioritize collecting timestamped injury updates.** These are development comparisons. Only the minutes models cleared the research thresholds. The markets scored better on both matched samples.

On the same 73,525 player decisions, updating a one-hour-stale report reduced mean absolute minutes error by **0.617** with the original model. Switching to the proposed model with the fresh report reduced it by another **0.107**. In this experiment, getting the update mattered about six times as much as changing the model. The two effects need not add in other settings.

## One test for each decision

- The sport-independent pieces are the fact ledger, replay clock, annual training boundary, immutable forecast identifiers, paired scoring and resource accounting. Reuse them across leagues. The current tournament uses specific NBA and NFL adapters.
- Use sport-specific models for team strength, participation, minutes and outcomes conditional on playing. For NBA games, retain the interpretable logistic model using past performance, rest, injuries and **previous games'** spreads. Keep a price-free forecast available.
- Evaluate role projections as the probability of appearing multiplied by minutes if playing. For a forward comparison, use small boosted trees for both when the team has any listed names. Fall back to the original linear pair when none are listed. The separate outage-trained pair is also worth tracking.
- Keep a regularized linear predictor and an empirical discrete distribution for each player stat. These are separate marginal distributions. A minutes gain does not establish a gain in points, joint events or prop prices.

## Late news had the largest practical effect on minutes

In [C1](../late-news.md), replay the same game at 30 minutes before tip with either the last report visible 90 minutes before tip or the latest report visible at the decision. All other features, weights and candidates stay fixed. These are two forecasts at the **same** time. The outcome is the one actually observed. The experiment cannot estimate how the game would have gone with a different lineup.

| NBA seasons ending 2025 and 2026 | Rows | Stale | Updated | Change, paired 95% interval |
|---|---:|---:|---:|---:|
| All candidates, linear minutes MAE | 73,525 | 4.943 | 4.327 | −0.617 [−0.697, −0.548] |
| All candidates, trees with linear fallback | 73,525 | 4.894 | 4.220 | −0.673 [−0.760, −0.598] |
| Newly Out, trees with linear fallback | 589 | 25.736 | 0.072 | −25.664 [−26.186, −25.123] |
| Same-status teammates, trees with linear fallback | 6,066 | 5.455 | 4.981 | −0.474 [−0.728, −0.302] |
| Same-status teammates, linear | 6,066 | 5.504 | 5.068 | −0.436 [−0.639, −0.300] |
| Affected games, baseline win log loss | 451 | 0.58730 | 0.57647 | −0.01083 [−0.02141, +0.00008] |
| All games, baseline win log loss | 2,460 | 0.58647 | 0.58440 | −0.00207 [−0.00470, +0.00052] |

Newly Out means a candidate with at least 25 prior minutes per team game whose archived status became Out over the hour. Of 589 such cases, 361 had a personal listing at the earlier time and 228 had none. None played. A first listing can reflect gaps in the archive. This count cannot establish when a player actually became unavailable. The teammate comparison excludes anyone whose own status changed and includes nonparticipants. The candidate set covers 2,432 of 2,460 games because it requires recent team history.

In the partial season, 762 same-status teammates across 56 affected games improved from 5.475 to 4.850 with the fallback model. Game log loss on those 56 rose by 0.00113 with wide uncertainty. The evidence for updating minutes is stronger than for changing win probabilities. C1 intervals are descriptive, with no adjustment for the several comparisons.

## Game probabilities

Lower log loss and Brier scores are better. The calibration gap is the count-weighted absolute difference between mean prediction and win frequency in ten equal-width bins. Accuracy picks the more probable winner and can favor a different model.

| Model | Primary log loss | Brier | Calibration gap | Accuracy |
|---|---:|---:|---:|---:|
| Logistic with previous prices, control | 0.584405 | 0.200330 | 0.01196 | 68.33% |
| Add dynamic team filter | 0.584011 | 0.200181 | 0.01243 | 68.25% |
| Filter adjusted for prior rest and absences | 0.585785 | 0.200898 | 0.02104 | 68.62% |
| Histogram boosted trees | 0.590342 | 0.202223 | 0.03353 | 68.41% |
| Neural player sets added to the logistic score | 0.586904 | 0.201394 | 0.01801 | 68.70% |
| Online probability average weighted by earlier losses | 0.584632 | 0.200342 | 0.01105 | 68.82% |
| Sports data only | 0.590828 | 0.202916 | 0.01984 | 68.05% |
| Sports data with score-only filter | 0.590438 | 0.202701 | 0.02060 | 67.80% |

The dynamic filter reduced loss by 0.000393 with a simultaneous interval of [−0.001206, +0.000406] for model minus control. The threshold was 0.002. It helped slightly in the first 30 days (447 games, 0.59285 to 0.59169), on large absences (1,000 games, 0.58612 to 0.58537) and under current-report removal (0.59176 to 0.59117). These slices overlap.

[Follow-up B1](followup.md) also tested predicting an earlier market's spread from pregame data, then mapping that estimate to win probability. Both fits used earlier seasons only. The linear version scored **0.583888** overall but worsened 2025, and its simultaneous interval for the difference was [−0.00331, +0.00239]. Boosting scored 0.587876 and a three-model average 0.584555. Training spread coverage was 3,688/3,690 and 4,918/4,920.

| Annual forward tests | Graded | Control | Dynamic filter | Linear spread predictor |
|---|---:|---:|---:|---:|
| NBA 2025–26 end years | 2,460 | 0.584405 | 0.584011 | 0.583888 |
| NBA 2020–21 end years | 2,139 | 0.623361 | 0.622630 | 0.619597 |
| NBA partial 2027 | 355 | 0.628374 | 0.626346 | 0.617898 |
| NFL 2022–25 season labels | 1,084 | 0.636864 | 0.634854 | 0.635535 |

The filter improved the point estimate in each of the four NFL seasons. The adjusted NFL interval [−0.00446, +0.00040] still includes zero. The NFL run refits coefficients, excludes ties from binary scoring, and tests team ratings only. It provides no evidence on transfer of basketball minutes or rules to another sport.

**Market comparison.** On 973 matched primary games with complete provider 100 moneylines, the baseline scored 0.58158, the linear spread predictor 0.58117 and normalized closing prices 0.57098. For 355 partial-season games those scores were 0.62837, 0.61790 and 0.60059. The close can see later news. It is an informative reference, with no evidence here that the model beats a tradable quote at the same time.

## Player models and missing inputs

| Sample | Candidates | Linear control | Two-stage trees | Linear fallback | Outage-trained fallback |
|---|---:|---:|---:|---:|---:|
| Primary | 73,525 | 4.327 | 4.226 | 4.220 | 4.216 |
| Team has no names listed | 1,528 | 7.633 | 7.897 | 7.633 | 7.445 |
| Remove every current report | 73,525 | 6.376 | 6.524 | 6.376 | 6.140 |
| Earlier NBA | 61,146 | 4.705 | 4.616 | 4.621 | 4.617 |
| Partial season | 9,987 | 4.215 | 4.123 | 4.101 | 4.123 |
| Partial season with no team names | 568 | 4.684 | 5.079 | 4.684 | 5.074 |

The original two-stage challenger improved minutes MAE by 0.101 [0.080, 0.121] on the primary sample. Directly predicting minutes including zero improved by 0.054. Averaging the two improved by 0.085. For the two-stage challenger the gain was 0.101 on 9,365 candidates averaging at least 30 prior minutes and 0.036 in the first 30 days.

B1 introduced routing after seeing the outage result. The linear fallback improved MAE by 0.107 [0.086, 0.125] overall. The outage-trained pair improved by 0.110 [0.088, 0.133]. Their point estimates passed the 0.1 screen. Neither interval guarantees a 0.1-minute gain. A team with no names may be healthy or missing a report. Natural missingness and deliberately hiding all reports gave different rankings. The linear fallback preserves the baseline in that situation and had the better partial-season result. It is the preferred candidate for a prospective trial.

Appearance Brier fell from 0.076058 to 0.074516 with linear fallback and 0.074094 with the outage-trained fallback. Both missed the predeclared absolute improvement of 0.002.

### Player stats and market lines

The ranked probability score (RPS) sums squared errors of the predicted cumulative distribution at integer thresholds. The relative score averages the five proportional changes from the control with equal weight. The primary test includes 51,195 appearances. Each separate distribution is conditional on playing. PRA means points plus rebounds plus assists.

| Method | Primary relative RPS | Earlier NBA | Partial season | Prop Brier |
|---|---:|---:|---:|---:|
| Ridge and empirical count lookup | Reference | Reference | Reference | 0.25596 |
| Boosted estimate and lookup | −0.101% | −0.102% | −0.215% | 0.25629 |
| Minutes times prior rate | +0.312% | +0.375% | +0.191% | 0.25895 |
| Forest with count distributions in leaves | +1.444% | +1.697% | +1.146% | 0.25678 |
| Equal average of ridge, boost and forest probabilities | −0.206% | −0.176% | −0.316% | 0.25507 |
| Normalized market | — | — | — | 0.24725 |

The probability average improved all five primary RPS estimates, with a simultaneous interval for average change of [−0.268%, −0.143%]. That falls short of the 0.5% threshold. The prop comparison covers just 2,270 eligible half-point lines in 57 games from the [minmaxxxer Pinnacle sample](https://huggingface.co/datasets/minmaxxxer/pinnacle-player-props-results-nba-nhl), credited to minmaxxxer under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We matched NBA logs, validated grades and selected the latest complete supplied opening or closing observation at or before the 30-minute cutoff. This selected sample lacks continuous quote histories and comprehensive voids. Model minus market Brier for the average was +0.00782 [0.00252, 0.01312] with resampling by game. No quotes entered these forecasts.

## How to interpret the evidence

[Protocol A1](plan.md) was written before fitting the challengers. The project had already used the primary and partial-season targets. [B1](followup.md) and [C1](../late-news.md) were exploratory follow-ups. None of the three is an untouched prospective test. The thresholds are engineering choices. We required an improvement of 0.002 in log loss, 0.5% in relative RPS, 0.1 minutes in MAE or 0.002 in appearance Brier, plus a simultaneous interval below zero, improvements in both primary seasons and no reversal larger than the threshold in the partial season.

For A1 and B1, resample whole UTC game weeks 4,000 times within season, preserving paired errors, games and teammates. Use Bonferroni intervals within each score family. These intervals condition on the fitted forecasts and cannot correct for reusing data, searching across experiments or dependence beyond the week. The published [scorecard](results.json) includes all screens, annual slices, intervals, training coverage, versions and file digests.

- Train on seasons ending 2022–24 for 2025, then expand through 2025 for 2026. Use 2022–26 for the partial 2027 test through December 13, 2026 at 05:00 UTC. Of 363 decisions in that last period, eight lacked a released label. Replay decision times in order and update ratings as earlier outcomes become visible. Fixed model weights change only at the annual boundary.
- Separately start in 2017, test 2020 and 2021 with expanding history and September 1 boundaries to keep the summer restart. Older files include two years without injury reports. Use previous consensus spread when present and SBR as an older fallback. The newer engine falls back to provider 100. The [NBA archive](https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md) cannot reproduce original arrival times or undo retrospective corrections. We estimate schedules at tip minus 48 hours, reports at publication, and results and archived prices at tip plus 12 hours.
- For [nflverse schedules](https://nflreadr.nflverse.com/articles/dictionary_schedules.html), start in 2019 with the same 12-hour lag and fit per season. No current price enters the forecast. The simulator excludes NFL ties from binary scores while retaining their information in team history.
- The [state-space ratings literature](https://arxiv.org/abs/2308.02414) and [simplified Kalman rating work](https://arxiv.org/abs/2104.14012) motivated a Gaussian random walk with a full team covariance matrix. The filter has separate observations for released margins and earlier prices. Each observation updates correlated team estimates. We halve the mean ratings at season boundaries. This scales quadratically in the number of teams within a league. The [cross-sport market study](https://arxiv.org/abs/1701.05976) motivated testing past price information across leagues.
- The small [Deep Sets](https://arxiv.org/abs/1703.06114) variant applies one shared transformation to every candidate, adds the home embeddings and subtracts the away embeddings weighted by prior minutes. This is permutation invariant and does not assume knowledge of actual starters. The [distributional tree literature](https://arxiv.org/abs/2502.05157) motivated testing empirical distributions in leaves. Our 32-tree forest uses conventional regression splits. These are local adaptations. We have not established a limit on graph networks, play-by-play models or larger simulations.

## Compute and verification

Local Apple silicon, Python 3.12, one thread per math library, no GPU. Measured component times for the 2026 fold in seconds. Game prediction covers 1,230 decisions. Player fitting starts with 145,750 candidates. Player prediction includes 36,653 ordinary decisions and the same number with reports masked. Costs below exclude scoring, loading and unrelated components.

| Component | Fit | Batch predict |
|---|---:|---:|
| Logistic game model | 0.0008 | <0.0001 |
| Game booster | 0.0165 | 0.0011 |
| Player-set residual on top of logistic | 0.1821 | 0.0030 |
| Linear appearance and shared ridge fit, minutes prediction | 0.079 | 0.001 |
| Boosted appearance and duration | 1.986 | 0.164 |
| Five ridge distribution lookups, incremental | 0.033 | 0.030 |
| Five boosted count models with lookups | 4.226 | 0.351 |
| Five-output distribution forest | 3.394 | 0.315 |

All three dynamic filter histories together took 0.099 seconds for 6,513 decisions. The recent NBA player comparison over all three folds took 35.55 seconds and peaked at 816 MiB. Processing 2,048 dense probability rows at a time reduced the initial peak of about 1,210 MiB. Comparison with the unbatched per-case outputs found a maximum absolute change of 1.78 × 10⁻¹⁵. The stored prop distributions were identical. The memory figures describe individual experiment processes.

The 2026 export containing both tree pairs is 219,447 bytes. Its pure-Python predictor and parity check took 2.52 seconds for 73,306 pairs. Both outputs matched the library implementation on all 167,024 recent ordinary and masked player rows, with zero observed absolute difference. This measures tree evaluation on prepared features. It excludes reloading the full JSON package for every request.

The verifier reconciled 2,823 feature IDs, 2,815 graded games and 83,512 candidate rows with the independent baseline forecasts and run digests. It also checked season-level conditional scores, archived prop results, input hashes, per-case evidence and exported models. The [late-report script](../late_news.py) separately rebuilt every 30-minute decision alongside its 90-minute report, then reconciled both fresh minutes forecasts and the fresh win forecast before reporting any changes.

## Reproduction

Use the repository root. The optional research environment is separate from the core.

```sh
python3.12 -m venv .data/arena-env
source .data/arena-env/bin/activate
python -m pip install -r research/arena/requirements.txt -e .
python -m pytest -q research/test_arena.py
```

The original workspace already has the environment and inputs. Activate it and skip installation there. For a new workspace follow the [baseline reproduction](../engine.md) with the output directory set to `.data/models` and snapshot set to `.data/dec13.sqlite`. Use the [pinned NFL CSV](https://raw.githubusercontent.com/nflverse/nfldata/02e2990f15c75345801e7640fffc857a3363799b/data/games.csv) as `.data/nfl.csv`. The historical props and partial NBA data under `.data/nba` must match [these hashes](../trials.sha256). The upstream archive can change. Exact reproduction then requires the preserved vintage. Raw files and fitted models are excluded from Git.

```sh
# Add --download to fetch missing 2017–21 files against early.sha256.
bash research/arena/run.sh
# Rerun the A1/B1 integrity and market checks without fitting.
python -m research.arena.verify
```

The script rebuilds derived files under `.data/arena`. It keeps the published scorecards in the repository unchanged. The test suite checks those scorecards against the source versions that generated them. A new experiment should retain the original versions or publish a newly verified run with updated hashes.

### Try a late scratch without the training libraries

Use the saved feature example from the [scenario guide](../../docs/forecast.md). This example uses the tree pair for listed teams and the original linear estimates otherwise. Omit `--out 203999` to see the unchanged report. The `specialist` route uses the outage-trained pair when the team has no listed names. The `tree` route always uses the ordinary tree pair.

```sh
python -m research.arena.rotation \
  --control .data/models/nba-2026.json \
  --model .data/arena/minutes-2026.json \
  --frame .data/models/feature.json \
  --route linear --out 203999
```

On game 0022500260 this changes player 203999 from 35.44 expected minutes to zero. This research path reports appearance and unconstrained minutes only. It leaves the game forecast, player stat distributions and 240-minute allocation untouched. For the joint scenario output use the existing `nba-predict` command. Load only trusted model files.

## Next decision

Freeze the existing control and linear-fallback challenger for the next unseen games. Record source receipt time, revisions, outages, team coverage and both predictions at the same cutoff before outcomes arrive. Capture synchronized two-sided quotes and voids for a fair price comparison. Evaluate natural missingness and updates separately. Wait for a new forward sample with the planned accuracy and calibration checks before changing the default. No ongoing collection or automatic promotion is enabled by this experiment.
