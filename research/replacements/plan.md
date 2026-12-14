# W278–283 · Who replaces whom?

December 14, 2026. Exploratory NBA archive reuse. Freeze before scoring.

1. W278. Use W12 audited rotations 2022–23 to partial 2026–27.
   Within regulation remove quarter boundaries and continuing players.
   Give each incoming player equal fractional credit per departure
   in a batch. Keep exact single changes as a separate target.
   At T−15 use last 30 released valid same-team games this season
   with an eight-game half-life. Results release 12 hours after tip.
2. W279. Predict a distribution over replacement candidates for each
   possible departing player in advance. Condition scoring on actual
   single departures with known outgoing players. Include unlisted
   entrants as a single outside option. Start with recent entry counts,
   smoothed and availability weighted. Compare pooled against adding
   four prior entries to directed pair counts and a symmetric alternative.
   Compare log loss, top choice accuracy and Brier in each scoring season.
   No current active roster, minute or score is visible to the forecast.
3. W280. Test whether those relationships improve W212 personal forecasts
   of minutes and shot attempts. Fit weekly ridge corrections on released
   appearances with W208 clipping and team budget reconciliation.
   Compare W212 as is, recalibration including marginal substitution and
   workload history, adding directed or symmetric links and a deterministic
   wrong-player control. Score minutes MSE including absences, attempts
   MSE conditional on appearing and five-stat average relative RPS. Also
   report players with at least one other teammate now projected below
   10% participation who averaged at least 25 regulation minutes in the
   last ten eligible team games. No filtering by actual absence.
4. W281. Primary window seasons ending 2025 and 2026 with 2023–24
   available for training. Require both seasons favorable and simultaneous
   paired weekly intervals excluding zero against W212 and the no-link
   recalibration. For conditional RPS require at least 0.1% reduction
   vs W212. Keep partial 2027 separate. Report 48 extra hours of delay
   on new history and correction stages and intervene on unreleased data.
5. W282. At T−14, use W170 one-cent books on known candidates and compare
   payout MSE vs midpoint. Apply the directed model's conditional count
   difference vs no links using the same probit mapping as W273. Also
   check a blend correcting W212 and a symmetric alternative. Require
   lower payout MSE by week and game and positive volume-filtered paper
   profit lower bounds at every delay with positive net after removing
   the best game. Keep existing observers unchanged.
6. W283. Verify temporal invariance and evaluate replacement rankings
   separately on the high-workload absence group. For each eligible
   team game, pick the largest projected increase over that player's
   own recent unconditional role among other candidates and report
   realized lift in minutes and attempts for the chosen player, including
   absences. Keep paired uncertainty by game and week. No causal claim.
