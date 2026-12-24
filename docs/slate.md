# Before each game

[Issued on schedule](issue.md) · [The recorded service, as it stood](recorded.md) · [Tomorrow: one edition for one day](tomorrow.md) · [The application](application.md) · [Module](../src/statseye/engine/season/slate.py) · [Tests](../tests/test_engine_season_slate.py)

The [issuer](issue.md) keeps every edition it issues, each as it was, and a record of every issue, made or missed, naming the games of its day as they were known when it was due. This reads them back two ways, as of a time: each game of a day with the last forecast of it there before it started, and how far the issues reached each game.

Four things are kept apart, and counted apart:

- **Due.** An issue was due before the game started: an opportunity on the schedule.
- **Issued.** Its edition was made and there in time, by its receipt, or it was missed.
- **There before the start.** Its edition was there before the game started. One issued in its grace can be there only after a start, and then it is not before that game.
- **Forecast.** That edition forecast the game, rather than saying why it could not.

An edition counts as there when its [receipt](issue.md#one-issue) says. In a replay, it is taken as there at the time its run is as of, and `delivery` says `replayed`: a replay shows the schedule working on the records, never when anything reached anyone.

```python
from statseye.engine.season.slate import coverage, slate

slate("editions/", "basketball", "nba", "2026-03-19")   # each game of a day, as the issues left it
coverage("editions/", "basketball", "nba")              # each game, at each issue before it
```

The application serves them at `/api/slate?s=SELECTION&day=DAY` and `/api/coverage?s=SELECTION`, as of the selection's cutoff. The **Tomorrow** page shows the first under "Before each game", and a line of the second under "Issued on schedule".

## Each game, as the issues left it

A game is on a day as the latest issue that named it had it, by its own name. For each game of the day, `slate` gives:

| Field | What it is |
|---|---|
| `forecast` | the last forecast of it there before it started: the edition, the issue, the time it is as of, when it was there (`delivered`), and its chance and margin as that edition gave them |
| `stale` | whether an edition after that one, still there before the start, could not forecast the game |
| `refused` | the latest such issue: its edition, time, what it said of the game, and why |
| `players` | the last projection of its players there before it started, with when the frozen model issued it. Where there is none, `players_why` gives what the last edition before the start said of them, such as `not yet` and when the frozen model issues it, or why none could say |
| `issues` | each issue that named it and was due before its start: missed or issued, what its edition said of it, and when that was there |
| `now` | what the latest edition that has it says of it, before or after its start, with that edition |

`moved` lists the games the day's issues named once and no longer: each with the day and start the latest issue gave it, or, where no later issue named it at all, the issue of its day that first left it out. Each has the latest edition that has it.

`season` is the last edition of the day that simulated a season. It is stale where a later one could not, and it gives that one and why.

Every number in it is one edition's, named with that edition and the time it is as of. None is made from two. One from an edition made with [the doubt about each team](seasons.md#keeping-the-doubt-about-each-team) says so: `by` is `doubted`. A forecast kept when a later issue could not make one stays as it was issued, with its own time. It is never said to be the latest, and the refusal is beside it. Joint questions, and what a result does to the season, are read from one edition's seasons, never put together from two. Player projections come from their own model and are shown apart from both.

A game's start is the one the latest issue that named it knew. An edition counts as before the game if it was there strictly before that start: one there as the game starts is not. Every edition a game's row names has that game. The forecast stays after the game begins, as the last one there before it.

## How far the issues reached each game

Each game any issue named is counted once, by its own name, on the day the latest issue gave it (`for`), with every day it was named on (`days`). A game moved to the next day is one game, and two listings. Missed issues name their games too, so a day all of whose issues were missed still counts every game.

For each game, `coverage` lists each issue that named it and was due before it started (`reached`): what its edition said of the game, or `missed`, and when that edition was there (`delivered`) and whether before the start (`before`). It also says:

- whether any issue was due before it started (`due`), and whether any edition was there before it (`there`);
- whether one there before the start forecast it (`forecast`), and what the last one there before the start said (`last`);
- whether its players were projected before the start (`projected`), and what the last edition there before the start said of them (`players`);
- where nothing there before the start forecast it, why (`gap`): no issue naming it was due before it started; every one due was missed; none was there before it started; or none there could forecast it;
- whether the latest issues still name it on its day (`listed`), and if not, the issue that left it out (`left`).

`total` counts the games still listed: how many had an issue due before the start, an edition there before it, and a forecast there before it, and how many were forecast by the last edition there before the start. It counts each gap, the game-day listings, the games named once and since on no day, the games by what the last edition before them said of their players, and what each slot said of how many games. A player projection not yet due when an edition was made says nothing of whether one was made later, so no game is counted as having one until it was projected. `delivery` says whether the editions' times are their receipts or a replay's.

It is a count of what was issued. It says nothing of how good any forecast was, and nothing in it is graded.

## A night issued whole

The [tests](../tests/test_engine_season_slate.py) issue one night of the invented league, its 15 November, start to end. A throwaway ledger is told four things more:

- **A late result.** An exhibition at 10 AM whose result comes only at 6:20 PM. Four hours after its start with nothing heard, no season is simulated.
- **A moved start.** At 5:40 PM, the 6:30 PM semifinal is moved to 8 PM.
- **A late correction.** At 6:10 PM, a result of the 13th is told the other way round.
- **A stop.** The issuer is stopped once, after keeping the half-hour issue's edition and before saying so.

| Issue | Due (New York) | Before | What it said |
|---|---|---|---|
| `three-hours` | 7:00 AM | the exhibition | every game forecast |
| `morning` | 9:00 AM | | every game forecast |
| `half-hour` | 9:30 AM | the exhibition | every game forecast. Said only at 9:50 AM, after the stop, with the time it was there |
| `start-1800` | 5:30 PM | the 6 PM semifinal | no season: the exhibition has not been heard of |
| `start-2000` | 7:30 PM | the 8 PM semifinal | every game forecast again |

There is no `start-1830`: by 6 PM, when it would have been due, the game was known to be at 8 PM. As of 6:10 PM, both semifinals keep the 9:30 AM forecast, marked stale beside why the 5:30 PM issue could not make one, and so does the season. Once the night is over, the 8 PM game has the 7:30 PM forecast, and the 6 PM game still has the stale one. Every issue before the correction is the edition made again as of its time. What each view said as of 9:40 AM, 6:10 PM and 7:35 PM is the same once the night is over.

Two more days in the tests:

- **A day nothing could be forecast.** An exhibition at 4 AM is never heard of again, so from 9 AM no issue simulates a season. No game is stale, as none was ever forecast: each names the last issue that could not forecast it, and why. Two issues are missed, and coverage gives each game's gap. An issue due at 6 PM is as of the 6 PM game's start, so it is not before that game.
- **A start moved sooner than its own issue.** At 4:55 PM the 6 PM game is moved to 5:15 PM. The half-hour issue was due at 5:30 PM as the day was known until then, and at 4:45 PM as it was known after. It was never both known and due, so it is neither made nor missed, and the game's last issue is the three-hours one.

And [eight cases](../tests/test_engine_season_delivery.py) of when an issue was there, and for which games:

- **A game that becomes the first.** The half-hour issue is made for the 6 PM game. At 5:40 PM that game is moved to 8 PM. The half-hour issue before the 6:30 PM game, now the first, is another issue, due at 6 PM, and is made.
- **A move while nothing ran.** The issue before the 6:30 PM game is due at 6 PM, while nothing runs. At 6:10 PM the game is moved. The run at 6:45 PM walks the schedule as it stood at each change, and says the 6 PM issue was missed, naming the day's games as they were then.
- **A slow save.** An edition stamped at 5:59:59 PM whose file is in place only at 6:00:04 PM is missed after a 6 PM grace, and kept as made.
- **A stop before the receipt.** The next run finds the edition there and writes its receipt then: issued if that is within the grace, missed if not.
- **There as a game starts.** An edition there at 6 PM on the dot is before the 6:30 PM game and not the 6 PM one.
- **Every issue missed.** Both games of the day are counted, each with its gap.
- **A game moved to the next day.** It is counted once, on the next day, with both days. The first day's slate lists it as moved, and every edition named for a game has that game.
- **A correction while a snapshot is copied.** The [snapshot](recorded.md) is read as of its pin and never later.

## What is not claimed

- That a forecast was right, or that more issues make better ones. Nothing is graded.
- That a stale forecast is current. It is the last one that could be made, with its time and why the next could not.
- That two editions' numbers can be combined. Each number is one edition's.
- That a game was reached when the issuer was not running. A gap says where nothing there before a game forecast it, and why, as far as the issues kept say.
- That an edition there before a start was seen by anyone. Its receipt says its file was there whole, by the clock of the machine that wrote it.
- That a replay's times are when anything was there. A replay takes each edition as there at the time its run is as of, and says so.
