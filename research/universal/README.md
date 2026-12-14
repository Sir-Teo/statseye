# W20–25 · Transfer across sports and NBA player forecasts

December 14, 2026 · [API and CLI](../../docs/online.md) · [Team outcomes](bench.json) · [Adaptive ratings](adaptive.json) · [Tennis](tennis.json) · [NBA score audit](props.json) · [Count smoothing](tails.json) · [Quoted lines](lines.json)

**Keep the shared runner. Keep the existing live NBA forecasts unchanged.** In historical replay, adaptive ratings reduced average log loss against a fixed rating in all nine competitions. They still trailed the closing benchmarks. A separate correction fixed zero probabilities in NBA player forecasts and improved exact-count log loss. It slightly worsened the point estimate on actual quoted contracts.

## W20–22 · How much history should a rating remember?

We ran 33,742 events across four sports, including warm-up, and scored 14,590. Each competition has separate state. Forecasts are issued 30 minutes before scheduled start. Results and previous market expectations enter training together 12 hours after start, or at the reported tennis duration if later. Historical timestamps are reconstructed. Current closing prices are withheld from the models and used for comparison and retrospective subsets.

* [W20](plan.md) compares venue, score updates, updates from previous market expectations and a filter with evolving uncertainty. The filter slightly improved on the fixed historical-price model in the NFL and trailed in NBA and pooled soccer.
* [W21](adaptive.md) compares 15 combinations of update speed and retention across seasons. It gives greater weight to models that predicted **previous** market-implied margins accurately. Squared error has a half-life of 500 released results. The reference updates each competitor by 20% of the error in expected margin and keeps half its rating between seasons. Missing market history triggers a 6% update from actual scores. Equal weights, weights based on outcome log loss and an adjustment for the last forecast error are included as controls.
* [W22](tennis.md) uses the same adaptive rule on individual players. We assign sides by hashing the match and player IDs because the source lists winners first. Reversing every pairing changed the corresponding player's probability by at most 1.45 × 10⁻¹⁵. Walkovers receive no feedback. We exclude 21 ATP and 22 WTA walkovers from evaluation and include 65 and 75 retirements respectively. The reports also show completed matches separately.

All figures below are natural log loss. Lower is better. The change and simultaneous 95% interval compare adaptive to fixed, using 4,000 paired resamples of weeks within competition and season. Adjustment covers the alternatives within each summary. It does not cover the entire research history. Draws are their own outcome, so a three-class loss should only be compared within its row.

| Competition | Scored | Scores only | Fixed | Adaptive | Change and interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| NBA | 2,460 | .599825 | .595162 | .594895 | −.000267 [−.000828, +.000342] |
| NFL | 1,359 | .662787 | .659941 | .658028 | −.001913 [−.004768, +.001128] |
| Five soccer leagues | 5,256 | .996282 | .979975 | .976420 | −.003555 [−.005180, −.002071] |
| ATP | 2,810 | .647923 | .624065 | .620485 | −.003580 [−.008217, +.001631] |
| WTA | 2,705 | .637384 | .617284 | .609623 | −.007661 [−.012079, −.003216] |

Germany, England, France, Italy and Spain saw changes of −.005662, −.004786, −.002805, −.002501 and −.002283 respectively. Both planned transfer tests required improvement with uncertainty accounted for in every sport or tour. Neither passed. An extra 48 hours of delay raised NBA loss to .597433 and WTA loss to .615374. Perturbing unreleased feedback preserved all 26,440 earlier forecast IDs in W21 and W22, including 28 pending outcomes, and changed 7,283 later forecasts. This checks information flow within replay. It cannot validate a vendor's publication times.

### How far from prices?

The NBA and NFL comparisons use Gaussian probabilities inferred from archived spreads with noise scales of 13 and 14 points. The soccer reference uses normalized reciprocal closing three-way odds. The respective reference losses were .575476, .631281 and .963838. On near-even games where the home and away closing probabilities differed by at most 20 percentage points, adaptive minus fixed was +.000111 NBA, +.002251 NFL and −.001387 soccer. This subset measures competitiveness of the matchup. Bid-ask width is a separate quantity.

| Matches with both prices | N | Adaptive | Opening | 90% opening + 10% adaptive | Closing |
| --- | ---: | ---: | ---: | ---: | ---: |
| ATP | 2,804 | .620416 | .592929 | .593670 | .588432 |
| WTA | 2,699 | .609944 | .585093 | .585633 | .573476 |

The blend worsened the opening probability on both tours. Adaptive also trailed fixed on the 40–60% closing subsets. No timestamped executable quotes enter these game comparisons.

## W23–24 · Audit the NBA player distributions

The [shared scorer](props.py) checked the frozen [W17](../possessions/README.md) and [W19](../matchups/README.md) distributions for points, rebounds, assists, made threes and combined points, rebounds and assists. We issued five questions for every candidate across 46,640 player-games. At result release we withdrew 67,685 questions for nonappearances and graded 165,515. All 20 season × model × stat mean ranked probability scores (RPS) agreed with the original reports to within 3.65 × 10⁻¹⁴. This verifies scoring of immutable forecasts. It does not independently reproduce their training.

**Each model assigned zero probability to 33 observed counts.** These included zeroes and unusually high counts within the supported range. Raw log loss is infinite. The scorer flags this explicitly. The [W24 experiment](tails.md) uses W19 mixed with one part per million of uniform probability as the finite log loss baseline. Every challenger gets that same minimum protection. We compare geometric, negative-binomial with a Poisson limit, and neighboring-bin smoothing. The adaptive version weights 16 choices separately per stat using only released losses. All smoothing is confined to each declared support. An overflow category is needed for unbounded production targets.

| Sample | Appearances | Change in log loss vs finite baseline | Relative RPS change vs W19 | Central Brier change vs W19 |
| --- | ---: | ---: | ---: | ---: |
| 2025–26 | 25,775 | −.003528 [−.004552, −.002574] | −.00532% | −.0000238 |
| Partial 2026–27 | 7,328 | −.004821 [−.006798, −.002264] | −.00381% | +.0000064 |

The central split is the integer threshold nearest 50% under W19. Exact-count log loss improved on all five stats in both samples, most for the combined count. Adding 48 hours to the feedback delay retained average gains of .003408 and .004817. Changing unreleased expert losses preserved all 16,612 earlier weight vectors per stat, including 178 pending player rows. The correction passed the planned log loss and deterioration limits on the other metrics. The partial season covers only eight weeks. We designed this test after inspecting the zeros, so forward validation matters.

## W25 · What happened at one-cent bid-ask spreads?

The [quote replay](lines.md) retained the [previous contracts, settlement and pricing rules](../possessions/README.md#what-happened-at-actual-lines). It verified the original W17 probabilities and W19 scores. On 6,418 graded lines the midpoint Brier score was .239976. With market adjustment W17 scored .239355, W19 .239375 and W24 .239386. The change from W19 was +.000011. Standalone W24 also trailed W19 by .000009. The simultaneous 95% interval for W24 with prices minus midpoint was [−.001453, +.000277] by game and [−.001067, +.000211] by week. Both include zero.

The settlement test includes 48 additional nonparticipation outcomes. It fixes side and limit at decision time, requires one cent of expected surplus and simulates one contract per signal. The assumed fee is 0.07 × price × (1 − price) with whole-cent debit rounding in this table. Each column replays the same 1,101 signals under a different delay. Never add these columns together.

| Simulated net | 1 minute | 3 minutes | 5 minutes |
| --- | ---: | ---: | ---: |
| End of observed minute | +$16.61 | −$2.45 | +$2.75 |
| Worst observed quote in minute | +$20.82 | −$5.45 | +$1.34 |

Different quote rules change which signals could fill. A worse quoted price can remove a losing fill. All six simultaneous intervals include losses under both game and week resampling. The [full report](lines.json) includes the alternative rounding convention, missing-quote scenarios and paired changes from W19. The market criterion failed. This is simulated execution using previously studied archives, with no verified fills or new prospective evidence.

## Data and reproduction

* [NBA archive](https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md) with [local pins](../../src/statseye/nba.sha256). Seasons ending 2022–26, evaluating 2025–26 end years. Only regular-season games enter W20–21.
* [nflverse schedules](https://nflreadr.nflverse.com/articles/dictionary_schedules.html) with [local pin](../trials.sha256). Regular seasons 2012–25, evaluating 2021–25 including four ties.
* [Football-Data](https://football-data.co.uk/downloadm.php) with [35 pinned files](../soccer.sha256). Top leagues from 2019–20 through 2025–26, evaluating the last three seasons including 1,346 draws. Assume UK local times.
* [ATP & WTA Matches with Odds by minmaxxxer](https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds/tree/df8e02c8d56a4fbe05e025870b824d1623bc778d), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), [checksums](tour.json). Warm up on 2025 and evaluate 2026. We reordered participants, derived margins, assigned feedback clocks and summarized results. Raw files stay in the local cache.

For W20–22, install the development environment from the [project guide](../../README.md#start-with-the-nba) and import the five NBA seasons. From the repository root, restore missing inputs and run the checks below. The download commands contact the named sources. Changed archives fail checksum validation.

```sh
source .venv/bin/activate
mkdir -p .data
if [ ! -f .data/nfl.csv ]; then
  curl -fL https://raw.githubusercontent.com/nflverse/nfldata/02e2990f15c75345801e7640fffc857a3363799b/data/games.csv -o .data/nfl.csv
fi
python -m research.universal.fetch
python -m research.universal.tour
bash research/universal/replay.sh
```

The optional NBA steps require the original [W19 replay files](../matchups/README.md#reproduction), including the older price archives and research environment. A fresh install of the core package alone lacks these inputs. In the configured workspace run the following commands.

```sh
source .data/arena-env/bin/activate
bash research/universal/replay.sh --props
python -m pytest -q tests/test_online.py research/test_universal.py
```

The offline script writes to the ignored `.data/universal` directory and checks each generated JSON file byte for byte. No GPU or live feed is involved. Numerical libraries and platforms can affect last-bit agreement. The [generic runner](../../src/statseye/online.py) consumes game forecasts in W20–22 and verifies frozen count scores in W23. W24–25 use the vectorized NBA research path for smoothing, uncertainty and execution.
