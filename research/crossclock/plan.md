# W239–244 · When game lines move, what is left for player forecasts?

Exploratory, reuse the W233–235 games and players. The total histories
after T−30 are a new input. Freeze the live W236–238 experiment.

* W239. Recover every eligible full-game total ladder from the D2
  metadata, including missing and stale T−30 contracts. Acquire minute
  bars from T−93 through T−5 and verify settlement and D2 overlap.
  Pair with W39 spreads and W7 home winners. Require the original
  snapshot to be recovered before scoring.
* W240. Separately change the price clock to T−90, T−15 and T−5
  with W233 E1 game estimates fixed at T−30. T−90 is a stale-price
  diagnostic, never a T−90 forecast. Compare game performance to the
  same model at T−30. Include all and the W227 simple baseline.
* W241. Apply the W234 allocation to each score model on the same
  D1 and W24 player probabilities with W9 T−15 participation. Compare
  changes to unconditional and active RPS and log losses against the
  T−30 game quotes. Keep the actual forecasting clock explicit.
* W242. For W235 one-cent lines at T−14, T−12 and T−10, compare fixed
  eight-cent capped revisions of midpoint. Use each of W24 and D1,
  and the level change from base to T−30, level to T−15, change from
  T−30 to T−15 alone, and simple change from T−30 to T−15. Compare
  settlement Brier, five-minute midpoint movement and W170 execution.
  No T−5 input is allowed in these decisions. Require simultaneous
  superiority over the midpoint and the W170 cost tests at every
  lead. Keep movement and settlement distinct.
* W243. Decompose improvement in Brier into signal, squared adjustment,
  signal on qualifying orders, missed volume and delayed matches. On
  matches decompose settlement P&L into residual against initial midpoint,
  half-spread, price improvement and rounded fee. Show signal and
  outcomes after one-contract-per-game filtering. Compare without the
  strongest game and separate exact quote from volume-qualified outcomes.
* W244. Learn a capped settlement correction sequentially using the
  game revisions, raw sports disagreement and a separate market-only
  control. Include delayed and perturbed-label controls, only update
  when an earlier settlement is available. No retraining on future
  bars. Require the same W170 tests. Treat signals as exploratory.

Report paired 20,000-draw game and week intervals within metric and
deadline, as in W233. The same games, players and outcomes recur.
There are only eight weeks. None of these combinations can demonstrate
a realizable fill from a minute candle or serve as forward validation.
