# Questions in words

[Seasons](seasons.md) · [What it would take](takes.md) · [A workspace for scenarios](workspace.md) · [Who played, and with whom](people.md) · [Questions about past games](unified.md#ask-questions-of-the-past) · [Module](../src/statseye/engine/season/ask.py) · [Sentences](../src/statseye/engine/season/phrases.py) · [Tests](../tests/test_engine_season_ask.py), [of joined questions](../tests/test_engine_season_composed.py), [of sentences](../tests/test_engine_season_phrases.py), [that one question is the same everywhere](../tests/test_engine_season_same_question.py)

A small language for asking about a season to come, past games and players. A question is read into a tree, every part is checked for what it is, and then the engine's own code answers it. Nothing typed is run as code.

```bash
python -m statseye.engine.season ask "chance of champion(team) for each team"
```

This asks an invented season, half played, and needs no data. `--names` lists everything that can be asked. `--size league` asks another invented season, `--workspace work` the season of a workspace with its scenarios, and `--nba 2026 --as-of 2026-02-01T17:00:00Z` the local NBA archive. `--json` prints each answer as data.

## The forms

| Question | Answer |
|---|---|
| `chance of champion(corran)` | a probability with its sampling error |
| `P(champion(corran) \| first(corran))` | the same as `chance of … given …`, as it is written in books. `E(wins(corran) \| …)` is a mean |
| `average of wins(corran) - wins(dunmere)` | a mean |
| `spread of wins(corran) at 10%, 50%, 90%` | the values at those points |
| `distribution of seed(corran)` | every value and its chance |
| `average of wins(corran, 2026-11-12)` | its wins by the end of that day, the competition's own |
| `average of wins(corran, next(3))` | its wins in its next three games of the table alone |
| `average of wins(corran, left)` | its wins in all the games of the table it has left. `wins(corran)` is over the whole table, with those it has won already |
| `chance of beats(corran, dunmere) and beats(alder-bay, next)` | its next game against a team, and a team's next game. `beats(corran, dunmere, 2026-11-07)` is theirs on a day. After the table, a listed game is asked of by its name, and a team's next is the next of those |
| `stakes of champion(corran) top 3` | the games left whose results say most about a chance |
| `path to champion(corran) at 60%` | [results that would bring it there](takes.md), put in |
| `distribution of games(corran, final)` | how many games it plays in a round, with 0 where it is not in it |
| `chance of count(beats(corran, game-07-2), champion(dunmere), playoffs(alder-bay)) >= 2` | how many of some things happen |
| `past share of home_win where lead("4Q 02:00") between -3 and 3 by season` | how often, in games that are over |
| `past average of final_margin where not overtime` | a mean over past games |
| `rate of pts(corran-1) - pts(corran-2)` | one player's rate less another's |
| `rate of together(corran-1, corran-2)` | the score in a whole game's time with both on the floor |

These can follow:

| Words | Meaning |
|---|---|
| `given beats(corran, game-07-2)` | only the simulated seasons in which that happens |
| `if game-07-2 = corran, cancel(game-08-1)` | the season changed and played again, set beside the season as it is |
| `for each team`, then `team` as a name | one row for each team |
| `for each player of corran`, then `player` | one row for each player |
| `top 5` | the largest five |
| `where …`, `by …` | which past games, and in what groups |

Conditions are joined by `and`, `or`, `not` and parentheses, and numbers by `+`, `-` and `*`. A minus sign between two names needs spaces, since names can have hyphens. A name with a space or an unusual character goes in quotes.

After `if` a game can go to a team, end in a `draw` or have a score such as `90-101`, the home side first. `out(player, team, 3)`, `move(game, "2026-12-01T20:00:00Z")`, `cancel(game)`, `withdraw(team)` and `scenario("name")` are the other changes.

## Joined questions

Anything that can be asked of a season to come can be joined to anything else of it, since every part is read from the same simulated seasons. Nothing is multiplied together. Beside its figure and error, each answer has:

| Field | What it says |
|---|---|
| `basis` | the one simulation it is read from, by its ID, with the season, the provider, the seed, the draws and what they assume |
| `reasoning` | `probability` or `average`; `joint` where things are asked together; `conditional` where something is given; `intervention` where something is put in |
| `status`, `why` | `supported`, or `conditional` on what was put in |
| `support` | how many seasons answer it, in how many of them it happens, and whether that is enough to read it by. Fewer than 100 is `thin`. With something given, its own chance and the number of seasons that have it |
| `without` | with something given: the answer without it, and how far it moves the answer, with the error of that difference taken season by season |
| `joint` | of things asked together: each one alone, what they would come to were they unrelated, and how far from that they are, with its error |
| `reads` | which games `next`, `left` and a pair of teams were read as, which of them are under way, and how many games the two have left |
| `counts` | of a total over the whole table: how much of it there is so far, and how many games are left |

A difference is `clear` where it is more than three times its error.

The figures of a player are estimated apart. They are no part of the simulated seasons, so nothing here gives a joint or conditional chance of the two, and a question that joins them is refused.

## In plain words

A text that is not in the language is read as a sentence, where it is one of a few forms. The answer then gives the question it was read as.

| Sentence | Read as |
|---|---|
| `P(Boston wins championship \| Boston finishes first)` | `chance of champion(BOS) given seed(BOS) = 1` |
| `P(Lakers beat Denver AND Dallas beats Chicago)` | `chance of beats(LAL, DEN) and beats(DAL, CHI)` |
| `P(Cleveland reaches conference finals \| Cleveland loses its next three games)` | `chance of reaches(CLE, conference_finals) given losses(CLE, next(3)) = 3` |
| `Expected wins for Memphis over the next 10 games` | `average of wins(MEM, next(10))` |
| `Which three remaining games most affect San Antonio's championship probability?` | `stakes of champion(SAS) top 3` |
| `How many games will Memphis win?` | `average of wins(MEM)` |
| `How many more games will Memphis win?` | `average of wins(MEM, left)` |
| `Will Memphis win at least 3 more games?` | `chance of wins(MEM, left) >= 3` |
| `How likely is Denver to win the championship?` | `chance of champion(DEN)` |
| `Which team is most likely to finish last?` | `chance of seed(team) = 15 for each team top 3` |
| `Where will Memphis finish?` | `distribution of seed(MEM)` |
| `Will Boston and Denver meet in the finals?` | `chance of meets(BOS, DEN, finals)` |
| `Will Boston win more games than Denver?` | `chance of wins(BOS) > wins(DEN)` |
| `How often does the home team win?` | `past share of home_win` |
| `How often does a team that trails at halftime come back to win?` | `past share of came_back(halftime)` |

A sentence about past games is one of the few in `PAST` of `phrases.py`. It tells how often a thing happened, and forecasts nothing.

"More" is of games still to come, one under way among them, and of the table alone: a round of the playoffs is asked of with `games_won`. Once the table is over, "how many more" is refused and says so. So is "how many more by 31 January", since a count by a day has those so far in it.

A sentence is never guessed at. One that could be read two ways is refused, and told what to say instead: "Los Angeles" is two teams, "wins 50 games" may be at least or exactly, and "if" may be learning that a thing happened or making it happen. A title or place the engine does not hold, such as a division's, is refused too. Parts in the language can stand in a sentence, as in `P(champion(BOS) | Boston finishes first)`.

`compose` in `phrases.py` puts a question together from a team, a target, a time and what is given. The Ask page does the same with a form.

A chance that somebody thinks is another can be [worked back from](beliefs.md), to what would have to be true.

## Of a published prediction

A chance or an average can be asked of [two times at once](insight.md#then-and-now), to say how far it moved. Both views answer the same question from the same seasons, or say which part of it they do not take. With a [watch](published.md) opened, any question can be asked of one prediction it published, from that prediction's own simulated seasons: see [What was published](published.md#asked-anything). What there is to ask, with each question written out, is listed under [Predictions](predictions.md).

## Rules it keeps

- **The answer is the engine's.** The same question asked in Python gives the same number, and the answer names its simulation, season and provider.
- **One question, one ID.** Spacing, a name or its ID, and which side of a comparison comes first make no difference. Every question can be written out in one settled way, and reads back as the same question. It has a JSON form too.
- **One game has one chance.** `chance of beats(corran, dunmere)`, alone, is the chance that game is played with in every simulated season, and not a count of them: `how` is `direct`, its error is 0, and the count is beside it as `sampled`. Given something, asked together with something, or with something put in, it is counted over the seasons (`how` is `sampled`). So is a game of a later round. Where strengths are drawn anew for each season, the chance is over all the strengths there may be, if the provider gives it, as [the forecast of the NBA](seasons.md#keeping-the-doubt-about-each-team) does: that is `direct` too, and its support says so. Where no provider gives it, it is counted. Each way the game can end is told so: a side wins it, does not, or neither does, and the three come to one. Asked [then and now](insight.md), both chances are the direct ones and so is how far apart they are. Where seasons are weighed one against another, as in [a belief](beliefs.md) or [between two people](between.md), every figure is a count of the seasons, so that two of them can be set against each other. There the direct chance is beside it as `direct`.
- **Types are checked.** `chance of wins(corran)` is refused, because wins is a number and a chance is of something that happens.
- **A mistake is shown at its place,** with the nearest names that exist.
- **`given` and `if` stay apart.** The first is learning that something happened. The second is making it happen. Where strengths are uncertain the two differ. With both, the condition is asked of the season as it is and again of the changed one.
- **What was learned is kept.** A season that was already given something stays so when a change is put in. Where the change takes away the game it was about, the question is refused.
- **What cannot be answered says why.** A condition that no simulated season meets is not called impossible.
- **A day is the competition's own.** `wins(team, day)` counts its wins so far and those of its games still to come that start on or before that day where the competition plays. That is New York for the NBA, so a game at 01:00 UTC is counted on the day before. A day before the cutoff's own is refused, since what had happened by then is on record. So is a day where one of the team's games has no start time, since nobody can say whether it is played by then. `losses`, `draws` and `points` take a day the same way.
- **A round's games include those played already.** `games(team, round)` and `games_won(team, round)` count every game of its tie in that round, as each season plays it out, with 0 where it does not reach it or has a bye. A walkover, or a match against a player who withdrew, counts as one match won.
- **What happens can also be asked of [what it would take](takes.md):** the results of the games left that bring its chance up to a level.
- **`count` takes each thing once.** In any order, two or more things that happen or not. The order makes no difference to the question's ID. One thing said in two ways is refused: `beats(corran, next)` and `beats(corran, game-11-1)` where that is its next game, one side winning and the other losing, more than 3 and at least 4. Two things that are told apart, and yet happen in the very same simulated seasons, are counted as two with a note that they may be one.
- **Nothing sent with a question is let go.** A written question takes no `team`, `time` or `given` beside it in the application. It is refused, with the name of what was sent and how to write it into the question.

## In code

```python
from statseye.engine.season.ask import ask, demo

world = demo(draws=20_000)
answer = ask(world, "average of wins(team) for each team if game-07-2 = corran top 3")
answer.rows, answer.question.id, answer.to_dict()
```

`World(future=…, history=…, book=…, workspace=…)` takes any of the four. A question about a part that is missing is refused.

Each of the newer words is a part of the engine first, and the tests hold the two to the same number:

```python
corran = future.team("corran")
corran.wins_by("2026-11-12"), corran.losses_by("2026-11-12"), corran.points_by("2026-11-12")
corran.wins_next(3), corran.wins_left(), corran.losses_left()
corran.games_in("final"), corran.games_won_in("final")
future.count(corran.champion, future.wins_fixture("game-07-2", "corran"))
```

## An example

The NBA season of 2025–26 as known on 15 January 2026 at 17:00 UTC, with 4,000 seasons and seed 42, rebuilt after the season from the archive. Denver were 28–13. Of their games left, 14 were played by 15 February. All of it is by [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team), which the application tells with `--exact`.

| Question | Answer |
|---|---|
| `average of wins(DEN, 2026-02-15)` | 35.99 (95% 35.94 to 36.05) |
| `spread of wins(DEN, 2026-02-15) at 10%, 50%, 90%` | 34, 36, 38 |
| `chance of wins(DEN, 2026-02-15) >= 36` | 61.1% (95% 59.5% to 62.6%) |
| `chance of count(playoffs(DEN), playoffs(LAL), playoffs(PHX), playoffs(GSW)) >= 3` | 94.3% (95% 93.5% to 95.0%) |
| `distribution of games(OKC, finals)` | 0 45.2%, 4 10.8%, 5 16.8%, 6 15.0%, 7 12.3% |
| `chance of games(OKC, finals) = 7 given reaches(OKC, finals)` | 22.4% (95% 20.7% to 24.2%), of 2,193 seasons |

Its rounds are `play_in`, `first_round`, `conference_semifinals`, `conference_finals` and `finals`, so the last two rows are of Oklahoma City in the NBA Finals. The first question took 8.1 to 8.8 seconds, which is the time to make the seasons. Each one after it took 0.01 seconds.

The [questions of the section above](#in-plain-words) were asked of the same season, as known then, with 20,000 seasons:

| Question | Answer | What it rests on |
|---|---|---|
| `P(Denver wins the championship \| Denver finishes first)` | 15.2% (95% 11.6% to 19.7%) | Denver finish first in 302 seasons, and win in 46 of those: `thin`. Without it 1.7% |
| `P(Lakers win their next game and Dallas wins its next game)` | 27.4% (95% 26.8% to 28.0%) | alone 43.6% and 62.3%, and 27.2% were they unrelated. The difference is not clear |
| `P(Cleveland reaches the conference finals \| Cleveland loses its next three games)` | 12.2% (95% 11.2% to 13.2%) | 4,146 seasons. Without it 21.1%, so it moves it by −8.9 points, error 0.5 |
| `P(Oklahoma City wins the finals and Denver reaches the conference finals)` | 3.2% (95% 2.9% to 3.4%) | alone 35.9% and 11.2%, and 4.0% were they unrelated. They are of one conference, and together come about less often, by 0.9 points, error 0.1 |
| `Expected wins for Memphis over the next 10 games` | 4.90 (95% 4.87 to 4.92) | 20,000 seasons |

The six took 1.3 seconds together, season and all.

## What is not claimed

The language adds no knowledge. A conditional chance is what to expect on learning a thing, in this simulation, and no measure of what it causes. The words for what is enough are by sampling alone: they say nothing of whether the provider's chances are right. A record by a day counts each game on its day as listed at the cutoff, or as a scenario moves it. A game postponed after the cutoff is still counted on its listed day. Chances rest on the provider given, and figures of past games and players describe them and forecast nothing. With `top` and `for each`, whoever comes first is partly the luckiest.
