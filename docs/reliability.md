# Every sport, the same way

[A projector left running](service.md) · [A rehearsal with trouble](rehearsal.md) · [Live nights](nights.md) · [Module](../src/statseye/engine/season/reliability.py) · [Tests](../tests/test_engine_season_reliability.py)

The [rehearsal](rehearsal.md) puts basketball through everything a live source does. This puts every sport the engine plays through the same service, with the same checks, and reports how each held up, next to the live nights.

```bash
python -m statseye.engine.season reliability OUT
python -m statseye.engine.season reliability OUT --live S --follower F
```

It needs no data and asks no network. Everything goes into `OUT`, with the whole report in `OUT/reliability.json`. It returns 0 only if everything held. `--sport` picks sports, `--days` how much recorded time after the first news (14), and `--draws` the seasons in each projection (200).

## What is run

Each invented competition is written into a ledger as it was recorded, every fact with the time it arrived. A service brings those facts into a ledger of its own at that time, and projects the season as it goes, in recorded time: it looks every quarter hour, projects at most every half hour, and at least every twelve hours. Each sport is run twice: once straight through, and once killed halfway, with its last sign of life lost, then started again on the same folder.

The same is then asked of every run:

| Check | What must hold |
|---|---|
| nothing lost | everything recorded by the end asked for is in the service's own ledger, in order, and nothing else is |
| made again | each projection sampled says the same, to the last digit, when made again from what it rested on |
| as if nothing happened | the last projection is the one made from the record alone at its time |
| recovered | killed, the service said it had ended without a word, and brought in what came after. Not killed, it said no such thing |
| on time | where nothing hindered it, no news waited longer than the [bound](service.md#what-one-turn-does) |
| fresh | from the opening to the end asked for, no stretch went longer without a projection than the pace allows, news or not |

The kill leaves nothing open. Every ledger is closed, and the run is opened again from its files as a new program would be, which then has to bring in what came after. A run in which no sport could be run says so, and does not say that everything held.

A projection made with other chances than the ones recorded is refused when it is made again, and that is reported under "made again".

## What each sport has

| Sport | What is run |
|---|---|
| Basketball | the invented league of four, every game action by action |
| Soccer | the invented league: its fixtures, its results, and the actions of the games played out |
| Tennis | the invented draw: its matches, their results, and the points of those played out |
| Football | unavailable: its invented competition is games with no season, since its tie-break rules have not been read |

## The runs of 17 December 2026

With the defaults, everything held:

| Sport | News | Killed at | Facts brought in | Projections | Refused | Median projection |
|---|---|---|---:|---:|---:|---:|
| Basketball | 20 Oct to 3 Nov | 27 Oct 23:04 | 4,734 | 65 and 65 | 0 | 0.03 to 0.08 s |
| Soccer | 21 Oct to 4 Nov | 28 Oct 02:00 | 410 | 88 and 88 | 0 | 0.04 to 0.09 s |
| Tennis | 21 Oct 05:00 to 22 Oct 09:00, the whole draw | 21 Oct 19:00 | 833 | 84 and 84 | 0 | 0.07 to 0.45 s |
| Football | unavailable | | | | | |

Two figures are the straight run and the killed one. The run with five checks took 31 seconds. With six checks, and the kill opening everything anew, it took 107 seconds with another test run beside it, which is also why its projections were slower. Each run passed every check of its version. The invented soccer and tennis competitions open a month before their first news, so the days are counted from that news. Counted from the opening, as at first, no game of theirs was played in the days run, and every check passed over an empty stretch.

## What is not claimed

- Basketball is the only sport followed live. The soccer and tennis runs are of invented competitions, and no source of theirs has been followed.
- Recorded time goes by as fast as the machine works, so how long news waited is the service's own work, not a source's.
- The checks say the service did what it was made to do. They are no evidence that any chance is right, and nothing is graded against how anything ended.
- The kill is one kill, halfway. The [rehearsal](rehearsal.md) has a kill at the busiest point, damaged files, and the rest, for basketball.
