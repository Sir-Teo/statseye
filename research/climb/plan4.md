# W594 · Games nothing here has seen

December 22, 2026. Written after new files were downloaded and their coverage was counted, and before any forecast of them. Committed locally on a branch before any score. It is not pushed.

W593 said no untouched past games were left. That was true only of the files on hand. Two public sources have more.

## Part one: six soccer leagues

The Netherlands, Portugal, Belgium, Turkey, Greece and Scotland, 2019–20 to 2025–26, from football-data.co.uk, with line-ups and values from the files of W593. No model or setting in this repository has read a result, price or line-up of theirs.

Nothing is tuned. The shipped settings are run as they are: `soccer`, and `soccer-lineups`. Both were fitted to Germany, England and France. 2019–20 only warms the filter up, and 2020–21 to 2025–26 count. Turkish matches of 2023 awarded without being played have no closing price and are left out.

- **Primary:** log loss with line-ups less without, all six leagues together, whole weeks resampled, 95%.
- **Also reported whatever they say:** each league, the earlier model, the closing price, and the share captured, with the class frequencies of W591 as the plain forecast.
- Games without line-ups in the files (late rounds in Greece, Belgium and Scotland, 804 of 11,958 in all) still count, and run on the team parts alone.
- A league that gets worse is named. No setting changes because of what comes out.

[fourth.py](fourth.py) scores it once.
