# First appearances in an existing competition

We saw excess win probability assigned to names without earlier appearances in 20 of 22 ranked histories. Across 13 head-to-head histories the gap was smaller and most mixed matches were tennis. These 35 files are development data. This protocol fixes one adjustment and a separate test before estimating the adjustment's performance. Use StatsEye revision `31cd00e` and the GUI's detailed historical check. The experiment affects only winner probabilities. Keep it out of live predictions, which also need consistent places, margins and pair comparisons.

## One rule for all sports

Use the exact side or entrant names in the competition. A starter who did not finish counts. A non-starter and the draw outcome have no appearances. Count the initial training events when deciding which names are new. Use only **scored** forecasts to learn the adjustment. Start each competition with residual sum S and information I both zero. Process dates in increasing order. All forecasts for a date use the same values of S and I.

In an event with both new and returning names, sum the original probabilities over the new names (P) and returning names (R). If either mass is zero, leave the forecast unchanged and skip the update. Leave all-new and all-returning events unchanged too.

- Let b be S / (4 + I), bounded to the interval from −ln 2 to ln 2. Multiply the odds of a new name winning by exp(b). Preserve the original draw probability and the relative probabilities of competitors within each group. Specifically multiply returning probabilities by (P + R) / (P exp(b) + R) and new ones by that factor times exp(b). Use the original vector exactly if b is zero.
- After all forecasts for a date, update once per eligible event that had a winner. For new-name win credit y and q = P / (P + R), add y − q to S and q (1 − q) to I. Use the original probabilities. Joint winners split a win equally. An observed draw gives no evidence about the conditional winner.
- This is a single regularized step for a logistic intercept at zero, with a prior standard deviation of 0.5 on the log odds. Bounding the change limits the effect of a few surprises. Neither value is fitted to the extra histories.

## Additional histories

Fix eight ranked histories using the [prior preparation rules](../confidence/cohorts.md) with only the sex and class choices changed. Use Dutch KNKF-SP raw Open SBD from 2012 through 2024, men at 66 and 120 kg and women at 52 and 84 kg. Use the same 39 senior IWF meets from 2018 through 2024, snatch only, men at 89 and 96 kg and women at 71 and 76 kg.

Add one match history using the previous women's medal-race procedure for **men's** IFSC World Cup speed climbing, 2015–2024. Use the archive with SHA-256 `4576e18111eb20e751e4d47098da04da34d60b7b6925c09a7051c14fc9d87cb2`. Use meet end dates. Infer gold and bronze pairs from ranks 1–2 and 3–4. Require distinct athlete IDs, unique ranks consistent with final ranks, and numeric elapsed times or one fall. Order the sides by a hash of meet and competitor IDs before comparing times. Treat the lanes as neutral. Skip missing pairs, wildcards, false starts, ambiguous or tied times and disagreements with the published winner. Report exclusions.

These are additional divisions from familiar data sources. The archives can overlap on dates and athletes. Keep all eligible events regardless of later appearances or results. Apply the app's normal warmup. Report any ineligible history without replacement.

## Evaluation

Compute candidate minus original half Brier score per event, using the full outcome vector and fractional credit. Also compute natural logarithmic loss with a floor of 1e-15 for scoring only. Report all events and the mixed subset, including unchanged predictions. Report each history and sport separately. A negative difference indicates an improvement.

The primary measure is the change in mean half Brier across all scored events, weighting each additional history equally. Also weight events equally and check log loss, directions and dependence on a single history. Consider another validation round only if both half Brier means and the history-weighted log loss fall, a strict majority of eligible histories improve on half Brier, at least two sport averages improve and the primary difference remains negative when omitting any one eligible history. Count ties against improvement. No retuning after seeing these scores. Report the 35 development histories separately.
