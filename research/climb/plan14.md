# W605 · The quarterback's own record

December 22, 2026. Written after a search on 2015 to 2025 and before this was tried on any other season. Committed locally on a branch before the count. It is not pushed.

The shipped NFL settings hold each quarterback as a part whose strength is learned from margins and past closing lines. This adds what he did himself: expected points added per play, passing and running, pulled towards the usual, and how little is known of him. The figures are nflverse's weekly player statistics (CC BY 4.0).

- **Who else played is not used.** Reserves come on once a game is decided, so a list of who did play would tell the result.
- **Two settings**, each from the same search with three seeds, in [frozen14.json](frozen14.json): `base`, which is the shipped design searched again, and `passer`. The home prior is held at its shipped value.
- **On 2015 to 2025** the aim, the mean of the loss on what came and on the closing chance, was .65380 and .65214. It gained in 2015-19 and 2020-25 alike.
- **Counted:** regular seasons 2001 to 2014, and 2026 so far. **These are not unseen.** W591, W592 and W595 scored other settings on them. This has not been tried on them.
- **Primary:** log loss on what came, `passer` less `base`. Whole weeks resampled, 95%. It ships only if the interval is wholly below zero.
- **Also reported whatever it says:** the same against the shipped settings and the closing price, and the squared distance from the closing price.
- The starter is the one listed in the schedule file, who did start. Expected points come from a model that nflverse fitted later on many seasons. It values plays, and is not told who won.

[gridiron.py](gridiron.py) scores it once.
