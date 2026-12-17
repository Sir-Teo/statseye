# Several sports on one page

[Seasons](seasons.md) · [A season on one page](chronicle.md) · [Trajectories](trajectories.md) · [Possessions and other units](units.md) · [Explorer](../src/statseye/engine/season/explorer.py) · [Page](../src/statseye/engine/season/explorer.html) · [Tests](../tests/test_engine_season_explorer.py)

Basketball, soccer, tennis and American football are asked the same questions by the same code, from a season down to one action.

```bash
python -m statseye.engine.season explore --out explorer
```

This needs no data and no network. It invents all four sports in under a minute and writes `explorer/explorer.html` and `explorer/explorer.json`. `--size small` takes a few seconds. `--sports tennis football` shows only those.

Files already on this machine can be read in their place:

```bash
python -m statseye.engine.season explore --nba 2026 --as-of 2026-02-01T17:00:00Z --soccer .archives/soccer-match-event-dataset --tennis .archives/tennis_pointbypoint --football .data/field/2025.parquet --out /tmp/explorer
```

Keep what that writes out of the repository. It holds its sources' data.

## What it shows

| View | Question |
|---|---|
| The season | where every side is heading, with the count behind each chance |
| Games to come | each game put in every way it can go, and whose chances that moves |
| Inside a game | the chance after every action, the stretches of play that moved it most, and every action |
| Side by side | the same measures and the same words in every sport |
| What can be asked | each question by sport: answered, answered on a condition, or not available and why |

## What each sport can answer

| | Basketball | Soccer | Tennis | Football |
|---|---|---|---|---|
| Table | yes | yes | a knockout has none | no rules declared |
| Title, and games to come | with supplied chances | with supplied chances | with supplied chances | no |
| Chance after every action | with supplied chances | with supplied chances | with supplied chances | no |
| Actions and stretches of play | yes | yes | yes | yes |

Football has its games and drives and nothing more. No football competition is declared, since its tie-break rules have not been read, and nothing here plays a football game forward.

The soccer and tennis archives hold no chances, and no model was fitted to give any. So the real matches there are shown without one, and the page says so. It never shows a missing number as zero.

## Rules it keeps

- **The season and its games agree.** An invented game is played out first and its score put in the season. A real game whose actions end on another score than the one on record is marked.
- **The moves add up.** What each stretch of play did to the chance sums to the whole way from the first chance to the result.
- **Opportunities are not alike.** A possession, a sequence, a service game and a drive are each what their sport goes by. The comparison is of the shape of the games. It says nothing of which is better played.
- **Goals alone do not say how often a side failed to score.** Where only scores are on record the rates are not given.

## In code

```python
from statseye.engine.season import explorer

shown = explorer.invented(["tennis", "football"])
body = explorer.gather(shown, draws=4_000, seed=42)
explorer.save(body, "explorer")
```

An `Exhibit` is one sport's season and games, and you can build your own: give it a `Season`, a provider and any `Played` games. Without a provider the season keeps its table and has no chances. `explorer.supports(exhibit)` says what can be asked of it.
