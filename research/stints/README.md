# W12 · When do starting lineups improve player forecasts?

December 13, 2026 · [Protocol](plan.md) · [Estimation](design.md) · [Scores](scores.json) · [Market replay](market.json) · [Prospective protocol](pilot.md)

**The pregame model improved player forecasts by 0.0874% against [W11](../redistribution/README.md), below the 0.1% minimum we set.** The strongest signal came from knowing who actually started. That information is available too late in postgame archives. Our next test uses only the lineups we actually receive before the deadline.

## Walk-forward test

We evaluated 73,525 candidate player-games in 2,432 NBA regular-season games in 2024–25 and 2025–26. We included nonparticipants in the starter and unconditional minutes tests. We scored the five count distributions on 51,195 appearances. All comparisons retain the original candidates, W9 appearance probabilities and W11 forecasts. The original W11 scores matched exactly.

1. Reconstruct the last 30 released team games within the season. For each player, measure start history, substitution times, quarter exposure, late-game role and overlapping on-court time with teammates. We model archived games as available 12 hours after tip and repeat the test with another 48 hours of delay for these new features.
2. Train the starter classifier each season on earlier seasons only, starting with 2022–23 as the initial history. Estimate the chance of starting given participation and condition the team on five starting positions. Allow for unlisted players. The original pregame candidates missed 127 starters in the two main test seasons on teams with profiles.
3. Record the forecast at 30 minutes before tip. Every Monday UTC, update a regularized correction from previously released errors, starting with the 2023–24 warm-up and a 5,000-appearance minimum. Fit count calibration on prior seasons. [Training windows](fit.json) include the latest contributing result. Actual starter flags for the target game enter only a separate hindsight comparison.
4. Average the relative change in ranked probability score (RPS) across points, rebounds, assists, made threes and their separately modeled points + rebounds + assists total. Lower is better. Resample 4,000 paired weeks within seasons. Intervals account for the five pregame comparisons in this experiment. Reuse of these seasons in prior model development limits inference.

The [leakage check](audit.json) changes 21,229 unreleased positive-minute outcomes at the January 12, 2026 UTC cutoff, reverses their starter flags and clears subsequent rotation features. The starter probabilities and conditional means for all 90,300 earlier candidate rows remained identical, including 178 with results still pending. The intervention changed 30,028 later forecasts. This tests the new stage given fixed upstream forecasts and earlier features.

The [archived tables](https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md) contain completed-game information. Source correction timing cannot be reconstructed from these files. We pinned [file hashes](sources.json) and [audited the histories](history.json). We reject prior substitution data for games with a failed source check, minute mismatch above 30 seconds, overlapping player intervals or invalid on-court counts. These exclusions keep the target games in evaluation. We use regulation time for role summaries. Historical rotation inputs lost 4, 4, 3, 0 and 7 games respectively in the seasons ending 2023–27. We use positive logged minutes to resolve participation discrepancies.

## Player results

| Inputs beyond W11 | RPS change | Minutes MAE if active | Points MAE if active |
| --- | ---: | ---: | ---: |
| W11 reference | 0 | 4.476 | 4.427 |
| Recalibration only | −0.0184% | 4.475 | 4.429 |
| Previous starts | −0.0319% | 4.463 | 4.429 |
| Add substitution history | −0.0574% | 4.448 | 4.425 |
| Add predicted starting five | −0.0874% | 4.436 | 4.423 |
| Same with 48 hours more delay | −0.0398% | 4.454 | 4.427 |
| Hindsight only, final starting flags | −0.6056% | 4.318 | 4.400 |

The primary change had a simultaneous 95% interval of −0.1462% to −0.0298%. The two complete seasons improved by 0.0741% and 0.1005%. A further 7,328 appearances in partial 2026–27 improved by 0.1346%. The largest gain was in the combined total. Made threes deteriorated by 0.0164%. Including nonparticipants, minutes MAE fell from 4.026 to 3.996.

Conditioning on five starters improved starter Brier score from 0.04221 to 0.04128 against the independent classifier. The frequency baseline scored 0.06578. Log loss worsened from 0.14621 to 0.14696 and the ten-bin calibration gap rose from 0.0033 to 0.0134. The hindsight improvement was largest among frequent reserves (0.981%) and mixed roles (0.944%), compared with 0.088% for regular starters. These comparisons motivate a prospective test, with no assumption that it recovers the full hindsight gain.

## Prices and execution

Only pregame inputs enter the historical market test. Across 5,209 graded one-cent lines in 160 games over four weeks, Brier scores were 0.239168 at midpoint, 0.241848 for independent W12, 0.238647 for W11 with the existing price correction, and 0.238743 for W12 with the same correction. W12's corrected difference from midpoint was −0.000424, with game-resampled 95% interval −0.001118 to +0.000260. It trailed corrected W11 by 0.000096.

| W12 modeled net across matched signals | One minute | Three minutes | Five minutes |
| --- | ---: | ---: | ---: |
| Whole-cent fee rounding | +$3.84 | −$1.64 | +$4.07 |
| Matched contracts, whole cents | 368 | 294 | 288 |
| Finer rounding | +$6.91 | −$1.45 | +$8.60 |

The 5,253 economic opportunities include contracts for nonparticipants. We apply the W11 delayed quote, limit and settlement rules for one contract per qualifying signal. The delay scenarios overlap and must be interpreted separately. All six intervals for net per contract included zero. Historical quotes cannot guarantee fills or volume. No consistent economic edge emerged.

## December 14 local paper trial

The [export](export.json) reproduced 9,987 partial-season candidate forecasts and 73,280 individual score checks. The [December 13 integration replay](check.json) covered six games and 179 candidates. At 90 and 30 minutes before tip, no teams met the confirmation rule. At both 15 and five minutes, 10 of 12 did. Eight of eight with archived assignments matched. Two lacked verification. The replay never wrote to the prospective ledger.

The temporary worker reads W11 at 30 minutes and E1 at 15 minutes, freezing the earlier roster and participation weights. It records W11, the pregame adjustment and the adjustment with confirmed starters together. Each team lacking five confirmed active starters retains the exact pregame forecast. The feed normally omits publication times, so the trial logs actual receipt and processing times and checks both collector freshness and revision age. Feed latency remains unknown. The trial grades one eligible decision per game after the later of result availability and 12 hours after tip. It reports confirmed teams separately and compares independent forecasts against identical fresh one-cent quotes. This single slate checks deployment and coverage. No orders are sent.

The computer must stay awake with the collector, E1, W10 and W11 running. Local artifacts live under `.data/stints/` in `dec14.sqlite`, `status.json`, `grade.json` and `pilot.err`. The worker ends December 15 at 2 p.m. Eastern or on logout. Inspect with `launchctl print gui/$(id -u)/local.statseye.stints.20261214` or stop with `launchctl bootout gui/$(id -u)/local.statseye.stints.20261214`.

## Reproduce

Use the existing W11 environment and its local upstream artifacts, including December 13 ledger snapshots. Keep the original archived tables. The optional source download refuses changed hashes. The offline replay compares eight reports byte for byte on one CPU thread.

```sh
source .data/arena-env/bin/activate
bash research/stints/replay.sh
python -m pytest -q research
```
