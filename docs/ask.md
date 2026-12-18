# Questions in words

[Seasons](seasons.md) · [What it would take](takes.md) · [A workspace for scenarios](workspace.md) · [Who played, and with whom](people.md) · [Questions about past games](unified.md#ask-questions-of-the-past) · [Module](../src/statseye/engine/season/ask.py) · [Tests](../tests/test_engine_season_ask.py)

A small language for asking about a season to come, past games and players. A question is read into a tree, every part is checked for what it is, and then the engine's own code answers it. Nothing typed is run as code.

```bash
python -m statseye.engine.season ask "chance of champion(team) for each team"
```

This asks an invented season, half played, and needs no data. `--names` lists everything that can be asked. `--size league` asks another invented season, `--workspace work` the season of a workspace with its scenarios, and `--nba 2026 --as-of 2026-02-01T17:00:00Z` the local NBA archive. `--json` prints each answer as data.

## The forms

| Question | Answer |
|---|---|
| `chance of champion(corran)` | a probability with its sampling error |
| `average of wins(corran) - wins(dunmere)` | a mean |
| `spread of wins(corran) at 10%, 50%, 90%` | the values at those points |
| `distribution of seed(corran)` | every value and its chance |
| `average of wins(corran, 2026-11-12)` | its wins by the end of that day, the competition's own |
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

## Rules it keeps

- **The answer is the engine's.** The same question asked in Python gives the same number, and the answer names its simulation, season and provider.
- **One question, one ID.** Spacing, a name or its ID, and which side of a comparison comes first make no difference. Every question can be written out in one settled way, and reads back as the same question. It has a JSON form too.
- **Types are checked.** `chance of wins(corran)` is refused, because wins is a number and a chance is of something that happens.
- **A mistake is shown at its place,** with the nearest names that exist.
- **`given` and `if` stay apart.** The first is learning that something happened. The second is making it happen. Where strengths are uncertain the two differ. With both, the condition is asked of the season as it is and again of the changed one.
- **What was learned is kept.** A season that was already given something stays so when a change is put in. Where the change takes away the game it was about, the question is refused.
- **What cannot be answered says why.** A condition that no simulated season meets is not called impossible.
- **A day is the competition's own.** `wins(team, day)` counts its wins so far and those of its games still to come that start on or before that day where the competition plays. That is New York for the NBA, so a game at 01:00 UTC is counted on the day before. A day before the cutoff's own is refused, since what had happened by then is on record. So is a day where one of the team's games has no start time, since nobody can say whether it is played by then. `losses`, `draws` and `points` take a day the same way.
- **A round's games include those played already.** `games(team, round)` and `games_won(team, round)` count every game of its tie in that round, as each season plays it out, with 0 where it does not reach it or goes through without a game.
- **What happens can also be asked of [what it would take](takes.md):** the results of the games left that bring its chance up to a level.
- **`count` takes each thing once.** In any order, two or more things that happen or not. The order makes no difference to the question's ID.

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
corran.games_in("final"), corran.games_won_in("final")
future.count(corran.champion, future.wins_fixture("game-07-2", "corran"))
```

## An example

The NBA season of 2025–26 as known on 15 January 2026 at 17:00 UTC, with 4,000 seasons and seed 42, rebuilt after the season from the archive. Denver were 28–13. Of their games left, 14 were played by 15 February.

| Question | Answer |
|---|---|
| `average of wins(DEN, 2026-02-15)` | 35.99 (95% 35.94 to 36.05) |
| `spread of wins(DEN, 2026-02-15) at 10%, 50%, 90%` | 34, 36, 38 |
| `chance of wins(DEN, 2026-02-15) >= 36` | 61.1% (95% 59.5% to 62.6%) |
| `chance of count(playoffs(DEN), playoffs(LAL), playoffs(PHX), playoffs(GSW)) >= 3` | 94.3% (95% 93.5% to 95.0%) |
| `distribution of games(OKC, finals)` | 0 45.2%, 4 10.8%, 5 16.8%, 6 15.0%, 7 12.3% |
| `chance of games(OKC, finals) = 7 given reaches(OKC, finals)` | 22.4% (95% 20.7% to 24.2%), of 2,193 seasons |

Its rounds are `play_in`, `first_round`, `conference_semifinals`, `conference_finals` and `finals`, so the last two rows are of Oklahoma City in the NBA Finals. The first question took 8.1 to 8.8 seconds, which is the time to make the seasons. Each one after it took 0.01 seconds.

## What is not claimed

The language adds no knowledge. A record by a day counts each game on its day as listed at the cutoff, or as a scenario moves it. A game postponed after the cutoff is still counted on its listed day. Chances rest on the provider given, and figures of past games and players describe them and forecast nothing. With `top` and `for each`, whoever comes first is partly the luckiest.
