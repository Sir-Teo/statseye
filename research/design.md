# StatsEye design · Forecasting with incomplete information

December 13, 2026 · Proposed architecture and a runnable NBA minutes experiment

**Design around one question.** Given everything we had received by a specific time, what is the distribution of outcomes for this event, and how does it change if one assumption changes?

## 1. A forecast is a reproducible decision

Use one Python package and one forecast function for live use, research and replay. Keep storage, sport rules and models behind small interfaces. The first deployment can be a local process with Parquet files, DuckDB and a lightweight transactional ledger. No server or accelerator required.

```python
# Proposed API. Only the historical minutes example at the end is implemented.
snapshot = store.as_of(game_id, issued_at)
base = engine.forecast(snapshot, bundle, seed=42)
late_scratch = engine.forecast(snapshot, bundle, seed=42,
                               overrides=[Out(player_id)])
comparison = compare(base, late_scratch)
```

Persist each forecast with its issue time, scheduled start as then known, input snapshot ID, data quality flags, feature version, model and calibration versions, training cutoff, random seed, runtime and scenario parent. A hypothetical override applies only to its branch. Confirmed news becomes a new observation and a new baseline. Store corrections as additional versions.

Use the same random draws when comparing branches. If a star is questionable, expose the forecast conditional on playing, conditional on sitting and the probability-weighted mixture. For correlated absences, model the joint availability states. Show the difference between the original mixture and forcing an absence separately from the full plays-versus-sits difference.

**Illustrative calculation.** With a 60% chance of appearing and team win probabilities of 58% if playing and 46% if absent, the baseline is 53.2%. Confirming the absence moves it to 46%, a drop of 7.2 percentage points. Subtracting the full 12-point gap would count some of the risk twice. These probabilities are invented to illustrate the calculation.

## 2. Accept diverse inputs and control their meaning

Keep the original source payload or a permitted reference and content hash. Adapters convert source-specific IDs, units and timestamps to a common envelope. Store the main facts in typed tables, with separate tables for schedules, roster memberships, reports, box scores, play events, tracking aggregates, contextual data and prices. New sparse stats can enter a typed extension table until they warrant dedicated columns.

| Required concept | Examples and behavior |
|---|---|
| Identity | Sport, competition, season, game, participant, team, source-specific ID and historical mapping version. Quarantine ambiguous matches. |
| Meaning | Metric ID, version, unit, denominator, scope, period, producer and definition. Distinguish per-minute, per-possession and per-game rates. |
| Time | Event or effective interval, published time, system receipt time, usable time and superseded revision. Keep all times in UTC, with local schedule context. |
| Availability | Observed zero, unreported, not applicable, stale, conflicting, invalid or source down. Record age, confidence and selection reason. |
| Quality | Schema and unit validation, duplicates, source coverage, late revisions, impossible values and team reconciliation. |

A fact can describe a future event. A schedule change for tomorrow is usable once received. A correction to yesterday's box score received tomorrow is unavailable today. Select the newest eligible revision by the forecast cutoff, including the time it took to process. Respect source semantics for a complete report versus an incremental change. See [point-in-time joins](https://docs.feast.dev/getting-started/concepts/point-in-time-joins).

Each derived feature declares dependencies, calculation window, minimum observations, missing-data policy, unit, version and tests. Recompute only affected descendants. Standardize each input once. Keep a feature only after testing its incremental contribution on future dates, including latency and missingness. Track competing definitions of a stat separately.

| Problem at issue time | Proposed response |
|---|---|
| Player unlisted or team has no report | Distinguish a complete submission from unknown coverage. Estimate participation from recent role and availability history. Show uncertainty. |
| Status changed late | Rebuild affected rotations, both teams' opportunities, game distribution and props. Keep the pricing snapshot separate. |
| Data provider outage | Use a validated reduced-input model. Train and test with entire sources hidden, including multi-day outages. Preserve the reason for fallback. |
| Rookie or trade | Borrow strength from comparable roles and league priors. Carry skill across teams while relearning minutes, lineup and usage. |
| Missing prices or stale quote | Publish the independent sport forecast. Suppress comparisons requiring a valid two-sided price. |
| Impossible roster or conflicting overrides | Identify the inconsistency. If a feasible forecast cannot be supported, abstain for the affected outputs and record lost coverage. |

## 3. Basketball model

1. **Estimate evolving skill.** Maintain separate, partially pooled estimates for player usage, shot types, conversion, assists, rebound chances and defensive impact. Update with new outcomes using learned shrinkage and decay per stat. Estimate teammate- and opponent-adjusted effects with regularized regression. Separate durable skills from team and role effects.
2. **Predict opportunity.** Model availability, entering the game, starting and minutes conditional on playing. Model a coach's rotation and likely replacements using previous substitutions and simultaneous lineups. Sample realistic lineups with five players per side. Require 240 team-minutes in regulation plus 25 per overtime. Enforce no minutes for absences and any explicit caps. Include an uncertain reserve pool when coverage is incomplete. Never blindly rescale a partial rotation.
3. **Generate outcomes.** Start with direct boosted and regularized distributional models for margin, total and individual stats. Build a separate simulator that draws shared pace, lineups, usage, possession outcomes, fouls, game state and overtime. Attribute each made shot, assist and rebound consistently. Wins and all player combinations can then be derived from the same draws. Validate the simulator against the simpler models before preferring it. Label independently calibrated marginal forecasts and never multiply them to infer joint probabilities.
4. **Use prices carefully.** Issue a sports-only forecast, a market benchmark and an optional combined estimate. Train the combination on past out-of-sample predictions. Test a regularized correction to the market's log odds. Use quotes available at the same time and threshold. For a hypothetical injury show the independent scenario first. A quote may already reflect that injury or become obsolete after it. A future closing price is a later comparison.
5. **Explain the change.** Show sources, timestamps, alternatives, status probabilities, redistributed minutes and opportunity changes, uncertainty intervals, model disagreement and the historical performance of this input configuration. Use paired scenario reruns to explain changes. Treat feature contributions as model behavior. Counterfactual accuracy is not directly observable for the unrealized branch.

For prop thresholds report over, under, push and void using the relevant participation and settlement policy. A player's did-not-play outcome can mean zero minutes for the rotation model and a void for a quoted prop. Keep those tasks separate.

## 4. Replay, evaluation and promotion

Use [rolling-origin evaluation](https://otexts.com/fpp3/tscv.html). Autoregressive features use past values. Walk-forward evaluation tests the entire process at successive cutoffs. A multi-day projection must simulate unknown intermediate results until actual outcomes have arrived.

- Advance the clock through data receipts, forecast deadlines, lineup updates and outcome releases. At each deadline run the same code used in production. Update state only when results become available. Keep all related rows for each game in the same evaluation fold.
- Start at 24 hours, 30 minutes and 5 minutes before scheduled tip, plus a separate event-triggered stream. Score fixed deadlines even if news never arrives. Compare revisions around late announcements on identical games.
- Fit preprocessing, feature selection, parameters and calibrators inside past-only folds. Compare expanding and rolling training windows. Update lightweight ratings after games, refit larger models on schedule, and reproduce that schedule in replay. Never tune on the final evaluation period.
- Preselect primary metrics. Use log loss for wins and listed binary props, CRPS for full distributions and minutes MAE for rotation diagnostics. Also report Brier, reliability curves, interval coverage, margin and total error, joint-event scores, latency, abstentions and compute cost. Group comparisons by week or game to respect correlated outcomes.
- Compare history-only, market-only, independent and combined models. Inspect outages, trades, questionable players, postseason, new coaches, major scratches and early-season games. Challenge each new source by removing it. Evaluate improvement and uncertainty across seasons before promotion.
- Freeze the current version and run challengers alongside it on future games. Track every trial, keep a rollback version and monitor data delays, calibration drift and performance by group. Historical work already viewed is development evidence.

**Release tests.** Removing all future records leaves the earlier forecast identical. A late correction changes only later baselines. A report outage triggers the documented fallback. Overrides leave the source data intact. In each simulation, player points add to team scores, combined props equal their components, team minutes balance and probabilities cannot increase as the threshold rises.

## 5. Resource and scaling policy

Start on a laptop with CPU histogram boosting, regularized models and incremental player states. Read only required Parquet columns and seasons. Cache rolling features by snapshot, use sparse matrices for lineup regression and batch the simulator. Increase simulation draws only until numerical uncertainty is small enough for the decision. Track numerical noise separately from real outcome uncertainty. For independent simulations near 50%, 10,000 draws give roughly 0.5 percentage points of Monte Carlo standard error.

Profile on a single thread first. Record peak memory and median and tail latency. Limit workers so each model does not spawn its own full thread pool. Batch retraining separately from the lightweight game-day path. Consider a GPU model when its improvement persists on the same evaluation rows and justify it against a CPU alternative, including any distillation loss.

Share time, identity, storage, distributions, evaluation, scenario handling and model registration across sports. A sport module owns eligibility, opportunity units, permissible transitions, scoring and settlement. Basketball allocates possessions and minutes. Baseball allocates innings and plate appearances. Soccer must allow draws. Keep the same evaluation protocol while changing sport-specific models.

## 6. Runnable experiment

[Script](minutes.py) · [Benchmarks](minutes-results.txt) · [Example override](scenario.txt) · [Source hashes](minutes.sha256)

Tested on Python 3.9.6. These are research dependencies for the experiment. The script downloads about 9 MB from the [NBA archive](https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md) into a temporary directory. The archive is mutable and a checksum change produces a warning.

```sh
python3 -m venv /tmp/statseye-minutes
/tmp/statseye-minutes/bin/python -m pip install -r research/minutes-requirements.txt
/tmp/statseye-minutes/bin/python research/minutes.py
/tmp/statseye-minutes/bin/python research/minutes.py --out 0022500260 203999
```

Training starts in 2021–22. For each of 2024–25 and 2025–26, fit on prior seasons only, then update player histories game by game. Select players appearing in at least five of the prior ten regular-season games for the team, including zeros for subsequent nonappearances. This pregame selection misses some returnees, rookies and infrequent reserves, and may include recently traded players. The evaluation includes 50,115 player-team-game observations. It differs from the earlier appearance-only study.

The model uses prior minutes, variability, appearances and days since the team's last game. The next version adds injury status indicators, team report presence and report age. The last adds the sum and maximum prior mean minutes of other qualifying players listed out. These are small histogram gradient-boosted regressions. The benchmark tests their raw predictions. The manual scenario separately forces Out players to zero in both branches and uses history alone if the team has no report rows.

| Minutes MAE ↓ | History model | Add status and report context | Add teammates |
|---|---:|---:|---:|
| 2024–25 | 6.90 | 4.75 | 4.58 |
| 2025–26 | 6.77 | 5.09 | 4.96 |
| Combined | 6.83 | 4.92 | 4.77 |
| Another player averaging 25+ minutes out, subject not tagged out | 6.76 | 6.09 | 5.65 |
| No game report, 506 observations | 8.54 | 8.92 | 8.85 |

The teammate contribution reduced MAE by 0.151 minutes, with a paired week bootstrap 95% interval of 0.122–0.187. Missing-report evidence covers few games and is exploratory. This replay uses the latest archived report published at least 30 minutes before the archived scheduled start. The source retains selected reports, reconciles IDs retrospectively and lacks our historical receipt times. There is no guarantee of exact real-time availability. This test measures minutes only.

The command uses Denver on November 19, 2025, with an artificial absence for Nikola Jokić. His estimate drops from 34.71 minutes to zero. The model raises Jonas Valančiūnas from 12.22 to 18.12. It sees aggregate missing minutes, with no knowledge of positions or replacement matchups. Covered players sum to 210.70 minutes before and 199.75 afterward. A roster-aware constrained allocation model is the next experiment. Neither the partial rotation nor an unobserved hypothetical outcome should be treated as a validated forecast of the final score.
