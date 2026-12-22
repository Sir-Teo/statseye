# W591 to W593 · One strength filter for every sport

December 21, 2026 · [Plan](plan.md) · [Sealed results](results.json) · [Frozen settings](frozen.json) · [Season wins](season.json) · [Second plan](plan2.md) · [Second results](results2.json) · [Third plan](plan3.md) · [Third results](results3.json) · [How to use it](../../docs/skill.md)

**One sport-independent filter beat the best earlier cross-sport model in all four sports, on games held out from its tuning. It did not beat the closing price in any of them.**

## Sealed games, scored once

Log loss of who wins, 30 minutes before the start. Smaller is better. *Captured* is how much of the way it goes from knowing nobody's strength (0%) to the closing price (100%).

| Sport | Games | Earlier model | New, tuned | Closing price | Captured, earlier → new | New less earlier, adjusted 95% interval |
|---|---:|---:|---:|---:|---:|---:|
| NBA 2018–21 and part of 2027 | 4,954 | .6186 | **.6095** | .6036 | 82% → 93% | −.0092 [−.0138, −.0047] |
| NFL 2001–11 and part of 2026 | 3,002 | .6405 | **.6292** | .6226 | 75% → 91% | −.0113 [−.0174, −.0054] |
| Soccer, Italy and Spain | 3,800 | .9836 | **.9746** | .9674 | 86% → 94% | −.0090 [−.0125, −.0053] |
| Tennis, WTA | 3,800 | .6138 | **.6038** | .5793 | 70% → 78% | −.0101 [−.0181, −.0021] |

The earlier model is W21 adaptive, the best that covered all four. In each sport the interval for the new model less the closing price is wholly above zero, so the price is still better.

### A sport nobody tuned for

The same games with settings taken only from the *other* sports, and no tuning on the sport itself.

| | NBA | NFL | Soccer | Tennis |
|---|---:|---:|---:|---:|
| Captured, no tuning | 85% | 81% | 83% | 76% |
| Captured, earlier model | 82% | 75% | 86% | 70% |

It is ahead of the earlier model in three sports and behind it in soccer. No interval was planned for this comparison.

### The whole margin

| | NBA | NFL | Soccer |
|---|---:|---:|---:|
| Distance from the margin that came (CRPS) | 7.262 | 7.592 | .816 |
| The same from the closing line | 7.203 | 7.540 | .811 |
| 80% ranges held | 81% | 78% | 85% |

Soccer ranges are too wide.

### Beside the best earlier NBA model

W21 adaptive knows no injuries, so for the NBA the stored linear spread model is the harder comparison. In 2020–21 (2,139 games) the new model scored .6172 against .6196, and the interval [−.0082, +.0033] includes zero. In the 355 games of 2027 it scored .6010 against .6179, interval [−.0251, −.0087]. These two intervals are not adjusted.

## A second climb (W592)

The first sealed games were spent, so new ideas were tuned on development games and then scored once on games neither round had scored: NBA 2022–23, NFL 2012–14 and all playoffs of 2001–25, five soccer leagues in 2020–21, and both tennis tours in April to June 2025.

**The planned comparison passed. The gain is all from tennis.** With each sport counted equally, the second round is better than the first by .0020 in log loss, 95% interval [−.0038, −.0005].

| Fresh games | Games | Earlier model | First round | Second round | Closing price | Second less first, adjusted interval |
|---|---:|---:|---:|---:|---:|---:|
| Tennis | 1,806 | .6163 | .6112 | **.6022** | .5596 | −.0090 [−.0181, −.0023] |
| NBA | 1,229 | .6418 | **.6316** | .6321 | .6222 | +.0005 [−.0008, +.0019] |
| NFL | 1,055 | .6447 | **.6311** | .6315 | .6288 | +.0004 [−.0015, +.0024] |
| Soccer | 1,826 | .9965 | .9859 | .9859 | .9772 | no change was made |

- **Shipped:** in tennis, a strength shared by a country's players, how often each has played lately, whether they have fewer than five known matches, and a last match given up. Captured on these games: 61% → 68%.
- **Not shipped:** the NFL starter, coach and week-off facts, and the NBA rotation and record changes. They helped on development games and not on fresh ones. The first-round settings stay.
- **Second round less the earlier model:** the adjusted intervals are below zero in NFL, soccer and tennis. In the NBA it is −.0097 [−.0203, +.0008].
- In the 287 playoff games the point estimate is ahead of the closing price, .6273 against .6355. The interval [−.0242, +.0076] includes zero, so nothing is claimed.

**Totals.** The same filter over the sum of two scores captures 62% (soccer) and 67% (NFL) of what the closing total knows, in squared error on the fresh games. No claim was planned for this. It ships as `statseye.totals`.

## New information (W593)

The second climb ended on a plateau, so the third added data: soccer line-ups and market values, tennis rankings and results from every tour, and NFL injuries with snap counts. The plan was committed on a local branch before any score. It was not pushed.

No untouched games were left. These are **reused** held-out games: earlier models had been scored on them, and nothing using the new data had.

| | Games | Shipped before | With new data | Closing price | Captured | Difference, interval adjusted for two |
|---|---:|---:|---:|---:|---:|---:|
| Soccer | 5,626 | .9783 | **.9764** | .9706 | 93% → 95% | −.0019 [−.0033, −.0003] |
| Tennis | 5,606 | .6019 | .5980 | .5730 | 76% → 79% | −.0039 [−.0097, +.0003] |

- **Soccer is a gain, and ships** as `preset("soccer-lineups")`. The eleven starters are parts of a side, and their market value is a factor. It is not even: Spain gains most, and Italy in 2022–26 gains nothing (+.0005).
- **Tennis is not claimed and does not ship.** The interval includes zero, and the ATP part did not improve (+.0005). Its files are also licensed for non-commercial use.
- **NFL was not tested.** Absences weighed by snaps, with starter, coach and week off, gained .00098 on development games, under the bar of .001 that was set beforehand.

**The first tennis count was wrong and is withdrawn.** It said −.0043 [−.0101, −.0001]. The archive dates a match only by its tournament's week, and in up to 78 of 7,717 matches the rating could already hold the match's own result. The repair uses real match times, waits longer where there are none, and refuses to run if a match's own result is in its rating. The flawed count is kept in [results3-first.json](results3-first.json). Soccer came out identical both times.

### Where the second climb stopped

These were tried on development games and gained less than .0002 over an equal search: strength that fades in days, opening lines of past matches, rest alone, playing at home in tennis, a side's record, moving soccer draws by the expected total, and averaging sixteen filters. The settings sit on a plateau. What is left between the filter and the closing price looks like missing information. In tennis, the quarter of matches with the least-known players has more than twice the residual spread of the others. That led to the third round.

### Speed

One forecast and one result learned, on one core of an M5 Pro: soccer 17 µs, NFL 22 µs, tennis 84 µs, NBA with every player 88 µs. A replay of 6,150 NBA games takes 0.54 seconds.

## Season wins, development only

The filter's strengths also go into the season simulator. These are the 2,760 ranges of NBA season wins (2023–26) that the [frozen forecast](../../docs/dynamics-development.md) was counted by. How fast strengths move was chosen for each season by the other three.

| | Distance from the wins that came | Ranges held (said about 86%) | Width |
|---|---:|---:|---:|
| Frozen forecast shown today | 2.605 | 67% | 6.8 wins |
| The same with its doubt | 2.456 | 85% | 11.0 wins |
| This filter with player rotations | **2.309** | 84% | 10.2 wins |

It is nearer than the frozen forecast in all four seasons, and level with the second row in 2026 (2.531 against 2.525). This is not a test. The game settings were tuned on some of these seasons, two ways of treating injured players and six paces were tried here, and ranges within a season share games. Four seasons are few. **The forecast users see has not been changed.**

## What to hold against it

- The first two plans were not committed or pushed before scoring, which the [decision record](../decisions.md) asks for. Nothing outside this checkout proves the order.
- Earlier studies had scored *other* models on some sealed games: the NBA seasons 2020, 2021 and 2027, Italy, Spain and WTA. NFL 1999–2011 and 2026 were not found in any.
- The archives are read afterwards. Release times are reconstructed. The NFL starting quarterback was public before each game, but the archive records it later.
- NBA and NFL closing chances are inferred from the spread. The close also sees 30 minutes more of news.
- Past games' closing lines are part of what the filter learns from. The price of the game being forecast is never read.
- None of this says anything about returns. A forecast behind the closing price has no edge over it.

## Sources of the new data

[nflverse](https://github.com/nflverse/nflverse-data) (CC BY 4.0), [transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets) (CC0), and Jeff Sackmann's tennis archive through [a copy on Hugging Face](https://huggingface.co/datasets/Aneeshers/tennis-sackmann-archive) (CC BY-NC-SA 4.0, research only). None of the files are in the repository.

## Run it

It needs the private local data in `.data`.

```sh
uv run --locked python -m research.climb.score dev      # development games
uv run --locked python -m research.climb.score verify   # the sealed count again, from the code as it is
uv run --locked python -m research.climb.season         # season wins
uv run --locked python -m research.climb.residual atp   # what is left, on development games
uv run --locked python -m research.climb.fresh verify   # the second count again
uv run --locked python -m research.climb.third verify   # the third, with the files in extra.sha256
```

`score sealed` ran once and refuses to run again. After that count, the player-rotation code moved into `statseye.squad` and the defaults for untuned sports were set. `verify` then gave the same sealed numbers with a largest difference of 0.

`fresh score` also ran once and refuses to run again. The code for fading strength was removed after it. Both counts then came out the same, to within rounding.
