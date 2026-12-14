# W54 · Missing starters

After W50's 413 expected missing slots versus 127 observed on teams with
profiles, test two alternatives against W50 calibrated. Retain its fixed
participation probabilities and calibrated conditional logits. Instead of
giving each anonymous player 2% prior probability, estimate the expected
number of unlisted starters directly from earlier seasons' released
outcomes. Bound below by the number required given participation capacity.
Shift conditional logits of listed players to allocate the remaining
positions. A team with no candidates is outside this dataset.

Compare a pooled mean and a Poisson ridge on team candidate count, expected
appearances, projected starter mass, start uncertainty, team minutes,
previous starts, previous appearances and player history length. Use
one season or more of previously issued W12 forecasts, requiring final
labels before season start. Calibrate both models separately per season.
Primary outcomes are starter Brier and log loss against W50 calibrated,
plus squared error of missing count per team. Six simultaneous intervals,
W50 paired resampling. Report 2025 and 2026 and partial 2027 separately.
Change future starter labels to audit the count layer. No live changes.
