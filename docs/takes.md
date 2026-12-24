# What it would take

[Questions in words](ask.md) · [Every horizon from one place](horizons.md) · [Held together](together.md) · [The application](application.md) · [Module](../src/statseye/engine/season/takes.py) · [Tests](../tests/test_engine_season_takes.py)

A team's chance fell overnight. What would bring it back? This finds results of the games left that, put in together, bring a chance up to a level, or back to where it was some days before. It says how likely those results are together, and what the chance becomes once they are put in.

```python
from statseye.engine.season.horizons import future

f = future(app, cutoff="2026-03-20T16:00:00Z", draws=4_000, seed=42)
f.takes("direct(ORL)", back=1)            # back to where it was a day before
f.takes("playoffs(DEN)", level=0.9)       # to a chance of 90%
```

What happens is said in [words](ask.md), so it can be anything the season can answer with yes or no: `champion(BOS)`, `seed(NYK) <= 4`, `wins(DEN) >= 50 and playoffs(DEN)`. The same is served at `/api/takes?s=SELECTION&question=…&level=80%` (or `&back=1`), printed by `app --view takes --with question=… --with level=0.8`, and asked on the **Ask** page under "What it would take". The tests hold the Python answer, the API's, the command's and another application's to be the same.

## How the results are found

The simulated seasons are split in two: the even-numbered ones to search, and the odd-numbered ones to say what was found.

1. **The search.** At each step it looks at every way each game left can go, in the seasons searched that have the results already chosen. It takes the way that raises the chance most for how unlikely it is: the gain, divided by the surprise of the result (minus the log of its chance). Where two tie, the earlier game is taken, the home side's win first.
2. **What it will not take.** A way found in fewer than 200 of those seasons. A way that raises the chance by no more than two standard errors of the gap between the seasons where it came about and those where it did not. A result already put in.
3. **When it stops.** When the chance reaches the level, when nothing raises it further, or after six results. Where all the seasons put the chance below the level, it looks for at least one way, even if the seasons searched are at the level by luck.
4. **Saying what it found.** The results are put in, and every season is played again from its own random numbers. The chance after, the chance now and how far it moved are all said from the odd-numbered seasons, season by season. The search never looked at those, so its luck is not in what is said.

Where nothing is taken, `why` says which of two things happened. No way raised the chance by more than chance alone. Or some ways did raise it, but each came about in too few of the seasons searched to tell from chance, and `why` gives how many. Where the two halves disagree, it says that too. On the invented league as known on 8 November, Brinmouth finishes first in 21.7% of all the seasons, and in 22.6% of the seasons searched. Asked for 22%, it still looks, and finds Brinmouth's win in game-11-2. The other half gives 32.9% with that win put in.

That last step matters. On the invented league as known on 8 November, with 4,000 seasons, the seasons searched say that Corran's win in game-12-2 brings its title past 18%. Put in, the seasons the search did not look at give 14.8%, below the 15.3% it has now. The answer then says it falls short, and why.

Where every way the season can go is counted, there is no luck to keep apart. All of the ways are searched, and the chances before and after are exact.

Where each season draws its own strengths, a result chosen in the seasons is also news of how strong a side is. The answer says so, and what it says after is of the results alone.

## What comes back

| Key | What it is |
|---|---|
| `question` | what happens, in its settled words |
| `level`, `since` | the chance to reach, and where it came from when asked `back` |
| `now` | the chance now, with its standard error |
| `steps` | each result: its game, sides, start, the side that wins it or `null` for a draw, its chance given the results above it, and the chance then in the seasons searched |
| `combination` | how often all of them come about, in all the seasons |
| `after`, `before`, `moved` | the chance with them put in, the chance now, and the move, all in the same unsearched seasons |
| `seasons` | how many seasons those are |
| `reached`, `why` | whether the chance after reaches the level, and why not |
| `rule`, `kind`, `note` | the rule above, `intervention`, and the note on drawn strengths |

## An example

The NBA season of 2025–26, rebuilt after the season from the archive, with 4,000 seasons and seed 42, by [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team), which `--exact` tells. Between 16:00 UTC on 19 March and the same time on 20 March, Orlando's chance of a direct place in the playoffs, the East's top six, fell from 42.3% to 32.0%, and Miami's from 33.0% to 23.7%.

`f.takes("direct(ORL)", back=1)` finds one result:

| Game | Starts | Wanted | Its chance | The chance then, in the seasons searched |
|---|---|---|---|---|
| Atlanta at Orlando | 1 April, 23:00 UTC | Orlando win | 47.4% | 46.1% |

Put in and played again, the 2,000 seasons the search did not look at give 44.1% ± 1.1%, from 32.4% in those same seasons: a move of 11.7 ± 0.7 points. That reaches the 42.3% of the day before. The result comes about in 48.5% of all the seasons.

## How long it takes

On the same archive, with both days' seasons already made: 0.1 seconds. Asked cold, `back=1` makes the seasons of the day before too: about 9 to 15 seconds for each day once the archive has been read, and about a minute for the first. On the invented league with 4,000 seasons, 36 searches with their checks took at most 0.02 seconds each.

## What is not claimed

- The results are one way there, found by a stated rule. They are not the only way, nor proved the likeliest.
- The search stops at six results. A level that needs more is said to fall short, with that reason.
- A result put in is a result alone: nothing here changes who plays, or how well.
- Nothing here is graded against what happened.
