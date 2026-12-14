# W75 · Structural requirements on paired binary events

After W73, 26 pairs with a known logical implication still assigned positive
mass to an impossible outcome. Implement the exact constraint. If A implies
B, set the joint hit probability to P(A). If P(A) exceeds P(B), move both
to their arithmetic mean to minimize unweighted squared movement, and flag
the conflict. Retain a separate, strict mode that rejects such inputs.

Score two policies at midpoint. First enforce only hard implications and
use independence elsewhere. Second keep W73 on points–threes and on pairs
involving PRA, impose the same hard constraints and use independence for
the other pairs. Report every affected pair, forecast conflict count and
maximum probability adjustment. Report four-category log loss and both-hit
Brier versus independence and versus W73 with 8 simultaneous intervals on
the combined archive. Show the same scores by archive, and on overlapping
pairs only, as diagnostics. If any realized outcome is assigned zero,
report that failure explicitly. Never clip to obtain finite log scores.
These are exploratory policies chosen after W73, not independent evidence.
