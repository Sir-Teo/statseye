# Every page as one application

[Seasons](seasons.md) · [A night](dashboard.md) · [A whole season](chronicle.md) · [Asking in words](ask.md) · [Module](../src/statseye/engine/season/application.py) · [Tests](../tests/test_engine_season_application.py)

There were pages for a season, a night, a year, every sport and the players, each made on its own. This puts them behind one selection, so that one can start with a title chance, go back to the possession that moved it, change how that ended, and be in the season that would have followed.

```bash
python -m statseye.engine.season app
```

This makes up four competitions and shows them in a browser on this computer. It needs no data and no network. With the local NBA archive, `--night 2026-04-12` opens a past night with every play as it came, and `--nba 2026` a whole past season. `--keep FOLDER` keeps questions and scenarios from one time to the next.

## The way back

1. **A chance.** Any number under Explore opens the games that made it: what the chance was, each result, correction and game under way since, and what each did. The parts add up to the chance.
2. **A game.** Every possession, with what it did to the game and what the game is worth to the team.
3. **A possession.** Who acted, who was on the floor, and every other way it could have ended, each with its chance and the season it would lead to.
4. **Another season.** "Play this season" puts one in. From then on every page is of that season, as of the moment the possession was over.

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

## The parts

| Part | What is in it |
|---|---|
| Today | games under way, what moved most since the day began and why, and what is wrong with the records |
| Explore | all sports and what can be asked of each, a team, a player, and what made a chance |
| Simulate | the games to come either way, one game, the bracket, and scenarios side by side |
| Replay | a game, a night, a season |
| Ask | [questions in words](ask.md), kept by name with their answer at the time |
| Research | what is on record, studies, how a service has done, and what a model must pass. It only reads |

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
| NBA, one past night | yes | yes | yes |
| NBA, a past season | yes | to look at. Only results have a time of their own there, so the season is seldom played on from one | yes |
| Soccer, tennis, invented | yes | a game's chance by action | no line-ups on record |
| Football, invented | no competition is declared, since its tie-break rules have not been read | scores only | no |

What is missing is said where the answer would have been.

## How long it takes

On an Apple M6, with 4,000 seasons. A page that takes longer says how far it is.

| | Invented league | NBA night | NBA season |
|---|---:|---:|---:|
| To open | 1 s | 21 s | 15 s |
| First page | 0.2 s | 10 s | 10 s |
| What made a chance | 8 s, 24 days | under 1 s | 14 to 26 s, 3 days |
| A game | 0.1 s | 0.2 s | 15 to 34 s |
| A possession turned, and its season | 0.3 s | 2 s | |

Asked again, each takes a few hundredths of a second. A chance is followed back as many days as you choose. Each day costs a simulation for every result in it, so the NBA begins with three.

## Safety

The server listens on 127.0.0.1 and no other address. It answers only requests that name it so, which keeps a web page from elsewhere from reading it. Only its own page can keep or forget anything. The page loads nothing from outside, and nothing here asks a source for anything.

## What is not claimed

- No chance of a real game or title here has been tested. They are learned from results by formulas with supplied numbers.
- What a possession did to a season is its effect on the game times what the game is worth. It leaves out what it did to what is thought of the teams.
- A change within three standard errors of nothing is gray, since it may be chance. With more seasons it may be told.
- After a miss nobody has the ball until the rebound is told. At that moment the model takes it as even, though the shooting side gets fewer than half.
- It is for one person on one computer. There are no accounts, and what is kept is one file.
- The records are taken to be at rest. Start it again to see what came in since.
