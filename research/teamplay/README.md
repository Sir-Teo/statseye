# W199–206 · Forecasting totals and their parts together

[Count and team API](../../docs/sums.md) · [NBA plan](plan.md) · [Soccer plan](transfer.md) · [Status comparison](status.md) · [Offline replay](replay.sh)

**Use team forecasts to inform player points.** Summing independent
player outcomes gave poor game forecasts. The reverse direction helped
a little. The much larger gain came from using the later availability
reports. The same allocation code also worked on soccer goals by half,
where a simple historical split performed best. Keep live trials
unchanged. These are exploratory comparisons on reused archives.

## W199–200 · Choose the game forecast

[Inputs](data.json) · [Game results](games.json)

We matched the W9 appearance forecasts, W24 conditional points and W70
overtime-aware game distributions 30 minutes before tipoff. Four games
lacked a paired roster, leaving 1,553 games and 46,596 candidate player
forecasts. Players outside the candidate list scored in 411 of the 3,110
available team records before pairing. The mean gap was 1.19 points and
the largest was 63. We retained those games and estimated a separate
unlisted-point distribution from earlier released gaps. Delaying those
releases by 48 hours changed the average distribution by .00043 in
total variation. Changing future gaps left all earlier forecasts intact.

Each team's independent player sum includes absences and unlisted
points. We enforce the W70 grid limits and exclude NBA draws. Half
uses the normalized geometric mean of the two joint laws. Adaptive
updates the weight on the independent sums using released exact-score
likelihood with a 250-game half-life. Its mean weight was .39%.
Changing future scores left earlier weights intact.

| Exact score log loss ↓ | Games | W70 team | Player sums | Half | Adaptive |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2025–26 | 1,214 | 7.70672 | 8.22114 | 7.75590 | 7.70825 |
| 2026–27 partial | 339 | 7.68278 | 8.17726 | 7.73295 | 7.68278 |

Half improved partial-season winner log loss slightly (.61651 vs
.61739) and lost on the full season (.58524 vs .57963). Use W70 for
game forecasts pending a stronger alternative.

## W201–202 · What helped individual forecasts?

[Player results](players.json) · [Estimator](players.py)

Each cell shows ranked probability score (RPS) for points, including
absences. This sums squared probability errors over count thresholds.
Lower is better. The first two columns use information available at
T−30. The last three use T−15. The minutes forecast shifts conditional
points via binomial thinning or independent Poisson addition based on
the W166 role change. The final column additionally reweights outcomes
to match the unchanged W70 distribution. Predicted points including
unlisted scoring matched team expectations within 8 × 10⁻¹⁴ points.

| Season | Raw | Team at T−30 | Availability only | + Minutes | + Team at T−15 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2025–26 | 2.38414 | 2.38357 | 2.28738 | 2.28221 | 2.27663 |
| 2026–27 partial | 2.33238 | 2.32886 | 2.28985 | 2.28842 | 2.28417 |

* In 36,631 full-season rows, matching team scores after the minutes
  update reduced RPS by .00558 (0.24%). The paired 95% interval was
  [−.00919, −.00214] by game and [−.01131, −.00130] by week.
  The improvement was .01540 in 9,727 rows where someone on the
  team had a status revision and .00203 on other teams.
* In 9,965 partial-season rows the reduction was .00426. The game
  interval [−.00919, +.00066] included zero. The week interval
  [−.00701, −.00031] used just eight weeks. For players who appeared,
  conditional RPS fell from 3.01150 to 3.00728.

Comparisons use 20,000 paired resamples by game and separately by
calendar week, adjusted for the comparisons within each metric and
sample. This does not correct for all past research on this archive.

## W203 · Prices, fees and delay

[Quote and settlement replay](market.json) · [Execution rules](../lateprops/execution.py)

The late forecast trailed midpoint on squared payout error for player
points at each decision time. The paper nets use one-contract limits,
a positive volume requirement and fees at the delayed quote. These
are hypothetical matches. The rows overlap and cannot be added.

| Minutes to start | One-cent lines | Midpoint | Late forecast | 1 min | 3 min | 5 min |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 14 | 5,813 | .189046 | .191397 | −$9.32 | −$2.71 | +$8.46 |
| 12 | 5,966 | .187321 | .189466 | −$0.47 | +$4.19 | +$2.80 |
| 10 | 5,701 | .187594 | .190214 | −$0.65 | +$4.63 | +$1.59 |

No entry, including a learned blend with midpoint, passed the delay
and uncertainty checks. The three T−14 delays matched different
samples of 403, 378 and 430 contracts. An improving net at a longer
delay is insufficient evidence for choosing that delay.

## W204 · Try the historical injury scenario

[Baseline and absence](scenario.json) · [Sensitivity grid](sensitivity.json) · [Sampler](scenario.py)

From the repository root after preparing the pinned inputs below,
run the following command with a fresh output directory.

```sh
python -m research.teamplay.scenario --event 0022500260 \
  --chance 203999=0 --draws 20000 --seed 20261214 \
  --output .data/teamplay/denver-example
```

The command prints a JSON comparison and writes baseline.npz and
scenario.npz. Omit the output option to skip the files. Repeat
`--chance PLAYER=PROBABILITY` for other roster changes. Use a game and
player in the paired historical panel. Impossible workload assignments
raise an error. This is a research command with archived inputs.

The fixture is Denver at New Orleans on November 19, 2025, using the
7:30 pm Eastern forecast. Holding the original W70 forecast fixed and
changing the player inputs to the half blend, making Nikola Jokić
unavailable reduced Denver's estimated win chance from 75.5% to 66.3%.
The projected lead fell from 11.55 to 7.10. This measures model
sensitivity. The half blend lets an intervention affect the game, but
it lost the exact-score test. The original team forecast may already
reflect player availability. This is **not a causal injury estimate**.

A probability between zero and one is a prior in this command.
The score constraint can revise it. For instance, .50 became .695.
To impose an external probability exactly, mix the separate
definitely-playing and definitely-out forecasts at that weight. For
quantiles, combine the distributions before taking the quantile.

Team scores, win probabilities and expected player points use the exact
discrete law. The exported arrays contain simulated draws. Player columns
follow each side's pid vector. Every draw preserves the two scores and
five times game duration in minutes per team, including unlisted
contributors. The sampler uses one extra five-minute period for any
overtime, a fitted rank distribution for rebounds and assists given
points, and feasible made threes. It caps assists by possible teammate
baskets. These caps can change marginal forecasts. Minutes reflect
active players' role weights with duration caps. The sampler omits
possession sequences, actual rotation schedules, rebound opportunities
and foul limits. Across both 20,000-draw runs, player mean points were
within .14 of the exact values. Monte Carlo agreement checks the code,
not predictive accuracy.

## W205 · Transfer to soccer

[Transfer results](transfer.json) · [Implementation](transfer.py) · [Source manifest](../soccer.sha256)

We predicted first- and second-half goals before kickoff in England,
France, Germany, Italy and Spain. After four warm-up seasons, 5,255
games had both labels in 2023–24 through 2025–26. Union Berlin–Bochum
on December 14, 2024 lacked half-time scores and was excluded. Each
league updates separately with a two-calendar-day delay. Altering
unreleased labels left 9,833 earlier matches unchanged and changed
2,617 later forecasts. Exact conditional means agreed with analytic
Poisson splitting within 2 × 10⁻¹⁵.

Average log loss for a team's two halves was 2.15880 for independent
half models, 2.15866 after imposing the full-game distribution and
**2.15004 using the league split**. The latter keeps the team-specific
full-game forecast and allocates it using historical timing by league
and venue. It won in all five leagues. The adjusted weekly interval
for constrained minus league loss was [+.00584, +.01139]. The ranking
survived an additional two days of delay. Model the team total first
and use league timing as the next baseline.

## W206 · Should a player probability be held fixed?

[Results](status.json) · [Implementation](status.py)

At T−15 we chose one player per team whose participation contributed
the greatest uncertainty to expected points. Holding the game and role
forecasts constant, we compared revising that player's probability
against keeping it fixed by mixing both definite states. This isolates
one change. W204 also changes roles and the game distribution.

| Selected-player RPS ↓ | Players | Minutes | Fixed | Revised |
| --- | ---: | ---: | ---: | ---: |
| 2025–26 | 2,428 | 3.36368 | 3.33911 | 3.33569 |
| 2026–27 partial | 678 | 3.16763 | 3.16700 | 3.15860 |

Mean absolute probability changes were 1.03 and .78 percentage points.
Revising had lower error in both samples. The full-season game interval
for fixed minus revised spanned zero [−.00687, +.01326]. In the partial
season it was [+.00178, +.01577]. Keep revision for estimated priors
and preserve explicit user assumptions in controlled comparisons.

## Reproduction

Use the historical research environment and local caches from
[allocation](../allocation/README.md), [joint scores](../joint/README.md),
[linked counts](../coherent/README.md), [late props](../lateprops/README.md)
and [soccer](../universal/README.md). The source archives and generated
arrays are local dependencies. A clean checkout alone cannot recreate
the snapshots. The replay runs single-threaded offline and checks
each regenerated report byte for byte against its copy here.

```sh
source .data/arena-env/bin/activate
bash research/teamplay/replay.sh
python -m pytest -q tests/test_sums.py research/test_teamplay.py
```
