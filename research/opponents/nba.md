# W554–564 · Different-player NBA halftime contracts

Historical follow-up on W410 and W73. No combined price, no trading
rule. Can information from full count distributions improve on learning
dependence only when both prices were available?

1. Use earlier W340 players and outcomes for warmup and W340 recent
   for scoring. In each pool use the complete eligible rosters for
   learning from outcomes. For each athlete and stat select the quote
   nearest .50, then narrowest width, then lexical ticker. Select afresh
   for the tight pool (one cent or below). Combine all different-player
   pairs. Verify athlete, fixture, issue and threshold identity. Preserve
   actual contract payouts, including conflicts.
2. Stratify by unordered stat pair and teammate versus opponent. Give
   each game one vote within each learning stratum. For identical stats
   symmetrize inputs. Compare independence with three six-bin W72 tables
   carrying 50 prior games per stratum. Learn from only priced binary
   outcomes on the same pool, from all player role forecast ranks and
   realized counts, or from all counts frozen after the earlier calendar.
   Hold both marginal probabilities at the starting midpoints. Separately
   evaluate role-based quarter revisions with the same fitted dependence.
3. Refit every Monday UTC using releases through the cutoff. Give
   the outcome-only input an additional 48 hours of delay in a stress
   test, including W340 delayed forecasts for rank learning and
   probability revisions. Verify that altering unreleased outcomes
   cannot change earlier forecasts. The frozen model uses only earlier
   releases in all recent weeks. Count each game equally in scoring.
4. Primary comparison is full count dependence vs independence on
   four-state exact log loss. Also compare against the binary control,
   and compare frozen vs independence, binary vs independence and
   full with revised marginals vs independent revised marginals.
   Report Brier score for both hitting. Apply W443 checks adjusted
   over 20 comparisons (five contrasts, two losses, two pools).
   Report teammate and opponent changes descriptively. Repeated
   pairs and prior research preclude market-return conclusions.
