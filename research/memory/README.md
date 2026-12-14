# W207–217 · What does a player's recent history tell us about today's role?

December 14, 2026 · [Shared history API](../../docs/memory.md) · [Original plan](plan.md) · [Follow-up](followup.md) · [Stress tests](validation.md) · [Offline replay](replay.sh)

**Keep the personalized NBA player forecast for prospective comparison.**
It reduced average distribution error by 0.143% against W166. The
strongest evidence was for players projected below 25 minutes. The
NFL snap model also benefited from remembering the player's history
across teams. These historical improvements did not establish an
advantage on NBA game winners or delayed prop purchases. All live
trials remain unchanged.

## W207 · Timing, coverage and identity

[Input hashes](sources.sha256) · [History and identity checks](fit.json) · [Feature code](data.py)

At 15 minutes before tip, start with the same [W166](../allocation/README.md)
conditional means, W9 appearance probabilities and W12 candidate lists.
The training history starts in the season ending 2023. Score the same
2024–25 and 2025–26 players as W166. Keep partial 2026–27 separate.

* A team-specific history tracks appearance errors for all candidates
  and conditional production errors for players who actually entered.
  Half-lives are 8 and 60 days. A second history follows players across
  teams over 8, 60 and 365 days. It keeps separate denominators for
  minutes, attempts and appearances. Historical observations enter at
  estimated box release (12 hours after tip) and age from tip.
* Of 155,812 candidate rows, 109,085 had a positive-minute appearance
  for the projected team. Five game/player pairs had an appearance for
  the opposing team. A team-aware join reproduced the archived targets
  exactly within 1e−8. Those five retained zero minutes for their
  original candidate team. None entered the W167 market archive.
* Every Monday UTC, train a multi-output ridge on previously released
  appearances, with 5,000 rows required and penalty 2,000 after scaling.
  Clip corrections using W11 limits and redistribute minutes to preserve
  the W166 expected team budget. Fit W12 count distributions using
  earlier seasons. Each player can have different measured histories
  at two decisions within the same week.
* Replacing every unreleased outcome near the middle of 2025–26 left
  all 127,159 earlier W208 predictions unchanged, including 233 pending
  observations. It changed 28,535 later rows. The same check passed
  for the richest W212 alternative. Upstream forecasts stay fixed
  in these tests. The archive cannot reveal all correction times.

## W208, W211 and W212 · Player forecasts

[First comparison](score.json) · [Personalized rates](personal.json) · [Estimator](personal.py)

We score points, rebounds, assists, made threes and their separately
forecast points + rebounds + assists total. Each statistic has equal
weight in the average relative change in ranked probability score (RPS).
RPS sums squared probability errors across count thresholds conditional
on appearing. Negative is better. Intervals below use 4,000 paired
weekly resamples within season and adjust for the alternatives within
the indicated comparison. They do not account for past archive reuse
or all the experiments in this project.

The W208 full model added recent shot attempts, conversion, possession,
rebounding and defensive statistics. Across 51,195 appearances, mean
RPS fell 0.094%, short of our 0.1% screening threshold. W211 kept the
context and error features and added either attempt or conversion
features. The respective reductions were 0.049% and 0.043%. The
conversion design includes make-rate deviations weighted by attempt
volume, so this is an imperfect separation. Full-model shot attempt
MSE fell from 11.656 to 11.588.

After seeing those results, W212 asked how many points, rebounds and
other contributions each player's prior rates imply at today's
projected minutes. We shrink each estimate toward today's baseline by
120 minutes of exposure and shrink minutes per appearance by five
appearances. A second variant also measures rates using only games on
the same team. A third interacts those features with expected minutes.
All three passed the follow-up screen. The simplest uses player-level
rates and retains team-specific histories for prior forecast errors.

| W212 personal vs W166 | Appearances | Relative RPS change | Adjusted 95% interval |
| --- | ---: | ---: | ---: |
| Both complete seasons | 51,195 | −0.143% | [−0.257%, −0.048%] |
| 2024–25 | 25,420 | −0.104% | [−0.168%, −0.026%] |
| 2025–26 | 25,775 | −0.181% | [−0.410%, +0.002%] |
| Partial 2026–27 | 7,328 | −0.311% | [−0.395%, −0.217%] |
| Below 25 projected minutes | 27,720 | −0.275% | [−0.516%, −0.112%] |
| At least 25 minutes | 23,475 | −0.037% | [−0.100%, +0.034%] |
| Large teammate revision | 2,826 | −0.717% | [−2.334%, +0.731%] |

The teammate group kept its own status while teammates' aggregate
expected minutes changed by at least ten. It has a wide interval.
Minutes MSE increased on that group from 38.198 to 38.378. Across
all 73,525 candidates, including nonparticipants, minutes MSE fell
from 31.381 to 31.336. The overall five-stat improvement over the
stronger W208 full model was 0.049%, adjusted interval 0.030% to
0.069% lower. This comparison was designed after seeing W208.

## W216 · How costly is stale information?

[Stress results](robust.json) · [Implementation](robust.py)

Keep the original candidates, upstream inputs, prior-season calibration
sample and evaluation rows. Only the new histories and weekly corrections
lose information. A stable hash hid 1,286 of 5,204 historical games.

| New historical inputs | Relative RPS change vs W166 | Adjusted 95% interval |
| --- | ---: | ---: |
| Ordinary release | −0.143% | [−0.268%, −0.044%] |
| Two extra days | −0.087% | [−0.219%, +0.055%] |
| Missing games | −0.098% | [−0.227%, +0.004%] |
| Both disruptions | −0.057% | [−0.195%, +0.083%] |

Under both disruptions, replacing all hidden and pending observations
left the same 127,159 earlier forecasts intact. All three degraded
conditions had adjusted intervals spanning zero. These tests describe
incremental information loss in the new model only.

## W213 · Game outcomes

[Game replay](games.json) · [Player impact model](../impact/README.md)

We reproduced W160's same-time participation update exactly, then
changed its projected rotation weights. On 2,460 complete-season
games the original winner Brier was .199277, compared with .199282
for W166, .199287 for W208 full and .199328 for W212's richest
interaction model. All adjusted change intervals included zero.
Keep the original game forecast. The simplest personalized model
was evaluated on player distributions, outside this game comparison.

## W209 and W215 · One-cent NBA player lines

[First price test](market.json) · [Personalized forecasts](prices.json) · [Quote rules](../lateprops/README.md)

At each deadline we rebuild the decision without later bars and verify
the W166 baseline. Standalone conditional probabilities are scored on
players who appeared. At T−14 on 19,902 such lines, Brier improved from
.198789 to .198392 with personalized rates. The market midpoint scored
.195887. Each lead favored the new model over W166, but each adjusted
game interval included zero. There were only eight calendar weeks.

The next table uses **settlement** on all eligible one-cent lines. The
model learns a weight toward the sports forecast from the midpoint
using previous settlements. Missing sports forecasts fall back to
midpoint. The paper policy uses a one-contract limit and requires
positive volume at the later quote. Net includes W170 fees. Each
delay selects a different set of hypothetical matches.

| Minutes to tip | Lines | Midpoint MSE | Personalized blend MSE | Net 1 min | Net 3 min | Net 5 min |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 14 | 20,839 | .194684 | .194716 | +$0.64 | +$4.54 | −$3.05 |
| 12 | 21,070 | .195558 | .195563 | +$5.04 | −$5.81 | +$1.91 |
| 10 | 19,963 | .194437 | .194462 | −$1.95 | +$0.12 | +$1.06 |

None of the blends or direct revisions passed the joint payout,
concentration and delay requirements. At T−14 there were only 18,
22 and 18 hypothetical matches. The tests overlap. Do not sum
returns across rows or delays. A bar cannot prove a fill.

## W210 and W214 · Transfer to NFL workloads

[Combined histories](snaps.json) · [Separate histories](units.json) · [Snap archive](../allocation/README.md#nfl-transfer)

Use W165's annual boosted appearance and conditional volume models
with identical allocation. Add 14, 90 and 365 day histories for
participation, volume, forecast errors and fraction of unit snaps.
The histories include eligible candidate games only. Retrain separately
for offense and defense. Positive snaps on both units contribute to
both evaluations. The 96-hour delay changes some candidate lists.

W210 combined player and player-team histories. All four pooled errors
fell, but 2022 defense worsened by 0.24 snaps² with the longer delay.
In the follow-up, player history alone and a half blend of W210 and
W165 passed the complete screen. Team-specific history alone failed.
The player-only results below improved each of the four seasons,
2022 through 2025. Weekly intervals adjust for 12 comparisons.

| Unit and release | Rows | W165 MSE | Player history MSE | Adjusted change interval |
| --- | ---: | ---: | ---: | ---: |
| Offense, 48 h | 44,676 | 263.635 | 261.437 | [−3.435, −1.013] |
| Defense, 48 h | 46,249 | 240.403 | 238.852 | [−2.412, −0.608] |
| Offense, 96 h | 44,681 | 264.517 | 262.046 | [−3.934, −0.980] |
| Defense, 96 h | 46,252 | 241.286 | 239.886 | [−2.346, −0.405] |

## W217 · Using the CPU scorer

[Export design](export.md) · [Parity report](export.json) · [Code](export.py)

The 1,033,851-byte local file `.data/memory/personal_model.npz`
contains the W212 adjustment, three histories and five annual count
calibrations. The last label was released at 15:30 UTC December 11,
2026. The snapshot is dated 00:00 UTC December 14. It ages available
observations forward and cannot acquire new results by itself.

Use `research.memory.export.read()` to verify and load the file without
pickle. Pass the result to `predict(model, row, base, at)` with Unix
seconds and one full set of team rosters at T−15. The row dictionary
requires aligned string arrays for pid and team, W12's nine conditional
means under base, appearance probabilities under "30" and "15", and
the five W9 status flags under status15. The separate base argument is
the W166 T−15 matrix in the same order. The output has the original
nine columns. Use `distributions(model, px, means)` with matching W12
pregame calibration inputs for the five conditional distributions.
Upstream pregame features, a Python research environment and freshly
released outcomes are required for a current deployment.

Rebuilding the state at each of 213 historical decisions with weekly
coefficients reproduced 9,987 partial-season player forecasts within
6.1 × 10⁻¹⁰ and 36,640 individual distribution scores within
1.5 × 10⁻¹⁰. This validates historical parity. The final snapshot was
never applied backwards. No live worker or external orders were added.

## Reproduce

Use the existing research environment and pinned local NBA logs, W12,
W166, W160, W167 and NFL snap inputs described in the [allocation](../allocation/README.md)
and [late prop](../lateprops/README.md) guides. A clean checkout alone
does not supply the archived inputs. Run from the repository root.

```sh
source .data/arena-env/bin/activate
bash research/memory/replay.sh
python -m pytest -q tests/test_memory.py research/test_memory_replay.py
```

The script limits numerical libraries to one thread, runs offline,
writes generated data under `.data/memory` and compares ten JSON
reports byte for byte. Unit tests use synthetic inputs.
