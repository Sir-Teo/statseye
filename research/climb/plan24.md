# W619 · College football against its closing prices

December 22, 2026. Written after looking at the seasons to 2014 and before any line or result from 2015 on was scored.

## The market, and the terms

Closing spreads and money lines from up to 22 books, 2006 to 2019, in sportsdataverse's `cfbfastR-data`. Its CC BY 4.0 licence says it does not cover betting lines; its [data-use notice](https://github.com/sportsdataverse/sportsdataverse-data/blob/main/DATA-USE.md) allows private research. So this is research only, the file stays out of the repository, and **nothing fitted here ships**.

Australian football was to be the market. The site its odds come from refuses automated reading, so its terms could not be read, and the copy of them elsewhere was not taken.

## What the seasons to 2014 showed

- **The filter knows nothing past the closing spread.** Beside it, over 2010 to 2014, it has a weight of −.04 ± .10.
- **The closing prices do not agree with each other.** The median closing spread told who won better than the median money line, and both were too shy of favourites. With one weight on the spread, each season left out in turn, the loss over 5,532 games was .0031 below the money line with its margin taken off in proportion, and .0021 [.0003, .0041] below it with the margin taken off by a power, the best of three usual ways.

## The test, once

Seasons 2015 to 2019, games with a spread and money lines.

1. **Does the reading of the spread beat the closing money line?** The chance is Φ(weight × spread / sd), both numbers from the seasons to 2014, against the median power reading of the money lines.
2. **Does the filter add to that reading?** With the weights found over 2010 to 2014.

Each holds if its 97.5% interval over whole weeks is wholly below zero. The other two ways of taking the margin off, the spread with no weight, and the filter alone are looked at beside them.

A yes to the first is no knowledge of football that the market lacks: the spread is a closing price too. It would say that one closing price is a better forecast than another, if read well.
