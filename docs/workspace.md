# A workspace for scenarios

[Several changes at once](studio.md) · [Seasons](seasons.md) · [Who played, and with whom](people.md) · [Projections kept up to date](timeline.md) · [Module](../src/statseye/engine/season/workspace.py) · [Page](../src/statseye/engine/season/workspace.html) · [Tests](../tests/test_engine_season_workspace.py)

A scenario says what is to be different about a season. A workspace is a folder that keeps scenarios by name, puts them together, sets them side by side and plays every recorded run again to check it.

```bash
python -m statseye.engine.season scenarios new work
```

```bash
python -m statseye.engine.season scenarios save work "Corran win" --force game-06=corran
```

```bash
python -m statseye.engine.season scenarios save work "Away day" --force game-07=90-101 --cancel game-10
```

```bash
python -m statseye.engine.season scenarios combine work "Both" "Corran win" "Away day"
```

```bash
python -m statseye.engine.season scenarios run work
```

```bash
python -m statseye.engine.season scenarios compare work --out scenarios
```

```bash
python -m statseye.engine.season scenarios check work
```

This uses an invented season and needs no data. `scenarios list work` gives the games to come and their IDs. `scenarios new work --nba 2026 --as-of 2026-02-01T17:00:00Z` starts from the local NBA archive. Keep such a folder out of the repository, since it holds the season it was started on.

## What can be changed

| Change | Command | Notes |
|---|---|---|
| A result to come | `--force GAME=TEAM`, `=draw` or `=3-1` | a score is the home side's first |
| A result that stands | the same with `--counterfactual` | marked as rewriting history |
| A missing player | `--without PLAYER=TEAM --games 5` | only where the provider was told what the player is worth |
| A date | `--move GAME=TIME` | after the cutoff |
| A game called off | `--cancel GAME` | |
| An entrant withdrawn | `--withdraw TEAM` | in a drawn knockout |

## Rules it keeps

- **The same changes are the same scenario.** Its ID is made of what it changes. Names, notes and the order it was put together in do not enter.
- **Scenarios that disagree are not combined.** Every clash is named and nothing is chosen between them. A score and a bare winner count as different, even when the same side wins.
- **A name keeps its meaning** until it is replaced on purpose. Runs hold the whole scenario, so an old run still says what it was of.
- **A result to come stays one.** Once the game has been played, the scenario is refused for the later season. It is not turned into a rewriting of history. `work.carry(season)` says which scenarios still make sense.
- **A check plays again.** `check` simulates every run from the folder and compares IDs and answers. Another provider, sampler or season is named as the reason.
- **Differences have their own error.** All sides are played with the same luck. What stands within three standard errors of nothing is shown as such.

## In code

```python
from statseye.engine.season import synthetic
from statseye.engine.season.workspace import Workspace

work = Workspace.start("work", synthetic.four())
work.save("one", force={"game-06": "corran"})
work.save("two", force={"game-08": "corran"})
work.together("one", "two", draws=20_000)["teams"]["corran"]["champion"]
```

`together` gives what each does alone, what both do at once and what is left over, with its error. Nothing left over means they add up.

Rules and providers are code and are not read from a folder. `Workspace.open(folder, competition, provider)` takes them and refuses any but the ones the workspace was started with.

## What is not claimed

A scenario is an assumption. The answers say what follows from it under the season's provider, and nothing of how likely it is. The more scenarios and teams are looked through, the likelier that one change stands out by luck.
