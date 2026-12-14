# StatsEye · NBA forecasting research

**December 12, 2026 · Pregame forecasts**

Scope covers win probability, scoring margin, game total and individual player outcomes. Live play, season futures and bet selection need separate evaluations. I reviewed public papers, preprints, model documentation, prediction records, open implementations and historical data. This is a targeted review, with original benchmark calculations below. Private model rankings and proprietary data feeds are outside what the public evidence can establish.

## The decision

**The strongest default forecast I can defend is the market consensus available when the forecast is made.** For games, use both moneyline probabilities with the bookmaker margin removed and a win model fit to the consensus spread. For props, compare with the two prices at the *exact threshold*. A 24.5 line alone does not specify the chance of scoring 25.

**The independent basketball model worth building first combines projected rotations with continuously updated player skills.** Dunks & Threes offers the clearest public blueprint I found with a substantial record of predictions published before games. DARKO and Opta DRIP offer complementary methods. The promising research question is how much player and lineup information improves predictions *after accounting for the market*. A simple combination failed to improve our game benchmark.

**For props, start with two competing methods.** Fit the conditional distribution of each stat directly with boosted trees. Separately model availability, minutes, opportunities and conversion, then simulate the game jointly. Compare them on identical players, lines and times. The joint model is especially useful for related outcomes such as points + rebounds + assists (PRA). I found no independently audited, multi-season public champion across prop categories.

## 1. What I measured

All numbers in this section are from [the local benchmark](bench.py) and [its recorded output](results.txt). Lower is better for every error score. Brier score is average squared probability error, so always forecasting 50% gives 0.250. Log loss penalizes confident misses heavily. Mean absolute error (MAE) is the average size of a miss in the original units.

### Games · four completed seasons

I used [llimllib's NBA archive and data dictionary](https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md), which joins NBA game logs with historical lines. Its consensus comes from [hoopR NBA data](https://github.com/sportsdataverse/hoopR-nba-data) and uses the median of multiple books at the last snapshot before tip. I scored 4,919 of 4,920 regular-season games in 2022–23 through 2025–26. One 2022–23 game lacked a line.

| Forecast | Winner accuracy | Brier | Log loss | Margin MAE |
|---|---:|---:|---:|---:|
| Dynamic team rating | 65.50% | 0.21404 | 0.61639 | 10.92 |
| Consensus closing spread | **68.66%** | **0.20204** | **0.58885** | **10.41** |
| Both inputs, fit together | 68.61% | 0.20208 | 0.58906 | — |

The market picked 3,370 of 4,908 winners. Eleven games had even spreads and count as 50% predictions in both probability scores. Accuracy excludes ties in each model's forecast. The closing total missed by **14.26 points** on average. Winner accuracy says nothing about how often the favorite covers a handicap.

| Season | Games scored | Favorite won, excluding even spreads | Closing spread Brier | Margin MAE | Total MAE |
|---|---:|---:|---:|---:|---:|
| 2022–23 | 1,229 | 66.29% | 0.21612 | 9.76 | 14.15 |
| 2023–24 | 1,230 | 69.36% | 0.19863 | 10.53 | 14.21 |
| 2024–25 | 1,230 | 69.52% | 0.19917 | 10.51 | 14.10 |
| 2025–26 | 1,230 | 69.49% | 0.19425 | 10.83 | 14.57 |

**How to read this.** Game mix changes from season to season. A 69% season can be less impressive than a 67% season if favorites were much stronger. Compare on the same rows. The team rating plus spread worsened Brier by 0.00004, with a paired 95% interval of −0.00017 to +0.00026. There is no convincing improvement. This tests one basic rating, leaving richer models open.

**Method.** Start 2021–22 with equal team strengths in point units. Give the home team two points except on neutral courts. After each game, move the teams oppositely by 6% of the margin surprise. Halve ratings over the summer. These are fixed baseline choices. Train separate zero-intercept logistic regressions on the team margin, the negative of the closing home spread and both together. Refit before each season using only prior seasons. Probabilities in the table are therefore *estimated from spreads*. The combined model only produces win probabilities.

**Direct moneyline check.** On 973 regular-season games with complete DraftKings opening and closing moneylines in 2025–26, normalizing both implied prices to sum to one gave Brier **0.19979 → 0.19483** and log loss **0.58213 → 0.57098**. The paired Brier difference was −0.00496 [−0.00798, −0.00177]. This subset has only 20 calendar weeks, uneven coverage and no uniform opening horizon. The archive's open and close labels come from ESPN. A close serves as a later reference when scoring a forecast issued hours earlier.

### Player props · real lines, matched outcomes

I used [minmaxxxer's CC BY 4.0 Pinnacle sample](https://huggingface.co/datasets/minmaxxxer/pinnacle-player-props-results-nba-nhl), October 24–31, 2026, filtering to the NBA. These are the uploader's last recorded pregame prices. Some quotes are hours old. The sample omits voids and ungraded props.

- All **2,278** quotes across **57 games** matched NBA box scores by player, date and team pair. Seven recorded stats differed by one unit. None changed the over/under grade. One player had two distinct points lines in one game, both retained. One opening line was missing.
- The full sample had a 47.5% over rate. Removing the price margin by proportional normalization gave a closing Brier of **0.24678**, against 0.25000 for always 50%. The paired difference was −0.00322 [−0.00527, −0.00120].
- **2,121** quotes had ten previous regular-season appearances in 2025–26 and 2026–27 combined. I compared the last ten stat average with the closing line and a smoothed historical hit rate with the price. For each prop the rate was (previous overs at today's threshold + 1) / 12. This weak baseline deliberately mirrors a common shortcut. It uses the closing threshold and no prices.

| Prop | Quotes with history | Last ten MAE | Line MAE | Hit-rate Brier | Price Brier |
|---|---:|---:|---:|---:|---:|
| Points | 640 | 5.58 | 5.23 | 0.26833 | 0.24752 |
| Rebounds | 483 | 2.34 | 2.26 | 0.25818 | 0.24272 |
| Assists | 300 | 1.94 | 1.88 | 0.24856 | 0.24529 |
| Made threes | 397 | 1.34 | 1.32 | 0.27117 | 0.25040 |
| PRA | 301 | 7.75 | 7.24 | 0.27273 | 0.24833 |
| All, weighted by quote | 2,121 | — | — | **0.26438** | **0.24677** |

The closing prices outscored recent hit rates by 0.01761 Brier [0.01071, 0.02447]. In this sample even a constant 50% forecast beat the pooled recent hit rates. Three-point prices were slightly worse than 50% on the matched subset. A single early-season week spanning roster changes cannot establish which categories have lasting advantages. The pricing test uses half-point lines. A whole-number line also needs a push probability.

All reported intervals are exploratory percentile intervals from 5,000 paired bootstrap resamples, by calendar week for games and by game for props. These preserve within-cluster dependence but do not fully capture repeated players, changing seasons or model selection. They condition on the fitted models and observed sample.

### How much do minutes matter?

Separately, I checked 84,031 appearances with ten earlier appearances **in the same season** across the four completed seasons. This covers players who took the court, including reserves, regardless of whether a prop existed. Here the stat per minute is the previous ten games' total production divided by total minutes.

| MAE | Previous ten average | Same rate × previous three games' mean minutes | Same rate × actual minutes, hindsight only |
|---|---:|---:|---:|
| Points | 4.76 | 4.79 | 3.91 |
| Rebounds | 1.96 | 1.97 | 1.67 |
| Assists | 1.38 | 1.38 | 1.26 |
| Made threes | 0.91 | 0.91 | 0.84 |
| PRA | 6.26 | 6.30 | 4.59 |

Knowing actual minutes reduced the points error by about 18% and PRA error by 27%. Simply shortening the minutes window made both slightly worse. **The opportunity is to predict rotation changes.** The hindsight column uses future information, including injuries during play, foul trouble, overtime and coaches reacting to performance. The differences cannot be claimed as attainable gains or causal effects.

## 2. What the research supports

### Game forecasting and player strength

| Evidence | Result and implication |
|---|---|
| [Dunks & Threes · Expected EPM and game results](https://dunksandthrees.com/about/epm) | The publisher reports 68.4% winners and 11.0 points margin MAE over 2,643 live forecasts in 2024–25 and 2025–26, versus 67.5% and 11.4 for its own baseline. A new model entered service in 2026–27. The older live record and newer historical simulation are distinct. Its games differ from our sample. |
| [DARKO · DPM](https://www.darko.app/about) and [Opta · DRIP](https://theanalyst.com/articles/nba-drip-daily-updated-rating-of-individual-performance) | DARKO updates estimates with stat-specific time decay and a modified Kalman filter. DRIP estimates offensive and defensive contribution from multiple data sources. [Opta's season model](https://theanalyst.com/articles/2026-27-nba-predictions-win-totals-finals-chances) combines player ratings, minutes and prior team performance. These inform architecture, with no comparable all-game win score established here. |
| [Manner · Modeling and forecasting NBA games, table 3](https://wisostat.uni-koeln.de/sites/statistik/user_upload/NBA_revision2.pdf) | On second halves of historical regular seasons, opening spreads picked 69.2% and a dynamic model plus spreads 69.4%. Spreads alone had lower margin MAE, 9.17 vs 9.22. Different scoring objectives can choose different winners. |
| [When Do Markets Fully Process Public Information? · 2026 preprint, table 2](https://arxiv.org/pdf/2606.07811) | A Kalshi study spanning 1,421 games in its paired pregame sample found Brier improved from 0.204 at 24 hours to 0.199 at close. This is a distinct market from sportsbook odds. [Player absence and betting lines](https://ideas.repec.org/a/eee/finlet/v13y2015icp130-136.html) also cautions against assuming an injury is still mispriced at close. |
| [Hardwood](https://github.com/roni-altshuler/nba_predictor) and [SportsDataHQ](https://sportsdatahq.com/track-record) | Self-reported comparisons favor closing prices. Hardwood reports 0.2070 market Brier vs 0.2141 for its margin model over 14,600 games. SportsDataHQ reports 0.589 market log loss vs 0.613 for its model over 4,920. Useful cross-checks, with different sources and evaluation rules. |
| [Lineup RAPM · 2026 preprint](https://arxiv.org/abs/2601.15000) and [Hoop Impact Bench](https://hoopimpactbench.org/) | Lineup estimates can borrow strength from individual players when a unit rarely plays. The impact benchmark weights players by minutes actually played, isolating rating quality. That removes a real source of pregame uncertainty. |
| [Walsh and Joshi · calibration versus accuracy](https://arxiv.org/abs/2303.06021) | Useful motivation for calibration diagnostics. Their wagering experiment covers a single season. Accuracy, precision of probabilities and realized returns answer separate questions. |

### Which headline claims survive scrutiny?

- The [2025 PLOS ONE review](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0326326) surveyed 34 papers across professional leagues. Its 98.9% headline traces to EuroLeague research, reference 53. It cannot establish a pregame NBA record.
- A [2025 Scientific Reports stacking study](https://pmc.ncbi.nlm.nih.gov/articles/PMC12357926/) used random splits. Future seasons can then inform earlier predictions. Use time-ordered folds for both base models and the model that combines them.
- A [long-sequence LSTM preprint](https://arxiv.org/pdf/2512.08591) reports 72.35% accuracy with inputs from previous games. I could not establish a matching market comparison with identical forecast times and games. Treat this as a replication candidate.
- [Uncertainty-Aware Machine Learning for NBA Forecasting](https://www.mdpi.com/2078-2489/17/1/56) reports **87.3%** accuracy for its combined model in table 6. Its simpler logistic model averages 67.9% across seasons in table 5. The [linked repository at revision d7bacd6](https://github.com/matteo6montrucchio/Dataset-Article/tree/d7bacd6442824c40b9c62b16fbf5425d37fe34a9) contains data and a README. Our script counted **zero populated home or away moneylines in the 1,319 rows labeled 2024**. Spreads and totals do exist. The paper discusses imputation for the baseline. I could not reconstruct the reported 2024 calibrated moneyline comparison or verify all feature timestamps for the combined model from those files. This limits reproducibility and does not establish the cause of the result.

### Player forecasts and simulations

| Source | What we can use | What remains unproven |
|---|---|---|
| [Dunks & Threes skill results](https://dunksandthrees.com/about/epm) | Over 2023–24 through 2025–26 the publisher reports 4.6 minutes average error vs 5.4 for season-to-date averages. Its reported improvement in points per 100 possessions was smaller at 3.8%. | Skill projections and box score means do not directly grade over probabilities. |
| [TheCapper probability record](https://thecapper.io/nba/projections/accuracy/) | At review time, 2,407 overnight forecasts matched to Pinnacle closing thresholds scored 0.251 Brier vs 0.247 for the closing price. [StatIQ](https://www.statiqsports.com/record/nba) reported a mixed picture by category, with its points MAE trailing the line. | Self-reported, evolving samples. Later prices have more information than overnight forecasts. |
| [NBA player simulator](https://github.com/pranay123-stack/nba-player-simulator) and [research note](https://github.com/pranay123-stack/nba-player-simulator/blob/main/reports/research_note.md) | On 3,690 games the author reports 8.5% lower distribution error for points and 11.7% lower for PRA after adding stochastic minutes and playing-time constraints. Shared game effects helped game margins more than individual stats. | The active list was assumed known with no historical timestamp. Several model changes were made together. The comparison is against an internal baseline. |
| [Calibrated box score forecasts](https://github.com/Nspiroff/nba-calibrated-forecasting) | Reported points CRPS fell from 3.549 for a simple Poisson to 3.337 with negative binomial regression and 3.274 with boosted quantiles. The 80% interval covered 49%, 73% and 83%, respectively. | This open experiment motivates testing dispersion and quantiles, without establishing how they compare to actual prices. |
| [LightGBM model card](https://huggingface.co/cbratkovics/nba-stat-predictor) and [XGBoost plus Monte Carlo](https://github.com/eduardo00-fv/nba-props-model) | Useful accessible baselines for player statistics. The former reports points MAE 4.764 vs 4.908 for the prior ten average. | Both condition evaluation on minutes actually played. The latter also discloses in-sample calibration. Replicate on a population defined before tip. |
| [Daily fantasy sports paper](https://link.springer.com/article/10.1007/s41060-024-00523-y) and [MacKinnon's experiments](https://www.matthewmackinnon.org/nba/research/experiments/index.html) | The paper evaluates blending across 14 models for fantasy production. The open research log documents unsuccessful experiments and changes in how bench players are counted. | Fantasy points combine stats with fixed weights. Success there can hide errors in individual categories. Repeated model selection needs a fresh test period. |

For deeper work, [stochastic substitution modeling](https://lirias.kuleuven.be/retrieve/89fc92d0-b32e-4939-91d3-48511d272788#page=53) offers a route to forecasting who enters and exits. [Cervone et al.](https://arxiv.org/abs/1408.0777) estimate possession value from tracking data, and [DeepHoops](https://arxiv.org/abs/1902.08081) evaluates individual actions. These could improve estimates of player skill. [Graph-based representations](https://arxiv.org/abs/2207.14124) can model interactions across sports, but that study's tests were in football and esports. None of those tasks directly measures NBA prop performance before tip.

## 3. The StatsEye design I would test

### Build an independent forecast and measure what it adds to prices

1. **Availability and role.** At each forecast time, estimate the probability of being available, entering the game and starting. Make alternative lineup scenarios for uncertain players. Estimate minutes conditional on role, coach, teammates, recent rotations, return from absence, rest and expected game competitiveness. Allocate 240 regulation player-minutes per team and 25 more per overtime. Simulate unexpected exits and garbage time.
2. **Player skill.** Estimate attempts, touches, potential assists, rebound chances and conversion separately when data permits. Learn how fast each changes with recent evidence. Pull small samples toward similar roles and career estimates. Use those skills as priors for regularized adjusted plus-minus, which estimates player impact while controlling for teammates and opponents. Keep usage changes separate from shooting skill.
3. **Game distribution.** Predict pace and offensive efficiency for both teams, accounting for expected lineups, opponent strength, rest, travel and venue. Benchmark with simple regularized regression and gradient-boosted trees. Estimate the two scores jointly, so their shared pace and overtime affect totals and margins. Grade win, spread and total separately.
4. **Player distributions.** Compare direct CatBoost or LightGBM threshold predictions with simulated opportunities. Test negative binomial models for overdispersed counts and binomial or beta-binomial models for makes given attempts. Score points as 2 × two-point makes + 3 × threes + free throws. Link assists to teammates' makes and rebounds to misses. Enforce monotone probabilities over increasingly high lines. Derive PRA within each simulation, preserving correlations.
5. **Market comparison.** Keep one model free of odds. Separately combine prices across books after removing each book's margin at matching thresholds. Train a conservative correction to the market's log odds using predictions made on earlier held-out dates. Compare market alone, basketball alone and combined. Use the market alone where the correction fails.
6. **Calibration.** Fit recalibration on later validation games, then freeze it before the test. Inspect errors for starters, reserves, rookies, trades, injury decisions and playoffs. For a 70% forecast, check whether similar events occur about seven times in ten. A simulator can generate millions of precise draws from incorrect assumptions, so compare every stage with simple alternatives.

**Example.** If a starting guard is questionable, first forecast the probability that he plays. Project the backup's minutes, touches and assists separately for each scenario. Average the backup's over probabilities using those scenario weights. A newly confirmed absence changes the weights, team strength and teammate roles at once. For the starter's own prop, model the chance of a void separately under the applicable settlement rules.

### What would count as beating the benchmark?

| Target | Primary test | Additional checks |
|---|---|---|
| Game winner | Log loss and Brier at the same time | Accuracy, calibration and coverage |
| Spread and total | Error in margin and total, probability of beating the quoted line | Distribution score, tail coverage, overtime and pushes |
| Player stat | Continuous ranked probability score (CRPS), which grades the whole forecast distribution | MAE, 50% and 80% interval coverage, error by expected role |
| Listed prop | Brier and log loss vs the two-sided price at the identical line | Push and void rates, alternate lines and calibration by category |
| Correlated outcomes | Joint event probabilities and a multivariate score | Pairwise dependence and consistency with team totals |

- Start with two proposed issue times, **24 hours and 30 minutes before scheduled tip**. Track the latest data actually received by each time. Compare with contemporaneous quotes and separately show the later close. If a prop does not yet exist, a stat distribution can still be issued.
- Preserve publication time, ingestion time, expected tip, provider, price, both sides, line, model version and the original forecast. Never overwrite a prediction. Use the injury report version available then, including team reports that have yet to arrive.
- Split by date with an expanding training period. Keep every row from one game together. Train the model that combines predictions only on earlier out-of-sample predictions. Keep a future evaluation period untouched after choosing the design. The seasons already inspected here are development data.
- Publish coverage, a paired uncertainty interval for the performance difference, and results both overall and by season. Preselect one primary score per test. Require a repeatable improvement on subsequent games before claiming superiority. Grade every eligible row and report any selected subset separately.
- If wagering performance later matters, use the quoted executable price and explicit settlement rules. [Sports-quant's replication](https://github.com/RasmusCodes/sports-quant) describes a false props signal caused by scoring nonparticipants incorrectly. A better probability score alone does not guarantee positive returns.

### First build and data choices

| Priority | Reference or source | Use |
|---|---|---|
| 1 | [NBA injury reports](https://www.nba.com/players/injury-report), [historical data dictionary](https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md) | Save every report version going forward. The archive retains selected historical snapshots, so test availability at each horizon. |
| 2 | [nba_api](https://github.com/swar/nba_api), [pbpstats](https://github.com/dblackrun/pbpstats), [hoopR](https://github.com/sportsdataverse/hoopR) | Team and player logs, substitutions, possession parsing and cross-checks. Validate event order, lineup totals, team changes and identifiers. |
| 3 | [The Odds API historical data](https://the-odds-api.com/historical-odds-data/) | Documents paid five-minute snapshots for additional markets including props from May 3, 2023. Check actual book and category coverage before committing. No paid access was used here. |
| 4 | [kyleskom](https://github.com/kyleskom/NBA-Machine-Learning-Sports-Betting), [NBA Games Outcome](https://github.com/johnson-lee-v0/NBA-Games-Outcome), [Hardwood](https://github.com/roni-altshuler/nba_predictor) | Reference implementations for tree models, logistic and sequence comparisons, and evaluation against the close. Their published scores were not rerun here. |

**First milestone.** Build a command-line forecast ledger and minutes model. Compare the minutes model to the prior ten and prior three averages on all players eligible at prediction time. Then test whether any gain translates into better points and PRA probabilities, especially when teammates are ruled out. Add game spreads, totals, rebounds, assists and threes to the same evaluation. Test a full possession simulator or sequence model only once it has a credible baseline to beat.

**Scaling beyond basketball.** Share event and participant IDs, data snapshots, timestamps, model training, distributions, quote matching, settlement and scoring. Keep the rules for opportunity and scoring in sport-specific modules. Basketball allocates possessions and minutes, baseball plate appearances and innings, soccer minutes and goals including the possibility of a draw. A common interface lets us compare different models without imposing basketball assumptions on every sport.

## Reproducing the research

From the repository root, use a temporary environment with Python and DuckDB. The benchmark downloads public inputs into a temporary directory and removes them on exit. It requires internet access and uses no credentials.

```sh
python3 -m venv /tmp/statseye-benchmark
/tmp/statseye-benchmark/bin/python -m pip install duckdb==1.4.5
/tmp/statseye-benchmark/bin/python research/bench.py
```

[Source checksums](sources.sha256) identify the input bytes used for [this run](results.txt). The NBA archive updates in place, especially the current season. The script warns if files change. The props and paper data are pinned to revisions. Only aggregates and code are included. Check data redistribution and production-use rights separately before launching a service.
