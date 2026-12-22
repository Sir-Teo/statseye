# W597 · The last injury report

December 22, 2026. Written after a look at development games and before any 2026–27 game was forecast this late. Committed locally on a branch before the count. It is not pushed.

Every NBA forecast so far stopped 30 minutes before the start, and was compared with a price from the start itself. Until December 2025 the official injury report came hourly, so there was nothing later to read. Since then it comes every 15 minutes, and the last one is 15 minutes before the start.

**Nothing is tuned.** The shipped NBA settings (W591) are run twice on the same games: with reports up to 30 minutes before the start, and up to 10 minutes before. The 10 leaves five minutes for the last report to come out. Results of other games are learned only up to the usual cutoff in both. No price of the game is read in either.

**On development games**, 824 from December 20, 2025 to the end of that season: log loss .5658 at 30 minutes and .5579 at 10, with .5535 for the closing price. The difference is −.0079 [−.0112, −.0042].

**The count:** all 2026–27 games on file. They have been scored at 30 minutes before, so they are a reused hold-out for the model, and new for this question.

- **Primary:** log loss at 10 minutes less that at 30, whole weeks resampled, 95%.
- **Also:** the squared distance from the closing line in points, which is far less noisy and says whether the news is read as the market reads it, and the loss of the closing price.
- With about 355 games the primary may stay unclear even if the gain is real. Then only the distance is claimed, as a distance.

**What to hold against it.** A report's time is the one printed on it. When it could first be read is not on file. [late.py](late.py) scores it once.
