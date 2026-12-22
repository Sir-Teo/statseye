# W598 · An early price brought up to date

December 22, 2026. Written after a look at development games and before any held-out game was used for this question. Committed locally on a branch before the count. It is not pushed.

No forecast in this study has read a price of its own game. In use, an early price is public long before the start, and the elevens about an hour before it. This asks whether an early price moved by what the elevens say is better than either the early price or the filter.

- The early price is the average `Avg` of the source files, taken in the days before a match. The closing price `AvgC` is only what the result is compared with.
- The filter is run with the elevens and with nobody named, on the W593 settings. The early price moves by a share of the difference, and by a share of the gap between the W591 filter and the price. Both shares are least squares of the move from the early to the closing price, on Germany, England and France 2022–26. One number, also fitted there, corrects every price for being too shy. All three are in [frozen9.json](frozen9.json).
- On development games the two shares told 16% of the move. Fitted on 2022–23 and used on 2024–26 the loss fell by .0006, and the other way round by .0008. Neither interval was clear of zero there.
- **Held out:** eight leagues, Italy, Spain, the Netherlands, Portugal, Belgium, Turkey, Greece and Scotland, 2020–21 to 2025–26. They were scored before for other questions. No early price of theirs was ever used.
- **Primary, both have to hold:** log loss less that of the early price, and less that of the filter with the elevens. Whole weeks resampled, 95%. Every price is corrected in the same way, so the correction cannot be taken for news.
- **Also reported whatever it says:** the loss less that of the closing price, corrected and as it stands, and each league.

[news.py](news.py) scores it once.
