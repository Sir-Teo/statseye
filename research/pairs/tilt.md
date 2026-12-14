# W496–504 · Recalibrate the number of opportunities

Use the same W444 six historical panels plus W452's 16 further soccer
divisions pooled by full and partial seasons. All have appeared in earlier
research. Hold W443 conversion curves fixed. Allow the number of
opportunities to change. Test one common algorithm with independent fits
per panel, including a single fit across the 16 additional divisions
carried forward from full seasons into the partial season.

Normalize the original probability of count k multiplied by
exp(a * log p(k) + b * z(k)). Use the original mean and standard
deviation for z, with unit minimum scale and clipping to ±4. Zero
probability stays zero. Parameters start at zero. Optimize the realized
log likelihood with penalty 50 times squared parameter norm. Limit a
to ±0.75 and b to ±1. Include a power-only model (b=0) and the W62
ten-bin rank adjustment with its default prior. Refit each Monday
using only released observations. Repeat with 48h additional delays
to forecasts and feedback. Verify unchanged early predictions under
future perturbations. Validate finite normalized tables, original
support, reproduction of the W443 and W452 joint baselines.

Primary test is the two-parameter model versus the original on joint
log loss. Secondary comparisons are power alone vs original, full vs
power and full vs rank on joint loss, full vs original on opportunity
RPS and full vs original and direct on success RPS. Use W443 game and
week resampling, both halves, extra delay and leave-best-game-out
checks. Correct across all 56 contrasts. Report improvements and failures.
