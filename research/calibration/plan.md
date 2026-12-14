# W62–64 · Learn forecast shape from probability ranks

Exploratory, previously used datasets. Frozen before running this experiment.
Use the same discrete probability integral transform recalibrator on all
tasks. Divide predicted probability space into ten equal bins, with 200
prior observations per bin. A realized count covers a range of possible
ranks. Allocate one unit proportionally over this range. Issue forecasts
using the relative frequency of each bin, preserving both order and zero
masses. Train on the base distributions originally issued, including
warm-up. No hyperparameter selection.

## W62 · Margin distributions

Use W55–56 expanding RMS reference distributions. Orient signed scores
toward the predicted favorite before recalibration, home on ties. One
model per league. Use original W55–56 evaluation splits, exclude partial
2027. For NFL and soccer with no prior season, use the unweighted initial
law to generate warm-up inputs. Evaluate exact log loss and RPS, plus
outcome Brier as a diagnostic. Six primary comparisons across NBA, NFL,
pooled soccer. Paired 10,000 resamples of full weeks within seasons.
Require prior forecasts unchanged if later outcomes change, with upstream
inputs held fixed.

## W63 · NBA player distributions

Use the pinned W24 distributions conditional on participation. Train
separately per stat on released appearances. Never condition issuance
on realized participation. Compare exact count log loss and RPS for the
five stats on the 2025–26 season, with partial 2026–27 scored separately.
Ten simultaneous comparisons per split, same week sampling as W62.
Repeat with 48 hours of extra result delay.

## W64 · Matched prop markets

Repeat W25 with W24 and W63. Same two archives, prices, contract and
participant joins, correction, delays, fee rounding and fill bounds.
Use the same combined-sample comparisons and gate as W25. A probability
score improvement alone is insufficient to establish positive returns.
