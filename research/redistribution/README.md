# W11 · Who picks up a missing teammate's minutes and shots?

December 13, 2026 · [Protocol](plan.md) · [Estimation choices](design.md) · [Inputs](features.json) · [Training windows](fit.json) · [Player scores](scores.json) · [Market tests](market.json)

**Earlier teammate combinations improved player forecasts. The pricing experiment still failed the consistency test.** Across 51,195 appearances, the new model reduced average distribution error by 0.426% against W4. In a separate replay of 5,209 tight lines, the price-adjusted forecast slightly trailed the existing W4 price correction. The three-minute execution scenario lost money under both fee assumptions.

## What the model learns

A player may have gained minutes in past games when a particular teammate sat. For each player we estimate how their minutes, shots and other production varied with each teammate's presence and minutes, restricting the history to earlier games the player entered. We shrink effects with little history. We then project changes using [W9 appearance probabilities](../participation/README.md) and [W4 minutes if active](../rotation/README.md). This is an association. Coaching decisions, schedule, team changes and other injuries can affect both players.

The experiment covers 6,505 archived games with results. We used past box scores for role histories, the original pregame roster candidates and archived reports available 30 minutes before tip. For each team we retained its last 30 released games in the season. Players with no recent team profile can be missing. The model uses the team budget as an input and does not force minutes to sum to 240.

* Use the season ending 2022 for the underlying W9 training history. Starting in the season ending 2023, record pregame predictions and release outcomes at tip plus 12 hours. At each Monday UTC boundary update a regularized regression using earlier released forecast errors. The 155,812 candidate rows include players who sat. Only positive-minute cases train the conditional correction.
* Compare W4 with weekly corrections using individual features, then team depth and expected production, then player-specific teammate responses. Repeat the full design using the previous fixed participation rule. All methods use the same candidates. The annual count distribution calibration uses earlier seasons and W4 forecasts before the corrections begin.
* Evaluate marginal distributions of points, rebounds, assists, made threes and points + rebounds + assists (PRA). The ranked probability score sums squared probability errors across integer thresholds. Average the relative change for each statistic with equal weights. Negative changes indicate improvement.
* Resample 4,000 paired weeks within seasons. Simultaneous intervals adjust for alternatives within the named comparison. These seasons influenced earlier research. The intervals cannot account for every past experiment.

## Player accuracy

| Relative score change vs W4 | Individual | Add team depth | Add teammate pairs | Pairs with older rule |
| --- | ---: | ---: | ---: | ---: |
| 2024–25 | −0.054% | −0.283% | −0.385% | −0.244% |
| 2025–26 | −0.103% | −0.359% | −0.467% | −0.126% |
| Both complete seasons | −0.079% | −0.322% | **−0.426%** | −0.185% |
| Partial 2026–27 | −0.276% | −0.434% | −0.457% | −0.333% |
| Teammate news, complete seasons | −0.059% | −0.314% | −0.446% | −0.329% |

The full model passed the 0.1% improvement screen. Its simultaneous interval for the primary reduction was 0.333% to 0.530%. It reduced error by another 0.105% against the team model, with a simultaneous interval of 0.063% to 0.159%. The later partial season contained 7,328 appearances and reused the historical source. The complete-season changes by statistic were −0.504% for points, −0.311% for rebounds, −0.497% for assists, −0.125% for threes and −0.694% for PRA.

The teammate-news subset contains 10,950 appearances across 954 games. A player's own status remained unchanged, and other expected missing minutes shifted by at least ten between T−90 and T−30 under fixed injury weights. These include first listings. Separately, the pair model improved by 0.441% in 7,517 cases with more missing minutes and by 0.456% in 3,433 cases with teammates returning.

| Mean absolute error among participants | Anchor | Individual | Team | Pairs |
| --- | ---: | ---: | ---: | ---: |
| Minutes | 4.543 | 4.524 | 4.495 | **4.476** |
| Points | 4.458 | 4.442 | 4.433 | **4.427** |
| Shot attempts | 2.706 | 2.645 | 2.628 | **2.620** |
| Offensive opportunities | 3.154 | 3.080 | 3.053 | **3.043** |
| Share of team opportunities, percentage points | 2.769 | 2.702 | 2.675 | **2.666** |

W4 supplies the minutes and points anchors. For the new volume targets the anchor multiplies W4 minutes by a shrunk historical rate. An offensive opportunity here is a shot attempt, plus 0.44 times free-throw attempts, plus turnovers. Share uses the sum over players for the game. This differs from official usage percentage. Using identical W9 appearance probabilities and counting missed games as zero, minutes MAE fell from 4.081 to 4.026, attempts from 2.162 to 2.096 and opportunities from 2.554 to 2.469.

### Which teammate matters?

In the [additional checks](controls.md), replacing current role changes with recent historical roles increased error 0.004% versus the team model. Scrambling current deviations across the other teammates while preserving their totals increased error 0.010%. The actual assignments reduced error 0.105%. Compared directly with the shuffled control, the real pair model improved by 0.115%, with a simultaneous interval of 0.068% to 0.171%. In the partial season the gain was only 0.022% and its interval included zero. A single fixed shuffle is a diagnostic. See [control results](controls.json).

## Tight prop markets

We matched W4's historical panel of 160 games across four weeks. The 5,209 conditional scores exclude nonparticipants. The 5,253 simulated decisions include those contracts and their settlements. We preserved the original modeled fee, same-side limit, delayed quote and missing-price rules. A matching quote does not establish executable volume.

| Forecast | Brier score |
| --- | ---: |
| Midpoint | 0.239168 |
| W4 independent | 0.241874 |
| W11 independent | 0.241773 |
| W4 price correction | 0.238628 |
| W11 price correction | 0.238647 |

W11's price correction added the new player estimate to the existing model of midpoint disagreement, other thresholds, revisions and recent player-stat errors. Its paired Brier change against midpoint was −0.000521, game-resampled 95% interval −0.001187 to +0.000135. Against the old correction the change was +0.000019, interval −0.000169 to +0.000210. On the 1,106 lines with teammate news it scored 0.239484 against a midpoint of 0.239315.

| Simulated net, one contract per matched signal | 1 minute | 3 minutes | 5 minutes |
| --- | ---: | ---: | ---: |
| W4, whole-cent rounding | +$10.03 | −$0.71 | +$0.82 |
| W11, whole-cent rounding | +$2.19 | −$6.31 | +$2.88 |
| W11, finer rounding | +$6.15 | −$0.72 | +$4.08 |
| W11, whole cents, teammate news only | −$1.94 | −$4.46 | +$0.64 |

The three delays are alternative scenarios and overlap. W11 matched 343, 262 and 264 quotes respectively with whole-cent rounding. Every W11 interval for net per contract crossed zero. Keep the existing market trials unchanged.

## Prospective check

The [one-slate test](pilot.md) covers December 14 Eastern. It reads the W10 and E1 ledgers and writes separate paired W4 and W11 forecasts to `.data/redistribution/dec14.sqlite` before the 30-minute deadline. The trial evaluates distributions, minutes and offensive opportunities, plus independent forecasts against eligible quotes. It sends no orders. The frozen W4 player state can lag recent results. Live box minutes are whole minutes. Turnovers come from the matching local response after verifying its hash and re-parsing the stored result. Disagreement excludes the case and is logged.

The [export](export.json) reproduced 9,987 historical projections and 36,640 marginal scores. The [retrospective integration check](check.json) used 13 local boxes and six December 13 snapshots with 179 candidates and 354 prior prop forecasts. It produced no prospective entries.

The worker runs in the current macOS login session through December 15 at 2 p.m. Eastern. It needs the awake computer, collector, E1 and W10. Inspect `.data/redistribution/status.json`, `.data/redistribution/grade.json` and `.data/redistribution/pilot.err`. Verify the process with `launchctl print gui/$(id -u)/local.statseye.redistribution.20261214`. To stop it early use `launchctl bootout gui/$(id -u)/local.statseye.redistribution.20261214`.

## Reproduce

Use the W10 environment, W4 and W9 artifacts, and original local source cache. The single-thread replay checks seven reports byte for byte and never writes a prospective prediction.

```sh
source .data/arena-env/bin/activate
bash research/redistribution/replay.sh
python -m pytest -q research
```
