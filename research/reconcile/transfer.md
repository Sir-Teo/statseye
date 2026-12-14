# W452–460 · Replicate on other soccer divisions

The six W444 calendars suggest that learning the success rate from
workload improves joint forecasts over W392. Restoring both marginals
fully worsened joint scores in all six, while a learned blend gave
small improvements in five. Freeze this test before reading shot
counts in W29's other 17 divisions. W29 already measured match
outcomes here, so only the new shot questions are a replication.

1. W452. Use the 2022–2027 pinned W29 files and exclude the five W391
   competitions. Read all finished matches regardless of prices.
   Record missing and invalid shot pairs. Include every division with
   at least 100 valid games in the two warm seasons, fixed at the
   start of 2023–24. Use complete shot pairs within those divisions
   for shot scoring and fitting. Preserve all W29 priced fixtures for
   outcome scoring even with unavailable shot fields. Retain the
   partial 2027 season as a separate check. Keep original UK times,
   30-minute decisions and 12-hour releases.
2. W453–455. Repeat W391 weekly update and W438 workload curves
   unchanged, pooled across eligible divisions. Train trees on the
   first two seasons, then update leaves and rate adjustments after
   feedback. Use home and fixed division indicators, entity and
   opponent released history. Repeat extra two-day delay and
   unreleased outcome mutation. Compare workload against W392
   historical rate and W438 constant offset. Compare W449 mixture
   against workload. Also record W445 against workload. Freeze
   primary exact joint log loss on the full three subsequent seasons.
   Report partial season scores with the same rules, by division
   and pooled. Correct intervals over four comparisons in each
   window. Require improvement in both halves, leave-one-game,
   delayed mean and both simultaneous 95% intervals. Report
   direct versus derived success ranked probability scores.
3. W456–458. Can these counts anticipate outcomes beyond the W30
   market average? Include all W29 fixtures with initial prices,
   restricting to eligible divisions. Features must exist before
   their own match even if that match has no shot observations.
   Take the last 15 released games with valid counts per team,
   shrunk with five zeros. Compare three historic balances, each
   signed relative to the opponent in those matches. Use goal
   difference divided by two, shots divided by ten and on-target
   shots divided by four. Subtract the previous initial market's
   home-minus-away win probability in the team's orientation
   from each scaled difference. Use the home-minus-away difference
   of these averages for a new game. Count histories for earlier
   games require valid initial prices. Use a common history for all
   three signals. Delay all feedback an extra 48 hours and perturb
   future goals, shots and targets.
4. Keep draw probability fixed. Forecast half the signed home-away
   difference as an additive residual on the W30 average using the
   numeric residual replay with penalty 100 and cap .03, respecting
   the probability simplex. Start on warmup fixtures. Compare goal
   history, both shot histories together and all three against the
   original average, plus all three against goals. Require W453's
   rules for half Brier and log loss, eight checks per window.
   Also score the closing average for reference where available.
5. W459–460. Keep W30's Bet365 3% projected surplus and 2% charge on
   winnings. Require positive performance in every full season and
   the partial season at the original price and after a move to the
   worse of initial and closing Bet365 (missing closing gives zero,
   never change side). Require adjusted paired game and week bounds
   against abstaining and report counts. Prices are asynchronous
   archive proxies. No live routing or orders.
