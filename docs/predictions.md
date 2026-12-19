# Everything predicted, and what follows from it

[What you believe](beliefs.md) · [Questions in words](ask.md) · [What moved and what matters](insight.md) · [What was published](published.md) · [Every horizon](horizons.md) · [The application](application.md) · [Module](../src/statseye/engine/season/predictions.py) · [Tests](../tests/test_engine_season_predictions.py)

One simulated season answers a great many questions, and a reader has to know them to ask. This lists them: every game of a day, of some days, of the rest of the table and of the playoffs, what each team does over them, each round, and how the season ends. It says which of it would change the picture most. Anything that is listed can be picked, and is then followed through the rest of the season.

```python
app.answer("predictions", s, over="tomorrow")                          # every game, and what matters
app.answer("predictions", s, over="week", what="reaches first_round")  # of the playoffs, not the title
app.answer("predictions", s, over="season", at="now")                  # of the last published prediction
app.answer("follow", s, given="Corran wins its next game")             # and what would follow
```

The same is served at `/api/predictions` and `/api/follow`, printed by `app --view predictions --with over=week`, and shown under **Predictions**. With `at`, a name, a time or `now`, it is of a [prediction that was published](published.md#asked-anything), from that prediction's own seasons and with nothing put in. Without it, it is of the time selected, with what was put in, and `now` in the answer says which.

## One answer, wherever it is asked

Every figure has its question beside it, in the [language of questions](ask.md): `event` for a thing that may happen, `of` for a number. The figure is not worked out here. It is asked of Ask, so the two are one, with the same error and the same count of seasons, and a test asks each one again. On the page, each figure opens to show what it rests on, and leads to Ask or to what follows.

## What can be looked over

| `over` | What is in it |
|---|---|
| `today`, `tomorrow`, `3 days`, `week`, `2 weeks`, `month` | the games that start on those days, counted from the cutoff's own day, by the clock where the competition is held. A game under way is of today, also where it began the day before |
| `table` | all that is left of the table |
| `playoffs` | the games listed after it, and each round: who is in it, the pairs likeliest to meet, and how often the first of them goes through when they do |
| `season` | how it ends for every team: its wins, with those so far, and each of its main chances |

`windows` lists them all with how many games each has, so that an empty one is seen before it is opened. `later` names the nearest days that have a game.

No game is left out. One that the seasons do not play is listed with `why` instead of chances: who is in it is not known, its start has passed with nothing heard of it, or it is not one of the games the bracket plays. `counts` has how many are told and how many are not. A listed game of a series that may be over before it has a third way to go, `Not played`.

## What may change the picture most

`changing` has the games by how much of a chance changes hands between all teams once the result is known, on average over how it may go: the same as [Insight](insight.md#the-games-that-matter-most) says. The chance is that of the title unless `what` names another. Each way a game can go has its own chance, how much changes hands then, and the three teams it moves most.

## What would surprise most

`surprising` has two or three results that, all come about, would leave the picture furthest from what it is now. How far is half of what all teams' chances move by, added up without their signs: of the title, the part of one title that would be in other hands.

Sampling alone makes such a sum larger than nothing, and there are thousands of combinations to pick from. So:

- each is found in one half of the seasons, and how far it moves the picture is told from the other half, which had no part in finding it;
- each result in it must add to what the others do, by more than three times the error of that. A result that says nothing would otherwise ride along with two that do;
- it must come about in 100 seasons of the half it is found in;
- one result is in two of those listed at most, and no two of them share two.

Where none passes, `tried` says how many were tried and `least` the least that a result would have had to add to be seen. More seasons show smaller ones.

`unlikely` has the single results least expected, one of a game, and how much would change hands on each.

## What follows

`follow` takes one or more things that may happen, one to a line, in words or in the language. It tells of the seasons that have all of them:

- each team's games won, its places, each round and the title, with it and without it, the largest move first. A team that it does not move is not listed;
- the pairs whose chance to meet it moves most;
- other games of the next days whose chances it moves clearly, of how many looked at;
- the games that matter most from there. Any way one of them can go can be put on top, and so on through the season.

`both` says how many seasons have it all. Fewer than 100 make it thin. Fewer than 200 are too few to look for what matters from there, and it says so. What no season has is refused, with how unlikely that makes it, as that does not show it to be impossible.

Whoever thinks a chance is another than the one told can [work back from theirs](beliefs.md) to what would have to be true. Two who do can find out [where they are apart](between.md).

**Learning it is not making it happen.** These are the seasons in which it happened, as they are. Where strength is uncertain, a win is also news of who is strong. To put a result in and play on, use Simulate, or `if` in Ask.

## Tried on the archive

The 2025–26 season was put together again as it stood at noon on 2 April, with 20,000 seasons. This shows what the rules find. It is no measure of how good the forecasts were.

- Of the title, none of that day's six games moved the picture clearly, and none of 196 combinations did.
- Of a place in the first round, three games stood out. New Orleans at Portland was first: 4.6 points change hands, give or take 1.4.
- The combination that would move that most was Phoenix winning at Charlotte and New Orleans at Portland. It came about in 9.2% of seasons and 14.6 points changed hands, give or take 4.4, where the two alone moved it 7.7 and 6.8.

Told from 4,000 seasons, a day of it takes a fifth of a second once the season is played, the 829 games left in mid-December about four seconds, and what follows from one result about one.

In a test, two coins that decide a title together were mixed with ten that say nothing. In 25 such slates the pair came first every time, and results that say nothing were in the combinations listed twice at most.

## What is not claimed

- That a combination listed is the one that would move the picture most. It is the one these seasons show most surely.
- That three times the error is proof. Of many hundreds tried, one that says nothing may still get through now and then.
- That a surprise here is an upset by anybody else's reckoning. Chances are those of the season selected.
- Anything of a period, of a player ahead, of awards, or of the next season. `apart` lists what is not predicted, with why.
- That such chances come true as often as they say. Nothing here is graded.
