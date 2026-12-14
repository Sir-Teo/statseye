# W17 · How much does the opposing rotation matter?

December 14, 2026 · [Initial plan](plan.md) · [Player scores](players.json) · [Market replay](market.json) · [Prospective protocol](pilot.md)

**The opponent's projected rotation explains most of a small gain in player forecasts.** Adding possession ratings to [W13](../dispersion/README.md) reduced average ranked probability score (RPS) by 0.1124% across 51,195 appearances in 2,432 games. The model passed the historical player test. Keep it in a local forward comparison. Game winners got slightly worse and the execution tests leave a profitable edge unproven.

## What was knowable at each prediction

1. Start with [Ramiro Bentes' NBA possession archive](https://github.com/ramirobentes/nba_data) for regular seasons ending 2022 through partial 2027. [Six pinned files](sources.json) contain 1,300,332 possessions in 6,505 games. Check keys, teams, both five-player lineups against box rosters, periods and both scores. The [audit](design.json) admits 5,324 games with exact scores and 1,063,975 possessions. Another 1,173 games qualify only when allowing up to three points of combined absolute score error. Three games fail lineup checks and five miss the wider score tolerance. Missing event text contributes no tagged attempts or turnovers. The points and possession still count.
2. These checks govern **subsequent training**. Forecasts at 30 minutes before tip use the previous roster model, including candidates who later sat. Weight each candidate by expected minutes from appearance probability and conditional minutes, normalized to five on court. There is no access to that game's eventual rotation. Grade conditional player distributions only on positive minutes. Keep all 2,460 games for the main game test.
3. Release historical box scores and possessions 12 hours after tip. Original receipt times are unavailable. Each Monday UTC update [offensive and defensive ratings](fit.py) from released games with a one-year half-life and a ridge penalty equivalent to 3,000 possessions. Estimate scoring, turnovers, field goal attempts and three-point attempts. Defense measures what opponents produce. Track pace over ten released games, adjusting for overtime. Grouping identical lineups within games reduces the two audit samples to 338,661 rows of counts and sums.
4. The [weekly correction](players.py) retains W13's pregame features, including previous forecast errors. Add eight effects each for the player, the rest of the projected team and the projected opponent, plus both teams' pace. Every fit uses only released appearances. The 48-hour sensitivity delays the new ratings and pace updates while retaining W13's calendar.
5. At January 12, 2026 UTC, changing future and pending inputs left [125,784 earlier rating rows](ratings.json) unchanged, including six pending games. Changing unavailable outcomes and later features at the final adjustment left all 90,300 prior candidates unchanged, including 178 pending. Each statistic changed for 30,028 later candidates. These checks cover the new stages with upstream inputs fixed. The archive may contain later corrections.

## Where the gain came from

Percentage reductions below give equal weight to each stat's relative RPS change. Positive means better. RPS measures the whole distribution by summing squared probability errors across integer thresholds.

| Sample | Appearances | Full W17 improvement over W13 |
| --- | ---: | ---: |
| 2024–25 | 25,420 | 0.0828% |
| 2025–26 | 25,775 | 0.1418% |
| Combined | 51,195 | **0.1124%** |
| Availability changes within those seasons | 10,950 | 0.0877% |
| Partial 2026–27 | 7,328 | 0.0528% |

With 4,000 paired week resamples within seasons and adjustment for five variants, the simultaneous 95% interval for the main improvement is 0.0724% to 0.1563%. The point estimate clears the planned 0.1% hurdle. The lower bound falls below it. The partial season and availability-change intervals include zero. These seasons have been used for earlier development.

All five stats improved in the two full seasons. Reductions were 0.0633% for points, 0.1513% for rebounds, 0.1108% for assists, 0.1101% for made threes and 0.1266% for points plus rebounds plus assists. Delaying updates gave 0.1083% overall and relaxing the score audit gave 0.1154%. Pace alone gave 0.0211% and scoring ratings alone gave 0.0705%.

The [follow-up comparisons](isolation.md) were chosen after inspecting the primary result. [Opponent effects alone](isolation.json) improved RPS by 0.1047%. Individual effects alone worsened it by 0.0037% and teammates alone worsened it by 0.0039%. The full gain fell to 0.0686% with possession updates restricted to prior seasons and 0.0434% when the final regression also used prior seasons only, compared with W13 on that same regression clock. Pregame features continued to evolve.

Could a cheaper [team average](team.md) do the same job? The [last 30 released opponent games](team.json) gave 0.0616% improvement. Weighting the opposing players by projected minutes improved a further 0.0431% relative to this simpler opponent model, with a simultaneous interval of 0.0255% to 0.0614%.

## What happened at actual lines

On [game outcomes](games.json), winner Brier rose from 0.199536 to 0.199593 on the W15 price-based forecast and from 0.201466 to 0.201847 on the sports forecast. Lower is better. Total points MAE moved from 14.709 to 14.694. On [1,393 tight winner lines](winners.json) W17 scored 0.192834 against the contemporaneous midpoint's 0.192534.

The [player comparison](market.json) keeps the two W13 archives, their different selection rules and their separate expanding price corrections. It checks W13 probabilities to 1e−10 before scoring. Of 6,466 decisions over 22 weeks, 6,418 had appearances. The other 48 retain settlement payouts in the cost test.

| Brier at one-cent player lines | Earlier 1,209 | Recent 5,209 | Combined |
| --- | ---: | ---: | ---: |
| Same-time midpoint | 0.243460 | 0.239168 | 0.239976 |
| W13 with prices | 0.242798 | 0.238601 | 0.239392 |
| W17 with prices | 0.242825 | 0.238550 | 0.239355 |

Without prices, W13 scored 0.241926 and W17 scored 0.241958. Better scores over entire distributions did not carry over to this subset of thresholds. For W17 with prices minus midpoint, simultaneous 95% intervals included zero under both game resampling (−0.001417 to +0.000167) and week resampling (−0.001045 to +0.000080).

The [simulator](../edge/execution.py) uses one contract, an assumed fee of 0.07 × price × (1 − price), debit rounded upward and at least one cent of expected surplus. Fix side and ask limit at decision time. Match a recorded quote within that limit at the exact delay. The table reports simulated total dollars after fees for 905 signals with whole-cent debit rounding. Each cell shows net and matched count.

| Observation requirement | 1 minute | 3 minutes | 5 minutes |
| --- | ---: | ---: | ---: |
| Delayed quote | +$7.21 (558) | −$1.24 (465) | +$1.15 (442) |
| Also require positive bar volume | −$1.35 (100) | −$5.23 (87) | −$0.77 (93) |
| Same contracts matched at all three delays | −$6.84 (216) | −$6.77 (216) | −$6.57 (216) |

Rounding to $0.0001 produced 1,135 signals and quote-based net of +$8.39, +$2.42 and +$1.46 respectively. Requiring volume changed those to −$0.50, −$3.81 and +$1.75. Volume does not establish that a specific order could have filled. The common sample uses future observations for diagnosis only. Never add these overlapping scenarios.

## Local forward test and reproduction

The [December 14 protocol](pilot.md) freezes ratings and model parameters at midnight UTC. The latest archived outcome release used was December 11 at 15:30 UTC. The [export](export.json) checks 49,935 distributions and 607 player ratings. [Six archived handoffs](check.json) check 179 candidates with simulated zero transfer delay and no inserts into the prospective ledger.

The recorder reads existing E1 and W11 decisions and writes only its own local trial. It compares W13, full W17 and the exploratory opposing rotation variant, with no prices or confirmed starters in the forecasts. Read `.data/possessions/status.json` for the heartbeat and `.data/possessions/grade.json` for missed, pending, invalid and graded games. The append-only decisions live in `.data/possessions/dec14.sqlite`. Grading waits for both 12 hours after tip and receipt of the box score. The local login session must remain awake with upstream workers active through grading. The recorder ends December 15 at 2 p.m. Eastern. No orders are submitted.

Run from the project root in the configured research environment. The replay requires the pinned NBA archive, earlier W13–W15 artifacts, both historical price archives, and local recorded snapshots for the handoff test. This is a research reproduction on those vintages. A new checkout alone cannot recreate prior local receipts.

```sh
source .data/arena-env/bin/activate
# Only when the six files are absent and the pinned versions are still published
python -m research.possessions.data --download
# Offline CPU replay checks all ten JSON reports
bash research/possessions/replay.sh
python -m pytest -q research/test_possessions.py
# Check frozen model identity without starting another recorder
python -m research.possessions.pilot
```

A changed upstream file fails its hash check. Model arrays, raw archives, receipt databases and machine-specific logs stay under the ignored `.data` directory.
