# Issued on schedule

[Tomorrow: one edition for one day](tomorrow.md) · [What was said, and when](history.md) · [The application](application.md) · [Module](../src/statseye/engine/season/issue.py) · [Tests](../tests/test_engine_season_issue.py)

An [edition](tomorrow.md) is made when someone asks for one. The issuer makes them on a fixed schedule instead. It keeps each one as it was issued, and writes down what became of every issue: made, or missed. Read back later, the folder shows what was forecast at each of those times. It also shows which times have no forecast, and why.

```python
from statseye.engine.season.issue import Issuer

issuer = Issuer(app, "editions/", sport="basketball", competition="nba")
issuer.run()        # every issue due by now: made, or said to be missed
issuer.follow()     # the same, at each issue and every five minutes, until stopped
issuer.issues()     # what became of every issue, the earliest due first
```

The command runs it once, over a span as a replay, or by the clock:

```bash
python -m statseye.engine.season issue --nba 2026 --editions editions --at 2026-03-18T12:00:00Z --until 2026-03-20T04:00:00Z --every 30
```

`--follow` runs it by the clock until it is stopped. The application serves what became of each issue at `/api/issued`, and the **Tomorrow** page lists the latest twenty under "Issued on schedule".

## The schedule

Each day with a game has five issues:

| Slot | When |
|---|---|
| `week` | 9 AM, seven days before |
| `eve` | 6 PM, the evening before |
| `morning` | 9 AM on the day |
| `three-hours` | three hours before the day's first game |
| `half-hour` | half an hour before the day's first game |

The times are by the competition's own clock. The last two come from the first game as listed when the issuer runs, so a game that moves moves them too. A day whose games are all called off has none. Two slots due at the same time make the same edition.

The schedule is fixed when the issuer first runs in a folder: its slots, draws and seed are written down then, in `issues/<sport>/<competition>/schedule.json`. A later run on other terms is refused. An issue due before the first run is not on the schedule at all.

## One issue

An issue's edition is made as of the time it is due. It is made from what was on record then, so making it later in its grace changes nothing in it. The tests make it one minute late and twenty-nine minutes late, and get the same edition. A result told otherwise after the issue changes nothing in it either: made again as of the same time, it is still the same edition.

It is compared with the last edition of the same day kept before it, so each says what changed since the issue before. The first of a day is compared with the last of any day.

It is kept in the folder's [`Editions`](tomorrow.md#kept-editions), and read back from the file. Only if it reads back whole, and accounts for every game of its day, is its record written. That record goes beside the editions, in `issues/<sport>/<competition>/<day>/<slot>.json`, and holds:

| Field | What it is |
|---|---|
| `for`, `slot`, `due` | the day, the slot and when it was due |
| `kind` | `issued` |
| `edition`, `file` | the edition's name and its file |
| `as_of` | its cutoff: what was known, the time it was due |
| `kept`, `noticed` | when the edition was written, and when the run that said so ran |
| `rebuilt` | whether it was kept more than an hour after it is as of |
| `selection`, `simulation` | the question asked, and the seasons it was answered from |
| `season`, `provider` | the season, and what gave each game its chance |
| `watermarks` | where each record source stood |
| `code` | the code that made it, as [`version.running()`](../src/statseye/engine/version.py) names it |
| `why` | why no season was simulated, where none was |

Each record is written once, whole or not at all, and never over another.

## What was not issued

An issue may still be made up to 30 minutes after it is due (`issue.GRACE`). That is half the hour after which an edition counts as rebuilt, so one made in time is never taken for a reconstruction. After that, the issue is missed. It gets a record of its own, with no edition, and why:

> not issued within 30 minutes of its time, as nothing ran from its time until 2026-11-06T15:00:00.000000Z: it last ran at 2026-11-04T22:31:00.000000Z. One made now from what was known then would be a reconstruction, not issued then

A missed issue stays missed. The issuer never makes it later as though it had been issued then. A forecast made later from what was known then can still be made and kept, and [`Editions`](tomorrow.md#kept-editions) marks it rebuilt by its two times.

A try that fails leaves no record, so the next run tries again while it is in time. Where every try fails until its grace is over, the missed record says so. A run stopped after the edition is kept but before its record is written leaves the edition. The next run finds it, reads it back, and writes the record with the time it was kept, even after the grace.

As of a time, `/api/issued` gives only what was so by then. An issue counts once its edition was kept, and a missed one once its grace was over.

## A replay is a reconstruction

Run as of a time gone by, as the command's `--at` does, each edition is kept at the time it is written. It is a reconstruction, and its record says `rebuilt`. A replay shows that the schedule works on the records as they were. It never shows what was issued at the time.

## An example

The NBA season of 2025–26, from the local archive, with 4,000 seasons, seed 42 and the frozen player forecasts. The replay runs every 30 minutes from noon UTC on 18 March to 4 AM on 20 March 2026. No source is asked for anything.

It ran 81 times and issued 10 editions, none missed: the 18th's from noon on, all four of the 19th's, the eve of the 20th, and the week-ahead issues of the 25th and 26th. Every one is marked rebuilt, as a replay's are. The four issues of 19 March:

| Slot | Due (UTC) | Games | Player forecasts |
|---|---|---|---|
| `eve` | 18 March, 22:00 | 8 forecast | 8 not yet |
| `morning` | 19 March, 13:00 | 8 unsupported | 8 not yet |
| `three-hours` | 19 March, 20:00 | 8 forecast | 8 not yet |
| `half-hour` | 19 March, 22:30 | 8 forecast | 2 projected, 6 not yet |

At 9 AM in New York the archive had nothing yet of the previous night's last game, 0022501007, though its start had passed. The engine does not simulate a season with a game in that state, so the morning edition says so and gives every game of the day as `unsupported`, with why. By 4 PM, three hours before the first game, the result was on record, and that issue forecasts every game again. The half-hour issue is due at the time the frozen model issues its forecasts of the two 7 PM games, so those two are projected and the six later ones are not yet.

## How long it takes

The replay above, 81 runs and 10 editions of 4,000 seasons each, took 33 seconds on this machine. A run with nothing due reads the games on record and simulates nothing. On the invented league with 400 seasons, the 18 tests take about 4 seconds.

## What is not claimed

- That an issue was made at its time when it was not. A replay's editions are reconstructions, and say so. So is any edition kept more than an hour after the time it is as of.
- That the issuer runs beside the live service. It runs on whatever the application can open: the invented competitions, the archive, a recorded night. Reading the live service's own records needs a place opened on its folder, read only, and there is none yet.
- That a schedule this one is right for anything. The five slots are a choice, written down and kept fixed. They are not a finding.
- That any issue was right. None is graded, and nothing here learns anything.
