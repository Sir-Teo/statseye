# W187–188 · Can one update work for different team sports?

Exploratory transfer after W186. Use W20 regular-season splits and
pinned inputs. Grade home and away team score distributions without
observing any team score market. Retain draws and grade both teams
equally. Warm up with all earlier seasons. Keep competitions separate.
The score model uses only results released 12 hours after scheduled
start, predicting at T−30. Market context is a separate retrospective
scenario with no defensible issue clock. Compare archived closing
handicap and total lines for NBA and NFL, non-closing average home win
and over 2.5 prices normalized within market for soccer. Never use
current prices in the prior or infer live profitability.

Use evolving league average and team attack and defense score deviations
with fixed update rates .01 and .08. Approximate NBA and NFL team scores
by rounded normals with SD 12 and 10, soccer goals by Poisson. Clip
means to plausible ranges. Project via W185 with fixed variance .01.
Standardize the home and away score, their difference and their sum
under independent team priors to get a working correlation. Compare
margin alone, total alone and both. Use home win and total above the
league baseline for US sports with Gaussian translations on both
sides. For soccer get prior home win and over 2.5 by Poisson.

Include a direct line conversion benchmark when both inputs exist.
For US sports split total plus or minus the expected margin. For
soccer solve independent Poisson rates matching over 2.5 and home win.
Report coverage and grade all comparisons on paired complete inputs.
Repeat the prior and both with 48 hours extra delay. Perturb future
results and verify prior estimates. Use ranked probability score and
exact log loss. Score all three sports, three updates versus prior and
both versus direct. Adjust simultaneous game and week bounds across
all 12 comparisons per metric using 20,000 draws. Report soccer
competitions separately as diagnostics. No economic test.
