# CPU forecasting trials · analysis plan

Written before fitting and scoring this set of challengers, December 13, 2026. This is a local development plan, not a registered blind study. Earlier work used 2022–26 NBA results and the October prop sample.

1. **Games.** Train through the preceding season. Evaluate NBA regular seasons ending 2025 and 2026, then separately stress-test the first 360 games ending December 12, 2026. Compare a rolling margin rating, regularized logistic regression with form/rest, pregame NBA injury features, boosted trees and a rating updated using **previous games'** prices. Keep the current line out of these models. Test a spread-only logistic fit and a combined fit separately at the close. Repeat the shared subset on NFL 2021–25, training from 2012. NFL binary forecasts condition on no tie. Primary measure is log loss, then Brier. Report coverage, seasons, and paired week intervals. Check feature blocks with the injury feed suppressed.
2. **Players.** On appearances with at least ten previous regular-season appearances, predict points, rebounds, assists, threes and PRA conditional on playing. Compare last ten, ridge, boosted trees and minutes × per-minute rates. Inspect the influence of teammate absences and fresh histories on points. Test probabilities on the existing single-week sample of quoted props, comparing identical rows with two-way prices. Grade average misses separately by stat and use Brier for the over event. The market sample cannot validate multi-season prop skill.
3. **Computation.** Use one CPU thread per library. Time training and bulk inference separately from ingestion. Compare the cost and numerical precision of random simulation against an exactly computable outcome probability. Quantify the marginal returns of extra compute, without assuming an exact marginal solves joint outcomes.
4. **Decisions.** Prefer cheap, stable methods where comparisons are inconclusive. A new system needs future time-matched evaluation before any claim of market superiority. Segments and secondary checks are exploratory. No paid data, ongoing infrastructure, or production deployments in this study.

## Exploratory extensions after seeing the first comparisons

The first results suggested that recent prices and pregame context help, and ordinary ridge competes with trees. Check a cheap player model with multiplicative role features and opponent form. Measure joint linear fitting across five outcomes. Check whether training to predict historical market spreads adds signal beyond a rating updated from previous lines. Include an additional NBA market benchmark using two-sided prices where available. Stress-test simulation with three uncertain players and a score distribution with a known CDF. These extensions are exploratory and cannot turn reused data into a new holdout.

## Additional transfer test decided before scoring soccer

Use 2019–20 through 2025–26 top-flight English, Spanish, Italian, German and French league results and average closing three-way quotes from Football-Data. Evaluate the last three completed seasons. For each league fit a multinomial classifier on earlier seasons of the other four leagues. Update the held league's team statistics chronologically without fitting coefficients to that league. Compare results/form, adding team strength inferred from prior matches' odds, and direct normalized current odds on identical rows including draws. Check pooled prior-season refitting as a sensitivity. Primary measure is three-way log loss. Exclude missing quotes from comparisons and report counts. This tests unseen competitions in soccer, not zero-shot transfer from another sport.

## Exploratory injury adjustment

A rolling estimate from past spreads can already reflect missing players. Test corrections based on the difference between today's reported absences and the historical absence state implicit in the rating, with coefficients trained to reconstruct prior spreads. Compare identical role features with and without this adjustment. Examine role weights using previous player appearances across seasons and cap them after long gaps. Test both headline log loss and error against the unobserved current spread, including the partial season already studied. Secondary market and segment checks cannot establish an advantage.

## Matched-input compute check

For an even comparison, rerun boosted trees on exactly the same expanded player inputs as the enhanced ridge fit. Include a fixed 50/50 average and paired differences. Predicting each category requires a separate tree model, while the linear models share a factorization. Time feature enrichment separately. Compare the same price-only baseline with a fixed 10% role forecast adjustment on the short prop sample. No tuning on that sample.

## Does joint modeling need a possession simulator?

Exploratory test on actual NBA appearances. Use the previous season's out-of-sample projected points, rebounds and assists from the role-aware linear model to find the 256 most similar predictions for each new forecast. Compare PRA distributions from whole historical stat lines versus independent convolution of exactly the same three marginal samples. Both methods have the same expected PRA. Also compare the scalar PRA lookup and the enhanced blend. Evaluate CRPS and central interval coverage, using paired week intervals. This isolates the contribution of dependence conditional on a simple grouping and does not test every possible game simulator.
