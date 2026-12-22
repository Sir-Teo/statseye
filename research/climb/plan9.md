# W599 and W600 · An opening NBA price refreshed, and two sports nobody tuned for

December 22, 2026. Written after development games were looked at for W599, and before any forecast of hockey or baseball was made for W600. Committed locally on a branch before either count. It is not pushed.

The prices are the free files of one publisher on Hugging Face (CC BY 4.0): NBA 2024–25, 2025–26 and 2026–27, NHL 2025–26 and 2026–27, MLB 2025, each with an opening and a closing consensus. When a price opened is not on file.

## W599 · NBA

The shipped NBA settings are run with the injury reports of 20 hours before the start and with those of 10 minutes before. As in W598, the opening price moves by a share of the difference and a share of the gap between filter and price. Both are least squares of the move from the opening to the closing price on 2024–25 and 2025–26, in [frozen10.json](frozen10.json).

On those two seasons, fitted on one and used on the other, this told 47% and 53% of the move. The loss fell by .0059 and .0087 from the opening price, both intervals below zero. It was not better than the filter alone in loss, and was nearer to the close.

**The count:** 2026–27 games in the archive. The filter was scored on them before. The opening prices were not used.

- **Primary, both have to hold:** the squared distance from the closing price in normal units is less than the opening price's, and less than the filter's at 10 minutes.
- **Also:** log loss against the opening price, the filter and the close. About 350 games are too few to settle small differences in loss.

[tipoff.py](tipoff.py) scores it once.

## W600 · NHL and MLB

`untuned(scale)` is what the package gives a sport nobody has tuned for. The scale is from general knowledge: 2.5 goals and 4.4 runs. Nothing else is chosen. Hockey counts from November 7, 2025, and baseball from May 1, 2025, about a month after each file starts. Starting goalkeepers and pitchers are not in the files.

- **Primary:** log loss less that of knowing only the home side's usual 54%, in each sport, 95%.
- **Also:** the share captured of the way to the closing price.

[unseen.py](unseen.py) scores it once.
