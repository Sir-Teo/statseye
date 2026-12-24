# Every page as one application

[Seasons](seasons.md) · [Every horizon](horizons.md) · [A night](dashboard.md) · [A whole season](chronicle.md) · [Asking in words](ask.md) · [A season gone by, behind a clock](travel.md) · [One place to predict from](predict.md) · [Your own league](own.md) · [Module](../src/statseye/engine/season/application.py) · [Tests](../tests/test_engine_season_application.py) and [previews](../tests/test_engine_season_previews.py)

There were pages for a season, a night, a year, every sport and the players, each made on its own. This puts them behind one selection, so that one can start with a title chance, go back to the possession that moved it, change how that ended, and be in the season that would have followed.

```bash
python -m statseye.engine.season app
```

This makes up four competitions and shows them in a browser on this computer. It needs no data and no network. `--file games.csv --points 3-1-0` opens [the season of your own league](own.md) instead. With the local NBA archive, `--night 2026-04-12` opens a past night play by play, and `--nba 2026` a whole past season. Both are put together afterwards, and every page of them says so. `--recorded FOLDER` opens a [snapshot of the recorded service](recorded.md) as it stood when it was copied. `--watch FOLDER` opens [what a watch published](published.md), with the other pages from its latest copy. `--keep FOLDER` keeps questions and scenarios from one time to the next.

## The way back

1. **A chance.** Any number under Explore opens the games that made it: what the chance was, each result, correction and game under way since, and what each did. The parts add up to the chance.
2. **A game.** Every possession, with what it did to the game and what the game is worth to the team.
3. **A possession.** Who acted, who was on the floor, and every other way it could have ended, each with its chance and the season it would lead to. Whatever else was put in stays in.
4. **Another season.** "Play this season" puts one in. From then on every page is of that season, as of the moment the possession was over.

A preview is the season it leads to, made in the same way and not by a shorter one. It has that season's whole selection and its simulation ID, so what it says is what is found there, also when it was kept by name or opened from its address. The last possession of a game is often told together with its end. The strengths are then learned again without that game, and with every other one known by then, so no other end rests on the one it replaces. A finished game is followed with the strengths as they were when it began. Where a possession cannot be put together with what else was put in, it says why, and there is nothing to press.

## One selection

| Part | What it decides |
|---|---|
| Sport and competition | whose records are read |
| Day | which games are listed. It changes no chance |
| As known at | the cutoff. Nothing that arrived later has a part in anything |
| Scenario | results put in, and whatever else a [scenario](workspace.md) holds |
| Possession | one possession that ended another way. It sets the cutoff to its own moment |
| Seasons played, and the seed | the simulation |

It is all in the address of the page, so an address can be kept or sent on. The same selection always has the same simulation ID, which every page shows. An address copied with its simulation says so if the records or the program have changed since.

Today and Replay show what happened, and say that what was put in has no part there. Explore, Simulate and Ask show the season with it.

## One chance for each game

`Plan.ends` says how a game may end in the seasons that are played out, and every page takes it from there: who is missing, how far the game has gone, and what was put in are all in it.

| | What is shown |
|---|---|
| A result that was put in | it is certain. What its chances were before is told beside it |
| A result rewritten | the one put in, and the one on record beside it |
| A game that can be drawn | each side's chance to win, and the draw. None is what the other leaves |
| What a game was worth | the home side winning less losing, as it was when the result first came. Each correction is a step of its own, at the time it was told, also on the same day, and changes nothing of that. A game that was first listed after the noon before it counts as having had no result at that noon |

## The parts

| Part | What is in it |
|---|---|
| Today | games under way, what moved most since the day began and why, and what is wrong with the records |
| Tomorrow | [one edition for one day](tomorrow.md): every game of it, forecast or with why not, the likeliest upsets, what each result does to each side's season, each team's next days, how far to trust it, and what changed since the edition kept before it, with [what was said before](history.md): a team's chance over the editions kept, and the results that came in around its largest move, what became of each edition [issued on schedule](issue.md), and [before each game](slate.md) the last forecast issued before it began, marked stale where a later issue could not make one |
| Ahead | [every horizon](horizons.md) and whether it can be answered, a day's games with their margins, each team's next seven days, [where the season ends](final.md): each team's places with what is proved of them, and each round of the postseason, all from the selection's simulated seasons, and whether they [hold together](together.md) |
| Explore | all sports and what can be asked of each, a team, a player, and what made a chance |
| Simulate | the games to come either way, [several changes at once](studio.md), one game, the bracket, and scenarios side by side |
| Replay | a game, a night, a season |
| Predictions | [everything predicted](predictions.md) of a day, of some days, of the table, the playoffs and how the season ends; the games and the combinations of results that would change the picture most; what follows from any of it through the rest of the season; and, from [a chance somebody else would give](beliefs.md), what would have to be true for it, what else it says and which game would show it; and, for [two people](between.md), whether they agree and the first result to show it. With a watch, of a published prediction too |
| Ask | [questions in words](ask.md), typed or put together from a team, a target, a time and what is given; with a watch, of a [published prediction](published.md#asked-anything) too. They are kept by name with their answer at the time, and [what it would take](takes.md): results of the games left that bring a chance up to a level, or back to where it was |
| Insight | [what moved, why, and what matters next](insight.md): the moves since an earlier day and which are unusual, what made one, the games to come that matter most, results that do most together, and one question then and now. With a watch, of a published prediction too |
| Reliability | [which questions it has answered reliably](trust.md) in the seasons that were counted, how far ahead, and what was never measured. The same word stands beside the answers in Ask and Predictions |
| Research | what is on record, studies, how a service has done, and what a model must pass. It only reads |
| Published | only with a watch: [tonight, tomorrow and the season as they were published](published.md), now or at any earlier time, what moved in the day before, which player forecasts are still due, and, apart and only when asked for, the same calculated again |

Opened with the command [predict](predict.md), there is one more in front: **Predict**, where you say what you expect before you are told, with seasons gone by one press away.

"In full" under Explore, Simulate and Replay has the single pages there were before, made for the same selection.

## From a program

```python
from statseye.engine.season.application import Application
from statseye.engine.season.places import invented

app = Application(invented("places", ["basketball"]))
here = app.select({"cutoff": "2026-11-18T00:35:00Z"})
chance = app.answer("trace", here, team="corran")["data"]
other = app.select({**here.to_dict(),
                    "turned": {"game": "1-4-game-2", "possession": 80, "way": "away three"}})
app.answer("simulate", other, team="corran")["data"]["now"]
```

`app --view trace --with team=corran` prints the same from the command line, and `/api/trace?team=corran` gives it to the page. None of them works out a chance of its own. The tests hold each against the engine asked directly.

## What each sport has

| | Season | Possessions | Players |
|---|---|---|---|
| Basketball, invented | yes | yes | yes |
| NBA, one past night | yes | yes, with estimated times | yes |
| NBA, a past season | yes | to look at. Only results have a time of their own there, so the season is seldom played on from one | yes |
| Soccer, tennis, invented | yes | a game's chance by action | no line-ups on record |
| [Your own file](own.md) | yes | scores only | no |
| Football, invented | no competition is declared, since its tie-break rules have not been read | scores only | no |

What is missing is said where the answer would have been.

## How long it takes

On an Apple M6, with 4,000 seasons. The two of the NBA are of [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team). A page that takes longer says how far it is.

| | Invented league | NBA night | NBA season |
|---|---:|---:|---:|
| To open | 1 s | 14 to 17 s | 13 to 17 s |
| First page | 0.2 s | 8 to 10 s | 10 s |
| What made a chance | 8 s, 24 days | under 1 s | 14 to 26 s, 3 days |
| A game, finished or under way | 0.1 s | 0.1 to 0.2 s | 0.1 s |
| What a finished game was worth | under 1 s | 21 to 25 s, and 0.1 s for another of that day | 10 to 12 s |
| A possession turned, and its season | 0.3 s | 2 s | |

Opening, the first page and a game were each timed in a new process, so nothing was at hand from before. Asked again, each takes a few hundredths of a second. A [folder kept between runs](startup.md) brings opening and the first page down to a few seconds.

What a finished game was worth is worked out from every result of the day it was played on, which takes far longer than the game. So the page asks for the game first (`stake=later`) and shows its curve, players and possessions. Then it asks `/api/stake` and fills in the rest when that comes. It lets go of an answer for another game or selection, or one that comes after the page was left. `/api/game` without `stake` waits for everything, as before, and gives the same numbers under the same simulation ID.

A chance is followed back as many days as you choose. Each day costs a simulation for every result in it, so the NBA begins with three.

## Safety

The server listens on 127.0.0.1 and no other address. It answers only requests that name it so, which keeps a web page from elsewhere from reading it. Only its own page can keep or forget anything. The page loads nothing from outside, and nothing here asks a source for anything.

## What is not claimed

- No chance of a real game or title here has been tested. They are learned from results by formulas with supplied numbers.
- What a possession did to a season is its effect on the game times what the game is worth. It leaves out what it did to what is thought of the teams.
- A change within three standard errors of nothing is gray, since it may be chance. With more seasons it may be told.
- After a miss nobody has the ball until the rebound is told. At that moment the model takes it as even, though the shooting side gets fewer than half.
- A past NBA night is not a recording of one. It is made from play lists saved after the games, which say when each play happened. When it could be read is an estimate, and whatever the source corrected that night is not in it.
- It is for one person on one computer. There are no accounts, and what is kept is one file.
- The records are taken to be at rest. Start it again to see what came in since.
