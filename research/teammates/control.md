# W227 · Same-clock controls for W224

Exploratory follow-up on the same 339 games. Compare W224 all to
the unaltered home-win midpoint at T−30 on winner log loss and Brier.
Also compare all four game losses to a market-only score distribution.
Use every W224 quote with the same weights. Invert each threshold as a
Gaussian location with fixed scales of 13 for margin and 18 for total.
Use the inverse-penalty weighted mean within each axis. Discretize the
margin on the W70 grid, exclude final ties, then generate a Gaussian
total given the margin, respecting parity. No training or fitted scales.

Test an intermediate control retaining W70's shape by exponentially
tilting on margin and total. Use the difference between the implied
market location and W70 mean over W70 variance on each axis, ignoring
the cross term. No player prices. Repeat paired comparisons within
each loss over 20,000 game and week draws. Require both upper bounds
below zero to claim improvement over the corresponding control. Report
the fraction of weeks won and worst leave-one-week-out difference.
