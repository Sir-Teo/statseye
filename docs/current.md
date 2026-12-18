# Kept current

[The recorded service, as it stood](recorded.md) · [Issued on schedule](issue.md) · [Before each game](slate.md) · [Module](../src/statseye/engine/season/current.py) · [Tests](../tests/test_engine_season_current.py)

A watch keeps predictions current from a running service, reading it and never writing to it. It reads the service's ledgers and its follower's, and keeps everything it makes in a folder of its own. Each tick reads where each ledger stands, and predicts again whenever:

- anything came in;
- the day turned;
- a game it names began;
- its last prediction is half an hour old.

```
python -m statseye.engine.season current tick   .archives/live-nba .archives/follow-nba --into work/current
python -m statseye.engine.season current follow .archives/live-nba .archives/follow-nba --into work/current --every 1
python -m statseye.engine.season current status .archives/live-nba .archives/follow-nba --into work/current [--as-of TIME]
python -m statseye.engine.season current coverage .archives/live-nba .archives/follow-nba --into work/current [--as-of TIME]
```

```python
from statseye.engine.season import recorded
from statseye.engine.season.current import Watch

watch = Watch(service, follower, "work/current", opener=lambda into: recorded.nba(into))
watch.tick()
watch.status()     # each answer: when, from what, whether current, why not
watch.coverage()   # every game watched: what was there for it before it started
```

These commands have not been run on the live service. They will be only once the evidence below has been reviewed and a reader for the live service is agreed to.

## One state, pinned

A prediction is made from one state of the service, never from a mix of two. The watch copies the three ledgers into a pin of its own, read only, as [a snapshot](recorded.md) does. It checks that three sets of watermarks agree: those read before the copy, those read after it, and those of the copies. If the service wrote meanwhile, the watch copies again, up to three times. After that the tick says the pin could not be made. Nothing is predicted, and the watermarks it last saw are written down, so the prediction it kept shows as behind them.

Each prediction keeps the watermarks and cutoff it was made from. The cutoff is taken once the first watermarks are read, so everything they count was received by then. The same watermarks and cutoff give the same editions. Only the latest two pins are kept.

## What a prediction holds

From one pin, as of the time it was taken:

| Answer | What it is |
|---|---|
| `tonight` | every game of the day, by the competition's clock: forecast, under way, over, or why not; its players where projected; every name the records know it by |
| `tomorrow` | every game of the next day, the same way |
| `season` | each team's chances, and what each of tonight's results does to them |
| `players` | the frozen player forecasts of both days, apart from the seasons |

Each prediction also lists the games of the last two days whose result it holds. A game that ends after the competition's day has turned has left `tonight` by then, and the list is where its result is read.

All four answers come from one simulation, and each answer names it, so any two chances read together come from the same draws. The editions are kept in `editions/` and read back. Only after that does the prediction count as available, at the time taken then. Every tick is written to `checks.jsonl`, with where the service stood and either what was made or why nothing was. A tick stopped partway through a line leaves that line on its own, and it is skipped when read.

## Status

`status` is read as of a time, from what had been written by then. For each answer it says:

- when the answer was calculated, from which watermarks, and when it was available;
- whether it is current, and if not, each reason: newer input not yet taken in, the day turned, a game began, too old, or no check since;
- why it is unavailable, where it is;
- for each game, since when its prediction has stayed what it is.

A season that could not be simulated, for instance while a game is under way and nothing of it is on record, is shown beside `last_simulated`. That is the last season that was simulated, and it is always marked `stale`, never current.

`delivery` gives:

- the ticks and predictions;
- the pins refused because the service kept writing;
- the failures, with their reasons;
- for every prediction that took in new input, how long it took from the newest thing received to the prediction being available;
- each span longer than the gap with no check, and how long after it the predictions were current again.

The refresh time, the gap and whether the watch is a replay are fixed in the folder's `watch.json` at the first tick. Every reader takes them from there, so the command and the module report the same thing about the folder.

## Coverage

`coverage` counts every distinct game the watch named, tonight or tomorrow, as one game. That holds whatever names the game went by, such as a schedule's name before its listing came in and the listing's name after. For each game it gives:

- its start, state and days;
- when a prediction naming it was first available before it started;
- whether any prediction forecast it before the start;
- what the last prediction before the start said, and why;
- whether its players were projected before then;
- when a prediction after the start first held its result.

So four things are counted apart: the games scheduled on the days watched, the predictions made, those there before each start, and the forecasts whose result has since been read. A forecast could be checked against that result, but none is: grading waits for the review after the research freeze.

A game that was called off, or named once and since on neither day watched, is counted separately. The totals reconcile: every game named is called off, left or watched. Every watched game was forecast, conditional, unsupported or not there by the last prediction before its start.

A watch on a clock of its own is a replay. What it says was available by a time is what a watch running then would have had, not what one actually did. Its coverage says `replayed`. A watch on the wall clock says `by receipt`.

## A whole night, twice

[The tests](../tests/test_engine_season_current.py) run a throwaway service through a night and watch it twice. The reference watch ticks every half hour and predicts at every tick. The second watch predicts only when it should, and goes through the following:

- the 11 PM game and the 11:30 PM game are both under way at 1 AM, the later one having been moved an hour, past midnight;
- nothing runs from 2 AM to 4:30 AM, neither the service nor the watch, so the 4 AM result is saved by the service half an hour late;
- the watch is started again, after one tick stopped partway through a line and another stopped partway through a copy;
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

## What is not claimed

- That the watch has run on the live service. It has run only on throwaway services and on copies of the recorded one, at rest, on a clock of its own.
- That the predictions are accurate. Nothing is graded, not even where a result has been read since, and no model was fit, tuned or compared.
- That a game the service could not name is counted. Coverage counts the games the predictions name.
- That a result read more than two days after its game began is counted. A prediction lists only those of the last two days.
- That a prediction is current for any longer than the time since the last check, or that the watch notices anything between two ticks.
- That latency counts the time before the service received something. It is measured from the newest thing the service had received by the cutoff, as the service recorded it.
- That a replay shows what was actually delivered. It shows what a watch running then would have had.
- That player coverage was exercised with player forecasts. The night here has none, so only the count of none is checked.
