# W270–277 · How much does a teammate's availability matter?

December 14, 2026 · [Scenario command and API](../../docs/peers.md) · [Initial design](plan.md) · [Follow-up](transfer.md) · [Later NFL sample](extension.md)

**Keep listing evidence as a candidate fallback for missing NBA injury
reports.** Its largest contribution is predicting who appears. The
teammate effect is smaller but measurable on points. We found no
reliable improvement in winner probabilities or delayed paper purchases.
In football the strongest result was for offense with 48-hour snap
reporting. The later sample is encouraging and still uncertain.

## W270–271 and W274 · Player predictions

[Replay](replay0.json) · [48-hour delay](replay48.json) · [Feature definitions](fit.py)

Use the [W262](../availability/README.md) T−30 forecasts. W9 is the
original participation probability. Sports recalibrates it using
basketball history and any available report. Combined adds contract
openings, breadth, age and interactions. No prices enter the player
forecast. This is a retrospective simulation. The availability of
an archived listing at its reported opening time is an assumption.
A real feed may arrive later or lose an entire page.

At each Monday UTC, fit on released examples. Use the original W9
probability for all arms during initialization. For each player take
the other candidates' expected minutes, workload change, depth,
scoring and uncertainty. Interact with the target's recent role.
Use the same personal inputs including W9 in every arm. A linear
model corrects ten-appearance averages after 1,000 appearances.
A separate probability of playing multiplies those conditional forecasts
when the question includes zeros. The individual control omits the new
peer columns but W9 itself can encode roster context.

Lower mean squared error is better. Each pair is W9 → combined, with
the same feature design and separate sequential fits.

| Report | Season | Candidates | Minutes MSE | Points MSE |
|---|---|---:|---:|---:|
| Withheld | 2025–26 | 29,966 | 76.163 → 74.458 | 38.217 → 37.478 |
| Withheld | Partial 2026–27 | 9,987 | 61.375 → 57.143 | 34.651 → 33.286 |
| Normal | 2025–26 | 29,966 | 42.948 → 42.700 | 28.082 → 27.992 |
| Normal | Partial 2026–27 | 9,987 | 33.295 → 33.039 | 26.294 → 26.251 |

With reports hidden, all six outcomes including zeros improved against
both W9 and sports in both seasons, including with an additional 48 hours
before weekly fits could use labels. The extra delay does not rebuild
the frozen upstream histories. With normal coverage the all-candidate
points comparison failed to replicate. The ordinary report is still
the better input by a wide margin.

Average both orders of switching personal participation and the peer
model. Outage points MSE fell by 0.739 and 1.365. Of this, the peer
model accounted for 0.036 and 0.147 respectively. This split includes
changes in fitted coefficients. The positive-minute points MAE fell
from 4.5613 to 4.5471 and 4.5413 to 4.5094. With normal coverage the
changes were only 4.4873 to 4.4855 and 4.4809 to 4.4749, and the older
result no longer cleared both controls with extra delay.

## W272 · Game winners

Anchor to team strengths learned from earlier scores and released
lines, with rest and home advantage. Predict residuals to historical
home spreads using the difference between projected rosters. Convert
the projected margin to a win probability with a fixed 13.5 point
normal scale. Each interval below is the adjusted weekly interval
for the log loss difference. Negative favors combined.

| Report | Games | W9 | Combined | Weekly 95% interval |
|---|---:|---:|---:|---:|
| Withheld | 982 | .588484 | .587890 | [−.002175, +.000984] |
| Withheld | 341 | .613389 | .613086 | [−.007699, +.004685] |
| Normal | 982 | .584445 | .584384 | [−.000476, +.000386] |
| Normal | 341 | .611116 | .611140 | [−.000955, +.001040] |

The first and second rows within each condition correspond to 2025–26
after warmup and partial 2026–27. The outage model also moved closer
to the archived spread by 0.055 and 0.050 points. The line is a
training target and diagnostic. Only outcomes test winner prediction.
There are 1,557 games with any candidates before warmup exclusions.
Four have candidates on one side only, two per season. The replay
retains available contributions. The scenario tool requires both sides.
New players missing from the candidate set remain a limitation.

## W273 · Tight NBA markets

[Paper results](market.json) · [Execution assumptions](../lateprops/README.md)

Among 21,116 one-cent decisions in the partial season, 20,159 matched
candidates across 341 games. Of those, 11,709 had a fresh quote.
Use actual fractional payouts and adjust the midpoint only for the
estimated teammate effect, with the fixed scales in the protocol.
Payout MSE was .188124 at midpoint, .188167 with normal reports and
.188253 with reports hidden. Sports corrections issued no signals.

| Input | Signals | Delay | Volume matches | Simulated net | Removing best game |
|---|---:|---:|---:|---:|---:|
| Normal | 11 | 1 min | 2 | −$0.12 | −$0.53 |
| Normal | 11 | 3 min | 0 | $0.00 | — |
| Normal | 11 | 5 min | 3 | +$0.34 | $0.00 |
| Withheld | 144 | 1 min | 34 | −$2.27 | −$3.31 |
| Withheld | 144 | 3 min | 17 | +$0.99 | −$0.11 |
| Withheld | 144 | 5 min | 21 | −$2.85 | −$3.43 |

Delays are alternatives for the same signals. Each simulated contract
pays up to one dollar. The W170 test requires at least a cent of edge
after the displayed ask and a rounded debit including the modeled
7% × price × (1 − price) fee. The later minute needs a no-worse
quote and positive volume. The bars cannot establish an actual fill.
No policy passed. No orders were sent.

## W275 and W277 · NFL snap counts

[Historical results](nfl.json) · [Later results](extension.json) · [nflverse snap counts](https://nflreadr.nflverse.com/reference/load_snap_counts.html)

Use [W214](../memory/README.md) cross-team player histories, with
the [W165](../allocation/README.md) annual models, participation
and unit budget. Position adds the player's last reported position
with positive snaps on that team and unit this season. Peers adds
the workload, changes and depth of other players at that position.
Candidates come from prior games. Current participation, position
and snap counts remain unavailable at prediction time.

| Sample | Unit | Release | Player-games | W214 MSE | Position | Peers | Week interval vs position |
|---|---|---:|---:|---:|---:|---:|---:|
| 2022–25 | Offense | 48h | 44,676 | 261.44 | 261.19 | 260.42 | [−1.31, −0.22] |
| 2022–25 | Offense | 96h | 44,681 | 262.05 | 261.90 | 261.43 | [−1.11, +0.15] |
| 2022–25 | Defense | 48h | 46,249 | 238.85 | 238.61 | 238.27 | [−0.75, +0.08] |
| 2022–25 | Defense | 96h | 46,252 | 239.89 | 239.55 | 239.38 | [−0.59, +0.26] |
| 2026 | Offense | 48h | 7,203 | 257.94 | 257.83 | 256.68 | [−3.18, +0.74] |
| 2026 | Offense | 96h | 7,204 | 258.20 | 257.40 | 257.08 | [−1.94, +1.30] |
| 2026 | Defense | 48h | 7,365 | 224.33 | 224.10 | 223.89 | [−1.25, +0.84] |
| 2026 | Defense | 96h | 7,364 | 224.86 | 224.83 | 224.51 | [−1.52, +0.73] |

Only historical offense at 48 hours beat both controls by game and week
and in every season. We then froze the design and opened a separate
2026 snap file. There were 193 games through December 7, of which 145
had eligible histories after three games per team. All four means
improved over both references. Eleven weekly clusters leave substantial
uncertainty. This tests the shared peer operation with sport-specific
features and separate fits. NFL positions provide no direct validation
of NBA contract listings.

## W276 · Which information mattered today?

[Fixed-coefficient comparison](fixed.json). Keep the combined model
fitted to the same history and change only today's peer inputs.
Compared with using W9 peers in that same model, combined lowered
conditional points MAE by .0047 and .0170 with normal reports, and
.0205 and .0664 with reports hidden. The changes cleared both cluster
checks in both seasons. Using W9 peer inputs when no teammate had a
listing retained most of the improvement. Feeding every player a
zero listing vector to a model trained on real listings was especially
harmful during the newer outage simulation. Missing books and verified
empty books should remain separate states. The fixed-model contrasts
measure sensitivity and can include distribution shift. Use the
independently trained W271 models for head-to-head accuracy.

## Verification and limits

All paired intervals use 20,000 game and week cluster resamples with
a 95% family adjustment within each comparison set. The archived
NBA data have been studied repeatedly. These adjustments do not cover
all past investigations. Changing unreleased responses left 23,758
earlier player predictions and 805 earlier game predictions intact.
Flipping one candidate per group left their own peer features unchanged
in all 3,110 groups. Mutating later positions also left earlier NFL
positions intact. These checks exercise the new layers and rely on
the upstream timing assumptions.

Run `research/ripple/replay.sh` with the research environment on
PATH at the repository root. It expects the pinned W9, W262, W167,
W164 and W214 inputs and the locally cached
`.data/ripple/snap_counts_2026.csv` from the
[nflverse release](https://github.com/nflverse/nflverse-data/releases/tag/snap_counts).
The upstream season file is mutable. The script requires the
December 14 snapshot with the exact digest in [extension.py](extension.py)
and never silently substitutes a newer version. The raw research caches
remain local. The replay regenerates six JSON files and checks byte
equality. See the [scenario example](../../docs/peers.md) for a single
historical decision.
