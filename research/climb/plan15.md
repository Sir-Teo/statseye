# W606 · Baseball against the market

December 22, 2026. Written after a look at 2015 to 2021 and before the filter was put beside a price of 2011 to 2014. Committed locally on a branch before the count. It is not pushed.

W603 had one season of prices, too few to tell the filter from the closing price. Here are eleven.

- **Prices:** an archive for 2011 to 2021 in [sportsbookreview-scraper](https://github.com/flancast90/sportsbookreview-scraper). The repository is under the MIT licence. The prices come from another site, whose own terms may differ, so they are for research only and **no setting fitted on them ships**.
- **The archive is wrong as published.** It pairs the home side of one game with the visitors of the next, and not one of its 25,597 records is a game that was played. [books.py](books.py) pairs them again. A price is kept only if Retrosheet has a game with the same day, sides and margin, and if the two sides' chances add up to between 1 and 1.08. That leaves 25,034 of 25,161 games.
- **The filter** is `preset("mlb")` as it ships. Here it also learns from past closing prices. It never reads the price of the game itself.
- **On 2015 to 2021**, 15,353 games, the loss was .6730 for the filter, .6736 for the opening price and .6715 for the closing price. The settings were tuned on the results of these seasons, so this flatters the filter.
- **Fitted there**, in [frozen15.json](frozen15.json): the opening price moved by a share of the gap to the filter, the closing price moved in the same way, and each price alone made bolder or shyer by one number, so that this is not taken for knowledge.
- **Held out:** 2011 to 2014, and 2025. The search for the settings did not score them. The results of 2011 to 2013 and 2025 were read for W602, and 2025 was put beside prices in W600, W601 and W603.

**Two questions, each with its own 95% interval, whole weeks resampled:**

1. Does the filter bring an opening price up to date? Log loss of the moved opening price less that of the opening price alone. Wholly below zero is a yes.
2. **Does the filter know anything that the closing price does not?** Its weight beside the closing price, fitted on the held-out games themselves. Wholly above zero is a yes. This is asked in place of a difference in loss, because a weight as small as the one seen (.19, give or take .13) would lower the loss by less than .0001, which no number of games here could show.

Even a yes to the second would not be a way to make money: a bookmaker's share is about 2.6% here.

[market.py](market.py) scores it once.
