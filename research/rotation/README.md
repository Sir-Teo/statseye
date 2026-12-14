# W4 · Conditional NBA player projections

December 13, 2026 · [Plan](plan.md) · [Training windows](fit.json) · [Forecast results](scores.json) · [Market tests](market.json) · [Paper pilot](pilot.md)

**The strongest result was a small, consistent improvement to the independent player model.** The combined forecast improved all five stat distributions in each of five evaluation periods relative to [W2](../dynamic/README.md). The exchange midpoint remained more accurate on its own tight lines. The model is a separate paper challenger.

## What changed

The model estimates how many of the 240 regulation minutes a team might have left after accounting for other players. It uses pregame profile history, recent participation, injury status, expected minutes and depth. It never uses the eventual list of participants as a feature. The estimate is a predictor. It does not force exactly 240 minutes, and can understate overtime or unusual rotations.

W2 updates through time. We fit six small boosted tree models once per season to earlier W2 errors. One adjustment estimates minutes and translates them to count changes at a shrunk per-minute rate. A second directly estimates each stat correction. A constrained blend learns how much of each adjustment to apply using earlier out-of-sample forecasts. It can retain weight on W2. The original 2018 forecasts seed calibration, and the 2019 initial blend uses equal weights. The distribution mapping trains on completed prior seasons only.

## Independent forecasts

All scores condition on playing positive minutes and having a pregame profile. Lower is better. Ranked probability score sums squared errors over integer thresholds. The average gives equal weight to the relative change in each of points, rebounds, assists, made threes and points + rebounds + assists (PRA).

| Season ending | Appearances | Blend vs D1 | Minutes MAE before → after W4 |
| --- | ---: | ---: | ---: |
| 2020 | 21,615 | −0.312% | 4.670 → 4.635 |
| 2021 | 22,269 | −0.547% | 4.678 → 4.606 |
| 2025 | 25,420 | −0.818% | 4.624 → 4.517 |
| 2026 | 25,775 | −0.818% | 4.664 → 4.568 |
| 2027 partial | 7,328 | −0.993% | 4.446 → 4.351 |
| All | 102,407 | −0.665% | 4.643 → 4.562 |

Against the stronger W2, the minutes adjustment improved RPS 0.251%, direct correction 0.282%, and their blend **0.327%**. The blend's simultaneous 95% interval was 0.284% to 0.374% lower, resampling 105 whole weeks within seasons and adjusting for three alternatives. Improvements ranged from 0.147% on threes to 0.482% on PRA. These development intervals cover the named comparisons only. The archives were reused across many prior experiments.

## Market follow-up

We used the same four weeks, 160 games and 5,209 fresh one-cent prop thresholds as W2. The [follow-up](followup.md) was designed after seeing the independent scores. Each market regression trains on earlier releases. It combines midpoint, independent disagreement, D1 joint signals and status revisions, with lagged player-stat errors when specified.

| Forecast | Tight-line Brier |
| --- | ---: |
| D1 sports | 0.243523 |
| W2 sports | 0.242916 |
| W4 minutes | 0.242130 |
| W4 direct | 0.241762 |
| W4 blend | 0.241874 |
| Midpoint | 0.239168 |
| W1 market correction | 0.238757 |
| W4 blend with market correction and lags | 0.238628 |
| W4 direct with market correction and lags | 0.238608 |

The W4 blend with lags improved three of four weeks. The game-resampled 95% difference versus midpoint was −0.001254 to +0.000165. Both directions remain plausible. In the [W2 one-contract simulations](../dynamic/README.md) including 44 nonparticipants, the same corrected blend earned +$12.47, +$3.66 and +$1.07 with fine debit rounding at 1, 3 and 5 minutes. Whole-cent rounding yielded +$10.03, −$0.71 and +$0.82. The direct version lost $3.47 at three minutes under fine rounding. The nested cost rule lost $0.34 after five minutes at whole-cent precision. Different delays overlap and must never be added together. A delayed quote cannot establish a fill.

## One-slate prospective pilot

The [locked pilot](pilot.md) uses the blend for distribution accuracy and evaluates the lag-adjusted version separately. It runs under a temporary macOS session job through 4 a.m. Eastern on December 15. It uses current E1 inputs and separate append-only decisions. It places no orders. Player filter states and regressions are frozen after December 12, with price corrections and price histories through December 11. Those frozen states may lag recent results. The test checks deployment and coverage on one slate. It does not replace the ongoing E1 trial.

The [export check](export.json) verified 10,229 rotation projections against the batch implementation and 120 underlying player means on four later game snapshots. The 1.5 MiB NumPy artifact stores numerical arrays and loads without pickle. A separate read-only smoke check replayed 237 prop forecasts twice. These checks are retrospective. Only timestamps written before the actual deadline qualify for prospective grading.

Status is in `.data/rotation/pilot.json`, with paired scoring in `.data/rotation/grade.json` and the isolated ledger in `.data/rotation/dec14.sqlite`. The temporary worker needs the current login session, an awake computer, and both collection and E1 forecasting. The Eastern schedule from the live feed can differ from the historical calendar. Stop the session job early with `launchctl bootout gui/$(id -u)/local.statseye.w4.20261214`.

## Reproduce

Use the existing W1 and W2 local data and arena environment. The offline replay retrains, compares the reports byte for byte, and checks the export on the four later snapshots. It never creates prospective predictions. The grade command may retrieve published settlements after results arrive.

```sh
source .data/arena-env/bin/activate
bash research/rotation/replay.sh
python -m pytest -q research
python -m research.rotation.grade
```
