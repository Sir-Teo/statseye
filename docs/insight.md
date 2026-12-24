# What moved, why, and what matters next

[What was published](published.md) · [Questions in words](ask.md) · [Eight questions](centre.md) · [What it would take](takes.md) · [The application](application.md) · [Module](../src/statseye/engine/season/insight.py) · [Tests](../tests/test_engine_season_insight.py)

A prediction says what it expects. This says how that differs from the prediction before it, what made the difference, whether the difference is out of the ordinary, which games to come matter most, and which of their results do most together.

```python
app.answer("insight", s, at="now")                                  # what moved in a day, and what of it is unusual
app.answer("insight", s, of="why", team="BOS", at="now", back=3)    # what moved one chance in three days
app.answer("insight", s, of="games", days=7, at="now")              # the games to come that matter most
app.answer("insight", s, of="together", team="BOS", size=3)         # results to come that go together
app.answer("insight", s, of="asked", question="average of wins(team) for each team", at="now")
```

With `at`, a time or `now`, it works from the seasons of a [prediction that was published](published.md#asked-anything), made again from its own saved input and refused unless they are the ones it was published with. Without it, it works from the time selected. What it is set against is the same competition `back` days before (1 unless given) or at a time, `since`. For a published prediction that is the last one there by then, or the first there is where the watch is younger. Every answer names both simulations.

**With something put in.** The games that matter and the results that go together are of the season that is selected, with what was put in, and `put_in` says what that was. A game whose result was put in is left out, as there is nothing left to learn from it. What moved, why, and then and now set two times side by side, each as it was known then. What was put in is no part of either, so they are refused, and say so. [Ask](ask.md) sets a season with it beside the season as it was. A published prediction has nothing put in.

The same is served at `/api/insight`, printed by `app --view insight --with of=games --with at=now`, and shown under **Insight**. **Published** asks by itself, after the page is drawn, whether anything moved unusually since the day before, and says so there.

## What moved

Each team's main chances, the title and a place in the bracket, with what they were, what they are and how far they moved. Two predictions of one watch play their seasons from the same random numbers. So a move is told season by season, and its error is that of the difference, which is smaller than that of two simulations apart. A move is `clear` where it is more than three times that error.

Each move has its `parts`: what the results did, and what the teams' chances did once they were worked out again from those results. Each kind of news is put into the earlier season and all of it is played again, in two orders, and a part is the mean of the two.

`results` has the games that came in between, each with the chance it had in the earlier seasons of going as it did. For a game of the table that is the chance those seasons were played with, or the one over all the strengths they drew from, [as wherever one game is asked of](ask.md), and not a count of them.

`insight.kinds(was, now, asks)` gives the same split by kind of news without the usual move, which takes the longest. It also takes an amount, such as a team's wins, and splits its average. [A week on](weekon.md) is told by it.

## Unusual moves

Most moves are ordinary. A night of ten games moves a great many chances, and a large move after a deciding game is what one should expect. So a move is not judged by its size alone.

The games in between are played over 40 times, as the earlier prediction had them. Each time the teams' chances are learned again from how those games came out, and the season is played again. That gives each chance its `usual` move, the root of the mean square of the 40, and the furthest of them, `most`. A move is **unusual** where all three hold:

- it is at least one point;
- it is more than three times the usual move, or three times its own sampling error where that is larger;
- it is further than any of the 40.

With no game in between nothing was to move, so any clear move of a point or more is unusual: something else that was read made it.

`because` names the kind of news that did most of it. An unusual move is worth a look. It does not say that anything is wrong, and an ordinary one does not say that all is well.

In a later round only winners are simulated, and the chances are learned from margins. So a game of one that is played over gets a score from its own chances, for the side that won. One that was not listed yet was played all along, as a game of its series, and is found there.

No usual move is told, and `why` says so, where a game in between was not among those the earlier seasons play, or where the earlier chances did not come from the season's results alone.

**Tried on the archive,** by [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team). The 2025–26 season was put together again as it stood on eight days, six of the table and two of the playoffs, and each was set against the day before, with 4,000 seasons. Of 480 chances one was called unusual: Cleveland's of the title on 5 February, up 4.5 points where such games usually move it 1.5, most of it from its strength worked out again. By the root of the mean square of each day's, moves were 0.2 to 1.1 times the usual, so the usual is about right or a little large. This checks the rule against its own simulation. It is no measure of how good the forecasts were.

## Why it moved

One team's chance, by kind of news and by game. Parts add up to the whole move. Each game has the result it had and the chance of it beforehand. What a game is worth depends on what was put in before it, so both orders are shown.

A game goes by the name the league's schedule gives it until its day, and by the name its follower gives it from then on. The two are known to be one game from the records that list both, and it is followed from one to the other. Random numbers go by a game's name, so one that changed its name and is still to be played is played by others. What that alone moves is `left`, and is said apart from the news.

Where only half of the news makes a season nobody could play, as with a game taken off and another put on in its place, that part is refused and `untold` says why.

## The games that matter most

A game matters by how much of a chance changes hands between all teams on learning its result, on average over how it may go. Of the title there is one, so this is the part of one title that moves from some teams to others.

With 30 teams and 50 games, the game that comes first would partly be the luckiest. So the seasons are split in two. Which teams each result raises is found in one half, and how far it moves them is told from the other. A game that says nothing then comes out about nothing, above or below, and not ahead by the luck of many teams. Each has its error, and whether it is clear.

The three teams it moves most are shown with their chance after each way it can go. Those are from all of the seasons, as [stakes](ask.md) gives them.

## Results that go together

For one team, pairs of results in the days to come, or sets of three, that raise its chance the most once all are known, and those that lower it the most. For pairs there are also those that do together what neither does alone: `beyond` is how far the two move it past what each does alone, added up.

Every pair is looked at, and sets of three by adding each result to the 30 best pairs. One is found in one half of the seasons, where at least 100 must have it, and only where it stands out from sampling error there. All that is told of it, its chance, what the chance becomes, each result alone and every error, is from the other half. In a list no game comes twice, or one strong result would fill it with company.

These are chances on learning the results. Bringing them about is [another question](takes.md). Where Ask has the words for a combination, `asked` has it written out, and Ask then answers it from all of the seasons.

## Then and now

Any chance or average [Ask](ask.md) can answer of a season to come, asked of both. Where the question means other games at each time, as a team's next three does, both answers are given and no move is.

`for each team top 3` has the three that lead now, in the order Ask has them, and the same three then. `ranked` says so. `if`, `stakes`, `path`, `spread` and `distribution` are refused by name.

## Time

With 4,000 seasons of the NBA, on a laptop that was doing other things too: 20 to 35 seconds for what moved, most of it the 40 replays, and 3 to 11 more for why. The rest took under a second. It is worked out once for each pair of predictions and then kept while the application runs.

That was with [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team). Its replays, and those of an invented league, use game chances that are nearly the right ones: two games whose sides are as far apart, to about a tenth of a point, share one law. Both sides of every replay do, and no chance is published from them. On 15 January, over eight ways, the usual moves of 32 chances came to 99.5% of those from the exact laws on average, the furthest off being small ones, in about a seventh of the time. With the doubt about each team kept, the replays use the exact chances.

## Tested

- The usual move, against the same replays worked out one at a time in the test.
- The rule, on nights that went as some of the earlier seasons had them: no more than 1 in 50 is called unusual. With one team's strength changed by something other than a result, its title chance is, and the cause named is the right one.
- Parts that add up, by kind and by game, also when a game has changed its name.
- The games that matter, against every way a small season can go, and by hand from the two halves. Asked of what no game bears on, they come out as far above nothing as below.
- The combinations, against every one there is in that small season. Their errors, against drawing the seasons over 4,000 times. Asked of luck alone, none is called clear.
- Games of a later round: their scores as often as their own chances have them, and no season changed by a listing that came late.
- Every kind of question it takes, with each thing that can be added to it alone and in pairs, against Ask: the same question read, the same games, the same simulation, the same teams in the same order and the same figures, then and now. Or it is refused, and the refusal names what it does not take ([tests](../tests/test_engine_season_same_question.py)).
- The whole on the [invented night](current.md#a-whole-night-twice), where both of the games in between had changed their names.

## What is not claimed

- Nothing here is compared with what came of it. How often such chances come true is not said.
- A cause is a piece of news that was put in, in the engine's own seasons. It is not a reason in the world.
- An unusual move is unusual for this model. What the model leaves out, such as a trade or an injury no source here tells of, shows only once results do.
- Combinations are found among two or three results, and not among all there could be. Sets of three grow from good pairs, so one whose pairs each look like nothing is missed.
- Players are not in it: their forecasts come from a model of their own.
