# A rehearsal with trouble

[Seasons](seasons.md) · [A projector left running](service.md) · [A projection kept up to date](timeline.md) · [Drill](../src/statseye/engine/season/drill.py) · [Figures](../src/statseye/engine/season/operations.py) · [Tests](../tests/test_engine_season_drill.py)

Before a service follows a live source it has to have been through what live sources do. A `Drill` runs whole nights through it: fifteen games at once, with the source down, slow, behind, cut short and unreadable, projections that take long, a full disk, and a program killed at its busiest that finds its files damaged.

```bash
python -m statseye.engine.season service drill /tmp/drill --html /tmp/drill.html
```

It takes from four to ten minutes, needs no data and asks no network. `--size four --games 2` is a small one that takes one minute. `--questions` has another program ask about the past all the while. It returns 0 only if everything that must hold does. Run again on the same folder, it goes on from where it was.

```python
from statseye import Ledger
from statseye.engine.season.drill import TROUBLES, Drill, stretch

drill = Drill("/tmp/drill", stretch(Ledger(":memory:"), games=15, days=3), troubles=TROUBLES)
drill.run()
drill.checks()          # what must hold, each with what is wrong with it, or None
```

## What runs

The source is made up of what a recorded night holds. It shows each game's whole play list as it stood at that moment, and the repository's own [follower](unified.md#follow-a-live-source) asks it, doubts it and takes what it shows into a ledger of the drill's own. The service projects from there. So what runs is what would run with a live source, but for the connection. There is none, and nothing here can open one.

`night` is any `Night`: an invented `stretch`, or a past NBA night put together from local files with `night.archived`.

## The trouble

| Kind | What happens |
|---|---|
| `down` | no answer for five minutes, and for thirty |
| `behind` | some answers are up to four minutes old, so that lists come out of order |
| `cut short`, `garbled` | some answers lack the rest of their list, or cannot be read |
| `slow source`, `slow projection` | an answer, or a projection, takes many seconds |
| `no room` | every write of the program to a file fails, by the system's own hand |
| `killed` | the program ends while it asks, projects or writes, and stays down. Its sign of life, its logs and its latest seasons can be damaged meanwhile |

The invented games bring more: one possession is told four ways, and one game is first said to have been won by the other side.

## What must hold

| Check | How it is made sure of |
|---|---|
| It asked and projected whenever it was time | all that was due is worked out from what came in and when, and held against what was made |
| Nothing the source told is missing | every game's actions at the end are the source's own |
| Each projection can be made again | some are simulated from the ledgers alone, and say the same |
| Each projection stands where the source did | each game is where the last list taken by then had it |
| The last is as if nothing had happened | the same chances, to the last bit, as a projector that never had any trouble |
| No news waited longer than was promised | [`pace.bound`](service.md#what-one-turn-does), for all that came while nothing failed |
| What was asked meanwhile has the same answer now | another program's questions are asked again |
| Nothing failed but in trouble | a failure outside the plan is a defect |
| Everything that went wrong was put on record, once, and is over | from the incident log |

## What was due

A service that stops projecting while games are on refuses nothing, and gets everything right at the end. So `drill.coverage()` does not ask the service whether it kept up. It goes through the receipts of the drill's own ledger and the times of every question, and says by when the next projection or question had to come:

| Due | After |
|---|---|
| first projection | each start of the program |
| news | anything that came in, within the [promised wait](service.md#what-one-turn-does) |
| quiet | the last projection, also if nothing came |
| asking | each time a game had more to tell |

```text
  what was due         expected  in time  excused  missed
    start                     1        1        0       0
    news                    414      409        5       0
    quiet                   357      357        0       0
    asking                 2584     2570       14       0
```

This is the small troubled night. A wait may be longer only by what the plan made go wrong in it, such as a program that was down or a source that did not answer. Nothing the service says of itself excuses anything. The command prints this table after the checks.

## The figures

A service writes down what each projection took and how old the news was that it counted, in `measures.jsonl`. `operations(folder)` works out the spread, for a service of any kind, and `service figures FOLDER --html PAGE` draws it. A percentile is always a value that was measured: the smallest that at least that share of all do not exceed.

Fifteen games at once on an Apple silicon laptop, 500 seasons to a projection, asking every five seconds and projecting every twenty at the most. The two troubled nights had the plan above. The stored night is 12 April 2026.

| | Half | 95% | 99% | Most |
|---|---:|---:|---:|---:|
| **Invented night, all troubles**, 355 projections | | | | |
| News to projection | 7.6 s | 21.0 s | 21.7 s | 35.1 s |
| Age of the evidence | 0.8 s | 15.0 s | 1,204 s | 1,806 s |
| Time a projection takes | 0.18 s | 20.2 s | 20.4 s | 20.5 s |
| Memory | 147 MB | 173 MB | 175 MB | 176 MB |
| **Stored night, all troubles**, 704 projections | | | | |
| News to projection | 11.9 s | 18.8 s | 20.8 s | 37.7 s |
| Age of the evidence | 0.4 s | 0.9 s | 316 s | 1,815 s |
| Time a projection takes | 0.18 s | 0.44 s | 20.2 s | 20.2 s |
| Memory | 228 MB | 261 MB | 266 MB | 267 MB |
| **Three invented evenings, no trouble**, 1,924 projections | | | | |
| News to projection | 8.0 s | 20.3 s | 21.2 s | 22.5 s |
| Age of the evidence | 0.7 s | 1.5 s | 1.6 s | 2.6 s |
| Time a projection takes | 0.37 s | 0.83 s | 1.58 s | 11.1 s |
| Memory | 203 MB | 290 MB | 296 MB | 298 MB |

No seed was left open by a tie, so no mass was unresolved. Each troubled night had four crashes. Recovery from one, which is the first projection after it, took 9 to 19 seconds on the invented night and 9 to 11 on the stored one. At most two contradictions were open at a time, and 80 corrections came in with one projection, after an outage. No news waited longer than was promised.

The ages of 1,800 seconds are the planned outage of half an hour. The times of 20 seconds are the slow projections of the plan.

Waiting takes no time in a drill and work takes as long as it does, so these are this machine's own times. The first projection of a program is the slow one, since the chances of every pairing are worked out again. That is most of a recovery.

## What it found

- A service killed while it first made its folder could never project there again.
- With a full disk the program ended. It now goes on, says so when there is room, and asks no source whose requests it cannot count.
- A damaged sign of life kept the program from starting. It now starts, says so, and takes every wait to be the longest, since it cannot know how long it was to be.
- A received result that named another winner than the play list was taken without a word. It still stands, and is flagged.
- The check that a projection was made whenever it was time asked only whether any was refused. A service that projected nothing while the games were on passed it, since nothing was there to be refused. It is now held against what was due.
- A projection took longer the more had been made, from 0.3 seconds on a first evening to 2.8 on a second. What was read of a game is now kept until something is added to it. Over three evenings the median went from 0.2 to 0.3 and 0.4 seconds. It still grows a little, since for three days each projection is held against what came after it.

## What is not claimed

- A made-up source fails in the ways it was told to. A real one will find others.
- The full disk is a limit on this program's writes, not a disk with no room. Loss of power is played by damaging files, not by pulling a plug.
- Times are of one machine. What a connection takes is a number in the plan and was not measured.
- Nothing here says whether a forecast is any good.
