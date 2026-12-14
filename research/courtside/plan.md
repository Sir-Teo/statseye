# W233–235 · Can we reproduce the team update using inputs available every day?

Exploratory evaluation on the previously studied W199 paired 2026–27
sample. Use the E1 independent estimated margin and total from the
same frozen model as the running E1 trial. Verify the refitted
parameters against its bundle. Use a Gaussian margin on nonzero
integers with scale 13. Use W70's conditional score model with the
last available 2025–26 parameter vector. Use the last prior-season
unlisted-points distribution from W199. Keep both frozen. No current
closing price or result in the input.

W233. Compare this base with W224 all and balanced updates, W227
market Gaussian and shift, the Gaussian with all thresholds, and a
variant locking the updated winner to its midpoint. Compare winner
loss with raw price. Also score the originally studied W224 forecast
as a reference. Primary metric is exact score log loss.

W234. Use the frozen E1 opportunity distribution, padding it to 128
counts and adding one part per million of uniform support. Compare
against W24 separately. Use the historical W9 T−15 participation
forecast with T−30 player priors and game prices. Update appearances
and counts jointly using W199. Compare unchanged, base, all, balanced,
locked and market Gaussian. Primary metric is unconditional point RPS,
with active RPS, log loss and appearance Brier as diagnostics.

W235. Evaluate on W221's one-cent lines. Compare active-player point
thresholds with midpoint. For settlements, compare midpoint with a
revision capped at eight cents based only on the all-minus-base change.
Replay W170 fee, delay, volume and concentration checks at each lead.
No new threshold search. Require every gate across all leads. Use
simultaneous paired game and week intervals with 20,000 draws within
each metric family for all three studies. Do not pool deadlines.
