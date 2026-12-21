# StatsEye decision record

> **The freeze was narrowed on December 21, 2026.** It now covers E1 and the NBA's 2026–27 season only. See [what is frozen and what is open](#december-21-2026--the-freeze-is-narrowed-to-e1). Where the text of December 14 and 20 says more than that, the later decision stands.

December 14, 2026 · [Live protocol](race/plan.md) · [Monitoring snapshot](monitoring-20261214.json) · [Inventory](inventory.json) · [Earlier development report](development-history.md)

**Keep the recorded market price as the benchmark. No model has established a consistent advantage after costs.** Freeze model and policy changes. Maintain the feeds, protect the observations and wait for the two existing E1 endpoints. Use the price-free predictions for scenarios and outages. All execution tests stay on paper.

## Two questions for the live comparison

Both use the last eligible forecast in the three minutes up to 30 minutes before tip. Pair predictions with a valid quote on the same snapshot and score the difference in Brier loss, informed minus price. A negative difference favors the challenger.

1. Does moving the normalized home-win price 10% toward the independent sports forecast improve game probabilities?
2. Does the frozen player adjustment improve the normalized threshold price for one near-even line per player, game and stat, conditional on positive minutes?

The [existing review code](race/evaluate.py) starts with the first complete UTC week on December 14. Its earliest review is **April 12, 2027**, allowing a week for labels. Require at least 16 populated weeks and 400 different matched games for each endpoint. Both 97.5% paired intervals must have upper limits below zero. Both must improve at least 60% of their weeks. Use the first eligible review cohort. No repeated significance calls, retraining on the review cohort, backfilling misses or automatic promotion. Even passing both tests would leave execution unproven.

### Six launch games, outside the review window

| T−30 measure | Sample | Price | Model |
|---|---:|---:|---:|
| Collector control, home-win log loss | 6 games | 0.626314 | 0.655348 |
| E1 informed, home-win Brier | 6 games | 0.214631 | 0.217582 |
| E1 informed, player Brier | 349 lines in 6 games | 0.236437 | 0.236321 |

Smaller is better. The control and E1 informed branch are different forecasts. The two slight differences in opposite directions give no reason to change the deployment. See the [timestamped snapshot with code hashes](monitoring-20261214.json). Check missing forecasts, unresolved identities, expired prices, DNPs and week coverage before interpreting a score.

## How much has been tried

At [checkpoint 7b3a18e](https://github.com/Sir-Teo/statseye/tree/7b3a18ec268693ba599cded5f1b21f0a017cb0ef/research), research contained **70 subdirectories, 342 Markdown files, 72 plan-named documents and 499 JSON files**. The [folder inventory](inventory.json) expands W1 through W590 in Markdown, including ranges and cross-references. These 590 identifiers include collectors, audits, replications and model variants. Many hypotheses share games. The archive lacks a complete denominator for every parameter choice or informal comparison. Counting labels as independent trials would misstate the evidence.

Local hashes can detect changes against this checkpoint. They cannot prove the historical ordering of plans and results. Earlier work remains exploratory, including studies with within-family corrections. Four to eight week clusters provide little information about extreme interval tails. More bootstrap draws or more correlated player lines do not add independent weeks. The first publication of E1 followed its launch. Preserve that distinction even though the six launch games are excluded from review.

## What the development results support

| Area | Useful finding | Decision |
|---|---|---|
| [Pregame outcomes and props](engine.md) | The model lost to quote probabilities on 2,270 matched player questions, 0.25596 vs 0.24725 Brier. | Retain the price reference and independent fallback. |
| [Halftime](intermission/README.md) and [third-quarter updates](restart/README.md) | Current counts drive most of the improvement over stale sports predictions. Neighboring quotes can improve hidden-line predictions on wide spreads. | No live change. Check active, tight prices separately. |
| [Execution](capacity/README.md) and [receipts](retention/README.md) | Historical bars omit book observations. Size and delay change what could be filled. | No return claim from a midpoint, next quote or simulated match. |
| [Opponent dependence](opponents/README.md) | Some joint-score improvements transferred across tennis seasons and soccer. | Useful for joint forecasts. No evidence of a general pricing advantage. |

No new candidate studies while E1 accumulates (*replaced on December 21, see below*). Keep frozen pilot journals intact and let bounded pilots expire. Do not extend exploratory pilots to chase positive subgroups. If research resumes, commit and push the plan, endpoints, multiplicity family, timing, evaluation code and exclusion rules before retrieving new outcomes. Record the published commit in each result. A change after inspecting results belongs to development.

## December 20, 2026 · Synthetic evaluation rehearsal

The only exception is engineering and testing the v3.0.2 evaluator on the invented four-team league. It may exercise a predetermined pace, weekly forecasts, incomplete schedules, result locks and paired scoring. The dates and results belong to the fixture. No real season is eligible.

Publishing this code does not start a study. The existing E1 endpoints, journals, timing and review criteria stay frozen. A matched comparison, access to real outcomes for a new study, a prospective run or a change to the forecast shown to users each requires a separate decision. No prospective window is reserved by this rehearsal.

## December 21, 2026 · The freeze is narrowed to E1

Decided by the owner. The freeze of December 14 stopped every new candidate study in every sport to protect one narrow comparison. It now protects that comparison and nothing else.

**Frozen, until E1's first eligible review is done** (not before April 12, 2027):

- E1's models, policies, endpoints, timing, cohorts and review criteria, all of `research/race/`, and its journals.
- The outcomes of the NBA's 2026–27 season, for any other study. No fit, choice, tuning or score may use them. This includes the games that the other live pilots recorded. Collecting them goes on.
- The other pilots' journals, which stay as they were written. They are not extended to chase a subgroup.

**Open again:** studies on everything else. That is every other sport and competition, and the NBA's seasons up to 2025–26. New models may be fitted and compared there.

What a study has to do has not changed:

1. The plan, endpoints, multiplicity family, timing, evaluation code and exclusions are committed and pushed before new outcomes are retrieved for it. The result names that commit.
2. Outcomes that were looked at before the plan are development, whatever they show. The four NBA seasons from 2022–23 to 2025–26 and the ten seasons of the [reliability count](../docs/trust.md) have been looked at.
3. The recorded market price stays the benchmark where there is one.
4. Nothing is promoted by a result. A change to a forecast that users see is a decision of its own.

This starts no study. Each of these still takes its own go-ahead: pushing, fetching new archives, more live collection, and the NBA test on 2026–27 games described in [the plan for moving strengths](../docs/dynamics.md), which stays on hold.

The [study register](../docs/study.md) enforces the date for the NBA's 2026–27 season. For every other real game it asks for a published plan and a person's decision that names the study.

## Operations and recovery

The live collector owns the primary feeds. E1 reads the local ledger and writes a separate decision journal. Separate receipt and depth samplers still make requests for measurements the minute ledger cannot supply. See [operations](../docs/live.md) for the current limitations and [disaster recovery](../docs/recovery.md) for snapshot and restore checks.

## 6. Reproduce and audit

Run from the repository root in a full checkout with Python 3.11 or later.

```sh
uv sync --locked --all-extras
uv run --locked pytest -q
uv run --locked ruff check src tests tools research
uv run --locked python -m tools.research_inventory | cmp - research/inventory.json
```

The inventory reads the published checkpoint from Git. A shallow clone must contain that commit. The default test command includes both test trees. See the [original reproduction guide](development-history.md#6-reproduce-and-audit) for the early benchmarks. [Live inspection](race/README.md) and [historical replay](restart/replay.sh) need the corresponding private local data. Do not infer a fresh replication from rerunning saved inputs.
