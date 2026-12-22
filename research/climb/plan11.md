# W602 · Starters again, on the decade before

December 22, 2026. Written after the W601 count and before any forecast was made for the seasons below. Committed locally on a branch before the count. It is not pushed.

W601 did not settle whether starters help. In baseball the loss fell by .0023 [−.0056, +.0007], in hockey it rose by .0011 [−.0008, +.0029]. Under 2,000 games each are too few for effects of this size. Whether starters help can be asked of results alone, so seasons without a price will do.

- **Games:** every regular game of MLB 2010 to 2021 and NHL 2010-11 to 2021-22, from the same two sources. The first season of each only warms up. Only their number and whether each names its starters were looked at.
- **Settings:** those of W601 in [frozen11.json](frozen11.json), with starters and without, unchanged. They were tuned on later seasons, so this looks back in time. Nothing is tuned again whatever comes out.
- **Primary, for each sport:** log loss on who wins, less that of the equal search without starters. Whole weeks resampled, 95%.
- **A sport's settings with starters ship only if its interval is wholly below zero.** Two sports are asked, so each interval should be read with that in mind.
- **What it cannot say:** no past closing price is learned from here, and in W601 one was. For hockey the two counts may then differ for a reason, and W601 is told beside this one whatever comes out.

[starters.py](starters.py) scores it once, with `decade`.
