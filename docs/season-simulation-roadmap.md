# StatsEye implementation brief through v3.0.0

Build a competition simulator that can answer **“Given everything known at this instant, what could happen from the next possession through the championship, and which games matter most?”** Start with the NBA. Prove the design transfers to a league with draws and an elimination tournament. Every answer should trace back to the same set of simulated seasons.

This is a proposed engineering sequence based on `engine-v1` at `2ecec42`. Recheck the branch before starting and retain any fixes already landed. Version numbers below describe proposed milestones. The interfaces are design targets.

## What to deliver first

Ship a runnable, offline example that takes a date, a frozen schedule, known results, a transparent matchup provider and a seed. Show the standings at that date, the distribution of final records and seeds, the probability of each postseason path and one inspectable championship run. Force the outcome of one remaining game and show how every team's chances change. Make this work on a four-team fixture before scaling to the NBA.

Work in small, independently testable changes. Complete the available engineering work in order. If an input is missing, keep the example runnable with an explicitly synthetic fixture and report exactly which real-data claim is blocked.

## Operating boundaries

> **Since December 21, 2026** the freeze covers E1 and the NBA's 2026–27 season only. [The decision record](../research/decisions.md#december-21-2026--the-freeze-is-narrowed-to-e1) stands where this brief says more.

- Follow the [decision record](../research/decisions.md). During E1, use deterministic fixtures, supplied probability tables, existing frozen outputs and historical reconstruction for engineering checks. Preserve model parameters, policies and evaluation cohorts. Defer new candidate studies, fitting, tuning and performance comparisons.
- Keep the live follower, collectors, receipt files, `research/race/`, E1 journals and original data untouched. Replay saved responses into temporary ledgers. Use no additional network polling. Keep simulated records in memory or a separate simulation store. Never append them to an observed ledger.
- Treat April 12, 2027 as the earliest E1 review. Research requires a separate decision to reopen it. Follow the existing publication and preregistration requirements before retrieving new evaluation outcomes. No automatic model promotion.
- Preserve unrelated work. Make local commits by milestone when authorized. Leave pushing, production changes and additional collection for explicit authorization.

## 0. Close the remaining timing gaps

Fix these before describing any output as timing-faithful. Reproduce each failure on the starting revision and keep a regression test.

1. In [api.py](../src/statseye/engine/api.py) and [grammar.py](../src/statseye/engine/grammar.py), determine receipt evidence at the **first showing** of a checkpoint. If there were no snapshot records through that instant, preserve the action-only fallback. Adding a first snapshot 70 seconds after a cutoff must leave the previous sighting, coverage, eligible events, forecast ID, replay and score unchanged.
2. Bound [feed health](../src/statseye/engine/health.py) by response arrival. A request in flight can count as initiated. Its status, contents, digest and reconstruction must remain unknown. Record completion time for failures. Treat old failures without that timestamp as timing-unknown. At Cleveland's 2026-12-16T02:44:21.604025Z cutoff only nine responses are available. The tenth arrives at 02:44:21.670508Z.
3. In [follow.py](../src/statseye/engine/follow.py), confirm suspicious withdrawals by missing action ID across distinct chronological snapshots. A reappearing ID clears its count. Three different truncated lists must never confirm every missing ID merely by reaching a counter of three. Preserve atomic ordering. If a safe partial reconciliation is ambiguous, hold the snapshot and explain why. Test repeated, stale, failed and interrupted polls and process restarts.
4. Share one explicit timing policy across sightings, coverage, warnings, replay, scoring and health. Retain 120 seconds as the documented default. Separate intentional pregame waiting from active gaps. Keep scoreboard and play-derived scores independent.
5. Pin the Cleveland replay and a bounded Portland replay by digest. Portland play `401910116320` first appeared at 05:12:44.582071Z after the 05:11:23.881005Z halftime receipt on December 16 UTC. A later reading may revise turnover history. The halftime input, turnover count and forecast at the original cutoff must remain unchanged. Use only a prefix if collection is incomplete.

## 1. v2.8.4 — Freeze a competition at a cutoff

Build a read-only season snapshot. Reuse [identity](../src/statseye/engine/identity.py), [participant perspectives](../src/statseye/engine/relative.py), [lineups](../src/statseye/engine/lineups.py), the event rules and ledger views. Keep official competition standings separate from descriptive `merged.records()`.

- Pin the schedule, results, action, identity, membership and availability views. Record scope, watermark, cutoff, source basis, precedence, identity confidence, format version and input digests. Interpret all dates in explicit time zones.
- Represent seasons, conferences, divisions, stages, groups, rounds, series, venues and qualification slots. Version the rules by competition and season. Keep stable fixture IDs across rescheduling.
- Classify each canonical fixture as settled, in progress, upcoming, postponed, canceled, unresolved or conditional. Reconcile duplicates and reversed sides. Report unknown orientation and conflicting results. Preserve the distinction between a missing fixture, a bye and an opponent to be determined.
- Compare schedule coverage with the season's expected totals and each team's obligations. Account explicitly for games with special standings treatment. Require a source for every remaining game or a documented rule that generates its slot. Never silently omit fixtures to complete a projection.
- Reconstruct records from settled results exactly once. Retain head-to-head, division, conference and score totals needed for ranking. For a game under way, continue from an eligible state using a compatible provider or mark the projection unsupported. Never replay a live game from tip as though it were unplayed.
- Distinguish a schedule known at the cutoff from an archive reconstructed later. Label historical assumptions and hypothetical fixtures. Never use the final season schedule to claim prospective coverage without evidence of when it was known.

**Exit test.** A postponement, a duplicate game, a reversed listing, a corrected result, a trade and a late alias resolution all coexist in one fixture. Inserting later facts leaves the earlier semantic snapshot and simulation ID unchanged. Pinning a prior watermark reproduces the original answer after a backfill.

## 2. v2.8.5 — Simulate the regular season

Separate the competition rules, matchup provider and sampler. A provider must answer a hypothetical matchup from the frozen inputs, including teams that have no scheduled head-to-head meeting yet.

- Start with a supplied matrix and exact enumeration. Add a read-only adapter to an existing frozen rating snapshot where supported. Inspect [strength.py](../src/statseye/strength.py). State whether strengths are fixed and whether games are conditionally independent. Keep all simulated state local to its draw.
- The archived [NBAPaths adapter](../research/paths/adapter.py) requires stored pregame inputs. Never reach forward for future rosters, lineups, prices, injuries, actual starts or results. A winner-only provider supports records. Any ranking rule requiring point differential needs a coherent score provider or an explicit unresolved result.
- Simulate one shared outcome per fixture per draw. Update both sides, head-to-head records and standings from that outcome. Apply legality checks at the game and competition levels. Respect simultaneous events and prevent a result from affecting an earlier or concurrent decision.
- Derive random streams from a stable seed, draw index, competition, scheduled fixture or bracket slot and purpose. Preserve the draw prefix when increasing sample size. Reordering teams, changing worker count, batching and resuming must reproduce the same trajectories. Use paired streams for comparisons.
- Enumerate all outcomes of a four-team toy league with six binary games. With equal independent chances there are 64 equally likely schedules. Each team expects 1.5 wins, total wins equal six, and each team goes undefeated with probability 1/8. Add unequal probabilities and partially completed schedules. Compare Monte Carlo estimates against the exact oracle with a stated error allowance.

**Exit test.** Publish distributions of remaining and final wins, losses, margin where supported, rank, threshold probabilities and joint outcomes. Show uncertainty, missing inputs and an inspectable path. An already completed schedule has a single deterministic regular-season outcome.

## 3. v2.8.6 — Make rankings auditable

- Implement separate season-versioned ranking rules. Verify the applicable competition documents and record sources and effective dates before claiming official parity.
- Support two-team and multi-team ties, restarts after a team separates, unequal numbers of games, head-to-head mini-tables and the exact eligibility criteria required by that season.
- Return a trace showing which criterion decided each rank, the evidence used and who remained tied. Preserve unresolved ties explicitly. Never use dictionary order, alphabetic order or an arbitrary coin flip to determine a consequential seed.
- Distinguish mathematical clinching and elimination from observing zero or all successes in a Monte Carlo sample. Provide a proof or label the statement as an estimate.

**Exit test.** Reconstruct one completed NBA season from independently sourced results and compare every official seed. Include adversarial tie fixtures with independently calculated outcomes. Report unresolved cases before enabling downstream bracket claims.

## 4. v2.8.7 — Generate the postseason dynamically

Implement play-in qualification, bracket construction, home court, series schedules, elimination, advancement, conference winners and the Finals. Generate later games only once their participants are determined in that draw. Respect games and series already completed at the cutoff.

- Distinguish direct qualification, play-in participation, making the playoff field, reaching each round and winning the title. Define the denominator for each probability.
- Track series length, matchup probabilities, upsets, sweeps, home court and paths to the title. Require actual or explicitly assumed dates when a provider depends on rest or travel.
- Validate a symmetric series and a small bracket against exact recursion. A completed best-of-seven stops at four wins. In a synthetic four-team symmetric knockout with fair independent games, each team has a 25% championship chance.
- In every resolved draw, each seed has one owner, eliminated teams never return and exactly one champion exists. Summed advancement probabilities must equal the relevant field sizes. Refuse or clearly separate unresolved draws and quantify their mass.

**Exit test.** One seed reproduces an entire season through the last game. Reopen the path at any saved checkpoint and reproduce the same continuation.

## 5. v2.8.8 — Make scenarios the main product

Expose a shared season distribution through a small typed API. The following names are illustrative.

```python
season = engine.season("nba", "2027", as_of=cutoff)
print(season.audit())
future = season.simulate(draws=100_000, seed=42)
cle = future.team("CLE")

future.standings()
cle.wins.quantiles([0.05, 0.50, 0.95])
cle.seed_distribution()
future.probability((cle.wins >= 50) & cle.makes_playoffs)
future.given(cle.seed <= 4).probability(cle.champion)
future.matchup("CLE", "BOS", round="conference_finals")
future.path(draw=1042)
future.explain_seed("CLE", draw=1042)
future.leverage(target=cle.champion)
```

Ship three distinct operations.

1. **Condition on a possible future.** Filter or reweight existing paths. Report retained probability, effective sample size and Monte Carlo error. Refuse zero-support conditions. Distinguish an impossible event from an unobserved rare one.
2. **Intervene and rerun.** Force a future game outcome, alter a future availability assumption or change an eligible schedule input. Regenerate affected paths with paired randomness. Never change a settled result in an ordinary projection. Require explicit counterfactual mode for historical edits. Unsupported injury or lineup effects must fail clearly.
3. **Explain a change.** Compare two dated projections. Attribute changes through documented sequential replays of results, schedule changes, roster news and revisions. Report order dependence and residuals. Describe leverage as the difference in conditional probabilities or as a paired intervention, whichever was actually calculated.

**Flagship question.** Which remaining game matters most for Cleveland's playoff chances, including games Cleveland does not play? Show chances given each winner, baseline chance, probability of each branch, paired uncertainty where applicable and the likely route through the standings. For exhaustive conditions, the weighted branches must recover the baseline.

## 6. v2.8.9 — Ship an inspectable season explorer

- Deliver a Python example, a CLI and a local interactive report using the existing reporting conventions. Include a cutoff picker, projected standings, win distributions, seed heatmap, playoff bracket, matchup matrix, schedule leverage and baseline-versus-scenario comparison.
- Let a user open any probability, inspect supporting draws, view a tiebreak explanation and trace the data and assumptions. Show observed and simulated games distinctly. Surface the largest data gaps at the top.
- Export plain JSON definitions and results plus CSV tables. Record content-based snapshot and simulation IDs, source pins, model and rules versions, seed, sampler version, draws, effective draws, conditional support and removed illegal mass. Keep operational timestamps outside the semantic ID.
- Target 100,000 regular-season and postseason paths on CPU in bounded batches. Stream summaries and regenerate individual paths by index. Benchmark 1,000, 10,000 and 100,000 draws with hardware, elapsed time, peak memory and reproducibility results. Report measured limits. Never manufacture a performance claim.
- Extend capabilities, audit and coverage. Classify each output as supported, conditional on an assumption, or unavailable with a reason. Separate sampling error from model and data uncertainty.

**Exit test.** From a clean offline checkout with bundled synthetic inputs, a single documented command generates the report. Repeating it produces the same numeric artifact and IDs. A full-size synthetic NBA-format fixture exercises all rounds. A real-data demonstration is labeled with its actual coverage and provenance.

## 7. v2.9 — Generalize the competition and game engines together

| Milestone | Implementation | Evidence required |
|---|---|---|
| 2.9.0 | Map opportunities, exposure, attempts, conversions, control changes and outcomes while retaining sport-specific detail | Existing reducers and forecast hashes retain parity where semantics are unchanged |
| 2.9.1 | Derive possession, drive, soccer sequence and tennis service-game hierarchies from versioned actions | Child segments reconcile to game totals, including corrections and incomplete segments |
| 2.9.2 | Add a soccer league with draws and a tennis knockout draw using the same competition runtime | Exact small examples, verified competition rules, correct promotion or qualification slots where supported, byes, retirements and walkovers |
| 2.9.3 | Extend roster intervals, substitutions, role, workload, rest, travel, surface, availability and opponent context | Every field exposes provenance and missingness, with no future membership or lineup leakage |
| 2.9.4 | Build a rules-driven trajectory runtime for actions, periods, games and seasons | Synthetic next-action policies terminate legally. Replaying the action stream reconstructs the same result and bracket |
| 2.9.5 | Add a shared evaluation harness and data manifests | Frozen and synthetic checks cover calibration, accuracy, coherence, coverage, forecast identity, timing and resources |

Extend participant analytics alongside this work. Include possession-adjusted statistics, exposure, quantiles, distributions, rolling windows, cohort comparisons and uncertainty that respects repeated teams and seasons. Keep descriptive comparisons separate from predictive experiments. Preserve the existing soccer and tennis reducers. Soccer league points, tennis draw progression and NBA seeding belong to competition rules.

## 8. v3.0.0 — Learned dynamics after research authorization

**Alpha.** Begin with one sport. Compare frozen direct forecasts, empirical transitions, partial pooling and one learned next-event candidate under a preregistered protocol. Rules decide what is legal. The model supplies probabilities for event type, timing, actor and outcome. Feed the resulting paths into the same game and season interfaces.

**Beta.** Test transfer on held-out competitions, seasons and sparse participants. Compare independent models, partial pooling, shared architecture and a shared encoder with sport-specific outputs under matched data and compute. Measure negative transfer. Use richer models only when the study supports them.

**Release.** Require three gates covering accuracy with calibration, temporal integrity, and coherence with coverage. Predefine endpoints and tolerances by question family. Include winner, totals, joint and conditional questions, next-event forecasts, final records, seeds and advancement. Treat a season as a dependent unit for season-level conclusions. Simulated draws measure numerical precision and never increase the number of observed seasons. Keep the market comparison where appropriate and retain the best validated per-sport provider if transfer fails.

## Handoff for every milestone

Provide the commit or working-tree diff, one runnable example, tests and mutation results, archive pins, performance measurements where relevant, unresolved cases and the next executable milestone. Run focused tests as you develop, then the default suite, available archive checks, lint, format and inventory checks. Report skipped checks and preserve existing baselines. The [engine guide](unified.md) is the reference for current interfaces and archive switches.

The final demonstration should move continuously from a recorded game state to an audited standings table, a reproducible title distribution, a paired scenario and one complete trajectory explaining the answer.
