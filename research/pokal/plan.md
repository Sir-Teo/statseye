# Plan: the German Cup told with the clubs' leagues

Written on 2 January 2027, after the develop half was scored and before the test half was.

The app is to get the German Cup (DFB-Pokal). A club plays one to six games a year in it, so most is known from
its league. In [European cups](../europe/README.md) it helped to learn from the leagues too. Nothing in the
model is changed.

- **Games.** OpenLigaDB has all 63 games of each season from 2016/17 to 2025/26. Develop: the seasons beginning
  in 2018, 2020, 2022 and 2024. Test: 2019, 2021, 2023 and 2025, 252 games. History is the season itself and the
  two before.
- **Put right first.** Up to 2023/24 the source has the final score in the place of that after 90 minutes. A cup
  tie is one game, so one that went to extra time was level, and is scored so. This was found on the develop half:
  the log loss there was too high for its Brier score.
- **Ways.** `own`, the cup alone. `home`, the cup, the three leagues and the division of each club. `band`, the
  cup with the division alone, gave the same as `own` on the develop half and is kept only to show it.
- **Measure.** Mean half Brier and mean log loss of `home` less `own`.
- **Rule.** The cup is new in the app, so there is nothing to defend: `home` is used if both means are lower on the
  test half, and `own` if not. 252 games are too few to expect a clear interval. On the develop half it
  reached zero. It is told either way.
- **Once.** The test half is scored once and its output kept.
