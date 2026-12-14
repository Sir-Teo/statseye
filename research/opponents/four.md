# W531–540 · Joint forecast of four counts

Use the ten W508 samples, keeping all previously chosen pairs. No price
or game result input. This is a follow-up to the W508 checkerboard
control outperforming the smooth model on tennis. The data have been
used before. Keep both individual W443 tables fixed. Score the exact
four counts as a single event, including zero attempts. Explicit
four-dimensional arrays are unnecessary.

* For each side partition the rank interval of the selected count and
  separately the conditional rank of a second count given the first.
  Fractional assignments preserve the original discrete probabilities.
  Learn a symmetric rank table on the two sides with 500 prior pairs,
  using the W72 normalizer. Train only on earlier released pairs.
* Compare six alternatives to independence. Use six bins on attempts,
  successes or failures alone. Also try 3 by 3 bins on attempts followed
  by successes conditional on attempts, and failures followed by successes
  conditional on failures. Finally combine all five with independence.
  Failures mean unconverted attempts, including break points conceded
  in tennis. Use the same code across populations.
* The mixture starts equally weighted. At each Monday multiply each
  prior by the likelihood of the released pairs under the forecasts
  actually issued for those pairs, raised to 1/4. Keep 5% uniform weight
  in each week's predictions via a convex mixture with uniform. Freeze
  scores before updating, including when several pairs release together.
* Primary comparison is mixture versus independence. Also compare
  mixture to the six-bin attempts control, each 3 by 3 variant to
  that control, and failures versus attempts. Adjust over 50 contrasts.
  Apply W443 paired checks on games and weeks, both halves, removing
  the best game and delaying inputs and feedback 48 hours. Reproduce
  W508's six-bin workload gain. Change unreleased ranks to verify
  chronology. Preserve the separate full and partial division results.
