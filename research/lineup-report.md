# How much could verified starters improve minutes forecasts?

[Study plan](lineup-plan.md) · [Full results, frozen weights and source digests](lineup-results.json) · [Live grading rules](../docs/live.md)

With the final starting assignments available, minutes error fell by **0.133 minutes per candidate** on the test slice. Most of the difference came from starters. The test covers only four UTC weeks. It provides a reason to collect prospective evidence. It cannot establish a pregame accuracy gain.

| Held-out group | Player decisions | Reference MAE | With starter information |
|---|---:|---:|---:|
| All | 3,627 | 3.722 | 3.589 |
| Starters | 1,194 | 4.163 | 3.768 |
| Other candidates | 2,433 | 3.506 | 3.501 |
| Reference minutes below 20 | 2,125 | 3.529 | 3.408 |
| Reference minutes at least 20 | 1,502 | 3.995 | 3.845 |

## What we tested

The [B1 two-stage model with linear fallback](arena/README.md) supplies an unconditional minutes estimate and appearance probability at 30 minutes. A ridge regression predicts the residual in minutes from the prior estimate, a change in slope at 21 minutes, starter status and its interactions with the estimate and absence probability. The adjustment is bounded to a final estimate between zero and 48. There is no team-total constraint. Player stat distributions, appearance probabilities and game forecasts stay unchanged.

We joined 49 dates of [NBA daily lineups](https://www.nba.com/players/todays-lineups) to the 355 previously graded games using league game, team and player IDs. We ignored final inactive designations and retained the original pregame candidate list. The 120 held-out games had 1,200 starting slots. Six starters were outside the existing candidate set and received no forecast.

Of 6,091 training candidates through November 19, 2026, 5,649 had a complete five for their team. November 20 was a release gap. The November 21 to December 12 split includes only results visible by December 13 at 05:00 UTC. We checked that training labels were released before the first test decision. All test candidates had team coverage. Paired resampling of calendar weeks gave a descriptive 95% interval for the MAE change of [−0.194, −0.070]. Among nonstarters the interval was [−0.040, +0.020].

**The assignments came from final rosters.** The archived lineup feed cannot prove those assignments were available before tip. This is a sensitivity experiment using ideal information. The control and its development sample have been studied before. The prospective test instead uses only recorded pregame confirmations and falls back to the same reference on incomplete or projected teams. It records separate paired forecasts and never replaces the control.

## Reproduction

Run after preparing the [architecture tournament](arena/README.md) inputs. The first command downloads absent historical daily lineup files. The second uses the research environment and writes scores and a separate candidate bundle under `.data`. Preserve existing exports before rerunning with refreshed sources. Compare file hashes with the published results.

```sh
.venv/bin/python research/fetch_lineups.py
OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .data/arena-env/bin/python -m research.lineup_trial
cmp research/lineup-results.json .data/lineups/scores.json
```

The 0.1-minute point threshold in the plan qualified the model for a forward comparison. The final fit includes eligible rows from the full frozen replay. The artifact is bound to the B1 model digest and the warm-up boundary. The first forward decision is separate from every training event.
