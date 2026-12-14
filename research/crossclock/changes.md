# W249 · Use changes on the same three archives

Exploratory after the W248 miss. Reuse the W246 questions and feedback
clocks, now in one three-domain run. Remove interpolation, absolute price,
level and numeric spread from the movement features. Use signed 1, 5 and
10 minute changes, missing changes set to zero, capped at two cents in
either direction. Add the mean of other visible changes, weighted by
exp(−absolute current midpoint distance / .15). For both include separate
effects for stale and wider-than-one-cent inputs. Enforce equal and
opposite corrections when all changes reverse by mirroring training rows
and doubling the penalty. Keep all W246 fitting and scoring settings.

Compare with carry, W246 local own, W246 local linked and a mirrored
own-changes-only control. Compare within league, pooled and other leagues
only. Require game and week upper bounds below zero relative to carry
and both own controls for all three leagues and both input delays.
Repeat the one-cent subset and report execution as diagnostics.
No model selection or forward validation on these reused outcomes.
