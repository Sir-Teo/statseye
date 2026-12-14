# W8 · Do player prop prices react late to injury reports?

December 13, 2026 · [Event selection](plan.md) · [Models and scoring](estimators.md) · [Coverage checks](coverage.md) · [Results](results.json) · [Sensitivity](sensitivity.json)

## Reconstruction

We compared consecutive archived NBA availability reports on the [W1 schedule](../walkforward/README.md) from 15 to 90 minutes before tip. A change must involve a player already listed on the same team. We combined changes on each team at each timestamp, then multiplied the change in estimated absence probability by minutes per team game over that team's last ten released games. The existing mapping uses 100% for Out, 85% for Doubtful, 50% for Questionable, 10% for Probable and zero for Available. These are modeling assumptions. The timestamp marks the archived report. News can circulate earlier and a live system can receive the report later.

There were 1,779 team updates involving previously listed players. Of 1,045 with at least five expected minutes added or removed, 241 lacked an eligible contract under the selection rules. The remaining 804 include 599 from 2025–26 and 205 from the partial current season. Each observation corresponds to one teammate, stat, strike and report. A player can appear in more than one revision.

* The common comparison has 1,375 points observations. We chose up to two eligible teammates with the highest prior ten-appearance points averages. Each needed at least ten minutes per recent team game, no change in their own listing and no current Out or Doubtful status.
* The expanded 2026–27 comparison has 4,953 observations across all eligible teammates and five stats. It includes 410 of the common observations. Do not add these samples. The earlier exchange archive had fewer products and required individual requests.
* We matched games, teams and players before retrieving price histories. A contract had to open at least 11 minutes before the report. The chosen strike was closest to the player's previous ten-appearance average. Selection was independent of eventual participation, prices and volume. See [selection](selection.json) and [quote hashes](archive.json).

The archived game profiles supply past performance only. We verified no intervening result release at any relevant report time relative to the original T−30 feature snapshot. We independently rebuilt teammate scoring averages from released boxes, verified every role's historical minutes and replaced all report-dependent features twice. In 653 cases where a revision landed at T−30 the new vector matched the original features. The [D1 distribution models](projection.json) were trained before the corresponding seasons. Both probabilities are conditional on playing. We used the revised roster as a scenario with the same game context. This does not identify the causal effect of a player's absence.

## Evaluation rules

Forecasting uses the first eligible report per ticker. Price eligibility requires a two-sided bar aged at most 120 seconds with width at most 5¢. A one-sided bar cancels earlier quotes. The main adjustment adds half the change in the model probability to the prevailing midpoint, capped at eight percentage points. The online variants update weekly with a tip plus 12-hour release clock. The main points and the expanded trial train independently. The main trial pools both seasons chronologically. Conditional scores exclude players who sat out. Simulated cash results retain fractional settlements.

Each economic test requires 1¢ of modeled surplus at the ask after the assumed taker fee. One contract, same ticker, same side and maximum price through the delay. Main results require the exact delayed minute. The carry sensitivity treats recent quotes as still available. Neither establishes executable liquidity. Receipt delay and order delay are separate. For instance, a two-minute report delay and three-minute execution delay test the ask five minutes after publication. No orders were sent.

## What changed after a report?

Of the common 1,375 observations, 299 from 212 games had valid quotes at all eight required times. On that subset the average signed five-minute move was +0.042¢ before the report and +0.007¢ after it, toward the over when more minutes went missing and toward the under on returns. Requiring just the three endpoints and weighting each of 377 team updates equally gave +0.048¢ before and +0.076¢ after. The 95% interval on the difference was −0.074¢ to +0.127¢. The expanded panel moved +0.067¢ before and +0.069¢ after on complete windows. No clear acceleration appeared after publication. The sample of continuously quoted contracts is selective.

| Conditional Brier, lower is better | Points, both seasons | Earlier points | Recent points | Expanded recent | Tight points |
| --- | ---: | ---: | ---: | ---: | ---: |
| Graded questions | 741 | 421 | 320 | 3,261 | 303 |
| Previous injury report | 0.247421 | 0.248894 | 0.245484 | 0.238243 | 0.254941 |
| Revised injury report | 0.245107 | 0.245275 | 0.244885 | 0.238238 | 0.253626 |
| Midpoint | 0.233694 | 0.233780 | 0.233582 | 0.231767 | 0.243595 |
| Half change, primary | 0.233313 | 0.232813 | 0.233971 | 0.232343 | 0.243622 |
| Full change | 0.233293 | 0.232059 | 0.234917 | 0.233285 | 0.243872 |

These forecasts assume immediate report availability. The common panel included four additional DNP contracts. One participating result differed from the payout. The expanded sample had nine DNPs and five discrepancies. We used exchange payouts for the cash simulations. These discrepancies remain unresolved.

On the common points sample, the new report improved the independent forecast by 0.002315 Brier, with a paired week interval from −0.004743 to +0.000321 for new minus old. On 1,334 participating questions including unpriced contracts, the improvement was 0.001628 and the interval again included zero. Adding half the change to the quoted probability had a pooled difference of −0.000381 versus midpoint (−0.001599 to +0.000906). The sign reversed in the recent sample. The weekly autoregressive outcome model with the new information scored 0.236863 versus 0.234497 for the midpoint on 671 matched questions.

## Receipt latency and simulated net

The [local timing audit](clock.json) found 44 distinct December 13 report timestamps across 264 game rows. First recorded availability lagged the timestamps by a median 92 seconds. None arrived in the first minute and 41 arrived within two minutes. Excluding the first collection gave a median 91 seconds. This includes publishing and polling delays and measures only one day.

At two minutes of extra report latency, the primary half adjustment lost money at all six combinations of execution delay and fee precision on both the common points and expanded samples. The full change did better on the points subset.

| Strategy with 2-minute receipt delay | 1-minute entry | 3-minute entry | 5-minute entry |
| --- | ---: | ---: | ---: |
| Points, half change, cent rounding | −$1.77 | −$0.75 | −$0.83 |
| Points, full change, cent rounding | +$2.78 | +$4.39 | +$4.97 |
| Same full change without best game | +$1.75 | +$3.53 | +$3.94 |
| Points, full change, fine rounding | +$3.86 | +$4.85 | +$4.65 |
| Expanded, full change, cent rounding | −$17.17 | −$17.45 | −$17.99 |

These are separate one-contract simulations. The full cent-rounded points strategy had 189 signals and 103, 107 and 101 matches respectively. The one-minute net was +$3.60 in the earlier season and −$0.82 in the later season. At five minutes it was +$2.49 and +$2.48. Using a single signal per game reduced pooled totals to $0.76, $1.88 and $2.18, respectively. Marking against the ten-minute midpoint instead of final payouts showed losses at every delay. Coverage differed across mark and settlement tests.

The [post-hoc stress test](stress.md) considered 108 settings, including all recognition delays from zero to five minutes. Across 654 games and 30 weeks, **zero settings had a positive simultaneous lower bound** whether we resampled games or weeks. See [all intervals and checks](stress_results.json). The attractive two-minute result warrants an independent check. There is no demonstrated trading edge.

## Reproduction and live check

The [December 14 paper pilot](pilot.md) uses the previously frozen D1 distribution and real first receipt and forecast times. The live ladder is size screened. A ticker has to have been observed earlier, which is stricter than checking its opening time. The December 13 historical preflight found 36 readable report windows and eight lines before deduplication. The preflight uses no outcomes and contributes no prospective predictions.

The temporary worker requires an awake, online, logged-in machine and the main collector. Its status is in `.data/revisions/status.json`, decision records in `.data/revisions/dec14/` and grades in `.data/revisions/grade.json`. The worker ends after grading at 4 a.m. Eastern on December 15. Stop early with `launchctl bootout gui/$(id -u)/local.statseye.revisions.20261214`. If outcomes or settlements are pending, `python -m research.revisions.grade` refreshes the grade after the checkpoint. No persistent login item, orders or external reporting.

From the configured CPU environment with the original D1, W1, W3, W8 and December 13 ledger caches, the offline replay regenerates seven reports and checks each byte for byte. It never writes prospective decisions.

```sh
source .data/arena-env/bin/activate
bash research/revisions/replay.sh
python -m pytest -q research
```
