# W611 · Ice hockey against eleven seasons of prices

December 22, 2026. Written after tuning on the seasons ending 2012 to 2019 and before any later game was set beside a price of this archive.

## What tuning showed

9,410 games with an opening and a closing price. Each was matched by day, sides and score, 9,411 of 9,412 possible.

- The shipped filter, taught past closing prices, has .6714 against .6730 for the opening price and .6712 for the closing price. Its own settings were tuned on the results of these games, so this flatters it.
- Beside the closing price it has a weight of .60, standard error .20. It is as large with the skaters of the *last* game in place of tonight's, so it does not come from box scores telling the result.
- **A fairer look:** settings searched on 2013 to 2015 alone, counted on 2016 to 2019. Moved less opening price −.0012 [−.0027, +.0004]. Weight beside the closing price .45, standard error .25. So the effect is smaller than it looks, and may not be there.
- Who is in goal added nothing clear, and is left out.

## Two questions, scored once

On the seasons ending 2020 to 2022 of the archive, and the games of 2025-26 and 2026-27 that have prices from the project's other source. All weights are frozen in `frozen16.json`.

1. **Does the shipped filter bring an opening price up to date?** The opening price moved by the shipped filter, less the opening price with a weight of its own.
2. **Does hockey know anything the closing price does not?** The closing price moved by the filter tuned with prices, less the closing price with a weight of its own.

Each holds only if its 97.5% interval, over whole weeks, is below zero. That allows for asking two.

## What to hold against it

- The results of these games were scored in W604, and the recent 1,679 three times. They are held out from tuning, and not unseen.
- The archive does not say when its opening price was taken, or whose it is. One price is not what everyone could get.
- It is for research only. Nothing fitted on it ships as a setting. A pass on the first question would be told in the guide as a use of `statseye.refresh`, with the user's own prices to fit the shares on.
- Beating a closing price in log loss would not be a claim of profit. The bookmaker's share is taken out here.

**Put right before scoring:** the archive dates January to March 2021 a year early. The year is corrected there, and each game must still have the same day, sides and score. This was found from counts of matches, without a score of any forecast.
