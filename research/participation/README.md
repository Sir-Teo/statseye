# W9 · Who will play, and does the answer help price teammate props?

December 13, 2026 · [Protocol](plan.md) · [Model choices](models.md) · [Feature audit](features.json) · [Fits](fit.json) · [Scores](scores.json)

**The appearance model passed the engineering test. The evidence for beating the market remains inconclusive.** The new classifier estimates the probability of entering a game. Its strongest practical use so far is estimating minutes and on-court contributions before a lineup is final.

## Chronological replay

The [B1](../arena/followup.md) candidates and outcomes match exactly. The archive contains 6,505 games with results and 32,885 availability snapshots. The two complete evaluation seasons cover 73,525 player-games across 2,432 games. The candidate set requires team history and misses opening games and some new players. The 9,987 later player-games cover 341 games in the partial 2026–27 season. These seasons have informed earlier development decisions. Prospective validation remains necessary.

* Fit the same 80-tree boosted classifier each year using only preceding seasons, starting with the season ending 2022. The first primary forecast uses three seasons for training. Release a result 12 hours after tip. Reconstruct team game histories, previous DNPs, minutes and points as of each forecast. Historical role averages include absences as zeros.
* At each cutoff, admit reports with archive timestamps through that cutoff. Use the player's status path, reason flags, time since listing, previously released history and team depth excluding the player. If the team has no named players, use a separate classifier trained without current reports. No names can mean a healthy roster or incomplete reporting. An individual without a listing on a reported team has a different input.
* Check historical role minutes and the T−30 report inputs against the archived profiles. Refit and reproduce B1 probabilities within 1e−10. The primary model has fixed annual weights and changing inputs. A separate ridge correction learns from previously released out-of-season forecast errors for the player, player and status, and team. Initialize it with the seasons ending 2023 and 2024.
* Resample paired weeks within each season 4,000 times. The primary sample contains 51 weeks. Simultaneous intervals adjust for alternatives in a comparison family. They do not correct for reuse of the archive across research rounds or all subgroup searches.

## Appearance at 30 minutes before tip

Lower Brier scores mean better probabilities. B1 here uses its outage-trained fallback. The previous linear model is the original control.

| Model | 2024–25 | 2025–26 | Both | Partial 2026–27 |
| --- | ---: | ---: | ---: | ---: |
| Original control | 0.071846 | 0.080296 | 0.076058 | 0.074035 |
| B1 | 0.069936 | 0.078277 | 0.074094 | 0.071544 |
| B1 with extra player history | 0.068794 | 0.076625 | 0.072698 | 0.069807 |
| Full model with report path and depth | 0.067008 | 0.074057 | **0.070522** | 0.069301 |
| Full model with weekly error updates | 0.066903 | 0.073944 | **0.070413** | 0.069272 |

The full model reduced Brier error by 0.003572 against B1, or 4.82% relative. The simultaneous interval for the change was −0.004457 to −0.002728. Against the original control it reduced error by 0.005537. Both comparisons passed the stated 0.002 screen and improved in each season. Log loss moved from 0.232206 to 0.220446 versus B1. Classification accuracy at a 50% cutoff rose from 88.78% to 89.32%.

On the 1,473 probable, questionable or doubtful rows, Brier fell from 0.23130 to 0.18649. For the 943 questionable rows alone, it fell only from 0.23696 to 0.23319. Do not generalize the pooled improvement to every uncertain injury. For the 1,528 naturally unreported team rows, Brier went from 0.16058 to 0.15715.

### How often should the model update?

The [additional cadence test](updates.md) used the same annual probabilities. The weekly autoregressive correction reduced Brier by another 0.000109, with a simultaneous change interval of −0.000164 to −0.000054. Updating at every release reduced it by 0.000119. In the partial season the changes were −0.000030 and +0.000048 respectively, both intervals crossing zero. Most of the gain came from the historical and report features. Weekly recalibration warrants a prospective comparison. There is little evidence for choosing a faster cadence. See [paired updates](updates.json).

### Report timing

| Available information | B1 | Full model | Full, partial season |
| --- | ---: | ---: | ---: |
| No current reports | 0.126801 | 0.124767 | 0.111962 |
| T−90 | 0.093964 | 0.089004 | 0.084391 |
| T−32 | 0.083706 | 0.079500 | 0.073369 |
| T−30 | 0.074094 | 0.070522 | 0.069301 |
| T−15 | 0.067874 | 0.064838 | 0.064013 |
| T−5 | 0.067874 | 0.064832 | 0.064010 |

Using T−32 as a two-minute lag proxy at T−30 cost 0.008978 Brier in the complete seasons, more than the 0.003572 gain from replacing B1. This contrast spans a scheduled report boundary. It cannot be extrapolated to any two minutes. The archive uses publication times. System receipt may be later, and the market may learn the news sooner. The T−30 training weights remain fixed at every cutoff. No earlier outcome entered the history between those cutoffs.

## Player contributions including missed games

Using identical [W4](../rotation/README.md) conditional minutes, the full model cut mean absolute error from 4.149 to 4.081 minutes, with a paired 95% change interval of −0.080 to −0.056. The original B1 minutes pipeline scored 4.216. With weekly updates the error was 4.079. The partial season moved from 4.043 to 3.991 with conditional minutes held fixed.

The [additional count test](counts.md) gives a player who sits zero production. It keeps the conditional count distribution fixed and adds the nonappearance probability to zero, preserving the possibility of playing and recording zero. Each conditional distribution was calibrated using earlier positive-minute outcomes. The mean relative ranked probability score improved **0.782%** against B1 with the same W4 conditional model, simultaneous interval 0.569% to 1.024%. All five improved in each season, including the partial season. See [count results](counts.json).

| Statistic | Reduction in ranked probability score |
| --- | ---: |
| Points | 0.827% |
| Rebounds | 0.832% |
| Assists | 0.694% |
| Threes made | 0.448% |
| Points + rebounds + assists | 1.110% |

A player prop may be voided when a player sits. These scores measure on-court production. They do not evaluate contract settlement.

## Does a revised injury probability improve teammate props?

The [transfer test](spillover.md) held the [W8](../revisions/README.md) sample fixed at 804 team updates and 5,918 contract observations. It used the annual full classifier. For changed players, it compared appearance under their observed status to appearance under an assumed clearance. It then recomputed the expected minutes and points missing from each teammate's lineup. This is a scenario assumption. W8 selected updates using its original injury weights. We reproduced both original D1 projections, verified 137 portable classifier predictions at T−30 and matched the original full-shift simulations exactly.

At two minutes after publication the common points panel had 779 eligible decisions, 775 graded basketball outcomes in 440 games. Adding the full modeled change to the midpoint reduced Brier from 0.232129 to 0.230591. The paired 95% difference interval was −0.003667 to +0.000658. The difference against the previous static full shift was −0.000321, interval −0.001063 to +0.000368. Neither establishes an advantage.

| Full change, 2-minute receipt delay | Graded | Net after 1 minute | After 3 minutes | After 5 minutes |
| --- | ---: | ---: | ---: | ---: |
| Common points | 775 | +$2.39 | +$1.83 | +$6.12 |
| Earlier points | 427 | +$2.98 | +$1.26 | +$3.49 |
| Recent points | 348 | −$0.59 | +$0.57 | +$2.63 |
| One-cent points | 319 | −$0.41 | −$1.21 | −$0.80 |
| Expanded recent, five statistics | 3,499 | −$19.20 | −$13.68 | −$12.67 |

Simulated one-contract net uses the W8 whole-cent fee assumption, the exact delayed quote at or better than the initial limit, and actual settlement fractions. Samples overlap and delays are separate scenarios. At one minute, 90 of 165 common signals matched a quote. At three and five minutes, 85 matched. All three common game-resampled 95% intervals for net per decision include zero. Exact minute quotes cannot establish fills or queue priority. No orders were sent. [Full results](spillover.json) include two fee assumptions, half and full shifts, and receipt at zero, two and five minutes.

## Reproduction and next check

With the pinned local W1, B1, W4 and W8 artifacts and the December 13 database snapshot, run from the repository root. This CPU replay compares all six reports byte for byte. It leaves live trials unchanged.

```sh
source .data/arena-env/bin/activate
bash research/participation/replay.sh
python -m pytest -q research
```

Next, compare the full and weekly estimates against B1 at actual receipt timestamps in a separate prospective ledger. Record missing reports, delays and candidates before learning outcomes. Preserve the existing paper trials. Keep the teammate pricing rule in research.
