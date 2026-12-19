# What a watch delivered

[Kept current](current.md) · [The recorded service, as it stood](recorded.md) · [Issued on schedule](issue.md) · [Module](../src/statseye/engine/season/nightly.py) · [Tests](../tests/test_engine_season_nightly.py)

After a night, one report says what [the watch](current.md) delivered: every game, every answer and every gap, counted. It is made from the watch's own folder, and from the last pin it kept for the schedule and the teams' names. It asks nothing of the service and writes nothing.

```
python -m statseye.engine.season current follow .archives/live-nba .archives/follow-nba --into work/night --until 2026-12-20T09:00:00Z
python -m statseye.engine.season current report .archives/live-nba .archives/follow-nba --into work/night [--as-of TIME] [--json]
```

```python
from statseye.engine.season import nightly

told = nightly.report(watch)   # as of now, or of a time
print(nightly.text(told))      # the same, to be read
```

## What it holds

| Part | What it says |
|---|---|
| `schedule` | the games the season lists on the days watched, beside those the watch named. A game in only one of the two is listed by name |
| `games` | each game once, whatever names it went by: when it was first there, how many predictions before its start forecast it, and the last of those with its chances and how long before the start it was there |
| `games`, `missed` | each span before the start in which the game was not forecast, with the word on it and why |
| `games`, `players_last` | the last word on its players before the start |
| `tomorrow` | the latest prediction's next day, every game of it, forecast or why not |
| `season` | every team's chances in the first and the last season simulated, and the moves between them |
| `unavailable` | each span of predictions in which an answer was unavailable, with every reason given and how often |
| `delivery` | the [watch's own count](current.md#status) of ticks, failures, latency, gaps and outages, and how long each prediction took to make |
| `checks` | every edition read back against the prediction it was made with, and every prediction's answers against the one simulation they name |

The season's first and last simulations are separate draws, so a move between them is clear only where it is more than three times the error of both together. Many moves are looked at, and the largest few are partly the luckiest.

No forecast is set beside its result. The report says when each result was read and stops there: grading waits for the review after the research freeze.

As of a time gone by, the report is what had been written by then. Of a watch on a clock of its own it says that it is a replay, and of one on the wall clock that it is by receipt.

## Tested

On [the invented night](current.md#a-whole-night-twice):

- Both games the season lists are named, and counted once each. One had two names and two days.
- Each game's last forecast is the last prediction there before its start that forecast it, with the chances of its edition. No later one before the start did.
- Each span a game was not forecast is listed with its reason, on made-up predictions: two reasons in a row are two spans, and a prediction that comes only as the game starts is not one before it.
- The spans of unavailable answers cover exactly the predictions in which the answer was unavailable.
- The season's moves are between the first and the last edition simulated, chance by chance.
- An edition taken away is listed as not read back. The chances it held are then unknown, and its forecast still counts as there in time.
- An outage that has not ended says so, and a folder with no pin left says the schedule cannot be read.
- As of an hour before the first game, the report holds nothing later.
- The command prints the same report, in words and as JSON.

## What is not claimed

- That any forecast is accurate. Nothing is graded, and no forecast is shown beside its result.
- That a game the season does not list is found. The schedule is the season's own, as the service knew it at the last pin.
- That a chance is what was shown to anyone. It is what was kept, read back, and there by the time given.
- That player forecasts are made here. They are given, or they are listed as not there.
