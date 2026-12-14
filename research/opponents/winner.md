# W521–530 · Does opponent dependence help predict winners?

Historical follow-up. Freeze before joining winners. Use the W508
forecasts for ATP, WTA and W452's 16 additional soccer divisions.
These samples have previously informed development. Eligible count
rows require available postgame stats, which can create selection bias.
No claim of prospective value.

1. Match exact event, competitors, cutoff, release and team order. Primary
   samples have valid initial prices. Keep reported retirements. Exclude
   walkovers and retain draws. Compare the closing probabilities only
   after predictions, on matched coverage. Opening times are approximate.
2. Compute chances of superiority as probability of a higher count minus
   probability of a lower count for shots and shots on target, reversing
   direction for tennis break points faced and breaks conceded (faced
   minus saved). Propagate the W508 four-rank workload coupling through
   both conditional laws. Integrate all count pairs. Repeat independently
   and verify that the marginals are unchanged.
3. Use the W456 initial average over four margin adjustments for soccer
   and W22's initial probability for tennis. Keep soccer draw probability
   unchanged. Predict the first side winning conditional on a decisive
   result. Exclude released draws from this binary fit. For all sports fit
   the W offset logistic model on Mondays using only released results,
   penalty 25, absolute log-odds shift capped at 0.25. Use the initial
   signed probability balance as a price-only feature. Add the two
   superiority features to that control, independently or coupled.
   Also include a count-only control on even decisive probabilities with
   log-odds cap 3. No intercept or competitor order dependence. Retain the
   initial draw mass even for this control. Verify clock perturbations and
   opposite-side symmetry. Repeat with 48h extra feedback delay.
4. Test coupled against opening, price-only and independent on half-sum
   Brier and log loss. Use W443's adjusted game and week intervals over 24
   contrasts, both halves, delay and best-game removal. Report a descriptive
   balanced-price subset using decisive probabilities from .40 through .60.
   Use W456's Bet365 economic simulation for soccer, including lower of
   opening and close, charge on profits and missing paired coverage. Tennis
   has normalized probabilities only. No economic claims for tennis.
