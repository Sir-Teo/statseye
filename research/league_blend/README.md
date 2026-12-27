# Combining two league forecasts

[0.2.0 results across 433 league-seasons](release.md) · [How to use Blend](../../docs/gui.md#adaptive-league) · [Evaluation plan](plan.md) · [Implementation](../../src/statseye/league_blend.py)

Blend is an experimental option in Adaptive league. The normal Quick replay and Adaptive forecasts are still available. These checks concern match outcomes using scores. They do not evaluate the separate fixture model with extra statistics or the simulation of final standings.

## What the replay found

Blend helped most in short histories. The table shows half Brier error, where lower is better. The last column is the paired 95% interval for Blend minus Quick. These are overlapping views of the same 213 league-seasons.

| Earlier league results | Games scored | Quick | Adaptive | Blend | Change vs Quick |
|---|---:|---:|---:|---:|---:|
| 2–19, restart each season | 3,562 | 0.277550 | 0.273848 | 0.271120 | −0.010396 to −0.003386 |
| 20–99, restart each season | 16,822 | 0.267364 | 0.266478 | 0.265268 | −0.002606 to −0.001637 |
| 20+, two-season blocks | 150,712 | 0.248610 | 0.249829 | 0.248412 | −0.000411 to −0.000067 |
| 20+, continuous | 153,053 | 0.247202 | 0.248893 | 0.247073 | −0.000295 to +0.000041 |

The share of correct top picks rose from 51.99% for Quick to 52.89% for Blend in the first window and from 58.76% to 58.82% with continuous history. Blend gave a positive draw probability to all 45 first draws in the two opening windows. Without MLB, continuous half Brier was 0.248730 for Quick and 0.248740 for Blend. There is little evidence for switching the default on long histories.

For a debut against an established opponent, Blend narrowly trailed Quick in continuous history (144 games) and led both controls in two-season blocks (114 games). With one to four appearances it beat Quick in both comparisons. Disabling the extra entrant correction or the extra reaction to surprising margins slightly improved continuous half Brier. Neither addition has an established independent benefit in real leagues.

In 192 fresh simulations, Blend scored 0.270786 in the first five appearances after a known strength change (1,726 matches). Quick scored 0.273931 and Adaptive 0.268916. The extra reaction helped relative to disabling it (0.271009), but Adaptive remained the best of the three here. Save forecasts before play to check how the models perform on a new competition.

## How earlier results enter the forecast

1. **Two controls.** The original Adaptive model learns in complete dates. Quick uses its regular schedule from the first date with at least 20 prior results, including a win. Before then, a separate Quick fit supplies early estimates from at least two results including a win. The filter for a requested date is a copy. Asking about a later fixture cannot move an earlier forecast forward in time.
2. **Model weights.** For games with a winner, write the conditional home probabilities as `q` for Quick and `a` for Adaptive. Estimate the weight in `q + w(a − q)` by least squares against earlier outcomes, constrained to [0, 1]. The estimate shrinks toward a starting weight based on the sport and amount of history. It discounts evidence by half every 2,000 decisive games. There is a separate allowance for a team with one to four games against an established opponent.
3. **Sport and league calibration.** The sport supplies a starting home advantage, confidence slope and draw rate. The initial effect of the venue fades with experience. A regularized logistic update estimates the remaining home and confidence corrections in the competition. Neutral contests have no venue effect.
4. **Entrants and changing strength.** A cohort adjustment uses the first five appearances against opponents with at least five prior games. It estimates the residual difference after both models have made their forecasts. It starts at zero, uses separate groups for promotion and other late entry, and fades as the newcomer plays. A further adjustment uses repeated unexpected margins, scaled by past margins and capped. A single result from a standing start cannot trigger it. The signal fades over long breaks, resets between seasons and learns how predictive it has been.
5. **Draw correction.** The sport prior contributes the weight of 32 matches to the historical draw rate. Draw probability is higher for even matchups. As actual draws accumulate, the forecast gives more weight to Quick and Adaptive's own draw estimates. The two sources have equal weight at 32 observed draws. An explicit no-draw rule overrides this mechanism.

All fixtures on a date see the same historical evidence. The ratings update only after that date's forecasts have been made. No feature indicates a future strength change. Starting settings are engineering choices informed by prior studies. They are not calibrated independently for every competition.

## Comparison protocol

We used 153,418 results in 213 league-seasons from 13 competitions in seven sports. Some seasons and game types are incomplete. We preserved the date of both games in a baseball doubleheader and used completion dates for suspended games. We used promotion for soccer and handball, and automatic draws for all sports. Multiple views of the same games must not be added together.

- Continuous histories restart across season gaps and between the two NBA sources. Two-season blocks use consecutive, disjoint pairs with a final single season where necessary. Both start scoring at 20 prior results including a win.
- The two opening checks restart each season. They score dates with 2–19 and 20–99 prior league results including a win. Eligibility is decided before the whole date, so a group can finish partway through a round.
- Debut means the first appearance in that history. An opponent with five earlier appearances counts as established. The first five games of a returning team are a rough proxy for season changes. Only the synthetic experiment identifies a known change in strength.
- The primary score is half the sum of squared probability errors for home, draw and away. Lower is better. Log loss floors the realized probability at one in a billion for scoring. Top pick accuracy divides credit evenly among tied favorites. All three measures weight games equally. The 95% intervals resample complete leagues or simulation seeds together, 20,000 times. They describe variation across these histories.
- Every variant sees the same fixtures. In the results, `no_calibration` omits the sport slope, initial venue adjustment and league recalibration. `no_entrants` omits only the additional entrant adjustment. `no_changes` omits the extra response to recent surprises. `quick_only` uses only Quick's probabilities at the combination step. `equal_weight` fixes the mixture at half. `no_draw_prior` uses the two components' original draw estimates. Other corrections keep learning for each variant.
- The league histories informed development, including choices made after an initial comparison. The separate simulation seeds are new examples of the same generator. Prospective performance remains unverified. The protected NBA season and E1 material were excluded.

## Reproduce the comparison

Use a project checkout, locked development dependencies and the compiled filters. Follow the [source registry and license notices](../owned/plan.md) for the local league files. The five additional NBA seasons use the project-pinned [basketball data archive](https://basketball-data.billmill.org/) ending in 2022 through 2026. Put those files together in a local folder. The comparison accepts those original hashes and the project's reviewed reissues. Use the NFL schedule pinned as `nfl.csv` in [trials.sha256](../trials.sha256) for this run. Omitting `--nfl` requires the original schedule in the owned registry.

From the checkout root, set `NBA` and `NFL` to the local folder and file. This procedure reads only local data.

```sh
export PYTHONPATH=.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
uv sync --locked
uv run --locked python -m statseye._fast
for mode in opening continuous pairs simulation fresh
do
    uv run --locked python -m research.league_blend.replay "$mode" \
        --out .data/blend --nba "$NBA" --nfl "$NFL" --workers 2
done
uv run --locked python -m research.league_blend.report .data/blend .data/blend/results
```

Keep the per-game arrays local. The final command checks matching normalized input hashes and counts, then writes CSV summaries, group and season breakdowns, confidence bands, input hashes and paired intervals. The simulations use [the earlier generator](../adaptive/simulation.py) with no labels supplied to the model.
