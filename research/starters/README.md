# W49–54 · Pregame starter probabilities under incomplete information

December 14, 2026 · [Roster API and injury scenarios](../../docs/roster.md) · [Initial plan](plan.md) · [Replay](replay.sh)

**Keep the playing-time model's participation estimate and adjust conditional starting chances.** On 73,525 player forecasts, the calibrated version lowered starter Brier error by 1.47% and log loss by 2.83% against [W12](../stints/README.md). It removed inconsistent probabilities. The improvement in count forecasts was very small. We did not find reliable profitability on one-cent contracts.

## W49 · Were the starters available in time?

[Replay](audit.py) · [Receipt results](receipt.json)

We read the 629 [NBA daily lineup](https://www.nba.com/players/todays-lineups) responses saved December 13, 2026. There were 153 distinct payloads. The parser at collection time rejected 142 responses. The current parser recovered all of them. Some players have a position-bearing projection and a separate roster row. A confirmed active roster entry does not confirm a projected starting position. An explicit inactive designation takes precedence. Ambiguous duplicates still fail.

We used the recorded poll completion as a conservative readiness time, imposed a 150-second receipt freshness test and checked the ordered team identities. The table counts teams with a complete five from the latest eligible response at each deadline. Outcomes came from verified ESPN final box scores. No historical decision was replaced.

| Minutes to scheduled tip | Accepted at the time | Reparsed | Status | Correct fives after reparse | Correct players |
| ---: | ---: | ---: | --- | ---: | ---: |
| 90 | 8 | 12 | Projected | 8/12 | 55/60 |
| 60 | 10 | 12 | Projected | 10/12 | 57/60 |
| 45 | 2 | 11 | Projected | 10/11 | 53/55 |
| 30 | 2 | 12 | Projected | 10/12 | 57/60 |
| 20 | 10 | 12 | Confirmed | 12/12 | 60/60 |
| 15, 10 and 5 | 10 | 12 | Confirmed | 12/12 | 60/60 |

First confirmations on this slate arrived 20.9 to 27.1 minutes before scheduled tip. This single day cannot establish a league-wide release schedule. Parsing cannot recover information from an HTTP error with no payload.

## W50 · Can a player start without playing?

[Models](roles.py) · [Results](roles.json)

W12 adjusted starter chances to account for five slots while keeping W9 participation separate. Across 2,432 games, 10,227 adjusted starter probabilities exceeded the original chances of appearing. The difference exceeded one percentage point for 792 candidates. The maximum was 23.24 percentage points.

* Joint conditioning of all three player states exactly reproduced W12 starting probabilities. Its revised play forecasts worsened participation Brier from .070522 to .070694, paired change +.000172 [+.000065, +.000300].
* Fixed participation gives every player on a team the same shift to conditional starter log odds. It preserves appearance estimates and fills five positions in expectation, including five anonymous players with two percent prior probability each.
* The calibrated version first fits a regularized logistic adjustment on older, released forecasts for players with positive minutes. Inputs include original logits, the W12 shift, playing probability, prior starts, role changes and teammate availability. Training for the first test season used 25,504 appearances. We refit annually. Changing 33,103 unreleased starter flags left all earlier calibration outputs unchanged and moved 9,987 later predictions.

| Starter probabilities | Brier | Binary log loss | Ten-bin calibration gap |
| --- | ---: | ---: | ---: |
| Independent | .042210 | .146208 | .00326 |
| W12 / joint | .041275 | .146958 | .01342 |
| Fixed | .040880 | .142942 | .00440 |
| Calibrated | .040669 | .142800 | .00556 |

The calibrated Brier change was −.000606 [−.000884, −.000354] and log loss changed by −.004158 [−.006073, −.002543]. Brier improved in both full seasons and partial 2026–27. Fixed participation alone gave the best three-state log loss at .34534 versus .34540 calibrated and .34939 joint.

## W51–52 · Did better role estimates help player props?

[Count replay](counts.py) · [Scores](counts.json) · [Market plan](market.md) · [Market replay](market.py) · [Results](market.json)

We reproduced the W12 weekly adjustments and all its archived distribution scores. The calibrated revision reduced unconditional minutes MAE from 3.99579 to 3.99505 minutes, a difference of about 0.045 seconds per candidate. On 51,195 appearances the mean relative change in ranked probability score across points, rebounds, assists, threes and their points + rebounds + assists total was −0.00329% [−0.00655%, −0.00023%]. The gain was small in every stat. The fixed version changed this score by −0.00164% [−0.00576%, +0.00227%].

Across the same 6,418 graded one-cent prop quotes as W13, Brier was .239976 at midpoint, .242195 for independent calibrated forecasts, .239509 after the existing W12 price correction, .239501 after the fixed revision and .239504 after the calibrated revision with the same correction. The W13 full model still had the lowest point estimate at .239392. The calibrated change against midpoint was −.000472 [−.000949, +.000239].

The execution replay uses all 6,466 opportunities across 630 games, including actual contract settlements for nonparticipants. Hold the original side and limit and select one contract per qualifying signal at an estimated surplus of at least one cent. Charge the observed delayed ask and [W14 fees](../visibility/README.md) with whole-cent debit rounding. Each column uses a different delay. The rows are overlapping diagnostics. Values are total simulated dollars for the calibrated revision.

| Execution observation | 1 min | 3 min | 5 min |
| --- | ---: | ---: | ---: |
| Exact delayed ask within limit | +4.19 | +5.85 | +0.73 |
| Plus reported volume | −1.40 | −2.20 | +3.17 |
| Contracts matching at all delays | −5.59 | −5.57 | −5.39 |

The last row uses future availability as a diagnostic. Historical bars cannot verify fills. These results provide no basis for assuming persistent net profit.

## W53 · December 14 local paper comparison

[Protocol](pilot.md) · [Calibration export](export.json) · [Integration check](check.json) · [Worker](pilot.py) · [Grading](grade.py) · [Injury archive](injuries.py)

The local worker reads W11 and compares four starting forecasts in the 180-second window ending 30 minutes before each scheduled tip. It checks the upstream snapshot and both completion clocks. It keeps a separate append-only decision ledger. No backfills. The last valid issue in the window is graded after the result arrives and at least 12 hours after scheduled tip. We recompute every version in the window before scoring. The partial-season export reproduced 9,987 historical probabilities with the portable calibration. We refit without the teammate-change flag because the live output omits it. A six-game integration replay verified all 179 prior W12 probabilities. Two actual starters were outside the candidate list.

A complete projected five triples conditional starter odds for listed players before reconciliation. Confirmed lineups supply hard starter assignments. Missing or stale data falls back to the calibrated branch. The [ESPN injury snapshot](https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries) is collected independently every ten minutes until the last scheduled tip at launch. Conflicting status fields stay separate. Injury snapshots are excluded from predictions in this trial.

The worker requires an awake Mac, the current login session and live W11 decisions. It stops December 15 at 14:00 Eastern. Check `launchctl print gui/$(id -u)/local.statseye.starters.20261214` and `.data/starters/{status,grade,injuries}.json`. The append-only database is `.data/starters/dec14.sqlite`. Raw injuries and their receipt log are in `.data/starters/injuries/`. To stop early use `launchctl bootout gui/$(id -u)/local.statseye.starters.20261214`.

## W54 · How many starters are missing?

[Plan](outside.md) · [Estimator](outside.py) · [Results](outside.json)

W50 calibrated assigned 413.2 expected starts to anonymous players across 4,860 team-games with profiles. There were only 127 actual unlisted starters. Refitting the historical rate each season predicted 94. A regularized Poisson model using pregame roster depth and recent participation predicted 106.7. Team-level mean squared error fell from .03100 to .02740 [change −.00451, −.00264]. Starter log loss improved from .142800 to .142299. The Brier change was −.000015 [−.000043, +.000013] and partial 2026–27 moved slightly in the wrong direction. This exploratory model remains outside W53.

## Reproduction

Run `sh research/starters/replay.sh` in the project's research environment from the repository root with the pinned W11–14 caches, raw December 13 receipts, E1 decisions and the live ledger present. It runs offline, checks seven saved reports and never starts a worker. The synthetic tests in `tests/test_roster.py` and `research/test_starters.py` require no historical archives.

W50, W51 and W54 resample whole UTC weeks within each season. W52 resamples weeks within archive. Each uses 10,000 paired draws with Bonferroni adjustment over six, four, six and four comparisons respectively. The historical windows are reused. Intervals describe each study's family and exclude selection across the broader research program. The main seasons end in 2025 and 2026. Partial 2027 is reported separately.
