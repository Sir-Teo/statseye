# The recorded service, as it stood

[Issued on schedule](issue.md) · [Found and taken by itself](sources.md) · [Before each game](slate.md) · [Module](../src/statseye/engine/season/recorded.py) · [Tests](../tests/test_engine_season_recorded.py)

The live service keeps the NBA season up to date in a folder of its own, from what its follower records. `snapshot` copies its ledgers into another folder, read-only, and pins them there. The copy reads as a place like any other, so the schedule can be issued from it, as a replay.

```
python -m statseye.engine.season snapshot .archives/live-nba .archives/follow-nba work/recorded
python -m statseye.engine.season issue --recorded work/recorded --editions work/editions --at 2026-12-13T13:30:00Z --until 2026-12-18T16:30:00Z --every 30
```

```python
from statseye.engine.season import recorded

recorded.snapshot(".archives/live-nba", ".archives/follow-nba", "work/recorded")
place = recorded.nba("work/recorded", data=".data/nba")
```

## The copy

The service's season ledger and registry and the follower's ledger are each copied whole, as one state of it, by SQLite's own backup from a connection opened read-only. The three are copied one after another, in a second or so. The copy goes into a new or empty folder in neither of theirs.

A copy waits up to 5 seconds for a ledger another program holds, and is then refused. A ledger between two states, with its log and no index or written to while at rest, is refused as `Unsettled`: it may well be read a moment later.

Nothing is written to their ledgers or their logs, and no file is made or taken away where they are. Like every reader of a SQLite ledger in write-ahead mode, the service's own included, the copy marks in each ledger's shared-memory index which state of it it reads. The tests check every other byte of both folders before and after.

`pinned.json` says:

| Field | What it is |
|---|---|
| `copied` | when the copy was begun |
| `from` | the two folders it was copied from |
| `archive` | the archive the service was made from, as its own `archive.json` names it |
| `watermarks` | the watermark each copy stands at: `season`, `identity` and `plays` |

## Read as a place

The place's records are made by the service's own code, from the copies. A copy that no longer stands at its watermark is refused. So is an archive that is not the one the service was made from. Nothing is brought in: the follower's day lists are not read, so it holds what the service had brought in by then.

A snapshot is told with the forecast the application has for the NBA, whatever the service was begun with. What a [watch](current.md) makes of its own copies is told with the watch's.

The records are read no later than the pin (`recorded.Pinned`). The copy holds whatever was written while it was being made. A correction that came in during the backup is in it, available after the pin. Asked for a season as of any later time, the records refuse, and say when the snapshot was copied. They refuse when the application, the command or any other code asks, and they say nothing arrived after the pin. The tests copy a ledger while a correction comes in. As of the pin, the score is as it was, and no read after it is made.

The command issues from a snapshot only as a replay (`--at`), and no later than the copy.

## Five days of the recorded service

A snapshot taken at 16:51 UTC on 18 December 2026 stood at watermarks 9, 8 and 1,233. The schedule was replayed over it every 30 minutes, from the archive's cutoff, 13:30 UTC on 13 December, to 16:30 on the 18th, with 4,000 seasons and seed 42. It took 247 runs and about 25 seconds. It issued 42 editions, one for each issue, none missed and none failed, each a replay.

The service's record begins on the 18th. Its folder was made at 01:41 UTC that day. The follower kept the game lists of 12 to 17 December only from 01:38, one after another, and the service brought each in as of when it arrived. As of any time before, every game of those nights had started with nothing heard of it since. So none of the 40 issues up to then could simulate a season, and each says so, game by game. From the morning of the 18th the season is simulated again. The morning issue forecasts the 12 games of the 18th, and the week-ahead issue of the 25th forecasts that day's 5.

[Coverage](slate.md#how-far-the-issues-reached-each-game) says the same for each game. All 90 games of the days issued had an edition there before they started, and 17 had a forecast. Each of the other 73 has the gap `no edition there before it started could forecast it`. None of the 35 games begun by the end of the replay was forecast. No player was projected: there are no frozen player forecasts of 2026–27.

## What is not claimed

- That anything after the pin is known. What came into a copy after it is there, and never read.
- That the three ledgers were copied at one instant. Each is one state of itself, copied within a second or so of the others.
- That a replay of a snapshot was issued at the time. No issuer ran then. The replay is a reconstruction from the record, and says so.
- That anything was recorded while the follower was not running. A gap in the record is a gap in what can be issued, and is said as one.
- Anything about how good any forecast was. Nothing is graded.
