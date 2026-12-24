# NBA season ranges with the doubt kept: the plan

December 24, 2026 · [The decision](../decisions.md) · [Results](README.md) · [Code](evaluate.py)

**This is development and confirms nothing.** The NBA seasons 2023 to 2026 were looked at before, and what is tried here is tried because of [what they showed](../../docs/dynamics-development.md). The season of 2026–27 is not read. This page, the code that counts and the option itself are pushed before the count.

## What is tried

The app takes every team to be exactly as good as its results say. The rating filter knows how unsure it is of that, and the app drops it. The option `places.unsure` keeps it: each simulated season draws every team's strength once, and each game is then played by the same possessions as now. Nothing is fitted.

An earlier count found the doubt to help, but played games by a normal margin, so two things were changed at once. Four ways are counted here to tell them apart:

| | Games by possessions | Games by a normal margin |
|---|---|---|
| Strengths exactly as rated | **frozen**, what the app tells now | margin |
| Strengths drawn from the doubt | **doubted**, the option | margin and doubt |

## What is counted

At each moment the earlier count used, about one a week, with 4,000 simulated seasons and seed 42: the spread of how many games each team wins, for every team with games left in the regular season.

- **What decides:** the ranked score of that spread, in games, lower is nearer. A season's ranges are averaged first, then the four seasons.
- **Told beside it:** how much the 80% ranges state, how much they hold, their width, the same by how many games are left, and the log loss of who wins the title.
- **Single games:** the log loss of who wins the regular-season games until the next moment, by the chance each way gives them.

## The rule, set before the count

The option is worth proposing to the owner if all three hold:

1. It is nearer than the frozen forecast in each of the four seasons.
2. Over the four, the share its ranges hold is within 5 points of the share they state.
3. Its log loss on single games is no more than .001 above the frozen forecast's, on the mean of the seasons.

"margin" and "margin and doubt" are there to understand, and are not candidates. Their numbers have to come close to the earlier count's (frozen 2.605, margin and doubt 2.456); if not, the count is told as not reproduced.

"Close" is within .03 of a game.

**Added before anything was counted.** The first start stopped before it read a season, as the file of 2022 that is opened with 2023 was not here. A review of the code then found three things, put in now with no number seen: ranges of teams with games nobody had listed yet are told apart, as in the earlier count; games left are those listed; and "close" has a number. The rule is as it was.

It is counted once. Whatever comes out, the default stays until the owner decides.
