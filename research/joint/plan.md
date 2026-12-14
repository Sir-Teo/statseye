# W66–67 · Two scores from one forecast

Protocol written before estimating results. These historical datasets have
been used in earlier experiments. No changes to live runs or W60.

W66 NBA uses W55 expanding margin probabilities around W15 T−30. Freeze
W1 autoregressive totals. W67 NFL uses W56 expanding margin probabilities,
W21 locations, and a total estimate from the league average and released
team errors on previous market lines (fall back to previous results).
Use a prior of 100 total errors at 18 points in NBA and 14 in NFL.
Update RMS from frozen total errors at each result release. Use margin
bounds ±100, total support 0–400 in NBA and 0–160 in NFL. Respect the
NBA draw exclusion. Integer score constraints only in NFL.

Keep every margin probability fixed across all methods. Compare three
conditional distributions of total given margin.

* Base. Discrete normal around projected total. Exclude totals below
  absolute margin or of different parity. Renormalize within margin.
* Dependence. Regress standardized total error on simulated absolute
  margin, squared absolute margin and signed error oriented to the
  forecast favorite (home if tied), in league margin scale units.
  Ridge penalty 500 with centered predictors and an unpenalized intercept,
  fitting only on released labels after 100 observations. Clip predicted
  shifts to one total error scale. At issue time evaluate all possible
  margins. Never condition the issued forecast on the final result.
* Score frequencies. Apply the same dependence model then multiply
  by a correction for each of the two individual scores. Pool sides.
  Use ratios of historical observed counts to expected counts on the
  original dependence forecasts. Add five counts to each numerator and
  denominator and cap ratios at 1/3 and 3. Normalize within margin.

Primary tests against base are joint exact score log loss and total RPS
for each alternative per sport. Use eight simultaneous intervals, with
10,000 resamples of paired whole weeks within season. Score NBA seasons
ending 2020–26, NFL regular seasons 2021–25. Separate partial NBA.
Expose total MAE, exact log loss, RPS by team side and threshold Brier
for both the over and the conjunction of a home win and over. Use lines
from the archive only for diagnosis after issue. Exclude pushes there.
Perturb later scores with frozen upstream inputs. Test that prior
predictions do not move. Compare learned score effects with dependence
alone descriptively. No claims of execution or returns.
