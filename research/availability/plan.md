# W261–266 · Can market activity improve the probability of playing?

Exploratory on previously studied games. Separate basketball participation
from exchange payout. Keep the live W10 observer fixed.

* W261. Use all W9 candidates for the 2025–26 and partial 2026–27
  seasons. Recover listing evidence at 90, 32, 30 and 15 minutes to
  tip from W3 and D1 metadata. Require both creation and opening
  through the cutoff, match event, player and team. Count distinct
  products and thresholds. No final contract status, duration, payout
  or participation in the features. No listing is ambiguous.
* W262. Predict positive minutes by correcting W9 log odds. Compare
  W9, a sports-only correction, listing presence alone and a combined
  correction with breadth and posting time. Use W9 role history,
  current status and no future update. Update weekly on released
  outcomes. Ridge penalty 10, max log-odds change 3. Retain no-book
  games. Test from the first Monday after four weeks of 2025–26.
  Report both seasons and the clock with no report at T−30.
* W263. In the partial season use W42 and W168 minute histories,
  including cleared books. Only visible bars can furnish features.
  Compare presence, activity and recent changes against W9 and the
  sports-only control at T−32, T−30 and T−15. Reset all corrections
  and use two weeks of warmup. Include a two-minute input delay.
* W264. Compare the T−32 adjusted forecast with W9 at T−30 on
  identical players to measure how much of the next update is already
  recoverable. Include uncertain statuses and absences separately.
  Never use the later report to select a forecast.
* W265. Repeat feedback with 48 additional hours of delay. Change
  hidden labels and future prices, require earlier forecasts and
  features unchanged. Check home/away and exact event cutoffs.
* W266. Propagate participation into unconditional minutes and points,
  keeping conditional performance fixed. Include nonappearances as
  zeros. Evaluate errors over all eligible players.

Primary endpoint Brier, secondary log loss and calibration. Use
20,000 paired game and week resamples with simultaneous intervals
within each season, lead, subset and metric. Require superiority over
both W9 and the sports-only correction to prefer a market feature set.
These are archived timestamps. Forward validation on actual receipt
times would still be required. No simulated profit claim.
