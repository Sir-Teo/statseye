# StatsEye · Which forecasting methods earn their cost?

December 13, 2026. NBA first, with NFL and European soccer transfer checks. This report updates the [earlier proposal](design.md) using experiments. It is development research. No results here demonstrate sustained superiority to current prices.

## Recommendation

Build a CPU-first forecasting service around a replayable record of what was known. Use a small set of models for distinct questions.

| Question | Default candidate | What to compare it against |
|---|---|---|
| How likely is a win, with a reliable current price? | The price after removing the bookmaker margin, plus a separate probability estimated from spread history | A frozen, modest correction from an independent model. Keep the price as reference while evidence is inconclusive. |
| What if today's line is missing? | A team rating updated with past prices, form and rest. Include availability if a suitable report exists. | An independent rating from scores alone. Exclude all price inputs from this version. |
| What does a player's next box score look like? | Regularized linear regression using role, rest, opponent and injury features. Fit five outcomes together. | Small boosted trees and a simple average, separately graded by stat. |
| What changes when a star sits? | Recompute affected means and conditional distributions. Show available, out and probability-weighted cases. | Recompute the score before and after the actual announcement. Compare forecast quality on the observed branch only. |
| Do we need to simulate? | Use a distribution lookup or sum the probabilities of a few possible lineups. | Add sampled paths only for joint events that require them. Quantify sampling error separately. |

The main risk is building an accurate-looking backtest using data that would have arrived too late. Prioritize an immutable as-of data store and prospective scoring over model scale. Today's quote and the final closing quote may be hours apart.

## 1. What appears to transfer

We tested 9,071 completed-season games or matches, plus 360 games of the 2026–27 NBA season separately. Each row below compares forecasts on identical events. Lower log loss is better. It rewards precise probabilities and penalizes confident mistakes. Soccer has a third outcome, so compare methods **within** each row.

| Test population | Count | History and context | Add previous prices | Current market reference | Change from adding previous prices, paired 95% interval |
|---|---:|---:|---:|---:|---:|
| NBA 2024–25 and 2025–26 | 2,460 | 0.59067 | 0.58419 | 0.57572 | −0.00648 [−0.01128, −0.00128] |
| NFL 2021–25, excluding ties | 1,355 | 0.64396 | 0.63826 | 0.61034 | −0.00570 [−0.01067, −0.00058] |
| Soccer 2023–24 to 2025–26, league held out | 5,256 | 0.99621 | 0.97547 | 0.96384 | −0.02075 [−0.02567, −0.01575] |
| NBA through December 12, 2026, separate stress test | 360 | 0.64297 | 0.62861 | 0.60217 | −0.01437 [−0.02393, −0.00416] |

**The reusable idea is to remember past market expectations.** A result of +12 after being expected to win by 15 conveys different information than +12 as a heavy underdog. We keep a second rating based on previous point spreads or soccer price probabilities alongside the results rating. The current quote enters only the benchmark and explicitly market-aware forecasts. This idea has precedents in the [Betting Odds Rating System](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0198668) and [Lopez, Matthews and Baumer's cross-sport study](https://arxiv.org/abs/1701.05976). Our update rules are deliberately simpler.

**NBA and NFL.** Team results ratings absorb 6% of signed margin surprise per team. Market ratings absorb 20% of signed spread surprise. Regress halfway to zero each offseason. We fit logistic models on prior seasons, adding recent margins and rest information. NBA context also includes reported absences weighted by recent roles. The current market comparator is a logistic fit on the current spread using previous seasons' results. NBA uses consensus closes in completed seasons and DraftKings for the partial season. NFL uses the archived spread field. Pricing cutoffs vary. None of these comparisons measures an executable betting return.

**Soccer transfer.** For each league, fit three-way logistic regression on earlier seasons from the other four leagues only. The held league supplies its teams' previous results and prices as inputs, with no coefficient fitting on its own matches. Three-way odds become probabilities by normalizing reciprocal decimal prices. The past-price rating uses the difference between home and away win probabilities. It improved log loss in England, Spain, Italy, Germany and France. Including the target league's earlier seasons in training improved pooled loss by another 0.00090. This supports sharing the approach while fitting to local data. We did not take NBA coefficients and use them in soccer. [Full league comparison](transfer-results.txt)

## 2. Could we beat the closing forecast?

**No reliable advantage emerged.** On the two completed NBA test seasons, the closing spread model scored 0.57572. Combining that spread with basketball context and past prices scored 0.57700. The difference of +0.00128 had a paired interval of −0.00027 to +0.00283. The corresponding NFL result was +0.00066 [−0.00270, +0.00394]. A few more correct winner picks can coexist with lower quality probabilities.

We also scored actual two-way DraftKings prices on 973 games with complete opening and closing quotes in 2025–26. Opening log loss was 0.58213, closing 0.57098. A 90/10 blend of closing moneyline and consensus spread log odds scored 0.57068. The difference of −0.00030 [−0.00077, +0.00012] is inconclusive. We did not optimize this mix. On the next 360 games, where only the DraftKings spread was used, this mix was virtually tied with its moneyline.

**What happens without today's line?** Training a model to estimate the spread from previous games' prices, team form and injuries, then converting that estimate to win probability, scored 0.58287 for the completed NBA seasons. It was slightly ahead of predicting wins directly from those inputs (0.58419), with an interval crossing zero. The ordering reversed in the NFL. Keep this as a challenger.

**Missing and changing data.** Adding NBA report context improved log loss from 0.59930 to 0.59067 on the completed seasons. Suppressing those inputs produced 0.59967. In the first 360 games this season the context model trailed the version without reports. That exploratory reversal could reflect noisy performance, early-season histories or coverage. The stress test also changed the price provider. Keep a history-only path and show which data were missing.

**Our injury experiment.** Prior prices can already reflect an injured star. We tracked the portion of previous absences and rest differences embedded in the price rating, then applied only the change in context. A direct adjustment using today's context was the control. Using the change reduced average error in estimating closing spreads from 1.95 to 1.46 points in 2024–25 and 2.05 to 1.77 in 2025–26. Winner log loss deteriorated by 0.00371 in the first season and improved by 0.00103 in the second. Getting closer to a sportsbook's number and getting closer to the outcome are different tests. [Implementation](adjustment.py)

## 3. The CPU tradeoff for player predictions

On **50,989 NBA appearances** in 2024–25 and 2025–26 with at least ten previous regular-season appearances, the following are average absolute misses in the original units. These forecasts are conditional on taking the court. Players who never appeared need a separate participation model. A combined points, rebounds and assists forecast is labeled PRA.

| Model | Points | Rebounds | Assists | Threes | PRA | Fit time across four folds |
|---|---:|---:|---:|---:|---:|---:|
| Last ten average | 4.7395 | 1.9642 | 1.3847 | 0.9136 | 6.2533 | — |
| Standard ridge | 4.5520 | 1.8948 | 1.3422 | 0.8968 | 5.9450 | 0.26 s |
| Standard boosted trees | 4.5527 | 1.8902 | 1.3398 | 0.8954 | 5.9440 | 15.08 s |
| Enhanced ridge | 4.5398 | 1.8860 | 1.3408 | 0.9008 | 5.9269 | 0.56 s |
| Enhanced boosted trees | 4.5512 | 1.8862 | 1.3417 | 0.8975 | 5.9329 | 32.72 s |
| Enhanced 50/50 blend | 4.5368 | 1.8830 | 1.3393 | 0.8984 | 5.9161 | Both enhanced fits |

The enhanced version adds opponent history and interactions such as minutes × production rate and role × missing teammate workload. The two enhanced models see the same inputs. One matrix factorization fits all five ridge targets. Trees fit each separately. Fit times include each model's own preprocessing and exclude common data assembly, evaluation and inference. They are local measurements, not production latency guarantees. The four fits include a calibration season and the separate partial-season check.

**What extra compute bought.** The enhanced blend improved PRA by 0.0109 units [0.0063, 0.0154] vs enhanced ridge. For points the gain was 0.0030 [−0.0006, 0.0067]. The cheaper intervention of adding reports to standard trees improved points error by 0.0687 [0.0549, 0.0855]. That test added the player's own status, report presence and teammate absences together. In the additional 7,442 appearances of 2026–27, standard trees led on points at 4.5435 vs 4.5687 for enhanced ridge. No single method dominates every stat or period.

A small linear model makes a good default for interactive updates. A periodic tree fit still costs only seconds here. For accuracy, keep both and evaluate fixed blends for targets like PRA. For a device with tight memory, serve the fitted models and retrain elsewhere or less frequently. Timing ratios for offline training cannot be applied directly to a single forecast.

### Full distributions and actual prop prices

We fitted a cheap distribution lookup. For each target and model, sort the **previous season's out-of-sample forecasts** into 40 equal-count groups. Each group's observed stat histogram supplies a full distribution for similar forecasts next season. It avoids generating thousands of samples to answer a threshold question. This is a coarse empirical approach, inspired by the wider work on [uncertainty from single-valued predictions](https://epubs.siam.org/doi/10.1137/22M1541915). It can be discontinuous at bin edges and needs more validation for extreme lines.

Continuous ranked probability score (CRPS) measures error across all thresholds, with smaller values better. For points the standard ridge empirical distribution scored 3.1891 vs 3.4116 for a Poisson distribution with the same predicted mean as input. Enhanced ridge scored 3.1821 and the corresponding blend 3.1804. The histogram can recalibrate the mean as well as the spread.

**Actual prices were a much harder test.** We graded 2,179 quotes from 57 games on October 24–31, 2026, with ten previous appearances in the available history. The [earlier benchmark](nba.md) required all ten within a shorter history and had 2,121. These quoted half-point lines represent an early-season, selected population. Excluded voids, varying quote times and a lack of verified ingestion timestamps preclude a live claim. The table reports pooled Brier scores at the same thresholds, weighted by quote.

| Forecast | Brier ↓ |
|---|---:|
| Previous ten mean with empirical lookup | 0.26443 |
| Standard ridge with Poisson probabilities | 0.26600 |
| Enhanced ridge with empirical lookup | 0.25919 |
| Standard ridge and tree blend with empirical lookup | 0.25875 |
| Always 50% | 0.25000 |
| Normalized final two-sided price | **0.24725** |
| 90% price + 10% enhanced ridge probability | 0.24745 |

Even the best of these independent model estimates trailed a constant 50%. The median-like choice of sportsbook thresholds makes many outcomes close calls. The observed price blend difference was +0.00019 [−0.00038, +0.00074]. The sample provides no reason to publish the blend as superior. Multi-season, time-matched prop prices are the largest evidence gap here. [Detailed output](trial-results.txt)

## 4. Where joint modeling actually helped

### Real player outcomes

For each appearance we retrieved the 256 most similar **past forecasts** from the previous season by standardized projected points, rebounds and assists. The sample provides two ways to calculate a distribution of the sum. Keep each historical game intact, or combine its three marginal distributions independently using an exact discrete convolution. These have identical expected totals. The difference measures what is lost by removing dependence. [Analog ensemble research](https://journals.ametsoc.org/doi/pdf/10.1175/MWR-D-12-00281.1) motivated the comparison.

| PRA distribution | CRPS ↓ | Coverage of nominal 80% interval | Mean interval width |
|---|---:|---:|---:|
| Independent components | 4.2078 | 76.4% | 16.64 |
| Keep historical combinations | 4.1893 | 83.9% | 19.20 |
| Direct estimate of sum, enhanced ridge | 4.1810 | 83.2% | 18.86 |
| Direct estimate of sum, enhanced blend | **4.1729** | 83.3% | 18.90 |

The same-row method improved CRPS by 0.01846 [0.01533, 0.02177] against independence. A direct prediction of the sum was better still. Coverage is inclusive and stats are integers, so quantile intervals can exceed nominal coverage. For a single sum, use the direct forecast as a strong baseline. For a conjunction like two teammates both scoring 20, a model of their dependence still needs testing. This experiment involved one player's three stats. [Code](dependence.py)

### Synthetic computation check

For 128 synthetic matchups, three independent uncertain player statuses change a normally distributed score margin. With three binary statuses, eight weighted probabilities solve the example exactly. We repeated each sampling method with 12 seeds. Errors below are **numerical error in percentage points relative to the specified model**, not real-world sports prediction error.

| Method | States or draws per matchup | RMS error | Median ms per 128 matchups |
|---|---:|---:|---:|
| Ordinary sampling | 512 | 1.963 | 0.605 |
| Ordinary sampling | 4,096 | 0.568 | 5.195 |
| Sample availability, compute win probability given lineup | 512 | 0.401 | 0.569 |
| Scrambled Sobol points plus conditional probability | 512 | 0.017 | 0.623 |
| Enumerate all availability states | 8 | 0 | 0.037 |

For hypothetical injury changes, reusing the same random draws on both branches reduced numerical RMS error from 2.69 to 0.97 percentage points at 512 draws. All methods were vectorized and reused random numbers across cases. Enumerating all states grows exponentially. The advantage of [conditional quasi-Monte Carlo](https://epubs.siam.org/doi/abs/10.1137/18M118270X) and [Sobol sampling](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.qmc.Sobol.html) here depends on a low-dimensional, tractable model. Recheck the error on complex paths. [Full timing results](simulation-results.txt)

## 5. What to build first

1. **A forecast ledger.** Store original observations, their publication and receipt times, revisions, forecast cutoffs, input hashes, model versions and user overrides. Issue a sports-only forecast, a prior-price model and an explicit current-price comparator. Store the forecasts before results are known.
2. **A compact CPU model bundle.** Persist team states, role features, linear coefficients, optional tree challengers and empirical distributions. Track dependencies so that an injury only invalidates the affected game. Cache scenario-independent work. The trial programs are benchmarks, not a deployed incremental service.
3. **An injury comparison.** Show the baseline, conditional on playing, conditional on sitting and the probability-weighted mixture. Give the player a zero-minute branch if absent and project replacement roles. Flag a missing report, stale quote or infeasible rotation. Show which information changed. Do not mechanically subtract a full injury effect from prices already conditioned on that news.
4. **A prospective test.** Freeze the baseline and challengers, forecast every eligible event at predeclared times, and score predictions on the same rows at the same timestamp. Include late scratches, missing feeds, low-minute roles and early-season games. Treat ungraded and void props explicitly. Identify the primary target, smallest useful improvement and evaluation window before looking. Require repeatability and acceptable latency before promotion.

I would spend the next data budget on a small coverage audit of timestamped injury, roster and both-sided prop history. Confirm the exact markets, availability and rights before purchasing. No subscriptions, GPU jobs, automations or deployments were used. More elaborate possession models, neural networks and tracking data remain untested candidates. This research does not establish a theoretical ceiling or a profitable strategy.

## 6. Reproduce and audit

These are rolling historical replays with annual model fits, daily changes to the underlying histories and no selection of games based on model confidence. The NBA and NFL tests run on one CPU with library thread limits set to one. Player history windows exclude the current game. For player stats, the forecast population conditions on appearances and at least ten prior regular-season appearances, crossing summers. The role model cannot answer who will play by itself. See the [separate minutes experiment](design.md) for an availability-sensitive population.

- **Sources.** [NBA logs, report timing, price definitions](https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md), [nflverse schedules](https://nflreadr.nflverse.com/articles/dictionary_schedules.html), [Football-Data results and pricing](https://football-data.co.uk/downloadm.php), [minmaxxxer Pinnacle sample, CC BY 4.0](https://huggingface.co/datasets/minmaxxxer/pinnacle-player-props-results-nba-nhl). The prop subset uses the supplied last prices, cross-checks grades and normalizes implied probabilities. The historical archive saves selected injury reports and uses retrospectively reconciled identities. We use the latest saved report published at least 30 minutes before the archived start. Actual receipt times are unavailable.
- **Training.** NBA starts in 2021–22. The last two completed seasons serve as development comparisons, with the partial 2026–27 season reported separately. NFL begins in 2012. Four ties in the five test seasons are excluded from scoring. Soccer begins in 2019–20. See the [analysis plan and exploratory additions](trial-plan.md). These data have already informed design decisions. No pristine prospective holdout has been scored.
- **Uncertainty.** Paired percentile bootstrap with 4,000 resamples of weeks for games and player statistics or of whole games for props. Intervals condition on observed samples and fitted forecasts. They do not adjust for all experiments, season drift or repeatedly observing the same players. Read small improvements cautiously.
- **Resource measurements.** The full NBA and NFL comparison took 64.69 s with 691.5 MiB peak process RSS in the recorded run. A fresh download run took 55.79 s with 755.2 MiB peak RSS. These times exclude imports, downloads and input setup. Memory includes process setup. The two runs matched on printed scores and intervals. Two 2027 name table files changed bytes. Comparing rows in both directions found no differences. The [input manifest](trials.sha256) and [soccer manifest](soccer.sha256) document the original bytes. Upstream revisions may change later runs.

From the repository root, using the tested Python 3.9 environment on macOS or a compatible Unix host, run the following. The cache path should be a dedicated directory. The scripts download missing public inputs and warn about checksum changes. No credentials required.

```sh
python3 -m venv /tmp/statseye-trials
source /tmp/statseye-trials/bin/activate
python -m pip install -r research/minutes-requirements.txt
python research/test_trials.py
python research/trials.py --cache /tmp/statseye-trial-data
python research/transfer.py --cache /tmp/statseye-trial-data
python research/simulation_trial.py
```

Use `--task games` or `--task players` on [trials.py](trials.py) to limit computation. [Player code](player_trials.py) · [Joint PRA check](dependence.py) · [Soccer code](transfer.py) · [Numerical check](simulation_trial.py) · [Eight deterministic tests](test_trials.py)
