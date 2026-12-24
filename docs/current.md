# Kept current

[What was published](published.md) · [What a watch delivered](nightly.md) · [The recorded service, as it stood](recorded.md) · [Issued on schedule](issue.md) · [Before each game](slate.md) · [Module](../src/statseye/engine/season/current.py) · [Tests](../tests/test_engine_season_current.py), [when things go wrong](../tests/test_engine_season_watched.py) and [what stays as it was published](../tests/test_engine_season_publication.py)

A watch keeps predictions current from a running service, reading it and never writing to it. It reads the service's ledgers and its follower's, and keeps everything it makes in a folder of its own. Each tick reads where each ledger stands, and predicts again whenever:

- anything came in;
- the day turned;
- a game it names began;
- a player forecast came due, or the player forecasts it was given changed;
- its last prediction is half an hour old, or its editions no longer read back.

Each prediction says which of these it was made for.

```
python -m statseye.engine.season current tick   .archives/live-nba .archives/follow-nba --into work/current
python -m statseye.engine.season current follow .archives/live-nba .archives/follow-nba --into work/current --every 1 [--until TIME]
python -m statseye.engine.season current status .archives/live-nba .archives/follow-nba --into work/current [--as-of TIME]
python -m statseye.engine.season current coverage .archives/live-nba .archives/follow-nba --into work/current [--as-of TIME]
```

```python
from statseye.engine.season import recorded
from statseye.engine.season.current import Watch

watch = Watch(service, follower, "work/current", opener=lambda into: recorded.nba(into),
              forecast="doubted")  # The one recorded.nba has. The folder is begun with it.
watch.tick()
watch.status()     # each answer, now: when, from what, whether current, why not
watch.coverage()   # every game watched: what was there for it before it started
```

[`report`](nightly.md) tells what a night delivered. On the live service, `tick` has been run once, supervised, as [below](#one-tick-of-the-live-service). `follow` is run on it only with `--until`, and only where a bounded night has been asked for.

## One state, pinned

A prediction is made from one state of the service, never from a mix of two. The watch copies the three ledgers into a pin of its own, read only, as [a snapshot](recorded.md) does. It checks that three sets of watermarks agree: those read before the copy, those read after it, and those of the copies. If the service wrote meanwhile, the watch copies again, up to three times. After that the tick says the pin could not be made. Nothing is predicted, and the watermarks it last saw are written down, so the prediction it kept shows as behind them.

Each prediction keeps the watermarks and cutoff it was made from. The cutoff is taken once the first watermarks are read, so everything they count was received by then. The same watermarks and cutoff give the same editions. Only the latest two pins are kept.

## When the service cannot be read

| What happens | What the watch does |
|---|---|
| A ledger is locked, between two states, or not there for a moment | reads or copies it again, up to three times in the tick, and counts each try that failed |
| It still cannot be read | writes the tick down with the stage that failed and why, keeps the last prediction, and tries again at the next tick |
| The folder is no service's, or a ledger was never there | before the first prediction, writes the tick down and stops with the reason; after one, treats it as an outage |
| A copy waits on a ledger another program holds | gives up after 5 seconds, where SQLite's own copying waits for as long as it is held |

A failed reading says nothing of where the service stands, so it never counts as nothing new. Until the service is read again, the last prediction is `stale`, `the service could not be read since`, with when it was last read.

## What is the watch's own

A watch begins in a new or empty folder, and goes on with the forecast it was begun with. A new one [keeps the doubt about each team](seasons.md#keeping-the-doubt-about-each-team) unless `--exact` is given. One begun before December 24, 2026 goes on without it. In code, `current.forecast(folder)` is the name of a folder's forecast, and None where it has none. It goes to `Watch` and to `recorded.nba` alike, as `forecast`. Where the two differ, a tick says so and predicts nothing. A watch refuses one that holds anything else, one inside the service's or the follower's folder, and one that holds either of them. One watch runs in a folder at a time.

Each pin is claimed by name in `claims/` before anything is copied into it. Only a claimed pin is ever taken away, and only by the files a pin is made of. A folder somebody else put among the pins stays, and so does a file put inside one, and nothing is taken away through a link. What a tick stopped while copying left behind is taken away by the next one.

## What a prediction holds

From one pin, as of the time it was taken:

| Answer | What it is |
|---|---|
| `tonight` | every game of the day, by the competition's clock: forecast, under way, over, or why not; its players where projected; every name the records know it by |
| `tomorrow` | every game of the next day, the same way |
| `season` | each team's chances, and what each of tonight's results does to them |
| `players` | the frozen player forecasts of both days, game by game: projected, not yet and when it is due, or why not |

Each prediction also lists the games of the last two days whose result it holds. A game that ends after the competition's day has turned has left `tonight` by then, and the list is where its result is read.

The first three answers come from one simulation, and each names it, so any two chances read together come from the same draws. The players' come from the frozen model, which `players` names; no season is drawn with them. 
## When a prediction is published

Five things happen in this order, each on the disk before the next:

1. both editions are kept in `editions/` and read back. The prediction gives that time as `ready`;
2. the prediction is kept in `made/`, with the schedule of its two days and the teams' names as the records then had them (`manifest`);
3. the tick's line is written to `checks.jsonl`, with the time before it was (`written`), where the service stood, what was made or why nothing was, and the digest of the prediction as it is on the disk;
4. the clock is read;
5. a second line is written, with the first one's digest and that time.

The first line is the receipt, and what publishes the prediction. Until it is there, no reader is given the prediction, and from then on every reader is. It cannot say when it was there, since its own time is taken before it is. The second line can, as its time is taken after.

So `available`, everywhere a prediction is read, is a time by which it was surely there, and `proof` is how that is known:

| `proof` | What is known | `available` |
|---|---|---|
| `confirmed` | the second line is there | its time |
| `next check` | there is no second line, as the tick was stopped or the folder is older. The next tick read the receipt | when that tick began |
| none yet | neither is there | when it is read, and so later each time, until a tick settles it |

`earliest` is the first it may have been there. A game that began between the two is counted as perhaps forecast before its start, and never as forecast. So a prediction begun in time whose receipt takes five seconds to reach the disk, and gets there after the start, counts as there after the start.

| What happened | What is said |
|---|---|
| The tick was stopped with its prediction kept and no receipt | it is not published. The next tick finds it, checks it against its editions and publishes it, at its own time. `uncertain` gives the earliest time it may have been there. It is not counted as there before a start in between, but as perhaps there |
| The prediction was changed, cut short or taken away since | it is lost: it is never shown or counted. The answers are unavailable, with why, beside the last ones that read back. The next tick predicts again |
| Only a part of a line was written, or the disk did not confirm it | the tick fails. What can be read of it proves no time by itself, as above |
| The folder is of format 2 or 3, from before the second line | every receipt is taken to have been there when the next tick began, and the last of them when it is read. Nothing is added to the folder |
| The folder is of format 2, from before receipts had a digest | all that the prediction says of an answer is made again from its edition. Where the two differ, that answer is unavailable, with the parts that differ, and none of its games counts as forecast |

A tick stopped partway through a line leaves that line on its own, and it is skipped when read.

## Status

`status` is read as of one time, or of one prediction by its name, and everything in it is from what was there by then. With no time given, that is now, by the clock; a replay read by a program with no clock of its own is read as of its end. So a watch that has stopped grows stale with nobody to say so. For each answer it says:

- when the answer was calculated, from which watermarks, and when it was available;
- whether it is current, and if not, each reason: newer input not yet taken in, the day turned, a game began, too old, no check since, or the service not read since;
- why it is unavailable, where it is;
- whether the tick that made it was written down (`finished`);
- for each game, since when its prediction has stayed what it is.

Being fresh is not being there. An answer is unavailable, whatever its age, when:

- no season could be simulated, for instance while a game is under way and nothing of it is on record;
- no player of either day is projected;
- the prediction, or an edition it is from, is gone or does not read back [as it was published](#when-a-prediction-is-published). The next tick finds that out too, and predicts again.

An unavailable answer is shown beside `last_good`, the last one that was not, with its own times. It is always marked `stale`, never current.

`players` gives each day apart: `available`, `partial` or `unavailable`, how many of its games are projected, why the others are not, and when the next is due. When one is due is known from the game's start and the model's lead time, and from nothing in a forecast not yet issued. The watch predicts again as it comes due, though nothing else is new.

`delivery` gives:

- the ticks and predictions;
- the predictions published only by a later tick, and those that no longer read back (`lost`);
- the pins refused because the service kept writing;
- the failures, with their reasons, and the tries that failed and were made again;
- for every prediction that took in new input, how long it took from the newest thing received to the prediction being available;
- each span longer than the gap with no check, and each in which the service could not be read, and how long after it the predictions were current again.

The refresh time, the gap and whether the watch is a replay are fixed in the folder's `watch.json` at the first tick. Every reader takes them from there, so the command and the module report the same thing about the folder.

## Coverage

`coverage` counts every distinct game the watch named, tonight or tomorrow, as one game. That holds whatever names the game went by, such as a schedule's name before its listing came in and the listing's name after. For each game it gives:

- its start, state and days;
- when a prediction naming it was first available before it started;
- whether any prediction forecast it before the start;
- what the last prediction before the start said, and why;
- whether its players were projected before then, and what the last word on them was;
- when a prediction after the start first held its result;
- when it was first forecast with the game already under way (`under_way`), and whether a forecast may have been there before the start with nothing that proves it (`perhaps`).

So four things are counted apart: the games scheduled on the days watched, the predictions made, those there before each start, and the forecasts whose result has since been read. A forecast could be checked against that result, but none is: grading waits for the review after the research freeze.

A game that was called off, or named once and since on neither day watched, is counted separately. The totals reconcile: every game named is called off, left or watched. Every watched game was forecast, conditional, unsupported or not there by the last prediction before its start. `days` gives the same counts for each day by itself, each game on the day it was last named on.

A watch on a clock of its own is a replay. What it says was available by a time is what a watch running then would have had, not what one actually did. Its coverage says `replayed`. A watch on the wall clock says `by receipt`.

## A whole night, twice

[The tests](../tests/test_engine_season_current.py) run a throwaway service through a night and watch it twice. The reference watch ticks every half hour and predicts at every tick. The second watch predicts only when it should, and goes through the following:

- the 11 PM game and the 11:30 PM game are both under way at 1 AM, the later one having been moved an hour, past midnight;
- nothing runs from 2 AM to 4:30 AM, neither the service nor the watch, so the 4 AM result is saved by the service half an hour late;
- the watch is started again, after one tick stopped partway through a line and another stopped partway through a copy, with somebody's own folder beside its pins;
- the watch's own saves take two minutes and one minute;
- the next morning the source takes a point back.

The checks:

| Check | Result |
|---|---|
| The service's and follower's files after every tick | the same, apart from the shared-memory index readers mark |
| Each prediction against the reference at the same time | the same watermarks, cutoff and answers, game by game |
| When it predicted | at noon and 4 PM, when the lists came in; at midnight; at 11 PM and 12:30 AM, when the games began; at 1 AM; and hourly otherwise |
| One simulation | `tonight`, `tomorrow` and `season` name the same one, in every prediction |
| The moved game | one game, named on both days and by both its names |
| Coverage | 2 games watched; both forecast before their start, by the last prediction before it too; no players projected, since none are played here |
| Results read | both at 4:31 AM, by the first prediction after the time nothing ran. One game had left `tonight` at midnight, still under way |
| The season under way | unavailable, shown beside the 12:30 AM simulation as `stale` |
| Not checked for an hour | `stale`, `not checked since` |
| Latency | 5 predictions took in new input: median 0 seconds, most 31 minutes (the service's half-hour late save plus a minute's save) |
| Time nothing ran | one span, 2 AM to 4:30 AM, current again a minute after the restart |
| Every earlier status and coverage, read again at the end as of when it was first read | the same |
| The correction | taken in at 10 AM; the earlier edition still reads 97–95 |
| The service writing during every copy | refused after three copies; the answers say `stale`, behind the watermarks last seen |

Read again after the night, from the stopped service and as of 12:30 PM, a watch on a clock of its own gives the same simulation and the same word on every game as the reference made at 12:30 PM. Its editions differ from those only in the watermarks they say they were read from, the whole night's. Its newest input is noon's list, not anything received later.

## When things go wrong

[More tests](../tests/test_engine_season_watched.py) put a watch through these, at noon on the same throwaway service:

| What went wrong | What was found |
|---|---|
| The watch stopped two hours ago | `stale`, too old and not checked since, by the module and by the command |
| Stopped between keeping a prediction and writing its tick down | as of 1 PM, noon's prediction stands and is `stale`; after a restart at 1:01 PM the 1 PM prediction is published from then, `uncertain` since 1 PM, and 1 PM still reads as it did |
| Five seconds between making a prediction and having it on the disk, over the start of a game | not there before the start, to anyone, then or later; a minute earlier, it is |
| Eleven changes to what a prediction says, from a game's word to its league | none shown or counted, with the digest in its receipt and, in the older format, without |
| The service locked twice in a tick, as it was read and as it was copied | predicted in the same tick, with two tries counted |
| Locked for a whole first tick | unavailable, with the stage and the error; predicted at the next |
| The follower's folder gone for six minutes | `stale` throughout, with one outage of 6 minutes and current again at once when it was back |
| A folder that is no service's | written down, and the watch stopped with the reason |
| A ledger held for good by another program | the copy refused in the time allowed |
| An edition taken away, cut short or changed | unavailable, beside the last one that reads back; predicted again at the next tick |
| A folder, a snapshot and a file of somebody's own among the pins | all still there after the pins around them were taken away |
| Player forecasts due at 10:30 PM and 11 PM, with nothing else new | each taken in as it came due: first 1 of 2 games projected, then both |
| A file of player forecasts that grows, is cut off, and changes over a restart | read again each time; cut off, the last ones stand and are `stale` |

## A day of the recorded NBA service

A copy of the recorded NBA service, made at 4:51 PM on 18 December 2026 and at rest, was watched on a clock of its own. It ran every half hour from 10 PM on 17 December to 4:30 PM on 18 December, with draws 4,000 and a gap of 45 minutes. This is a replay: what was received by each time, read from the copy. Times are UTC; days are the league's.

| What | Result |
|---|---|
| Ticks and predictions | 38 and 38, none failed, no gap |
| Time per tick | median 0.61 seconds, at most 8.3 |
| One simulation | `tonight`, `tomorrow` and `season` name the same one in all 38 |
| Run again into another folder | the same answers, prediction by prediction |
| Games watched | 19, each known by the schedule's name and the listing's together |
| Forecast before the start | 16 |
| Not forecast by the last prediction before the start | 3, the games of 17 December. Until 2 AM no season could be simulated: 35 earlier games had begun with nothing heard of them by then, and each of the three says so |
| Results read | the 3 games of 17 December at 2:30, 3 and 4:30 AM. None of the 16 forecast games had begun when the copy was made, so no forecast's result was read |
| Latency | none measured: the copy never moved, so no prediction took in anything new |

## One tick of the live service

On 18 December 2026 at 9:09 PM Eastern time, after review, one `tick` was run on the live service while it followed that night's games. It was run from the committed code, into a new folder outside the service's and the follower's, by the clock.

| What | Result |
|---|---|
| Time | 6.8 seconds from start to end, 252 MB of memory, 15 MB on disk, nearly all of it the pin |
| Input | watermarks 9, 8 and 3,068. The newest thing received was 25 seconds old at the cutoff. The copy holds nothing received after it, and each ledger in it is whole |
| One simulation | `tonight`, `tomorrow` and `season` name the same one, as do both editions read back |
| Against the service | all 60 season chances are the service's own, projected 18 seconds earlier |
| Tonight | 12 games, all under way and all forecast as games under way |
| Tomorrow | 4 games, all forecast, more than 20 hours before they start |
| Players | unavailable for all 16 games: no player forecast was given for them |
| Read as of other times | nothing was there a second before it was delivered. With no other tick it is `stale`, not checked since, after the gap of 10 minutes, and too old after 30 |
| The service and its follower | the same files, sizes and times before and after, and both still running |

It was one tick, so it measures no latency, outage or recovery. No forecast of it has been set beside a result.

## What is not claimed

- That the watch has followed the live service through a night. One tick has been run on it. Everything else here is of throwaway services, and of copies of the recorded one, at rest, on a clock of its own.
- That the predictions are accurate. Nothing is graded, not even where a result has been read since, and no model was fit, tuned or compared.
- That a game the service could not name is counted. Coverage counts the games the predictions name.
- That a result read more than two days after its game began is counted. A prediction lists only those of the last two days.
- That a prediction is current for any longer than the time since the last check, or that the watch notices anything between two ticks.
- That latency counts the time before the service received something. It is measured from the newest thing the service had received by the cutoff, as the service recorded it.
- That a replay shows what was actually delivered. It shows what a watch running then would have had.
- That the player forecasts watched here are a model's. The night has none. The tests give made-up ones, to check when they are due and what is covered.
- That a service written to while it cannot be read is caught up with at once. What came in is taken in at the next tick that can read it.
