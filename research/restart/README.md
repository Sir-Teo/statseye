# W565–590 · Third-quarter NBA updates

December 14, 2026 · Development archive · [Protocol](plan.md) · [Features](state.md) · [Forecast scores](sports.json) · [Primary](prices-primary.json) · [Other thresholds](prices-rest.json) · [Combined](prices-combined.json)

We used two historical calendars with 662 and 338 test games. The
first issue is a full minute boundary after the restart with 30 seconds
allowed for play delivery. Further issues follow four and nine minutes
of wall time later. The ordered feed cannot skip unpublished plays.
First-half participants remain eligible even if unseen in the third
quarter. Estimated publication times and final archived corrections
limit what can be inferred about live availability.

We fit fixed partitions on earlier released labels and update the
remaining count distributions weekly. We changed unreleased labels in a
test and verified identical earlier forecasts. At +9, mean relative
ranked probability score across points, rebounds, assists, threes and
PRA was 0.90752 and 0.89830 for updated counts versus 1.0 at halftime.
Adding floor and teammate evidence gave 0.90670 and 0.89682. The small
extra improvement over counts survived the study's checks on both
calendars. Most of the gain came from updating counts.

## Hidden thresholds and executable prices

We pinned 19,878 primary questions under halftime probabilities before
retrieving quotes. The [follow-up](anchors.md) withheld those prices,
using only the other 57,275 contracts to update count distributions.
At +9, on 17,247 two-sided primary questions the [hidden forecast](anchors.json)
scored 0.20560 Brier versus 0.21149 for the midpoint. Among the 2,231
primary quotes at most one cent wide, it scored 0.20479 versus 0.20417.
The [activity check](activity.md) found no robust advantage for any
tested comparison on active one-cent lines at +4 or +9. See the
[spread breakdown](activity.json). A large gain on wide quotes can
coexist with no advantage on the most competitive lines.

On the combined tight panel at +4, only 29 of 227 signals had a
qualifying one-minute price and recorded volume. Net after modeled
fees was +1.27 payout units, falling to −2.65 and −1.93 at three
and five minutes. No execution rule passed the full checks. The
72 paper comparisons overlap. They cannot be summed. The archive
does not show our queue position or actual fills.

The [offline replay](replay.sh) requires W339, W340, W354, W364,
the pinned priors and locally cached public candles. Run
`sh research/restart/replay.sh full` to rebuild from those sources
and compare reports byte for byte. Omit `full` to verify the saved
forecasts and recompute scores. Study plans and historical results
were first pushed together. These studies do not affect E1.
