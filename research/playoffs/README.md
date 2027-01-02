# The play-offs of the NFL

[`tools/playoffs.py`](../../tools/playoffs.py) plays the regular season out 10,000 times, gives the seeds out by the rules of the league each time, and plays the
bracket on. **The rules gave the right sides and first-round pairs for all 48 conferences from 2002 to 2025.** What the rules ask after the strength of
schedule, such as points and touchdowns, is left to lot.

By a [plan](plan.md) made before, 22 past seasons were then told once from the results up to five, ten and fourteen weeks:

| Half Brier score, lower is better | StatsEye | The same for all | Who is in today |
|---|---:|---:|---:|
| Makes the play-offs | 0.0560 | 0.1185 | 0.0938 |
| Wins the division | 0.0440 | 0.0938 |  |
| Is the first seed | 0.0153 | 0.0293 |  |
| Wins the Super Bowl | 0.0144 | 0.0151 |  |

| Chance to make the play-offs | Cases | Told | Happened |
|---|---:|---:|---:|
| 0% to 2% | 494 | 0.4% | 0.6% |
| 2% to 10% | 257 | 5.4% | 7.0% |
| 10% to 25% | 251 | 17.2% | 18.3% |
| 25% to 50% | 321 | 37.2% | 38.6% |
| 50% to 75% | 284 | 62.5% | 59.5% |
| 75% to 90% | 170 | 82.5% | 81.8% |
| 90% to 98% | 158 | 94.5% | 92.4% |
| 98% to 100% | 177 | 99.6% | 100.0% |

Places in the play-offs and divisions are told well. **Who wins the Super Bowl is not**: the chances are hardly better than 1 in 32 for all, and of the 28 above 25%,
told as 31%, 14% won. That is four of 28, from few seasons, so it says little either way. The three days of one season are not three tests. The [whole output](told.txt) has each.

`seasons.txt` holds who won each game, from [nflverse](https://github.com/nflverse/nfldata) (CC BY 4.0), so that `tests/test_playoffs.py` can hold the rules against it.
