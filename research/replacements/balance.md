# W287–288 · Keep the personal probabilities

W284–286 improved joint log loss in all three seasons but made each
marginal worse on average. Keep the fitted forecasts fixed. Project
the pair forecast back to the history-only entrant and departure
marginals with iterative proportional fitting on exactly the original
allowed cells. Compare joint log loss vs both history and the raw pair
model across each scoring season. Require adjusted game and week upper
bounds below zero vs each reference in each season. Report exact
single changes separately and simultaneous changes separately. Repeat
after a further 48 hours of delay. No tuning or change to upstream fits.

Freeze a local CPU model at December 14 00:00 UTC. Use only released
observations and store the last 30 valid rotations by team this season
in aggregate. Reconstruct historical forecasts with seasonal fits
and histories as of each cutoff, compare single-team and batch scoring,
and test roster order, absence, repeated players and outside categories.
A future caller supplies its own W212 and W218 inputs. This frozen model
does not collect a feed or refresh its own history.
