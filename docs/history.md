# What was said, and when

[Tomorrow: one edition for one day](tomorrow.md) · [Issued on schedule](issue.md) · [The application](application.md) · [Module](../src/statseye/engine/season/history.py) · [Tests](../tests/test_engine_season_history.py)

Each [edition](tomorrow.md) is kept as it was issued. Read together, the kept editions are a record of what was forecast and when. This reads them back to answer four questions:

- What did it say yesterday, or a month ago?
- What did it say about this game before it began, and how sure was it?
- How did a team's title chance move?
- Which results came in around its largest move, and how much of the move do they account for?

```python
from statseye.engine.season.history import History, told

h = History(app, selection)
h.said("2026-03-17T12:00:00Z")      # the latest edition as of then
h.believed("2026-03-17T12:00:00Z")  # the latest that was there by then, and how that is known
h.game("0022501016")                # what each edition said of a game, until one said it was over
h.team("SAS", "champion")           # a chance, edition by edition, and how far it moved
h.revision("SAS", "champion")       # its largest move, and the results that came in between

told(app, selection, ago=30)        # the edition that was the latest a month before
```

The application serves the same answer at `/api/history?s=SELECTION&team=SAS` (or `&game=…`, `&at=…`, `&ago=…`). The command prints it with `app --editions FOLDER --view history --with team=SAS`. The **Tomorrow** page shows it under "What was said before", for any team. The tests hold the Python answer, the API's, the command's and another application's to be the same.

## Which editions are read

The selection decides which editions are read:

- **Asked the same way.** The same competition, the same things put in, the same draws and the same seed. An edition with a result put in answers another question, so it is left out.
- **By the same forecast.** An edition made with [the doubt about each team](seasons.md#keeping-the-doubt-about-each-team) says so in `forecast`. The NBA has had it since December 24, 2026. Such an edition is read only by an application that keeps the doubt, and one made without it only by one that does not. The NBA editions of before are read with `--exact`. A move between the two would be the change of forecast, and not news.
- **Up to its cutoff.** Only editions as of the selection's cutoff or before it. The record runs up to the time the selection looks from, and no further.

Only these editions can be asked for by name: `edition(id)` refuses one as of a later time or asked another way. `Editions.read` still reads any edition kept, for browsing the folder as a whole.

Every file is checked as it is read. The edition's name must be the digest of its contents, and its file the one its name and times give. What it says changed since an earlier edition must be what comparing the two gives, as that is left out of its name. A file that fails is refused by name, and nothing is written over it.

Each answer says when each edition was kept. One kept more than an hour after the time it is as of (`edition.LATE`) is `rebuilt`: made later from what was known then, and not what was said at the time. The page marks it "rebuilt later".

Of two editions made from the same knowledge for different days, `said` gives the one for the later day. `team` counts them once, as they come from the same seasons.

## What each answer holds

| Answer | What it says |
|---|---|
| `said(at)` | The whole edition that was the latest at that time: the last one as of then or before. |
| `believed(at)` | The latest edition that was there by that time, with when it was kept and how it is known: `supported` by the receipt of its issue, `conditional` by its store's word alone, or `unavailable`, naming the latest as of then and why it is not what was said: it was kept after, or by a replay. `told(at=…)` and `told(ago=…)` give it beside `said`. |
| `game(id)` | Each edition that listed the game, with its kind, chance, margin and seasons, until one said it was over or called off (`done`). `before` is the last one made before the game began, with that edition's account of how far to trust it. |
| `team(id, what)` | The team's chance as each edition said it, with its error. `moved` is the change from the one before, clear only where it is more than three times the error of the two together, as [the edition itself](tomorrow.md#since-the-edition-before) says. `what` is one of the things every edition says of every team, such as `champion`. |
| `revision(id, what)` | The largest move of that chance, from one edition to the next, and the results that came in between. |

An edition lists only the games of its own day. What was said of a game a month ago is there only if an edition for its day was made a month ago.

## The results that came in between

For the largest move, what came in between is every game that changed from one edition's records to the next. Each has a `kind`:

| Kind | What changed |
|---|---|
| `result` | Over by the later edition and not by the earlier one. |
| `corrected` | Over by both, with its result told otherwise since. `was` is the earlier result, `result` the later. |
| `withdrawn` | Over by the earlier edition, and not by the later one. |
| `called off` | To come at the earlier edition, called off by the later one. |

Each result is put to the earlier edition's own seasons, made again as that edition was asked:

- **`alone`.** In the seasons where the game went the way it did: their share, the chance in them, and how far that is from the chance in all of them.
- **`together`.** The same, for the seasons where every one of the results came about.
- **`rest`.** The rest of the move, from `together` to what the later edition said, with the error of the two together.

A correction, a withdrawal or a game called off is not put to them. Every one of the earlier seasons has the game as it was then, so none can say what the change does. Each is listed with why, and `together.apart` names it. A result the earlier seasons do not play is listed the same way. What those changes did is part of `rest`.

These seasons are the earlier edition's own, so this is what it already said each result would do. That holds only if the seasons made again are the ones issued, so `remade` checks both ends of the move:

- The earlier edition's seasons made again must be the simulation it names, and must give the chance it said.
- The later edition's seasons made again must be the simulation it names. Otherwise the results between may not be the ones it knew.

`simulations` gives each end's kept and remade simulation. Where either check fails, `remade` is false and `why` says which. The saved move still stands, as the editions said it, and the page shows the warning above the results. The question asked is the same either way, so the selection is the same; only the simulation tells them apart.

The rest is what those results alone do not account for. Partly that is how strong each side now looks: a result also changes the chances given to every later game, which the earlier seasons cannot show. Partly it is anything else learned in between, and partly that the two editions are separate simulations.

## An example

The NBA season of 2025–26, rebuilt after the season from the archive. Seven editions were made from what was known at 16:00 UTC on each day from 14 to 20 March 2026, with 4,000 seasons and seed 42, by [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team), which `--exact` tells. Each edition is for the next day. They are reconstructions kept later, not forecasts issued then.

San Antonio's chance of the title, as each said it:

| As of | Chance | Moved |
|---|---|---|
| 14 March | 34.5% ± 0.8% | |
| 15 March | 40.5% ± 0.8% | +6.0, clear |
| 16 March | 41.8% ± 0.8% | +1.3 |
| 17 March | 40.7% ± 0.8% | −1.1 |
| 18 March | 44.5% ± 0.8% | +3.8, clear |
| 19 March | 43.0% ± 0.8% | −1.5 |
| 20 March | 35.2% ± 0.8% | −7.8, clear |

Its largest move came from 19 to 20 March. Eight results came in between, among them San Antonio's 101–100 home win over Phoenix. Put to the seasons of the 19th, none of them alone moved it by more than 1.1 points. All eight came about together in 2.1% of those seasons, where the chance was 38.8% ± 5.3%. The rest of the move, −3.7 ± 5.3 points, is not clear: so few of those seasons had all eight that what the results account for together is itself uncertain.

## How long it takes

On the same archive, with each day's seasons already made:

- `said`, `game` and `team` read files only, in under a hundredth of a second.
- `revision` makes the two editions' seasons again: about 9 to 15 seconds each when they are not already made.
- Making the seven editions took 57 seconds for the first, which reads the archive, then 9 to 15 seconds each.

## What is not claimed

- That a result caused a move. What a result did is what the earlier edition's seasons said it would do, and nothing more.
- That an edition kept after its time was issued then. These are reconstructions, as each file's two times say, and each answer marks one kept more than an hour late as rebuilt.
- That a check on read stops someone set on changing a file. It finds a file changed by mistake or by hand. Anyone can write a new edition with a matching name.
- What a correction did to a chance. The earlier seasons cannot say, and it is left in `rest`.
- That any edition was right. None is graded, here or anywhere else.
