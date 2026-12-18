# A projector left running

[Seasons](seasons.md) · [A projection kept up to date](timeline.md) · [A rehearsal with trouble](rehearsal.md) · [Feed health](unified.md#how-a-game-was-collected) · [Module](../src/statseye/engine/season/service.py) · [Tests](../tests/test_engine_season_service.py)

A [`Projector`](timeline.md) makes a projection when it is told to. A `Service` tells it to, for as long as it is left running: it starts again after a crash, waits longer after each failure, writes down what went wrong and when it was over, and can be looked at from another program.

```bash
python -m statseye.engine.season service rehearse /tmp/rehearsal --minutes 90
```

This runs through an invented night in recorded time, with no data and no network. Run it again on the same folder and it goes on from where it was. `service look FOLDER` tells how a service is and returns 0 only if all is well, so that a monitor can use it. `service incidents FOLDER` lists what went wrong, and `service figures FOLDER --html PAGE` draws how long everything took. [`service drill`](rehearsal.md) runs a whole night with everything going wrong.

```python
from statseye.engine.season import Projector
from statseye.engine.season.service import Service, look

service = Service("projections/nba", lambda store: Projector(records, provider, store=store))
with service:
    service.run()                      # until it is sent a termination signal

look("projections/nba").state          # from anywhere else
```

## What one turn does

1. Its supply brings in what there is. The plain one does nothing, because something else fills the ledgers.
2. If there is news, and the last projection is not too recent, the season is projected. Without news it is projected every five minutes, since silence is news too.
3. Flags and failures are put on record once when they begin and once when they end.
4. A sign of life is written.

News that comes while nothing fails is in a projection within the gap, one turn, two polls and one projection, which is `pace.bound(poll=…, projection=…)`. That holds too for news dated a little later than it arrived.

`Pace` holds the times. A failure is tried again after 5 seconds, then 10, then 20, up to 10 minutes. The wait is on disk before anything else is done, so a restart does not cut it short. A failing supply does not stop the projections.

## The folder

| File | What it holds |
|---|---|
| `projections/` | the projector's own store: a chained log and the latest seasons |
| `incidents.jsonl` | starts, stops, recoveries and what went wrong, each line bound to the one before |
| `status.json` | the last sign of life. It is replaced as a whole |
| `measures.jsonl` | for each projection, how long it took, how old its news was, and the memory held. It may lack lines: a figure that cannot be written holds nothing up |
| `lock` | held by the one program that runs the service. The system frees it however the program ends |

## States

| State | Meaning |
|---|---|
| `ok` | nothing is known to be wrong |
| `degraded` | it runs, and something is flagged: a quiet game, a late start, a permit that ran out |
| `failing` | its supply or its projection fails, and is being tried again |
| `silent` | no sign of life for more than a minute |
| `stopped` | it was stopped, and said so |
| `none` | there is no service in the folder |

## Recovery

Memory is never trusted over the disk. After a failed projection the projector is made again from its store, and after a crash the open alerts are read from the incident log. The tests kill a rehearsal around its writes, start it again, and compare: the projections have the same IDs, and the incidents are the same, as if it had never been killed.

That holds in recorded time, where the clock waits. A service in real time misses what the clock passed over while it was down, and makes its next projection from everything on record by then.

## A full disk and damaged files

With no room to write, the service goes on and alerts `disk`. What could not be put on record is said, with its own time, as soon as it can be. Until then no source is asked, since a request that cannot be counted is not made.

A `status.json` that cannot be read does not stop it from starting. It says so in the incident log and takes every wait to be the longest there is, because it cannot know how long it was to be. A season that is damaged is simulated again. A log altered in the middle is refused and never written to, and the projections stop until a person has seen to it.

## Asking a source

**There is no live connection here, and adding one is a separate decision.** A supply that asks a source outside this machine, or that does not say whether it does, is refused without a `Permit`. That is a file a person writes:

```json
{"source": "espn", "by": "who allows it", "given": "2026-11-01T00:00:00Z",
 "until": "2026-11-08T00:00:00Z", "seconds": 30, "purpose": "what for"}
```

A permit is for one source, for a time, and no more often than it says. Requests are counted on disk before they are made, so a restart does not ask sooner. When the permit runs out the asking stops and the projections go on from what is there. Nothing in this package writes a permit.

This is a safeguard against asking by mistake. It is not a security boundary, since code that ignores the service can still open a connection.

## What is not claimed

- It has run over invented nights, one stored night and, as [live nights](nights.md), a feed a follower filled while the games were played. It has never asked a source itself.
- One machine and one program per folder. The lock does not work on every network drive, and there is no Windows version.
- It does not start itself at login and sends no messages. Something else must read `look`.
