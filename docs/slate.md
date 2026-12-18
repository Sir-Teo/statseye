# Before each game

[Issued on schedule](issue.md) · [The recorded service, as it stood](recorded.md) · [Tomorrow: one edition for one day](tomorrow.md) · [The application](application.md) · [Module](../src/statseye/engine/season/slate.py) · [Tests](../tests/test_engine_season_slate.py)

The [issuer](issue.md) keeps every edition it issues, each as it was. This reads them back two ways, as of a time: each game of a day with the last forecast of it issued before it started, and how far the issues reached each game.

```python
from statseye.engine.season.slate import coverage, slate

slate("editions/", "basketball", "nba", "2026-03-19")   # each game of a day, as the issues left it
coverage("editions/", "basketball", "nba")              # each game, at each issue before it
```

The application serves them at `/api/slate?s=SELECTION&day=DAY` and `/api/coverage?s=SELECTION`, as of the selection's cutoff. The **Tomorrow** page shows the first under "Before each game", and a line of the second under "Issued on schedule".

## Each game, as the issues left it

For each game of the day, `slate` gives:

| Field | What it is |
|---|---|
| `forecast` | the last forecast of it issued before it started: the edition, the issue, the time it is as of, and its chance and margin as that edition gave them |
| `stale` | whether an issue after that one, still before the start, could not forecast the game |
| `refused` | the latest such issue: its edition, time, what it said of the game, and why |
| `players` | the last projection of its players issued before it started, with when the frozen model issued it. Where there is none, `players_why` gives what the last issue before the start said of them, such as `not yet` and when the frozen model issues it, or why no issue could say |
| `issues` | what each issue before the start said of it |
| `now` | what the latest issue says of it, before or after its start |

`season` is the last edition that simulated a season. It is stale where a later issue could not, and it gives that issue and why.

Every number in it is one edition's, named with that edition and the time it is as of. None is made from two. A forecast kept when a later issue could not make one stays as it was issued, with its own time. It is never said to be the latest, and the refusal is beside it. Joint questions, and what a result does to the season, are read from one edition's seasons, never put together from two. Player projections come from their own model and are shown apart from both.

A game's start is the one the latest issue that lists it knew. An issue counts as before the game if it was due before that start. The forecast stays after the game begins, as the last one issued before it.

## How far the issues reached each game

For each game of every day issued, `coverage` lists each issue of its day due before it started, with what it said of the game: `forecast`, another kind, `not listed`, or `missed`. It also says:

- whether any of them forecast it;
- whether the last of them did;
- whether its players were projected before the start (`projected`), and what the last issue that said anything of them said (`players`);
- where none forecast it, why (`gap`): no issue of its day was due before it started, every one before it was missed, or none could forecast it.

`total` counts the games each way, the games by what the last issue before them said of their players, and what each slot said of how many games. A player projection not yet due when an issue was made says nothing of whether one was made later, so no game is counted as having one until it was projected.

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
| `half-hour` | 9:30 AM | the exhibition | every game forecast. Said only at 9:50 AM, after the stop, with the time it was kept |
| `start-1800` | 5:30 PM | the 6 PM semifinal | no season: the exhibition has not been heard of |
| `start-2000` | 7:30 PM | the 8 PM semifinal | every game forecast again |

There is no `start-1830`: by 6 PM, when it would have been due, the game was known to be at 8 PM. As of 6:10 PM, both semifinals keep the 9:30 AM forecast, marked stale beside why the 5:30 PM issue could not make one, and so does the season. Once the night is over, the 8 PM game has the 7:30 PM forecast, and the 6 PM game still has the stale one. Every issue before the correction is the edition made again as of its time. What each view said as of 9:40 AM, 6:10 PM and 7:35 PM is the same once the night is over.

Two more days in the tests:

- **A day nothing could be forecast.** An exhibition at 4 AM is never heard of again, so from 9 AM no issue simulates a season. No game is stale, as none was ever forecast: each names the last issue that could not forecast it, and why. Two issues are missed, and coverage gives each game's gap. An issue due at 6 PM is as of the 6 PM game's start, so it is not before that game.
- **A start moved sooner than its own issue.** At 4:55 PM the 6 PM game is moved to 5:15 PM. The half-hour issue was due at 5:30 PM as the day was known until then, and at 4:45 PM as it was known after. It was never both known and due, so it is neither made nor missed, and the game's last issue is the three-hours one.

## What is not claimed

- That a forecast was right, or that more issues make better ones. Nothing is graded.
- That a stale forecast is current. It is the last one that could be made, with its time and why the next could not.
- That two editions' numbers can be combined. Each number is one edition's.
- That a game was reached when the issuer was not running. A gap says where no issue before a game forecast it, and why, as far as the issues kept say.
