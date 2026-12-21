# Players beside the seasons

[Tomorrow](tomorrow.md) · [Every horizon from one place](horizons.md) · [The application](application.md) · [Module](../src/statseye/engine/season/frozen.py) · [Tests](../tests/test_engine_season_frozen.py)

The simulated seasons play games, not players. A player is projected here only by the frozen per-game forecasts that the `nba-linear-v1` model already made: before each game, each player's chance to play, and their expected minutes, points, rebounds, assists and threes. This shows those forecasts beside the seasons. They keep their own origin, and nothing joins them to the seasons.

```python
from statseye.engine.season.frozen import Frozen

frozen = Frozen.read(".data/models/season-2026.jsonl", bundle=".data/models/nba-2026.json")
app = Application([place], frozen={place.key: frozen})
f = future(app, cutoff="2026-01-16T23:45:00Z")
f.players("0022500589")   # Cleveland at Philadelphia, as the frozen model forecast it
edition(app, cutoff="2026-01-16T23:45:00Z", day="2026-01-16")["players"]
```

`frozen.reread(path, bundle=…)` gives them to [a watch](current.md), reading the file again whenever it has changed. `known(as_of)` says what there is of them as of a time: the model, its lead time, and how many had been issued by then, with a digest. Nothing of one issued later is in it.

The command takes them with `--frozen` and `--bundle`, beside `--nba`:

```bash
python -m statseye.engine.season app --nba 2026 --frozen .data/models/season-2026.jsonl --bundle .data/models/nba-2026.json
```

The **Tomorrow** page then shows each game's players. Without them, the player horizon stays unavailable, and says why.

## Three rules

**Shown once issued.** The model issues a game's forecast at its trained lead time, 30 minutes before the start. An answer as of an earlier time is told it was `not yet` issued, and when it will be. An edition as of the evening before a game has no player forecast of it, and says so for every game.

Before then, nothing said comes from the forecast, or from whether there will be one. When it is due comes from the game's start as known at the time and the lead time. The lead time is the bundle's, or the one given, or else the one every forecast in the file shares. Every forecast must have that lead time. So a forecast issued later, a warning in it, or none at all leaves an earlier edition the same, down to its name. Once due, a game with none issued is `uncovered`: "no forecast of this game by this time".

What is read is copied, and the copy is what is shown. Changing the rows or the bundle passed in, or what `rows` returns, changes nothing here.

**Shown only if intact.** Every forecast's `forecast_id` must be the digest of its contents. Given a bundle, every forecast must be that bundle's, and the bundle must pass its own check. A file that fails is not read at all. All 1,230 forecasts of the 2025–26 season pass, and 1,216 of them project players.

**Never joined.** The forecast's own chance that the home side wins comes from a model of its own. It is shown apart from the seasons' chance and under its own name. No player is played in the seasons. Nothing here puts a player's forecast and a game's result into one chance. That would need a simulator that joins them, and there is none.

## What each game says

`status` is one of:

| Status | What it means |
|---|---|
| `projected` | Issued by this time, with each side's players. |
| `not yet` | Not issued by this time. `why` says when it is due. Its `origin` gives the model, the lead time and when it is due, with the bundle's identity where there is one. It gives no forecast identity. |
| `uncovered` | Nothing for it. `why` says why: the model made no forecast of the game by this time, made one of other sides, or projected no player, with its own warnings. |

A projected game gives:

- **`origin`**: the model and its identity, the time it was trained through, when the forecast was issued and how long before the start, and the forecast's own identity. `rebuilt` is true when the forecast was made after the season from the archive as it stood at its time, rather than issued live.
- **`game`**: the model's own chance that the home side wins.
- **`teams`**: for each side,
  - its players by expected minutes, each with their chance to play, what they are expected to do, and what they are expected to do if they play. What they are expected to do counts the chance they do not play.
  - each player on that side's injury report, with their status and whether they are projected.
  - `not_projected`: those on its roster who are neither projected nor reported, where the season's book of players gives a roster.
- **`warnings`**: the model's own, as it gave them.

## An example

The NBA season of 2025–26 as known at 23:45 UTC on 16 January 2026, which is 6:45 PM in New York, for that day's six games. Two games start at 7 PM. Their forecasts were issued at 6:30 PM, and they are `projected`. The other four start at 7:30 PM or later, and they are `not yet`.

For Cleveland at Philadelphia, the frozen model gives Philadelphia 60.5% to win. The seasons give 52.1%. They are two models, from two origins, and neither is a check on the other.

| Player | Plays | Minutes | Points |
|---|---:|---:|---:|
| Tyrese Maxey | 99.9% | 36.9 | 27.3 |
| VJ Edgecombe | 99.8% | 33.1 | 14.9 |
| Joel Embiid, probable | 99.3% | 30.1 | 24.3 |
| Donovan Mitchell | 99.9% | 37.2 | 29.5 |
| Evan Mobley | 99.9% | 35.3 | 19.3 |

Philadelphia had six players on its report:

- MarJon Beauchamp, doubtful, and Johni Broome, doubtful, are not projected.
- Hunter Sallis and Eric Gordon are on its roster but neither reported nor projected.

Cleveland had six players out. Three of them are projected all the same, with almost no chance to play: Darius Garland, Dean Wade and Sam Merrill. Three are not projected at all.

The model's own warning for both sides is that reported players are outside the recent rotation.

All of these forecasts are `rebuilt`. They were made in December 2026 from the archive as it stood 30 minutes before each game, not issued live that night.

## How long it takes

Reading the 1,230 forecasts and checking every one took 0.3 to 0.9 seconds. Once the seasons were simulated, the whole edition with them took 0.09 to 0.26 seconds, the more for the more games projected.

## What is not claimed

- That any of these forecasts is right. None is graded here, and the [decision record](../research/decisions.md) keeps every study of this season's outcomes closed until the E1 review.
- That they were issued at the time. The saved forecasts of 2025–26 were rebuilt after the season, and they say so.
- That a player's forecast and a game's chance agree. They come from different models.
- That a team's chance in the seasons counts who plays. A player out changes a game only as the seasons' chances count an absence, as on [Ahead](horizons.md).
- That a forecast can be made at any other time. The model was trained for 30 minutes before the start, and nothing here asks it about any other time.
