# Predict, and again a week on

[A season gone by](travel.md) · [A question without a name](blind.md) · [A few predictions each week](challenges.md) · [Why a chance moved](insight.md) · [How you have done so far](record.md) · [One place to predict from](predict.md) · [How it is worked out](../src/statseye/engine/season/weekon.py) · [Tests](../tests/test_engine_season_weekon.py) · [How your judgment is changing](develop.md)

A forecast is not one number said once. It is said, something happens, and it is said again. Here you do that with a season gone by: you say three things of a team on a day nobody chose, you are told what the next week brought, and you say two of them again. Only then are you told what the forecast said on both days, and what moved it.

```bash
python -m statseye.engine.season travel --nba 2023 2024 2025 2026 --keep .archives/rounds
```

Then open the tab "A week on". `--soccer` and `--tennis` add [other sports](travel.md).

## What is asked

| | What | How it is said | When it is settled |
|---|---|---|---|
| 1 | The team wins its next game | a chance | within the week |
| 2 | What it ends the table with: its wins, or its points where the table goes by points | a range you are 80% sure of | when the table is done |
| 3 | How its season ends: whether it plays in the rounds after the table, or a place such as the title or relegation, or a round of a draw | a chance | when the season is over |

A draw such as a tennis tournament has no table, so the second is left out there. Where a competition is over sooner than a week would leave room for, it is asked again after half of its days.

You also say whether you remember how that season went.

## The order of things

1. **A team and a day are dealt.** You are told the table of that day and the team's last five games.
2. **You give your three answers.**
3. **It is a week later.** You are told the results of that week, the table, any result that was corrected and any change to the team's schedule. Nothing of the forecast is told.
4. **You say the second and the third again.** Leave one as it is to keep it, or change it, and say why if you like.
5. **The forecast of both days is told,** beside your answers, with what moved it.
6. **How the season ended is told when you ask for it,** for every team of that season you were dealt, at once.

Both of your answers are kept. Neither can be taken back, and a step that is refused changes nothing.

## Nobody picks what is dealt

A number is drawn for each. It decides the season and the team. The day is the earliest one of that season that you have not been past, of the days a round [can begin on](travel.md), which go by the schedule as it was before the season began. The team is one with a game in the next seven days for whom the third thing is still open on that day. Had every later game gone the other way, the same would have been dealt: a test checks that.

Where there is a table and rounds after it, the third thing is whether the team plays in those rounds. Otherwise the number decides which of the things a season can end in is asked.

So you go through a season forward, a week at a time, each time with another team. Nobody is dealt for a day whose forecast of them you were shown.

## Why the end of a season is held back

How a season ended for one team tells something of every other team in it. Told after each week, the second team you were dealt in that season would be no test any more. So what came of the second and the third thing is held until you ask how the season ended. Then it is told for all of them, and from then on that season is one you know: what you say of it afterwards is kept as practice.

The game is over within the week, so its score is told at once.

## What your answers are held to

- **A chance** is scored by its distance from what came, squared: 0 at best, 1 at worst, and 0.25 for somebody who always says 50%.
- **A range** is scored by how wide it is plus ten times how far outside of it what came was. That is what a range somebody is 80% sure of is held to: a narrow range is better only as long as it holds. Less is better.

The two are never put on one scale. Your first answer and your second are scored alike, so you can see whether the week helped you.

**Answers of one season are put together first.** Its teams end where they do together, so two answers of one season are not two separate trials. Every season counts once, by the mean of its answers, whatever it is that is counted.

**The forecast's figures are set beside yours and are not scored here.** That is for a study with its terms set down beforehand.

## What moved the forecast

The two forecasts are made from the same random numbers, so what differs between them is what the week brought. The earlier season is played again with each kind of news put in by itself, in both orders, and the two are averaged (see [why a chance moved](insight.md)):

| | |
|---|---|
| The results themselves | the games that were played in the week |
| Changes to the schedule | a game moved, called off or listed since |
| The teams' chances, worked out again | how good each team is taken to be, with the week's games counted in |

The same is told of what the team ends the table with, by its average. A kind of news of which there was none is listed with nothing beside it. Where the kinds do not simply add up, what is left over is said.

The games of the week are listed with the chance the first day's forecast had given each. A game of the table has [one chance](ask.md) there as everywhere.

## What might have been

You are also told what the first day's forecast had in the seasons where the team's game went the other way than it did. That did not happen. It shows what the game was worth, and nothing is ever held against it: it is in no score, of yours or of the forecast.

## What counts as your own

An answer counts as your own where

- you said that you do not remember that season,
- you had not been later in it, in [a round](travel.md), in [a question that was dealt](blind.md) or in another week of these, and
- no forecast of that day or a later one had been shown to you for that team, or in a round of that season.

The rest is kept and told apart as practice, with why. A second answer counts only where the first one does.

What you are told here counts as known to you in your rounds and blind questions of that season: the week's results, the forecasts of both days, and the end of the season once you asked for it.

A week that you leave after its results were told still counts for what you had said.

## From a program

```python
from statseye.engine.season import places
from statseye.engine.season.travel import Traveller

app = Traveller([places.league(".archives/four.sqlite")], folder=".archives/rounds")
app.act({"do": "open"})
app.act({"do": "first", "remembers": "no", "game": 0.6, "low": 4, "high": 7, "chance": 0.7})
app.act({"do": "second", "amount": {"low": 5, "high": 7, "why": "two wins"},
         "chance": {"keep": True}})
app.answer("weektold", app.select())["data"]     # Both forecasts, and what moved them.
app.act({"do": "ends"})                           # How that season ended.
app.answer("weekon", app.select())["data"]["how"]
```

Every step is written to the same file as the rounds, and another program that opens it finds all of it again. A season whose records no longer say what they said on those two days is kept and not gone on with.

## What is not claimed

- That a handful of answers shows how well somebody sees ahead. Scores of a few weeks are mostly chance.
- That the forecast shown is what StatsEye would have said on the day. It did not exist. It is worked out now, from what is taken to have been known then.
- That the forecast is good, or better than you. Nothing here scores it.
- That the split of what moved the forecast is the only one there is. The kinds of news do not simply add up, the order they are put in matters, and the mean of two orders is one fair way to tell it.
- That what might have been would have been. It is the forecast's own seasons, and no more.
- That somebody who says they do not remember a season knows nothing of it. Who won a title is hard to forget. What is counted rests on what you say.
- That a range of 80% is what you gave. Nobody checks how sure you were. Over many answers, about four in five should hold.
