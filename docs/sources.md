# Which records to predict from

[One place to predict from](predict.md) · [Which seasons gone by are here](coverage.md) · [What the service recorded](recorded.md) · [A season gone by](travel.md) · [How it is worked out](../src/statseye/engine/season/sources.py) · [Tests](../tests/test_engine_season_sources.py)

Until now somebody had to say which records to predict from: copy the service's ledgers, name the copy, name the day to read it up to, and name each season gone by. All of that can be found. So it is, and what was found is said, with how old it is.

```bash
python -m statseye.engine.season predict --auto --keep .archives/mine
python -m statseye.engine.season sources
```

The first opens [Predict](predict.md) on the freshest records of the NBA season that are kept here, with every season gone by beside it. The second only says what is here and what would be taken. Neither asks anybody outside for anything.

## What is looked at

| | Where | |
|---|---|---|
| The recorded service, as saved | `.archives/live-nba` and `.archives/follow-nba`, or `--service` and `--follower` | its ledgers are copied into a folder of their own first, [read only](recorded.md) |
| The latest season of the NBA archive | `.data/nba`, or `--data` | results alone, and when each could be read is an estimate |
| Seasons gone by | every earlier season of the NBA archive, the public soccer archive and the public archive of tennis points, where they are there | each behind [a clock of its own](travel.md) |

Whatever cannot be opened is listed with why, and is never left out without a word. A season of the archive needs the one before it, so the earliest one cannot be used, and that is said.

## Which is taken

**The records that heard the latest.** Records are as old as the last thing they heard, whenever they were copied or read. A copy made a minute ago of a source that stopped a week ago is a week old.

Where two heard equally late, the service's own are taken before an archive, since they hold what was heard while a game was on. Nothing is taken by its name, by the order of a folder or by the time a file was written.

## How far they are read

Records can end with games that had begun and have no result. Nothing can be forecast from there: the season would be simulated with those games still to come. So such records are read up to **the last noon at which nothing was missing**, and the page says which noon that is and how many games had no result.

`--now MOMENT` reads them up to another moment instead.

## What is said of it

The page has a part "Which records these are":

- which records were taken, and where they lie,
- the last moment they heard anything, and how long ago that is by the clock on the wall,
- that nothing on the page is of this minute, where that is more than 15 minutes ago,
- the moment they are read up to, where it is before their end, and why,
- everything else that was looked at, and why it was not taken or cannot be used.

How old they are is worked out each time the page is read. A page left open for a day says a day more.

[What a chance is taken of](predict.md) does not change with any of this. A game that has begun since the records stopped is over in the world and open by the records, and no chance of it is taken.

## From a program

```python
from statseye.engine.season import sources

found = sources.on("work/found")                 # What is kept of the season that is on.
pick = sources.taken(found)                      # The one that heard the latest, or None.
pick.heard, pick.at, pick.games                  # When it last heard, how far it is read, what it holds.
place = pick.open()                              # The place to predict from.
past = sources.gone("work/found", apart=[place.records.competition.season])
sources.told(found, pick, past)(wall)            # What the page says of it at a moment.
```

`sources.probe(kind, title, where, make)` looks at any records of one's own the same way.

## What is not claimed

- That the records taken are of now. They are the freshest here, and can be days old. How old is said, and is not hidden behind the time of a copy.
- That anything was fetched. Nothing is. Records that stopped stay stopped until somebody collects again.
- That the forecast from an earlier noon is what would have been said at that noon. It is worked out now, from what the records hold of the time until then.
- That an archive's times are the times things were known. When each result could be read is an estimate there, as the archive says of itself.
- That records which heard later are better in any other way. They are only later.
- That every season gone by is whole. Each says what it lacks.
