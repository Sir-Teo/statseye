# W156 · Validate the archive against displayed one-unit spread prices

Lock before W41's first request. Reuse that scheduled December 14
public book collection as-is. This audit measures the quality of
historical labels. It creates no new live forecasts or orders.

Require a replay-verified W41 issuance. Keep every one-cent spread in
the initial size-screened book in home-margin orientation, independent
of forecast and later coverage. At T−30 (primary), then over all 14
scheduled decision leads (secondary), compare both sides at the same
original ask limit with the exact scheduled regular snapshots one,
three and five minutes later. Require the original W41 read checks.
No replacement. Track missing slots separately from unavailable
tickers. Show time offsets. For the primary comparisons use only slots
with a successful target read. Also count missing slots as no matches.

Retrieve one fixed batch of public candles per game after the final
pregame window. Convert away contracts to home orientation. Anchor
carry at the actual initial ask. Compare exact, two-minute and full
carry to the displayed target. Include invalidating updates. Report
confusion counts, matching frequency and between-source disagreements.
Retain the full set and the subset also matching the starting exact
bar. Expose raw hashes. A request failure cannot be repaired by
picking a different contract, sample or clock. One slate, descriptive
only. Clock offsets, depth and quote changes can all affect agreement.
