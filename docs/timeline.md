# A projection kept up to date

[Seasons](seasons.md) · [Trajectories](trajectories.md) · [A night on one page](dashboard.md) · [A season on one page](chronicle.md) · [Check the whole engine](evaluation.md) · [Timeline](../src/statseye/engine/season/timeline.py) · [Refresh](../src/statseye/engine/season/refresh.py) · [Runnable night](../examples/projection_timeline.py) · [Tests](../tests/test_engine_season_timeline.py)

A season simulated once is out of date at the next basket. A `Projector` makes one projection after another, each from the one before, and keeps what every one of them said, rested on and turned out to have wrong.

```bash
python examples/projection_timeline.py
```

This plays an invented night with no data and no network: a game's actions arrive, one is corrected, the program is stopped and started again, and the night is replayed.

```python
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.season import Projector, Records, Source, Store

records = Records(competition, [Source(ledger, scope, "espn", rules=BASKETBALL_RULES, plays=actions)])
projector = Projector(records, provider, draws=20_000, store=Store("projections/nba-2027"))

projector.at("2026-12-16T02:41:30Z")                      # and again whenever there is news
projector.history("CLE")                                  # its title chance at each time
projector.explain("CLE", since="2026-12-15T17:00:00Z")    # what moved it
projector.latest()                                        # the last one, and how old it is
```

**Nothing here asks a source for anything.** It reads ledgers that something else fills and writes to none of them. Connecting it to a feed is a separate decision. [A service](service.md) keeps a projector running over ledgers that something else fills.

## What one projection covers

The recorded actions of each game under way give where that game stands. The provider's policy gives every way it may end from there. Those laws go into the season around it, which gives places, qualification and titles, and the record says what is new since the projection before.

Its ID is a digest of all of that and of the ledgers' watermarks. Asked again for the same times with the same watermarks, it gives the same IDs, so a past night can be replayed from what was kept of it.

## Only what changed is played again

Every random number has an address: the seed, the game, the purpose and the draw. A season in which no result moved therefore ends as it did, and `refresh` plays again only those in which one did. The answer is the one a new simulation would give, number for number, with the same ID.

It plays everything again, and says why in `projection.reuse.why`, when it cannot be sure of that:

- the rules or teams changed, or a fixture was added, dropped or turned round
- a result counted before was corrected
- each team's strength is drawn another way than it was
- strengths move from game to game (a `pace`), and a game is over, called off or moved past another
- the bracket has moved on, or the chances of later rounds changed

Chances fitted to the season as it goes are of the last kind. Each new result then costs a whole simulation.

## Silence, lateness and gaps

`projection.complete` is false when something is known to be missing. `projection.flags` says what:

| Flag | Meaning | Projected anyway |
|---|---|---|
| `quiet` | nothing heard of a game under way for 5 minutes | yes, from where it last stood |
| `differs` | a source's own scoreboard and its list of plays give different scores, and who won is not in doubt | yes, from the plays |
| `late` | a game should have begun and there is no word, in the playoffs as before them | yes, as if still to come, for 4 hours |
| `overdue` | a game under way should have begun over 5 hours ago | yes |
| `open` | ties leave more than 2% of the simulated seasons without an answer to some question | yes, with the bounds that leaves |
| `unreadable` | a game under way has no actions, or ones its rules refuse | no |
| `blocked` | no projection could be made, and why | no |

A poll that brought nothing new counts as having heard. `Limits` changes the times and the 2%.

Every refusal is recorded like any other projection, with the reason and no chances in it. That includes a season that cannot be read, chances that cannot be had, and ties that leave every question open in every season. Asking wrongly, such as for a time before the last projection, raises an error and records nothing.

### A game that is over

Where no result has been received, a game may be over by its actions. One game settled wrongly goes into every simulated season, so it is first held against whatever else the source says: its own scoreboard, and any scores its rules refused.

- If every count of them gives the same winner, the game is settled and flagged `differs` until a result arrives.
- If any gives another winner, or none, it is not settled, and nothing is projected until a result arrives or the source agrees with itself.

Another source's result, or this one's own, goes before any of this. Where a received result differs from what the game's own actions come to, it stands and is flagged `differs` for a day.

### How much was answered

`projection.answer(team, what)` has the chance and its error, how many seasons had an answer, the share that had none because a tie stands, and the least and most the chance could be over all of them. They are in the record for every team and question, however small the share is.

A play a source leaves out shows up only as a scoreboard that differs, and only if the scoreboard is kept. The [follower](unified.md#follow-a-live-source) keeps it.

```bash
python examples/projection_timeline.py --followed .archives/follow-nba/kept --every 5
```

This replays the answers kept from a real game, San Antonio at Cleveland on 15 December 2026, inside an invented season. Of 29 projections, 6 were made while the two scores differed. At the end 27 rested on plays the source had since changed: 7 where the score or possession had stood another way, and 20 where it had not.

## Corrections

No projection is rewritten. When a result or an action it rested on is told another way later, it is marked in `projector.corrected` and in `history`. The mark keeps every cause: which game, whether its result or its actions, and whether it matters. A three that becomes a two does, another name on a rebound does not. The mark matters if any of its causes does.

Actions are looked at again for three days after a projection, and results for as long as the timeline lasts.

## Then and now

A question about the past can be asked in two ways, and they answer differently.

```python
projector.explain("CLE", since=start, until=moment)                    # as it was known then
projector.explain("CLE", since=start, until=moment, corrected=True)    # as it is told now
projector.explanations(since=start, until=moment, by="game")           # every team, and by game
```

**As known then** uses the projections made by that moment and the corrections found by then. Nothing received or found out later has a part in it, so the answer is the same whenever it is asked, also after a restart. `marks(until)`, `history(team, until=...)` and `latest(now)` keep to the same rule.

**As corrected now** makes both projections again from the results and actions that were on record at their times, as they are told at the last projection. A late basket counts if its place in the game is before the last action heard of by then. Nothing that happened afterwards is put in. It is refused if a result was taken back and none is given in its place.

The answer's `note` says which of the two it is. With nothing corrected they agree.

## What is kept

A `Store` is a folder of its own, marked as simulated. It refuses a folder that holds anything else, or projections made with other rules, draws or seed.

- `timeline.jsonl` has a line for each projection, bound to the line before. An altered line is refused when it is read. One cut short by a crash is dropped.
- `seasons/` has the latest simulations, up to `most` bytes (1 GiB unless you say otherwise), each with its checksum. One that is gone or damaged is simulated again from the log and must come to the same ID.

Only `keep` simulations, two by default, are held in memory. `Store(folder, reads=True)` changes nothing in the folder, so another program can look back while one adds to it.

## Speed

Measured on an Apple M6 with 16 GB, for the NBA's format with 550 games left, as one game's actions arrive. The same seasons simulated anew are beside it.

| Draws | One update | Of that, simulating | Simulated anew | Peak memory | On disk for 9 projections |
|---:|---:|---:|---:|---:|---:|
| 10,000 | 0.3 s | 0.04 to 0.11 s | 0.5 s | 343 MB | 18 MB |
| 50,000 | 1.1 to 1.6 s | 0.09 to 0.42 s | 2.6 to 3.1 s | 546 MB | 90 MB |

Writing the seasons to disk takes most of the rest. Between 0 and 7% of them were played again.

The first projection is slower by about 20 seconds with a provider that plays possessions, which works out the law of every pairing once. A log line is about 17 kB for thirty teams.

A game that ends moves more seasons than a basket does. At 20,000 draws about a third were played again, in 0.5 to 0.6 s against 1.0 s anew.
