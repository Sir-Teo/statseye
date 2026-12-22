# W601 · Who pitches and who is in goal

December 22, 2026. Written after a search on earlier seasons and before any forecast with starters was made for the seasons below. Committed locally on a branch before the count. It is not pushed.

W600 gave hockey and baseball no starting goalkeepers or pitchers. Here each side has its starter as a part, and two facts of that player before the game: a record against what is usual, pulled towards the usual, and how little is known of the player. A pitcher's record is strikeouts, walks, hit batters and home runs. A goalkeeper's is saves of the shots faced. The same code serves both sports.

- **Data:** pitchers and game logs from the public MLB Stats API, goalkeepers from [fastRhockey-nhl-data](https://github.com/sportsdataverse/fastRhockey-nhl-data) (CC BY 4.0). The starters are those who did start. The pitcher listed beforehand is the one who started in over 99.6% of cases, so that list may have been put right later. This is a test of knowing the starter shortly before the start, not days before.
- **Search:** NHL 2022-23 to 2024-25 and MLB 2022 to 2024, the first season of each only to warm up. Results alone, as no prices of those seasons are on file. The aim was the mean loss on who wins and on winning or losing by two or more. An equal search was told nothing of starters. All four settings are in [frozen11.json](frozen11.json).
- **On those games** the loss on who wins fell by .0014 in hockey (.6607 to .6593) and .0027 in baseball (.6805 to .6778), in each of the two scored seasons of both sports.
- **Held out:** the games counted in W600, NHL from November 7, 2025 and MLB from May 1, 2025. **They were scored once before**, with untuned settings. No setting was chosen on them, but this is their second use.
- **Primary, for each sport:** log loss on who wins, less that of the equal search without starters. Whole weeks resampled, 95%.
- **Also reported whatever it says:** the same against the untuned filter of W600, against the opening and the closing price, and the share captured.

Settings here have two advantages over W600 that are not starters: seasons of history before, and in hockey shots and games on consecutive days. The equal search has them too, so the primary count does not mix them up with starters.

[starters.py](starters.py) scores it once.
