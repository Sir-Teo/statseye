# W84–86 · Sports evidence on the full tight ladder

Exploratory follow-up after W81–83. Frozen before running these variants.
Use all W42 one-cent quotes at T−35 with up to two minutes of carry.
No central strike selection. Never require availability of a future price.
The baseline is W83 ladder. All models start with zero correction, use
the same penalty (10), .08 cap and [0,1] bounds. All comparisons include
20,000 paired game and week resamples. Bounds adjust within each wave.

## W84 · Can a simple history forecast price movement?

Estimate a player's hit probability for each strike from all released
positive-minute appearances since the start of 2025–26, with a 12-appearance
half-life. Add four pseudo-observations at the decision midpoint to shrink
sparse histories. Include the difference vs midpoint and its interactions
with stat. Compare the history residual alone, the W83 ladder, and the
combination to carry at T−30, and the combination to ladder. Four contrasts.
Report missing-as-flat sensitivity and check mutations of future counts.
Exclude any W24 precomputed probabilities from the T−35 features.

## W85 · Does it predict settlement?

Refit those same three models on actual contract payout, including fractional
settlement, released 12 hours after scheduled tip. Four paired contrasts in
squared error. Report binary Brier separately for verifiable appearances.
Report the matching rate between player outcomes and payouts. Preserve
discrepancies in payout evaluation. Delay feedback 48 hours as a stress.
For each model use W14 fixed side, limit and one-cent after-fee hurdle,
one unit per signal, cent debit rounding. Hold to settlement after simulated
one-, three- and five-minute entries, exact and positive-volume variants.
Adjust the 18 net results together. Require improved payout forecast and
positive simultaneous lower bounds at all delays and both execution rules.

## W86 · Does W24 generalize beyond the selected central quote?

At T−30 repeat W85 predictive comparison for all tight strikes, taking all
available bars through T−30. Also compare W24 residual and ladder plus W24
against carry, and ladder plus W24 against ladder and ladder plus history.
Eight contrasts total. Fall back to the midpoint when W24 is absent.
T−30 post-decision observations are incomplete for this wider universe,
so do not simulate execution here. These tests overlap the W25 games.
