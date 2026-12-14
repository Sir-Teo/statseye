# W431–437 · Where does the predictive information enter?

December 14, 2026. Reuse the previously examined W245–249 NBA,
NFL and NHL totals and W420 NBA halftime props. This is exploratory
and tests a new target on known calendars. No orders or policy changes.

1. For every exact one-cent-or-tighter initial quote, predict four
   exclusive outcomes five minutes later. The line can be unavailable
   at that width, unchanged at that width, down or up. Require exact
   two-sided endpoints, also before the recorded Q3 restart in NBA
   props. Keep every initial line in the joint score.
2. Use three successive binary questions. Does a tight quote remain?
   If so, does it move? If it moves, does it go up? Fit one hierarchical
   frequency table per question with one count per side initially and
   50 observations of shrinkage toward the next coarser context. Score
   each factor in natural log units, zero for unreached questions.
   Also show conditional scores among reached questions. Compare
   total joint log loss and multiclass half Brier to global rates.
3. Separate model per panel. Use every W246 decision from 75 to 10
   minutes before scheduled start. Require exact initial prices.
   For W420 use earlier as warmup plus all recent decisions. For
   totals use W249's common two-week warmup. Issue equal times
   together and release all labels after six minutes, including
   missing endpoints. Repeat adding 48 hours. Reverse unreleased
   labels and check all earlier predictions.
4. Own context splits on midpoint within 25–75 cents, current volume
   of at least one, then absolute one-minute movement of at least
   half a cent. Use signed movement instead of absolute for direction.
   A missing prior acts like no change. Linked model adds the mean
   one-minute move of other thresholds on this game total or this
   player's statistic. Use the same binning, shared for all panels.
   On halftime props compare an additional W340 role discrepancy
   split at ±2.5 cents. Use exact historical changes for props and
   W246 price history with up to two minutes of carry for totals.
   Compare to a flat four-class table with the same signed context.
5. Primary comparisons are own versus global, linked versus own,
   linked versus flat and the halftime role extension versus linked.
   Resample paired joint log loss by fixture and week with 20,000
   draws and adjust for all 13 comparisons. Require both intervals
   below zero and improvement with extra delay, in both halves and
   after removing the best fixture. Show components even on failure.
   Secondary diagnostics include first eligible decision per contract,
   log loss on each reached branch and moves clearing both modeled
   debits with ideal access. Do not condition an order on survival.
