# Issued on schedule

[Tomorrow: one edition for one day](tomorrow.md) · [Before each game](slate.md) · [The recorded service, as it stood](recorded.md) · [What was said, and when](history.md) · [The application](application.md) · [Module](../src/statseye/engine/season/issue.py) · [Tests](../tests/test_engine_season_issue.py)

An [edition](tomorrow.md) is made when someone asks for one. The issuer makes them on a fixed schedule instead. It keeps each one as it was issued, and writes down what became of every issue: made, or missed. Read back later, the folder shows what was forecast at each of those times. It also shows which times have no forecast, and why.

```python
from statseye.engine.season.issue import Issuer

issuer = Issuer(app, "editions/", sport="basketball", competition="nba")
issuer.run()        # every issue due by now: made, or said to be missed
issuer.follow()     # the same, at each issue and every five minutes, until stopped
issuer.issues()     # what became of every issue, the earliest due first
```

The command runs it once now, by the clock until it is stopped with `--follow`, or as a [replay](#a-replay-is-kept-apart) of a time gone by:

```bash
python -m statseye.engine.season issue --nba 2026 --editions editions --at 2026-03-18T12:00:00Z --until 2026-03-20T05:00:00Z --every 30
```

With `--recorded`, it replays a [snapshot of the recorded service](recorded.md) instead.

The application serves what became of each issue at `/api/issued`, and the **Tomorrow** page lists the latest twenty under "Issued on schedule".

## The schedule

Each day with a game has five issues, and one more for each later start:

| Slot | When |
|---|---|
| `week` | 9 AM, seven days before |
| `eve` | 6 PM, the evening before |
| `morning` | 9 AM on the day |
| `three-hours` | three hours before the day's first game |
| `half-hour` | half an hour before the day's first game |
| `start-HHMM` | half an hour before each start of the day, games starting together as one, named by the start's time on the competition's clock |

The times are by the competition's own clock. Half an hour is when the frozen player forecasts are issued, so each game's own last issue is the first with its players projected. An issuer given frozen forecasts with another lead time uses theirs (`issue.slots_for(lead)`). An issue before a start that is due when another issue of the day is due is that issue: the first start's is the half-hour issue.

An issue is its day, its slot and the time it is due. Issues come from the schedule as it was known when each was due, never from a later one:

- A game moved before its issue moves the issue. The issue it had before was never both known and due, so it is neither made nor missed.
- A game moved after its issue was due leaves that issue owed. Each run walks the schedule as it stood at every change on record since the last run that settled everything (`settled` in `ran.json`), so an issue due while nothing ran is still found, and said to be missed.
- A slot can be due twice in a day. The half-hour issue made for the first game is one issue. If that game is moved later, the half-hour issue before the new first game is another.

An issue's record names its day's games as they were known when it was due (`known`), missed ones too, and, before a start, the start (`start`) and the games starting then (`games`). A day whose games are all called off has no issues. Neither has a day before any of its games was known: the week before a playoff day scheduled later has no issue. Two slots due at the same time make the same edition.

On the 2025–26 NBA archive, 1,216 of the 1,230 games have frozen player forecasts. Walked as the schedule stood at each change, the five slots alone are owed 820 issues, which reach 272 of those games between the player forecast and the start. With one issue before each start, all 1,216 are reached, by 1,447 issues. That is a count of times on the saved schedule, with nothing simulated. It runs with `STATSEYE_FULL_ARCHIVE=1`.

The schedule is fixed when the issuer first runs in a folder: its slots, draws and seed are written down then, in `issues/<sport>/<competition>/schedule.json`. A later run on other terms is refused. An issue due before the first run is not on the schedule at all.

## One issue

An issuer that publishes runs at the time of its own clock. Asked to run as of any other time, to come or gone by, it refuses and writes nothing, so nothing it publishes is kept before the time it is as of. A time within a second of the clock (`issue.SKEW`) is its own.

An issue's edition is made as of the time it is due. It is made from what was on record then, so making it later in its grace changes nothing in it. The tests make it one minute late and twenty-nine minutes late, and get the same edition. A result told otherwise after the issue changes nothing in it either: made again as of the same time, it is still the same edition.

It is compared with the edition of the latest issue before it of the same day, so each says what changed since the issue before. The first of a day is compared with the latest issue of any day. An issue made with [the doubt about each team](seasons.md#keeping-the-doubt-about-each-team) is compared only with others made so, and one made without it only with those. In one folder an issue is made once, by whichever forecast comes to it first. An issue whose record or edition cannot be read is passed over, so one broken file stops no other issue.

Each try is written down in `issues/<sport>/<competition>/tries/<day>/<time>-<slot>/`, three times. It is written down when it begins, with the code running. It is written down once its edition is made, with the edition's name and file, before the edition is kept. The edition is then kept in the folder's [`Editions`](tomorrow.md#kept-editions). Once its file is in place, whole, a receipt says when (`available`): the time on the clock after the file was linked in, not the time the edition was stamped with. The edition is read back from its file. It is issued only if:

- it reads back as made, whole, accounting for every game of its day;
- it was kept by the code that began the try;
- it was kept no earlier than the time it is as of;
- its receipt says it was there no later than 30 minutes after that (`issue.GRACE`). So a try begun in time whose file is in place a second late is missed. The tests stamp an edition at 5:59:59 PM and slow its file so that it is in place at 6:00:04 PM, after a 6 PM grace: it is missed, and kept as made.

Only then is its record written, beside the editions, in `issues/<sport>/<competition>/<day>/<time>-<slot>.json`. It holds:

| Field | What it is |
|---|---|
| `for`, `slot`, `due` | the day, the slot and when it was due |
| `known` | every game of its day, with its start, as known when it was due |
| `start`, `games` | for an issue before a start, the start and its games, as its edition knew them |
| `kind` | `issued` |
| `replay` | whether it is a [replay](#a-replay-is-kept-apart) |
| `edition`, `file` | the edition's name and its file |
| `as_of` | its cutoff: what was known, the time it was due |
| `begun`, `made`, `kept` | when its try began, when the edition was made, and the time it was stamped with as it was kept |
| `available`, `proof` | when its file was there whole, by its receipt, and whether the try or a later run wrote that receipt |
| `noticed`, `written` | the time the run that said so is as of, and when it wrote this |
| `rebuilt` | whether it is a reconstruction: a replay, or kept more than an hour after it is as of |
| `selection`, `simulation` | the question asked, and the seasons it was answered from |
| `season`, `provider` | the season, and what gave each game its chance, as the try found them |
| `watermarks` | where each record source stood |
| `code` | the code that kept the edition, as [`version.running()`](../src/statseye/engine/version.py) names it |
| `recorded_by` | the code that wrote the record, which differs only where a later version finished a stopped run |
| `why` | why no season was simulated, where none was |

Each record is written once, whole or not at all, and never over another. Two slots due at the same time for the same day make the one edition, and each says it is issued.

## What was not issued

An issue may still be made up to 30 minutes after it is due (`issue.GRACE`). That is half the hour after which an edition counts as rebuilt, and the two answer different questions: the hour says whether an edition was made later from what was known then, and the grace whether it was issued. After that, the issue is missed. It gets a record of its own, with no edition, and why:

> not issued within 30 minutes of its time, as nothing ran from its time until 2026-11-06T15:00:00.000000Z: it last ran at 2026-11-04T22:31:00.000000Z. One made now from what was known then would be a reconstruction, not issued then

Each reason is one of:

| Why | When |
|---|---|
| its edition was there only at a time | its receipt is after the grace. It stays kept, as made and not as issued, and `late` names it with its receipt's time |
| every try while it was in time failed | each try began in time, and none kept an edition |
| the run from a time came to it only at a later one | the run began in time and reached this issue after its grace, the issues before it having taken the time |
| nothing ran from its time until a time | the issuer was not running |
| no run while it was in time came to it | a run before its grace was over passed it by |

A missed issue stays missed. The issuer never makes it later as though it had been issued then. A forecast made later from what was known then can still be made and kept, and [`Editions`](tomorrow.md#kept-editions) marks it rebuilt by its two times. An edition kept by hand, in time or not, is no try of the issuer's, so it is never taken for an issue.

A try that fails leaves no record, so the next run tries again while it is in time, and the walk of the schedule begins again from the earliest that failed. A run stopped after the edition's receipt but before its record is written leaves the edition, the try and the receipt. The next run finds them, checks the edition is the one the try made, there in time, and writes the record, even after the grace. The record keeps the try's times and code, and says in `recorded_by` which code finished it.

A run stopped after the edition is kept but before its receipt leaves no proof of when its file was there. The next run that finds it writes the receipt then, and says so in `proof`: the file was there by that time, and nothing says it was earlier. Found within the grace, it is issued. Found after, it is missed, and kept as made.

A file that is broken, where an issue's edition is to be kept or where its try left it, stops that issue alone. Each run says it failed, by that file, and nothing is written over it.

## As of a time

As of a time, `issues()` and `/api/issued` give what had been written by then, and nothing written later. An issue found missed only after a stop is said to be missed from when it was found. One finished after a stop is said to be issued from when its record was written, with the earlier time its edition was kept. So what is said as of a time is the same before and after anything written later. The tests compare the whole answer as of 14:31, before and after a run at 16:00, and as of a microsecond before 16:00 and on the dot. A replay is read by its own clock: as of a time, what it had come to by then.

Each record said is checked against its file, its schedule, the try that made its edition, its receipt, and the edition, read back:

- Its day, time and slot must be its file's.
- An issue before a start must be named by the start's time on the competition's clock, and due its lead before it.
- The start it names must be one of its day's games as it names them. Before the first game, it must be the first.
- It must have been come to between its time and when it was written.
- Its edition, file, times, code, question, seasons and watermarks must be the edition's.
- The day's games it names must be the edition's, all but those called off. The games it names before its start must be the edition's games starting then.
- The edition must be asked on the schedule's terms. It must be kept no earlier than its time, and there, by its receipt, within its grace and before the record was written.

One that does not agree is refused, by its file.

## A replay is kept apart

An issuer opened with `replay=True`, as the command's `--at` opens it, runs as of times gone by, never of one still to come. Each run is taken as made at the time it is as of. Its editions and records go to `replay/` in the folder, a folder of editions of its own, on a schedule of its own: nothing of it is among what is published, and the application started on the folder shows none of it. Each record says `replay` and `rebuilt`. That holds even for a replay of the last hour, whose editions [`Editions`](tomorrow.md#kept-editions) would not call rebuilt by their two times alone.

A replay shows that the schedule works on the records as they were. It never shows what was issued at the time. Started on `replay/`, the application shows it, under "Replayed on schedule".

## An example

The NBA season of 2025–26, from the local archive, with 4,000 seasons, seed 42 and the frozen player forecasts. The replay runs every 30 minutes from noon UTC on 18 March to 5 AM on 20 March 2026, into `editions/replay/`. No source is asked for anything.

It ran 83 times and issued 17 editions, none missed, the same 17 files as before the schedule was walked: the 18th's from noon on, all seven of the 19th's, the eve of the 20th, and the week-ahead issues of the 25th and 26th. Every one says it is a replay, and rebuilt. The seven issues of 19 March:

| Slot | Due (UTC) | Games | Player forecasts |
|---|---|---|---|
| `eve` | 18 March, 22:00 | 8 forecast | 8 not yet |
| `morning` | 19 March, 13:00 | 8 unsupported | 8 not yet |
| `three-hours` | 19 March, 20:00 | 8 forecast | 8 not yet |
| `half-hour` | 19 March, 22:30 | 8 forecast | 2 projected, 6 not yet |
| `start-2000` | 19 March, 23:30 | 6 forecast, 2 unsupported | 6 projected, 2 not yet |
| `start-2100` | 20 March, 00:30 | 2 forecast, 6 unsupported | 7 projected, 1 not yet |
| `start-2200` | 20 March, 01:30 | 1 forecast, 7 unsupported | 8 projected |

At 9 AM in New York the archive had nothing yet of the previous night's last game, 0022501007, though its start had passed. The engine does not simulate a season with a game in that state, so the morning edition says so and gives every game of the day as `unsupported`, with why. By 4 PM, three hours before the first game, the result was on record, and that issue forecasts every game again.

The half-hour issue is due when the frozen model issues its forecasts of the two 7 PM games, so those two are projected. Each later start has its own issue, due when its games' players are projected. A game that has begun is `unsupported` in the issues after its start: the archive has nothing of it until its result. [Before each game](slate.md) keeps each game's last forecast issued before it began. Each of the eight games has its own last issue, and each is the first that projects its players.

## How long it takes

The replay above, 83 runs and 17 editions of 4,000 seasons each, took 35 seconds on this machine, walking the schedule as it stood at each change since the run before. A run with nothing due reads the games on record and simulates nothing. On the invented league with 400 seasons, the issuer's tests take about 10 seconds.

## What is not claimed

- That an issue was made at its time when it was not. An edition kept after its grace, or by hand, is not issued. A replay's editions are reconstructions, kept apart, and say so. So is any edition kept more than an hour after the time it is as of.
- That a clock is right. An issue is timed by the clock of the machine it runs on, which is taken as it is.
- That the issuer runs beside the live service. It runs on whatever the application can open: the invented competitions, the archive, a recorded night, and a [snapshot of the recorded service](recorded.md), copied read only.
- That a receipt is when anyone read an edition. It says the edition's file was there whole by then, by the clock of the machine that wrote it.
- That a schedule this one is right for anything. The slots are a choice, written down and kept fixed. They are not a finding.
- That an issue is made for a start the schedule did not know of at the time, or for a day before any of its games were known. A game moved too close to its start to be issued before it is left without that issue; [coverage](slate.md#how-far-the-issues-reached-each-game) says so, game by game.
- That the walk sees a change the records do not hold. It reads the schedule as it stood at each change on record, by when each became available; a change nobody recorded is not seen.
- That any issue was right. None is graded, and nothing here learns anything.
