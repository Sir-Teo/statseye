# W31–36 · Can a competitor’s price history tell us where the next price will move?

December 14, 2026 · [Soccer study](replay.json) · [Feature tests and cross-sport comparison](driver.json) · [Tennis stress test](tennis.json) · [Earlier soccer seasons](earlier.json) · [Recorded trial](pilot.md)

**A small correction based on previous market movements helped forecast closing probabilities across soccer and tennis.** In the NBA it did not clear our uncertainty or delay checks. We have no repeatable evidence of a profitable outcome strategy after costs. We kept the production NBA models and the original soccer trial unchanged.

## How to read the results

The score is half the sum of the squared errors across outcomes. Use the closing probability vector to measure price forecasting and the actual one-hot result to measure match prediction (half Brier). Negative changes favor the candidate. A 1% reduction in closing error does not mean an extra percentage point of win probability or expected profit.

The historical replays assume initial prices are available 30 minutes before scheduled start. The soccer source describes its [early and closing snapshots](https://www.football-data.co.uk/downloadm.php). The odds in a record may have been sampled at different times. We cannot recover the original observation time, order depth or achievable price. The [tennis archive](https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds/tree/df8e02c8d56a4fbe05e025870b824d1623bc778d) by minmaxxxer, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), provides opening and closing probabilities. We assigned sides independently of winners, rebuilt time order and excluded walkovers. See [W21–22](../universal/README.md) for the NBA and tennis sources and timing.

We resampled paired games together by calendar week within seasons, using 4,000 draws in W31 and W33. W34 and W35 use 10,000 draws of four consecutive weeks with circular wrapping. The 95% intervals adjust for comparisons within each planned family. Repeated experiments on shared archives and dependence across longer periods could overstate confidence.

## W31 · Predict, wait for feedback, then update

[Plan](plan.md) · [Team state](teams.py) · [Coverage](archive.json) · [Results and annual fits](replay.json)

The score archive includes 41,876 finished matches, including 45 without an early average. Only previous seasons from the top five source divisions enter the annual regressions. Each of the 17 other divisions supplies its own lagged history for forecasting. Feedback requires seven days between starts. Cold starts use league priors. Two goal models use independent Poisson scoring with 60- and 240-day half-lives. We also track relative strength, outcome surprises and earlier price movements.

We compared each forecast with the [W29 provider model](../trust/README.md). The complete test covers 17,857 matches in 135 weeks in 2023–24 through 2025–26. Partial 2026–27 has 2,440 matches in 20 weeks.

| Forecast | Closing error, complete | Closing error, partial | Result score, complete | Result score, partial |
| --- | ---: | ---: | ---: | ---: |
| Providers | .00087446 | .00083392 | .302232 | .297884 |
| Providers plus team history | .00086961 | .00082707 | .302225 | .297840 |
| Full, trained on closing prices | .00086803 | .00082793 | .302243 | .297830 |
| Full, trained on results | .00112604 | .00122123 | .302010 | .297507 |

The primary full model reduced complete-season closing error by 0.74%. Its result score got slightly worse. The direct result fit improved the point estimate but its intervals included zero. Freezing all team updates at season start lost the closing advantage. Replacing pending and future feedback changed 11,221 later full forecasts and left all 8,981 earlier forecasts unchanged, including 147 pending results. See the report for delayed feedback, standalone goal forecasts and log loss.

## W33 · Isolate the useful part of history

[Plan](driver.md) · [Reusable Python feature](../../src/statseye_lab/movement.py) · [Results](driver.json)

For each previous match, calculate how much the closing probability difference between the two sides moved from its early value. Credit the signed change to one competitor and its negative to the other. Decay at a 120-day half-life with four neutral prior matches. Subtract the two competitors’ estimates for the next matchup. The implementation matched the original soccer history within 7 × 10⁻¹⁷.

In the 17 transfer divisions, we refit the provider regression with just this extra variable. The closing error fell **0.60%** in completed seasons and **0.81%** in partial data. Improvements covered 17/17 and 16/17 divisions respectively. The complete-season change was −0.00000521 with simultaneous bounds [−0.00000642, −0.00000406]. The partial change was −0.00000674 [−0.00001159, −0.00000207]. Strength alone, outcome surprises alone, both together and randomly reversing the movement signal each failed to improve the complete-season closing score. The outcome change for movement was −0.00000922 [−0.00002632, +0.00000938].

For other sports we used 0.10 times the signed difference, rounded from the first soccer history fit. We shifted half toward one side and half away from its opponent, capped at five points per side, floored and normalized. We applied this directly to the early price with no sport-specific fit.

| Competition | Graded | Closing error change | Outcome score change | 28-day delay, closing |
| --- | ---: | ---: | ---: | ---: |
| NBA | 973 | −.00000223 | −.00001468 | +.00000943 |
| ATP | 2,804 | −.00000992 | −.00004492 | −.00000707 |
| WTA | 2,699 | −.00002317 | −.00005546 | −.00002004 |

Both tennis tours cleared the closing test. Only WTA cleared the initial outcome interval. The NBA sample lacked 1,487 early prices, so coverage is a concern. Swapping sides reversed the feature and modifying unreleased closing prices preserved earlier signals in every competition.

## W34 · Stress the tennis result

[Plan](tennis.md) · [Results](tennis.json)

On 11,252 matches across 2025 and 2026, the correction improved closing error on each tour in both years, including matches priced between 40% and 60%. Each outcome point estimate also improved. **Every adjusted outcome Brier interval included zero** under the four-week resampling test. The second test reuses 2026 and includes 2025, which supplied earlier history. It is a sensitivity check.

The following returns assume one unit on the side receiving the positive correction. We abstain on ties, move the price halfway to the close, add 0.005 to the implied cost and deduct 2% of positive winnings. This is a simulated adverse fill with no measured execution time. The source lacks executable opening spreads.

| Tour and year | All matches, return per unit | 40–60% matches | Adjusted interval for 40–60% |
| --- | ---: | ---: | ---: |
| ATP 2025 | +3.26% | +5.18% | −3.00% to +14.21% |
| ATP 2026 | −1.85% | +1.60% | −7.88% to +9.91% |
| WTA 2025 | −3.78% | −1.80% | −10.35% to +7.75% |
| WTA 2026 | −2.21% | +2.80% | −7.40% to +14.35% |

## W35 · Try two earlier soccer seasons

[Plan](earlier.md) · [Source hashes](earlier_sources.json) · [Report](earlier.json)

We locked the same 0.10 correction before downloading 2019–20 and 2020–21, started empty and used the initial average as reference. These periods predate the development data. The choice of rule still benefited from later seasons.

| Season | Graded | Closing error reduction | Divisions improved | Reduction with home and away within 10 points |
| --- | ---: | ---: | ---: | ---: |
| 2019–20 | 6,893 | 0.77% | 20/22 | 0.87% |
| 2020–21 | 7,644 | 0.92% | 22/22 | 1.17% |

Both seasons passed the closing criterion, including the longer feedback lag. Only the first cleared the outcome interval. In a separate simulation we took the largest projected gross return above 1.03 at an early Bet365 price, with 2% deducted from positive winnings. The corrected rule returned +16.22% on 622 signals and −8.51% on 512. The reference returned +19.37% and −16.14%. Every full-season return interval included zero. Only 21 and 28 corrected signals qualified in the balanced subset.

## W32 and W36 · Local paper trial

[W32 protocol](pilot.md) · [Initial batch receipt](first.json) · [W36 protocol](shadow.md) · [Secondary receipt](shadow.json)

The frozen W32 worker reads [fixture and result files](https://www.football-data.co.uk/matches.php) about every three hours. It records the first eligible forecast at least 30 minutes before kickoff. Changes to observed kickoff time invalidate a comparison. Results require a completed file received at least two hours after kickoff. Later revisions remain visible. The recorder checks division files for missing results or closing prices after a day.

At 06:38 UTC on December 14 the collector issued nine predictions with six forecasts apiece. Five fixtures belong to the transfer divisions and four to source divisions. The first file was modified about 65.5 hours before receipt. The forecasts led kickoff by 10.4 to 13.6 hours. All nine were pending at the initial audit. We reconstructed 64 observations from two raw files and the saved decision clocks. The local hash receipt allows subsequent comparisons against that initial history. It provides no independent timestamp.

W36 separately locked the simple rule at 06:48 UTC before kickoff. Its largest initial home-probability adjustment was 0.14 percentage points. Future W36 scores are deterministic comparisons computed from the W32 decisions on demand. The original trial retains its own primary forecasts. No orders are sent. Starts must precede January 5, 2027 at 00:00 UTC. Polling ends January 12 at 00:00 UTC. This short trial cannot satisfy the twelve-week promotion requirement.

The local macOS job requires an awake computer and logged-in session. It has no login autostart. Check the job and replay the saved observations from the repository root.

```sh
launchctl print gui/$(id -u)/local.statseye.soccer.20261214
cat .data/fixtures/paper/status.json
.venv/bin/python -m research.fixtures.record
.venv/bin/python -m research.fixtures.audit
.venv/bin/python -m research.fixtures.shadow
```

The local directory `.data/fixtures/paper/` holds the SQLite ledger, raw files, polling log and latest grade. The audit uses a temporary backup, checks the initial receipt, parses each committed raw batch and regenerates decisions. The watch command is `.venv/bin/python -m research.fixtures.record --watch`. Start it only if the local job is absent. It checks the frozen model identity and takes a single-worker lock.

## Offline reproduction

Use the [W29 workbooks and W26 sources](../trust/README.md#reproduce-locally) including the pinned partial season, [tennis and NBA caches](../universal/README.md#data-and-reproduction) and research environment. Missing older workbooks can be obtained with `python -m research.fixtures.earlier --download`. Existing hashes must match. The replay avoids overwriting the score history used by the live trial.

```sh
source .data/arena-env/bin/activate
bash research/trust/replay.sh --soccer
bash research/fixtures/replay.sh
python -m pytest -q research/test_fixtures.py tests/test_movement.py
```

The second script reproduces five reports byte for byte in the original environment. Different numerical libraries may change the last digits. The portable movement feature and local recorder require only Python's standard library.
