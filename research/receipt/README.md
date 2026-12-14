# W10 · Participation at actual receipt time

December 13, 2026 · [Protocol](plan.md) · [Transport experiment](transport.json) · [Recorded input checks](check.json) · [Weekly initialization](seed.json)

The [W9 classifier](../participation/README.md) uses NBA availability history. Its training archive timestamps each publication. The prospective feed sees a report after download and parsing, and often sees more copies of the same report. W10 measures both differences and runs an isolated forecast trial. This work evaluates who plays and how many minutes they contribute. It does not place orders or test market profits.

## When the model can see a report

We replayed six December 13 games using the exact saved E1 input watermarks. There were 179 candidates at each of four checkpoints. Player identities, schedule, historical minutes, snapshot, feature identifier and B1 probabilities had to match. We repeated all 24 projections and obtained identical results. These checks are retrospective and excluded from prospective scores.

| Minutes before tip | Median reports received per game | Median seconds from publication to availability | Reasons recovered |
| ---: | ---: | ---: | ---: |
| 90 | 24 | 97.9 | 59 / 60 |
| 30 | 28 | 86.2 | 60 / 61 |
| 15 | 29 | 88.9 | 60 / 61 |
| 5 | 30 | 90.3 | 60 / 61 |

The lag is for the latest available report at each snapshot. Games can share a PDF. These medians reflect one slate. At a scheduled publication boundary the newest report can be unavailable even when the collector is current.

The current feed stores status and player identity. The experiment reads the original local PDF of the most recent admitted report using its batch hash. It verifies the hash and publication header, matches team, date, name and status, and admits clearly aligned reason cells including two-line injury rows. Ambiguous matches remain unknown. Predictions retain each publication, receipt and readiness timestamp and the input watermark. A PDF failure falls back to the stored player statuses and records the error. No new network requests are required.

## Transferring from the archive

Brier score for positive playing time, lower is better. The primary comparison includes 73,525 candidate player-games in 2024–25 and 2025–26. T−32 is a proxy for an unavailable T−30 report. Each annual fit uses only earlier seasons. The blind branch handles teams with no named players.

| Model | T−32 | T−30 | T−15 | T−32 partial 2026–27 |
| --- | ---: | ---: | ---: | ---: |
| B1 | 0.083706 | 0.074094 | 0.067874 | 0.075524 |
| W9 full | 0.079500 | 0.070522 | 0.064838 | 0.073369 |
| W9 without reason fields at inference | 0.079532 | 0.070529 | 0.064838 | 0.073369 |
| Refit without timing and status history | 0.081347 | 0.071595 | 0.065379 | 0.073595 |
| Exploratory refit keeping status changes | 0.079487 | 0.070516 | 0.064832 | 0.073541 |

The T−32 removal of reason fields cost only 0.000032 Brier in W9, while removing timing and revision history together cost 0.001847. These tests reuse historical development seasons. The paired intervals in the JSON reports resample weeks within seasons and adjust for the alternatives in each family.

### How much can an unchanged report move a forecast?

A [synthetic stress test](cadence.md) changed issue frequency and refreshed stale report timestamps without changing a single current status or reason. In the primary T−32 experiment W9 Brier rose from 0.079500 to 0.079711. It retained most of its average gain over B1. However, **672 forecasts shifted by more than ten percentage points**, with a maximum change of 22.7 points. All 672 came from the later complete season. Altering only the report count produced no shifts that large. See [stress results](cadence.json).

The [additional refit](stable.md) discards observation counts and times. It retains the initial status and actual status changes, which duplicate reports leave unchanged. The input arrays were identical under that stress in both full seasons and the partial season. Its T−32 paired difference against W9 was −0.000013 with a 95% interval from −0.000125 to +0.000110. Accuracy was similar, with the partial-season estimate slightly worse. Its benefit is stability under redundant publications. This candidate remains outside the locked trial. See [refit results](stable.json).

## Local prospective comparison

The trial covers regular-season games scheduled December 14, 2026 through January 10, 2027 Eastern. The recorder stops January 11 at 2 p.m. Eastern, leaving time for delayed grades. It requires the login session, an awake computer, the existing NBA collector and the E1 trial. It runs in the current macOS session only. The launch does not install a login agent.

* At each lead the last completed entry inside the preceding 180 seconds is eligible. Both the upstream snapshot and the local forecast must fall inside that window. Save all five forecasts on the same players in one append-only record. No backfilling.
* The primary comparison is W9 full against B1 at T−30. Secondary methods include weekly residual updates, the refit without timing and revision history, and W9 without reason inputs. Also evaluate leads of 90, 15 and 5 minutes. Use B1 conditional minutes for every method so differences in minutes isolate appearance probabilities.
* The weekly correction reproduces the 155,812 out-of-season W9 appearances and nonappearances used to initialize its regression. The warm archive supplies 355 current-season results. Live team profiles follow E1's recorded result availability. Weekly updates use graded T−30 pilot records only, after both result availability and tip plus 12 hours, through Monday at 00:00 UTC. The gap between the seed and trial remains outside residual training.
* Track missing decisions, schedule changes, exclusions, pending grades and invalid results separately. Grade absent players as zero minutes after confirming both teams have positive-minute box entries. Compare paired Brier, log loss and minutes error, with descriptive game-resampled Brier intervals once five games have matured. Grades can change after official corrections.

Check the running process with `launchctl print gui/$(id -u)/local.statseye.receipt.20261214`. The status, scores, append-only database and error stream are in `.data/receipt/status.json`, `.data/receipt/grade.json`, `.data/receipt/trial.sqlite` and `.data/receipt/pilot.err`. A running process with zero issued forecasts does not constitute prospective evidence. To stop this worker early, use `launchctl bootout gui/$(id -u)/local.statseye.receipt.20261214`.

## Reproduce offline

Use the existing arena environment with pypdf 7.3.1, the W9 artifacts, the archived database, the local NBA catalog, the December 13 recorded E1 decisions and original PDF cache. The replay compares five reports byte for byte. The pilot command without a flag prints the trial identity only.

```sh
source .data/arena-env/bin/activate
bash research/receipt/replay.sh
python -m pytest -q research
python -m research.receipt.pilot
```
