# How far ahead it sees

[Which questions it answers reliably](trust.md) · [Every kind of prediction, over and over](replays.md) · [A season gone by](travel.md) · [The same questions of every sport](yardstick.md) · [Where a season ends](seasons.md) · [Decision record](../research/decisions.md) · [Module](../src/statseye/engine/season/reach.py) · [Tests](../tests/test_engine_season_reach.py) · [Strengths that move, in development](dynamics.md)

The forecast of a season is made of many, some for tomorrow and some for half a year on. This takes what [replays](replays.md) kept of whole seasons and counts it by how far ahead it was, each season apart.

```bash
python -m statseye.engine.season replays --nba 2023 2024 2025 2026 --into .archives/replays
python -m statseye.engine.season reach --nba 2023 2024 2025 2026 --from .archives/replays --into .archives/reach
```

The first makes the forecasts and the second only counts them. Neither asks a network for anything. A season that has moments missing is refused, unless `--partly` is given.

## What is counted

Five things, which are never added up with each other:

| | What is asked | How far ahead |
|---|---|---|
| Who wins a game | which side wins, of every game on the schedule of the day | days until it begins |
| How many games a team wins | at the end of the regular season | games the team has left |
| Who gets into the playoffs | whether it plays in the first round | games it has left |
| Where a team ends | its place in its conference | games it has left |
| Who wins the title | whether it does | games it has left |

The games left are in the groups 61 or more, 41 to 60, 21 to 40, 11 to 20 and 1 to 10. The days are up to one, to a week, to a month, to three months, and more. Games of the postseason stand apart, since only the next ones are ever known.

Beside the forecast stands `alike`: the same seasons drawn with every team as good as every other. It knows the table and the games left and nothing of who is good. So whatever the forecast is nearer by comes from knowing that. Both answer the same questions.

- **For an amount** such as wins: the narrowest range in the middle of the chances that has at least 80% of them, how much was in it, how often what came was, on which side it was where not, and the ranked probability score.
- **For a chance**: the squared differences, halved, beside what chances like these would score on average if each of them were right. Where the first is the larger, they were surer than they could be. Chances of the same size are also put together, with how often it came about.

**A schedule that is not all there.** Since 2023–24 the NBA lists 80 games of each team before a season. Two more are set in December by how its cup goes, and are kept back here until they begin. A team that has games nobody listed yet is counted apart, since the question is another one: the forecast says what it does of the games that are known.

**What is not scored** is counted too: refused, void, or not settled. Of what hangs on how a season ended nothing is counted before all of it is there.

The groups, the scores and what stands beside them were written down before the four seasons were counted. That one season's ranges were too narrow had been seen before, and is why this was made.

## What is kept

Each season has a folder:

| | |
|---|---|
| `rows.jsonl.gz` | a line for each forecast: the thing, the team or game, the moment, the season, the code, the files, the seed, how many seasons were drawn, the ID of the simulation, how far ahead, what was said, what was said with all alike, and what came |
| `season.json` | every count, and the games that were never asked about, by name |
| `misses.md` | every forecast that was far off, by thing and distance, so a number in the report can be followed to the days behind it |

Beside them are `report.md` and `report.json` for all of them, `cases.json` and `answers.json`.

A miss is an amount outside its range, or something that came about although it was given 10% or less.

A season that is not over is left out by itself. What hangs on its end is not looked at before all of it is there, and that takes nothing from the seasons that are over: not from what all of them come to together, nor from the misses and the cases.

Each case in `cases.json` says how it was made: the code, the inputs, the seasons drawn, the seed, the simulation, and whether its forecast was the chance a game is played with or a count of seasons. What came of it is in `answers.json` alone.

**To open one**, begin [a round](travel.md#cases-to-try) on its day, with the team and the question. Nothing later is told, you answer, see what the forecast was, and go on to what came. `cases.json` does this for a few of each thing and season, with as many that were no misses:

```bash
python -m statseye.engine.season travel --nba 2023 2024 2025 2026 --cases .archives/reach/cases.json
```

## What came of it: four seasons of the NBA

Every week of 2022–23 to 2025–26, 128 moments, 4,000 seasons drawn at each with seed 42, by the code `1d0801ec8f2b`. That is [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team), without the doubt about each team. Each season has the one before it as its history. Nothing was changed after the numbers were seen. The split by distance is there to look around with, not to prove anything.

**How far ahead can it see?** That depends on what is asked.

| | Nearer than with all alike | As sure as it should be |
|---|---|---|
| Who wins a game | at every distance in all four seasons, also more than three months ahead | at every distance, as near as can be told |
| How many games a team wins | at every distance in all four seasons | only in the last ten games, about three weeks. With 11 to 20 left, in March, a little too sure. Before that far too sure |
| Who gets into the playoffs | no. It was nearer in 3 of 20, counting each season at each distance | no. Much too sure in the first half of a season |
| Where a team ends | no. It was nearer in 5 of 20 | no. Too sure until the last ten games |
| Who wins the title | cannot be told. Nearer in two seasons, behind in two | cannot be told from four champions |

So it tells who is better than whom for months ahead, by a little. How sure it is of one game is about right. How sure it is of what many games of a team come to is not, until few of them are left.

### Who wins a game

How much nearer the forecast was than with all teams alike. 0% is no better. The score is the squared difference, so 0.25 is what a coin gets.

| How far ahead | 2022–23 | 2023–24 | 2024–25 | 2025–26 | All four | Forecasts | Score | Score if its chances were right |
|---|---|---|---|---|---|---|---|---|
| within a day | +10% | +21% | +24% | +17% | +18% | 654 | 0.2020 | 0.2163 |
| a day to a week | +6% | +13% | +14% | +19% | +13% | 3,626 | 0.2165 | 0.2195 |
| a week to a month | +6% | +13% | +14% | +15% | +12% | 12,626 | 0.2176 | 0.2201 |
| one to three months | +6% | +11% | +11% | +15% | +11% | 23,886 | 0.2215 | 0.2225 |
| more than three months | +4% | +13% | +13% | +22% | +13% | 9,947 | 0.2161 | 0.2240 |

These are not the same games in each row. Here they are, every game that was asked about at each of the distances:

| The same games, asked | 2022–23 | 2023–24 | 2024–25 | 2025–26 | All four | With all alike |
|---|---|---|---|---|---|---|
| up to a week | 0.2212 | 0.2138 | 0.1984 | 0.1804 | 0.2032 | 0.2484 |
| a week to a month | 0.2236 | 0.2172 | 0.2028 | 0.1855 | 0.2071 | 0.2484 |
| one to three months | 0.2296 | 0.2201 | 0.2146 | 0.1978 | 0.2154 | 0.2484 |
| more than three months | 0.2319 | 0.2198 | 0.2149 | 0.1961 | 0.2155 | 0.2484 |
| *games* | 439 | 455 | 464 | 456 | 1,814 |  |

Being closer to the game helps in every season, though not by much. Three months ahead still has about three quarters of what the last week has over a league of equals. The likelier side won 69% of the games of the next day and 64% to 65% of those further off.

### How many games a team wins

The range is the narrowest in the middle that has at least 80% of the chances. If it were right, the two columns in the middle would agree. The score is in games.

Where the whole schedule was known:

| Season | Games left | Forecasts | Teams | Moments | The range had | and held | Fell short of it | Went beyond it | Games wide | Off by, games | Score | Score with all alike | Seasons |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2022–23 | 61–82 | 121 | 30 | 5 | 84.0% | 51.2% | 28 | 31 | 10.2 | 6.0 | 4.40 | 5.21 | 1 |
| 2022–23 | 41–60 | 179 | 30 | 8 | 84.3% | 57.5% | 41 | 35 | 8.7 | 4.4 | 3.22 | 4.07 | 1 |
| 2022–23 | 21–40 | 203 | 30 | 8 | 85.8% | 73.4% | 33 | 21 | 6.6 | 2.9 | 2.05 | 2.59 | 1 |
| 2022–23 | 11–20 | 90 | 30 | 4 | 87.8% | 83.3% | 10 | 5 | 4.7 | 1.5 | 1.08 | 1.47 | 1 |
| 2022–23 | 1–10 | 97 | 30 | 4 | 93.6% | 95.9% | 1 | 3 | 2.4 | 0.8 | 0.52 | 0.59 | 1 |
| 2023–24 | 61–82 | 17 | 17 | 1 | 84.3% | 52.9% | 6 | 2 | 9.4 | 5.1 | 3.81 | 7.50 | 1 |
| 2023–24 | 41–60 | 174 | 30 | 7 | 84.9% | 68.4% | 27 | 28 | 8.4 | 3.9 | 2.91 | 5.33 | 1 |
| 2023–24 | 21–40 | 198 | 30 | 7 | 86.1% | 67.7% | 36 | 28 | 6.5 | 3.0 | 2.22 | 3.44 | 1 |
| 2023–24 | 11–20 | 91 | 30 | 4 | 87.8% | 79.1% | 7 | 12 | 4.6 | 1.7 | 1.17 | 1.85 | 1 |
| 2023–24 | 1–10 | 90 | 30 | 3 | 94.1% | 94.4% | 2 | 3 | 2.2 | 0.7 | 0.48 | 0.67 | 1 |
| 2024–25 | 41–60 | 142 | 30 | 6 | 84.8% | 59.2% | 29 | 29 | 8.3 | 4.5 | 3.42 | 5.46 | 1 |
| 2024–25 | 21–40 | 193 | 30 | 8 | 85.7% | 65.8% | 31 | 35 | 6.5 | 3.1 | 2.26 | 3.61 | 1 |
| 2024–25 | 11–20 | 88 | 30 | 3 | 88.2% | 80.7% | 9 | 8 | 4.6 | 1.7 | 1.24 | 2.02 | 1 |
| 2024–25 | 1–10 | 91 | 30 | 4 | 93.3% | 95.6% | 2 | 2 | 2.1 | 0.7 | 0.47 | 0.74 | 1 |
| 2025–26 | 41–60 | 136 | 30 | 6 | 84.9% | 54.4% | 32 | 30 | 8.4 | 5.0 | 3.83 | 6.25 | 1 |
| 2025–26 | 21–40 | 198 | 30 | 7 | 85.8% | 56.1% | 42 | 45 | 6.5 | 3.5 | 2.62 | 4.38 | 1 |
| 2025–26 | 11–20 | 89 | 30 | 3 | 88.0% | 80.9% | 10 | 7 | 4.4 | 1.7 | 1.17 | 2.29 | 1 |
| 2025–26 | 1–10 | 91 | 30 | 4 | 93.7% | 90.1% | 5 | 4 | 2.2 | 0.7 | 0.48 | 0.70 | 1 |
| **all four** | 61–82 | 138 | 30 | 6 | 84.1% | 51.4% | 34 | 33 | 10.1 | 5.8 | 4.33 | 5.49 | 2 |
| **all four** | 41–60 | 631 | 30 | 27 | 84.7% | 60.2% | 129 | 122 | 8.5 | 4.4 | 3.31 | 5.20 | 4 |
| **all four** | 21–40 | 792 | 30 | 30 | 85.9% | 65.8% | 142 | 129 | 6.5 | 3.1 | 2.29 | 3.50 | 4 |
| **all four** | 11–20 | 358 | 30 | 14 | 88.0% | 81.0% | 36 | 32 | 4.6 | 1.7 | 1.17 | 1.91 | 4 |
| **all four** | 1–10 | 369 | 30 | 15 | 93.7% | 94.0% | 10 | 12 | 2.2 | 0.7 | 0.49 | 0.67 | 4 |

Where a team had two games that nobody had listed yet. The forecast is then of 80 or 81 games and what came is of 82:

| Season | Games left | Forecasts | Teams | Moments | The range had | and held | Fell short of it | Went beyond it | Games wide | Off by, games | Score | Score with all alike | Seasons |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2023–24 | 61–82 | 107 | 30 | 4 | 84.3% | 50.5% | 25 | 28 | 10.0 | 6.3 | 4.68 | 7.89 | 1 |
| 2023–24 | 41–60 | 13 | 13 | 1 | 83.3% | 38.5% | 2 | 6 | 9.2 | 5.6 | 3.97 | 5.94 | 1 |
| 2024–25 | 61–82 | 104 | 30 | 4 | 84.2% | 45.2% | 22 | 35 | 10.0 | 6.4 | 4.73 | 7.60 | 1 |
| 2024–25 | 41–60 | 72 | 30 | 3 | 84.5% | 47.2% | 19 | 19 | 9.1 | 6.2 | 4.93 | 6.33 | 1 |
| 2025–26 | 61–82 | 103 | 30 | 4 | 84.0% | 59.2% | 18 | 24 | 9.7 | 5.2 | 3.84 | 8.10 | 1 |
| 2025–26 | 41–60 | 73 | 30 | 3 | 84.4% | 50.7% | 16 | 20 | 9.0 | 5.5 | 4.08 | 6.61 | 1 |
| **all four** | 61–82 | 314 | 30 | 12 | 84.1% | 51.6% | 65 | 87 | 9.9 | 6.0 | 4.42 | 7.86 | 3 |
| **all four** | 41–60 | 158 | 30 | 7 | 84.4% | 48.1% | 37 | 45 | 9.1 | 5.8 | 4.46 | 6.42 | 3 |

It was wrong on both sides about as often, so the ranges are too narrow and not in the wrong place. With 21 or more games left they should have held about 85% and held 48% to 66%. This had been seen in 2025–26, and is so in each of the other three.

### Who gets into the playoffs, where a team ends, who wins the title

Nearer than with all alike, or behind it (−):

|  | Games left | 2022–23 | 2023–24 | 2024–25 | 2025–26 | All four | Forecasts |
|---|---|---|---|---|---|---|---|
| Who gets into the playoffs | 61–82 | −31% | 0% | +26% | +38% | +2% | 452 |
|  | 41–60 | −24% | −9% | −8% | −21% | −16% | 789 |
|  | 21–40 | −29% | −22% | −5% | −73% | −34% | 792 |
|  | 11–20 | −1% | −17% | −13% | −79% | −27% | 326 |
|  | 1–10 | −16% | −7% | +10% | −59% | −17% | 244 |
| Where a team ends | 61–82 | −12% | +8% | +4% | +14% | +2% | 452 |
|  | 41–60 | −13% | −4% | −16% | −9% | −11% | 789 |
|  | 21–40 | −15% | −13% | −4% | −11% | −11% | 792 |
|  | 11–20 | +9% | −11% | −3% | −14% | −4% | 358 |
|  | 1–10 | −1% | −8% | 0% | 0% | −3% | 369 |
| Who wins the title | 61–82 | −18% | +37% | +22% | −20% | +7% | 452 |
|  | 41–60 | −15% | +35% | +47% | −37% | +7% | 789 |
|  | 21–40 | +24% | +44% | +51% | −18% | +24% | 792 |
|  | 11–20 | 0% | +92% | +63% | +1% | +39% | 327 |
|  | 1–10 | −11% | +81% | +75% | −26% | +29% | 270 |

For the playoffs the trouble is chances that are too far from the middle. When it all but ruled a team in or out:

| Games left | Almost sure of | It said, on average | it came |
|---|---|---|---|
| 61–82 | 232 of 452 | 97.9% | 90.1% |
| 41–60 | 477 of 789 | 98.1% | 93.9% |
| 21–40 | 511 of 792 | 98.5% | 98.2% |
| 11–20 | 214 of 326 | 99.0% | 99.5% |
| 1–10 | 149 of 244 | 98.5% | 100.0% |

And over the whole range, beside the chances of single games, which are about right:

| It said | A team gets into the playoffs: on average | it came | Forecasts | The side at home wins: on average | it came | Forecasts |
|---|---|---|---|---|---|---|
| 0% to 10% | 1.6% | 2.4% | 670 | 8.2% | 3.3% | 30 |
| 10% to 20% | 14.8% | 30.8% | 130 | 16.5% | 13.6% | 719 |
| 20% to 30% | 24.8% | 48.6% | 107 | 25.9% | 22.5% | 2,929 |
| 30% to 40% | 34.7% | 39.8% | 123 | 35.5% | 33.6% | 6,213 |
| 40% to 50% | 45.1% | 51.9% | 104 | 45.3% | 45.6% | 9,550 |
| 50% to 60% | 55.2% | 54.5% | 121 | 55.0% | 55.8% | 11,964 |
| 60% to 70% | 65.1% | 59.0% | 105 | 64.7% | 64.9% | 9,900 |
| 70% to 80% | 74.9% | 63.6% | 143 | 74.5% | 74.8% | 6,671 |
| 80% to 90% | 85.1% | 79.1% | 187 | 83.8% | 85.8% | 2,503 |
| 90% to 100% | 98.3% | 95.0% | 913 | 91.9% | 90.4% | 260 |

What the team that won the title had been given, on average over the moments of each distance:

| Season | Won by | 61–82 left | 41–60 | 21–40 | 11–20 | 1–10 |
|---|---|---|---|---|---|---|
| 2022–23 | DEN | 1.4% | 4.5% | 22.2% | 11.7% | 6.3% |
| 2023–24 | BOS | 30.7% | 34.5% | 37.2% | 75.5% | 61.3% |
| 2024–25 | OKC | 22.8% | 38.8% | 44.2% | 52.4% | 57.8% |
| 2025–26 | NYK | 3.2% | 7.3% | 5.4% | 14.5% | 3.9% |

### What was asked about

| Season | Moments | Regular games | Asked about before they began | Over before the first moment | On no schedule at any moment before | Postseason games asked about |
|---|---|---|---|---|---|---|
| 2022–23 | 32 | 1,230 | 1,091 | 139 | 0 | 0 of 90 |
| 2023–24 | 32 | 1,230 | 1,067 | 133 | 30 | 0 of 89 |
| 2024–25 | 33 | 1,230 | 1,060 | 140 | 30 | 0 of 91 |
| 2025–26 | 31 | 1,230 | 1,060 | 140 | 30 | 0 of 92 |

The 30 games in each of the last three seasons are the two of each team that how the cup goes decides. They are kept back until they begin, so they were on no schedule that could be asked about. The same goes for the postseason, which the files have a game of once it has begun, and for the cup's final, which is among the last column's. What was said of getting into the playoffs and of the title is counted above.

Forecasts far off, each of them listed in `misses.md` of its season:

| Season | games | wins | playoffs | places | title |
|---|---|---|---|---|---|
| 2022–23 | 0 | 208 | 30 | 130 | 16 |
| 2023–24 | 6 | 212 | 8 | 105 | 0 |
| 2024–25 | 6 | 240 | 11 | 146 | 0 |
| 2025–26 | 14 | 253 | 13 | 156 | 20 |

The figures for wins in 2025–26 are the same as those of a count made apart from this one: 690 forecasts, 437 in their range, 123 short of it and 130 beyond, of which 176 and 98 were on a schedule not all there.

## What is not claimed

- **That this is how it will do on seasons to come.** These are over, and were put together afterwards from files. The numbers of the rating were settled in work that had looked at them. It is development evidence. Nothing was fitted, chosen or changed by it, and nothing may be [before the E1 review](../research/decisions.md).
- **That it was said at the time.** Every forecast here was worked out now, from what was known then.
- **That the rows are trials of their own.** Thirty teams and thirty weeks of one season are one season. What hangs on its end went one way once. Four seasons that all point the same way would do so by luck one time in eight.
- **That the distances are the only difference between the groups.** A team with 60 games left is also one whose season has barely been seen. Where the same games are set beside each other at every distance, that is said.
- **That a schedule was just as it stands here.** The files have each game on the day it was played in the end. One that was moved stands there from the first, so for a few games the distance is not the one of the time. [What the archive leaves out](travel.md#what-the-archive-leaves-out) has the rest.
- **Why a forecast was off.** That ranges were too narrow fits with each team's strength being taken as known and as staying what it is. It does not show it.
- **Anything of injuries, trades or line-ups**, which the forecast is not told of.
- **Anything about a market**, which is not looked at here.
