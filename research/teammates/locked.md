# W229–230 · Hold the quoted probabilities fixed

W229. Use the same W228 match set and the simple market Poisson
forecast. Match both partitions (home/draw/away and over/under) to
the unmodified normalized prices with iterative proportional fitting.
Compare with W228 simple and soft market fit. Test an adaptive mixture
of five sharpened or flattened distributions, each rebalanced to the
same prices. Raise each score probability to a power in
{.85, .925, 1, 1.075, 1.15} before balancing. Equal initial weights,
then Bayes updates using exact scores from earlier matches after two
days. Pool across leagues. Retest at four days and after changing
unreleased outcomes. Evaluate exact score log loss and team RPS.
Break down exact loss into match result, over/under conditional on
result, and specific score given both. Compare the mixture with
the fixed balanced model and compare both with simple and soft fits.

W230. In NBA, the overlapping ladder midpoints cannot be assumed
consistent. Lock only the home winner to its exact W227 midpoint.
Apply this constraint to W224 all and W227 simple and tilt. Also
apply W224's soft adjustment to simple before locking. Use the same
five-member online mixture over powers of W224 all, with the original
game outcome release clock and a two-day extra delay check. Compare
exact loss, team and total RPS. Check that winner probabilities agree
to 1e-9 in each locked variant. Compare each with W224 all and compare
the adaptive model with unpowered locked W224 and locked simple.

Use paired simultaneous game and week intervals within each metric
and sport. Look for improvements over the strongest fixed controls
with both upper bounds below zero. No claims of time-stamped execution
or future generalization. Both samples have been studied previously.
