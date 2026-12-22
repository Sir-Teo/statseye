# W604 · Hockey from shots and the skaters who dress

December 22, 2026. Written after a search on seasons up to 2018-19 and before any forecast was made for the seasons below with this code. Committed locally on a branch before the count. It is not pushed.

Goalkeepers did not help in W601 and W602, and the settings there came from two seasons only. This starts again from eight.

- **Data:** [fastRhockey-nhl-data](https://github.com/sportsdataverse/fastRhockey-nhl-data) (CC BY 4.0), 2009-10 on. The skaters are the 18 who dressed.
- **Three settings**, each from the same search with two seeds, in [frozen13.json](frozen13.json). `team` knows results and games on consecutive days. `shots` also learns from the shots of past games, and takes a shootout as level. `skaters` adds the mean record of the skaters who dress: shots, goals, assists, blocks and penalties per game. The home prior was held at .1, as warm-up seasons leave nothing to tune it by.
- **On 2011-12 to 2018-19** the loss on who wins was .6738, .6726 and .6709. A fourth with goalkeepers gave nothing (.6708) and was dropped.
- **Held out: 2019-20 to 2026-27 so far**, all later than the search. These games are not new to this folder: W601 and W602 used their results and goalkeepers. No record of a skater was read before.
- **Primary:** log loss on who wins, `skaters` less `team`. Whole weeks resampled, 95%, wholly below zero.
- **The skaters ship** only if `skaters` less `shots` is wholly below zero as well. If not, `shots` ships, if its interval against `team` is.
- **Also reported:** the games since November 7, 2025 with prices, on which past closing prices are learned from as in W600. That is their third use.

[rink.py](rink.py) scores it once.
