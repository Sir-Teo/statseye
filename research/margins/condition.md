# W46 · Can we improve the margin forecast without changing winner odds?

Follow-up after W45. Same reused seasons. Keep W15 and W21 win/draw
probabilities exactly, learning only how points are distributed conditional
on winning or losing. Compare with a stronger Gaussian control, re-estimating
both the pregame location slope (no intercept) and residual RMS each
season from all earlier released games. Use identical slope, RMS and
outcome probabilities on both arms. Correct absolute margins using W45 on
that fitted Gaussian before both arms are reconciled to winner forecasts.
Report exact log loss and RPS with simultaneous 95% intervals over six
comparisons (three sports and two losses). Show season splits. As a further
check compare with a predictor using only past absolute margin frequencies
plus 100 games of Gaussian prior, the same win/draw probabilities, and no
match-specific location within each side. Also score observed spread lines
on W44 using its own T−30 winner midpoints, separating exact outcomes and
market price agreement. No trades, no live-model changes.
