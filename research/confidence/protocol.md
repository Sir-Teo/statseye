# Confidence trial across sports

Locked before evaluating the nine additional files in the accompanying cohort plan. The motivation comes from the 13 field and 13 match histories examined earlier. Those will be reported separately as development data. No selection or tuning on the nine additional histories. Use existing StatsEye revision e993949 for every forecast, with the usual file import, date cutoff and training periods.

## Single candidate

For a probability vector p for any match or field form three forecasts by raising its probabilities to powers 2/3, 1 and 3/2 and normalizing each to sum to one. This preserves zeros and ties. Give them initial weights 1/4, 1/2 and 1/4. Issue the weighted mean of the three vectors. Give each competition its own weights. After issuing every forecast on a date, subtract that day's summed logarithmic loss from each component's log weight. A shared result divides credit equally. Use natural logs with a 1e-15 floor only where taking logs of forecast probabilities. Use the actual results on all earlier scored dates only. The initial unscored training events are for fitting StatsEye alone. Do not update on the evaluation date itself before all of its predictions have been made.

This candidate addresses confidence alone. It cannot change the order of the favourites. A change to winner probabilities alone need not agree with the underlying model of places or margins. Keep the experiment separate from production forecasts.

## Decision rule

Primary measure is paired mean half Brier difference, candidate minus ordinary StatsEye, averaged equally across eligible additional samples. Also report the event-weighted difference, the direction for each sample, the per-sport mean differences and the sample-weighted change in logarithmic loss against ordinary StatsEye. Compare ordinary StatsEye with the unchanged Elo and simple forecasts on the same events. Use the same score for every event regardless of field size. No eligible forecasts means no estimate. Never replace an ineligible sample.

Advance to further independent validation only if both half Brier averages and the sample-weighted log loss decrease, strictly more than half the eligible samples improve on half Brier, and at least two of the three sport groups improve on average half Brier. Do not change the default forecast on the strength of this trial. These are historical archives with known starters and overlapping schedules. Any tie or unscorable result counts against meeting the relevant improvement criterion. Report all outcomes even if the candidate fails.
