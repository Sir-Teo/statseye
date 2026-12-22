# W596 · Does the filter know anything the closing price does not?

December 22, 2026. Written after a look at development games and before any held-out game was used for this question. Committed locally on a branch before the count. It is not pushed.

By itself the filter is behind the closing price in every sport. It may still hold something the price does not. If so, the price moved a small share of the way towards the filter beats the price.

**A trap found on development games.** Moving the price .15 of the way gained .0004 in tennis. About as much came from only making the price shyer, which adds no knowledge. A blend is therefore compared with the price already corrected for its own lean, and not only with the price as it stands.

- For each sport, one number `alone` stretches the price. Two numbers `k` and `w` stretch it and then move it a share `w` towards the filter. All are fitted on development games and fixed in [frozen7.json](frozen7.json). The filter's settings are the ones frozen before: W594 for tennis, W593 for soccer, W591 for the NBA and NFL.
- **Primary: tennis**, 2017 to March 2025, 37,865 matches: log loss of the blend less that of the corrected price, whole weeks resampled, 95%. Only tennis has enough games to show a difference of this size.
- **Also reported whatever they say:** the same for eight soccer leagues, the NBA and the NFL, the blend less the price as it stands, and the corrected price less the price, which says how fair the benchmark has been. The NFL's stretch is at the edge of the grid, .20, and is likely too large.
- These games were scored before for other questions. No blend was ever scored on them.
- The price is the last one before the start, so a blend is a forecast at that moment. This is a study of information. Nothing here is advice to bet, and .0004 is far smaller than a bookmaker's margin.

[blend.py](blend.py) scores it once.
