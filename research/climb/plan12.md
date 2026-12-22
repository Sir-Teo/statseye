# W603 · Baseball from open data, with the lineup and the bullpen

December 22, 2026. Written after a search on 2014 to 2024 and before any forecast was made for the seasons below with this code. Committed locally on a branch before the count. It is not pushed.

*The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".*

W602 showed that the starting pitcher helps, but MLB's terms keep its settings in research. Retrosheet lets anyone use its data for anything, also to sell, if the notice above is shown prominently. Everything here is fitted again on Retrosheet alone.

- **Three settings**, each from the same search with two seeds, in [frozen12.json](frozen12.json). `team` knows results only. `pitcher` adds the starter's own record. `all` adds the records of the nine batters who start and of the side's relief pitchers.
- **On 2015 to 2024** the loss on who wins was .6787, .6756 and .6744. A fourth, which also learned from the batting of each game, gave nothing and was dropped.
- A day's games are forecast from the results of earlier days. The pitchers and batters are those who did start. Games broken off and resumed are left out.
- **Held out, never read before from any source: MLB 2026** (2,428 games, after everything used in tuning, with 2020 to 2025 as history), **and MLB 1996 to 2009** (1995 warms up). MLB 2025 is reported beside prices, and is no test: it was scored in W600 and W601.
- **Primary:** log loss on who wins, `all` less `team`. Whole weeks resampled, 95%. It holds if the interval on 1996 to 2009 is wholly below zero and the difference on 2026 is below zero. One season is too short to ask more of it.
- **The lineup and bullpen ship** only if `all` less `pitcher` meets the same two demands. If not, `pitcher` ships, if it meets them against `team`.
- Nothing is tuned again whatever comes out.

[diamond.py](diamond.py) scores it once.
