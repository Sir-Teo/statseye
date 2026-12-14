# Which forecasts improved, and did they beat same-time prices?

13 December 2026 · [Six scorecards, confidence intervals and hashes](results.json) · [Primary protocol](plan.md) · [Secondary checks](extension.md) · [Outage and calibration follow-up](diagnostics.md)

**Keep the production baseline. Test the new player distributions alongside it.** The new model improved all five stats in the main NBA replay and closed about 16% of the old model's Brier gap to the exchange. The exchange still forecast every stat better. Fitting a small correction to prices showed a possible gain over four evaluation weeks. That finding needs fresh data.

The most useful operational change is to distinguish a missing feed from a working feed with no reported injuries. During a simulated outage, retraining participation and stat forecasts for that situation recovered part of a large loss. The largest gain for team predictions was in combined scores. There was no convincing improvement in NBA margins.

## What the experiment measures

- Forecast 30 minutes before scheduled tip. Use the [frozen A1 decisions and annual training boundaries](../arena/README.md), including the archived estimates of when history became available. Use only earlier seasons to train each annual model. Update team histories only after their release times. Current prices enter comparisons and explicitly identified blends, never the independent models.
- Primary NBA seasons end in 2025 and 2026. The older test begins with 2017–19 training data and scores 2020 and 2021. The partial season ending 2027 contributes 355 completed games by the archive cutoff. Eight ungraded games are excluded. Season results were previously used in other experiments. These are development tests, even when fitting is chronological.
- Lower scores are better. Brier is the mean squared error of a probability against a binary result. Ranked probability score (RPS) adds those squared errors over every integer threshold, including observations beyond training support. For a cross-stat comparison, calculate the relative change in mean RPS separately for each stat, then average those five changes equally. This avoids letting high-count stats dominate. See [Gneiting and Raftery on proper scoring rules](https://sites.stat.washington.edu/raftery/Research/PDF/Gneiting2007jasa.pdf).
- Resample entire Monday–Sunday UTC weeks within each season, 4,000 paired draws. The main comparisons use Bonferroni-adjusted 95% intervals within each listed family. All players and thresholds in one game move together. These intervals do not correct for the whole history of experiments, overlapping seasons, persistent player effects or later choices. Eight recent weeks, four calibration weeks and two Pinnacle weeks give especially fragile uncertainty estimates.

## 1. Full player distributions

The control predicts a player's conditional mean with ridge regression and interpolates 40 empirical count histograms. The new model first estimates a mean from the same information plus per-minute production × exposure, absence and role interactions. It then regresses all threshold indicators on a cubic spline of that mean. Role volatility, minutes, shot mix, status and teammate absences adjust the shape. A single matrix solve per stat and shared training batches keep the cost low. Clipping and sorting each predicted cumulative distribution gives nonnegative probability masses summing to one.

| Candidate | Main relative RPS | Simultaneous 95% interval | Older NBA |
|---|---:|---:|---:|
| Smooth only, original mean | −0.076% | [−0.103%, −0.050%] | −0.161% |
| Add role context | −0.278% | [−0.333%, −0.225%] | −0.422% |
| Add opportunity interactions to the mean | **−0.507%** | **[−0.630%, −0.401%]** | **−0.574%** |
| Equal mix of opportunity and control | −0.393% | [−0.461%, −0.335%] | −0.418% |

The primary sample has 51,195 appearances in 2,432 games. Recent roster history is required for eligibility. The older sample has 43,884 appearances. The opportunity model improved by 0.579% in 2025, 0.436% in 2026 and 0.841% on 7,328 partial-season appearances. The pooled estimate just clears the 0.5% research screen. The interval includes smaller effects, and one full season fell below 0.5%. Control RPS reproduced exactly. There is no claim that the true improvement exceeds the screen.

| Stat | Primary RPS change | Matched lines | Old Brier | New Brier | Exchange Brier |
|---|---:|---:|---:|---:|---:|
| Points | −0.322% | 4,518 | 0.24073 | 0.23972 | 0.23397 |
| Rebounds | −0.830% | 4,343 | 0.24296 | 0.24202 | 0.23810 |
| Assists | −0.620% | 3,775 | 0.23403 | 0.23337 | 0.22993 |
| Made threes | −0.305% | 3,822 | 0.24225 | 0.24162 | 0.23931 |
| Points + rebounds + assists | −0.456% | 3,433 | 0.24883 | 0.24804 | 0.24288 |
| **Overall** | **−0.507%** | **19,891** | **0.24163** | **0.24082** | **0.23667** |

The RPS and line columns use different samples. The last four columns cover the partial season, weighted by individual matched lines. Each distribution is a separate marginal. The model cannot price correlated joint events. Its mean-to-CDF mapping uses fitted means on training rows. This can overfit within training, so the annual tests matter. Rare tails flatten at the bounds of the mean spline and the count support stops at the largest training observation.

### Where the ideas came from

[Matthew Mackinnon's published NBA experiment](https://www.matthewmackinnon.org/nba/research/285-e01/index.html) uses threshold classifiers with earlier forecast features. His [experiment index](https://www.matthewmackinnon.org/nba/research/experiments/index.html) distinguishes participation from realized appearances. We tested a smaller shared linear system and both scoring populations. [Isotonic distributional regression](https://academic.oup.com/jrsssb/article/83/5/963/7056107) offers a different way to turn predictors into conditional distributions. Our spline works with continuous covariates and enforces monotonicity only across count thresholds using [rearrangement](https://arxiv.org/abs/0806.4730). None of these public results establishes a comparable sports benchmark under our eligibility, timestamp and scoring rules.

## 2. What happens when injury information disappears?

The original control and opportunity models normally see the latest available injury information. Under a complete simulated outage, all personal and teammate report features are masked. Keep the eligible pool and realized outcomes fixed. An unconditional count forecast assigns nonparticipation probability to zero and retains the chance of zero even when playing. A contract graded only for participants uses the conditional distribution.

| Test | Change in average relative RPS | Reference |
|---|---:|---|
| New counts with the same play probabilities, 73,525 candidates | −0.408% | Regular control |
| Regular control during simulated outage | +22.160% | Regular control with reports |
| New counts during outage, original play probabilities | +0.201% | Outage control |
| Retrain masked counts, keep original play probabilities | −0.044% | Outage control |
| Retrain masked counts and logistic participation | −3.495% | Outage control |
| Retrain masked counts and use B1 outage-trained tree participation | **−4.260%** | Outage control |

The last result has a simultaneous interval of [−4.815%, −3.743%] and improved in both seasons. The percentages have different denominators. Even the best recovery leaves about 17% more error than the regular control with reports. For appearances alone, training the count model without news reduced outage error by 2.098%. Under ordinary collection, the new counts improved 0.537% when names were listed and worsened 0.808% in the smaller 1,042-appearance slice without names. The latter slice mixes true empty lists and incomplete coverage. **Use explicit source health to decide when to fall back.** No outage routing was deployed.

## 3. Same-time price reconstruction

[Kalshi contract metadata](https://docs.kalshi.com/api-reference/market/get-markets) supplies identifiers, terms and open times. We queried [minute candles in bounded batches](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks). Select the latest candle ending in the ten minutes through the cutoff. Reject a missing, crossed or one-sided latest close. Normalize the YES ask by the sum of that ask and the NO ask implied by the YES bid. Select one line per player, game and stat closest to even probability, breaking ties by narrower spread, lower threshold and ticker. Each YES target is the stated integer count or greater. No settlement values or trade prices enter the models.

- **Coverage.** Of 84,855 eligible player contracts, 72,192 had a usable close. After selecting 21,122 central lines, 852 lacked a model candidate and 379 had no positive minutes. The scored sample covers 321 players and 341 games. Median close age was 60 seconds. We recovered some prices in all 355 games. We excluded 5,030 contracts opening after cutoff and 43 contracts with unresolved player names before requesting candles.
- **Paired differences.** New minus old Brier was −0.000817, with an unadjusted interval of [−0.001232, −0.000336]. New minus exchange was +0.004149, simultaneous interval [+0.002406, +0.006182]. An equal-weight blend scored 0.23707. Equal game weighting gave 0.24111 for the new model and 0.23684 for the exchange. Using the midpoint gave 0.23663 for the exchange.
- **Sensitivity.** With spreads at most five cents and closes at most two minutes old, 13,879 lines remained. New model Brier was 0.24410 against 0.23923. On the separate [minmaxxxer Pinnacle sample](https://huggingface.co/datasets/minmaxxxer/pinnacle-player-props-results-nba-nhl) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), aligned with NBA logs and filtered as in [A1](../arena/README.md)), the same 2,270 lines in 57 games scored 0.25596 old, 0.25467 new and 0.24725 market. The two sources may include the same games. Their line selections differ.
- **Limits.** Historical metadata is a retrospective universe filtered by close time. Removed contracts, corrections, delays, fresh order sizes and availability at the original decision cannot be established. An old close is a proxy, even when its candle ends exactly at cutoff. Official logs supply outcomes. This tests forecast accuracy on matched questions. It cannot establish execution or profitability.

### Does the model add information to prices?

[Research on combining probability forecasts](https://academic.oup.com/jrsssb/article/72/1/71/7076442) motivates checking calibration after pooling. We initialized on at least 21 days of data. Each Monday we refit a small regularized correction using only prior games released by then. The augmented version also sees the gap between independent prediction and price. The gap coefficient ranged from 0.158 to 0.180. The coefficient is a development estimate and could change as more games arrive.

| Forward test on 9,933 lines in 160 games | Brier |
|---|---:|
| Independent opportunity model | 0.239924 |
| Exchange | 0.236766 |
| Recalibrated exchange | 0.236787 |
| Exchange plus independent model correction | **0.236618** |

The augmented change versus raw exchange was −0.000148 [−0.000360, +0.000148] after adjustment. Versus recalibrated exchange it was −0.000168 [−0.000331, +0.000072]. Only four test weeks contributed. Both intervals cross zero. Freeze the rule and gather fresh forecasts before deciding whether it helps.

## 4. Combined score, margin and portability

We tested rolling team scores, then added opponent-adjusted attack and defense, then a team estimate based on previous games' market totals. The features update from released scores, shrink in the offseason and use sport-specific decay. A ridge model estimates the residual around the evolving league total or the signed home margin. All richer models include A1 features, including lagged spread ratings. The league-average total is a deliberately simple baseline. The last column uses the target game's archived closing line as a separate benchmark with uncertain timing.

| Total points MAE | Games | League | Rolling | Adjusted | Add past totals | Archived close |
|---|---:|---:|---:|---:|---:|---:|
| NBA 2025–26 | 2,460 | 15.860 | 15.086 | 14.814 | **14.726** | 14.334 |
| NBA 2020–21 | 2,139 | 15.854 | 15.132 | 15.033 | **14.987** | 14.600 |
| NFL 2022–25 | 1,084 | 10.734 | 10.640 | 10.560 | **10.442** | 10.182 |

The full total model beat the evolving league average in each of the eight complete test seasons. Main NBA change was −1.133 points [−1.504, −0.751]. NFL change was −0.292 [−0.490, −0.090]. NBA **margin** MAE moved from 10.847 to 10.850, an inconclusive change. NFL margin moved from 9.915 to 9.902. The portable finding concerns total points. Tie exclusions follow A1 even for totals. Inputs use the [NBA archive](https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md) and [nflverse schedules](https://nflreadr.nflverse.com/articles/dictionary_schedules.html). The simple score updates explore the idea of time-varying team strengths discussed by [Bozzo and Vidoni](https://link.springer.com/article/10.1186/s40537-026-01626-y). This implementation does not estimate their full likelihood.

### Exchange game forecasts 30 minutes before tip

| 355 paired games each | Independent Brier | Equal mix | Exchange |
|---|---:|---:|---:|
| Winner | 0.21954 | 0.21204 | **0.20685** |
| Total, central line | 0.26111 | 0.25333 | **0.24846** |
| Margin, central line | 0.26411 | 0.25493 | **0.24841** |

The winner model is the A1 incumbent. For the total and margin, use the empirical error distributions of annual forecasts in 2025–26 to translate a point estimate into a threshold probability. Orient both margin sides to the home team. The winner exchange log loss fell from 0.60264 at 90 minutes to 0.59845 at 30 minutes, versus 0.62837 for the independent 30-minute model. Mean absolute movement was 0.79 percentage points. Winner accuracy alone would favor the blend at 66.76% over the exchange at 65.92%. Its probabilities scored worse on both proper scores.

## 5. Live boundary and reproducibility

At **12:10:49 Eastern on December 13**, the separate [forward script](forward.py) saved 330 representative player thresholds for six upcoming NBA games, with control, opportunity, exchange and augmented probabilities. The model correction was refit on the mature historical sample. This one early-day observation has a different lead time and more stringent live quote checks. Keep it out of the T−30 test. All six outcomes were pending when checked. The script leaves the collector and its production model untouched. It adds no new scheduled process.

The saved research model is 155,692 bytes. In a single-thread run, training the final opportunity model from matrices took 0.20 seconds. Predicting all five distributions for 30 feature rows took 0.29 ms median and 0.31 ms at the 95th percentile over 200 warm batches. These figures exclude retrieval, feature extraction and model loading. The complete count comparison peaked near 1.11 GiB on this machine. Exported forecasts reproduced held-out RPS. This prototype requires the research environment with NumPy and SciPy.

Use the [A1 environment and pinned input instructions](../arena/README.md#reproduction) first. The retained response bodies, matrices, fitted models and forward file stay under the ignored local data directory. Full reproduction requires those archive vintages. Exchange endpoints can age out and market metadata can change. The verification command checks raw response hashes against the stored manifests, source and evidence hashes against the published scorecard, and probability results. Timings and peak memory can vary.

```sh
source .data/arena-env/bin/activate
python -m pytest -q research
python -m research.frontier.verify
# Rebuild all six historical reports from cached bytes, including fitting and grading.
bash research/frontier/run.sh
# Read the sealed early-day snapshot against recorded outcomes, without modifying it.
python -m research.frontier.forward --grade .data/frontier/forward-646d4193ecd7e521c8e4257cc06dc7782f8700b4c32e851c91630959f6aa4708.json
```

The rebuild defaults to offline mode. In a separate workspace, set `STATSEYE_OFFLINE=0` to attempt retrieval of missing public responses. A changed vintage will fail verification against this report. Running `python -m research.frontier.forward` explicitly creates another timestamped research snapshot when live quotes are fresh. It never backdates forecasts.
