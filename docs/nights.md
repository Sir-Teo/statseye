# Live nights

[A projector left running](service.md) · [Follow a live source](unified.md#follow-a-live-source) · [Module](../src/statseye/engine/season/live.py) · [Tests](../tests/test_engine_season_live.py)

The NBA season, kept up to date while games are played. Two programs share the work. The follower asks the source for each game's plays and keeps every answer. The service asks nobody: it reads what the follower kept and projects the season whenever there is news.

```bash
python -m statseye.engine.follow --ledger F/follow.sqlite --keep F/kept --wait --interval 30 --hours 16
python -m statseye.engine.season live run S --follower F
python -m statseye.engine.season live report S --follower F
python -m statseye.engine.season live look S --follower F
```

`F` is the follower's folder and `S` the service's. Only the follower asks a source, so a person decides when it runs and how often it asks. The service needs no [permit](service.md#asking-a-source).

## What the follower keeps

| File | What it holds |
|---|---|
| `follow.sqlite` | each game's plays, dated when each answer arrived |
| `kept/raw/` | every answer, under its SHA-256 |
| `kept/polls.jsonl` | every poll of a game and what came of it |
| `kept/days.jsonl` | every request for a day's list of games, asked when the follower begins and again when it is done |

A game the source has put off or called off is said and left alone, since it never ends. `--hours` stops the night whatever is still open.

## How the service reads it

The archive gives the season as it stood when its files were made. The day lists give what has happened since and what happens tonight. `live run` writes the archive into the service's own ledger once, and pins the folder to it: an archive that has changed since is refused, and needs a folder of its own.

Each turn, the lists that have arrived are brought into that ledger, dated when each arrived. A list brings a game's listing, and its result where the source has it over. A changed score or status is a new revision. Bringing a list in again writes nothing, so a restart changes nothing.

A game of the source's is the archive's game when exactly one game between the same two teams, home and away, starts within twelve hours of it. The judgment goes into the folder's registry with the list it rests on. Where both speak of a game, the source is preferred, since it is the later word: its start, its postponement and its result stand. A game that is none of the archive's is left out and reported, because adding it would add a game to two teams' seasons.

The plays are read where the follower put them. A game under way is played on from where its plays leave it, and one whose plays and the source's own scoreboard disagree is flagged `differs` until they agree.

## The report

`live report` describes each night, from noon until six the next morning in New York:

| Part | What it says |
|---|---|
| games | polls by outcome, plays added and corrected, corrections after the end, the longest wait between answers and the slowest answer |
| day lists | how many were kept or failed, games put off, and games that are none of the archive's |
| service | projections and refusals, how long each took, how long news waited for one, how often it waited beyond the [bound](service.md#what-one-turn-does), flags, incidents, and how many games left the live list at once |

It describes how the follower and the service behaved. It grades no projection against how the games ended.

## The first nights

On 2026-12-17 the archive's last results were from 12 December. The day lists of 12 to 17 December were each asked for once, 30 seconds apart, and their 43 games were all joined to the archive's, none left out. With them the season could be projected again: without them every game since 12 December was unresolved and every projection refused.

The first live run on 2026-12-17 projected within half a second after the first, and flagged real disagreement between a game's plays and the source's own scoreboard for up to half a minute at a time. The service was stopped and started again mid-game to cap what it keeps, and went on from its folder.

The nights of 18, 19 and 20 December are followed the same way. Their outcomes are not in this document. `live report` gives them.

## What is not claimed

- One source, one league and one machine. A game rescheduled to a later date is matched only if the archive already has the new date.
- A list is asked for when the follower begins and when it is done. A postponement announced in between is known from the game's plays falling silent, and not from the list, until the end.
- The times are those of this machine's clock. The service's measures describe the service and are no evidence about the games.
- Nothing here was run for more than a few nights, and none of it unattended across a restart of the machine.
