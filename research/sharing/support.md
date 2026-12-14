# W256–257 · Restrict unsupported predictions

W255 partition 4 showed a large miss in NFL when wide-book features
were absent in the initial local history. The shared coefficient can
be large in raw units when a training column is constant. Treat all
results as exploratory and include all partitions.

* W256. Freeze each locally constant feature to its only observed
  value. Keep the W250 fit unchanged. As a separate sensitivity,
  clip every feature to the local training interval. Derive limits
  from finite released training pairs only. Check chunked and batch
  limits. Include both input delays and full history.
* W257. Repeat both earlier and later evaluations. Compare the two
  guards on the all-slopes model with the original, carry, local
  and the extra-penalty control. Average losses across partitions
  within row before testing. Include worst partition and count
  wins against independent local training. Use the W255 uncertainty
  settings and retain game-balanced diagnostics. Inspect one-game
  fits and the prevalence of unsupported rows. No strategy change.
