# The doubt, or the other way of playing a game (v3.1, in development)

[What v3.0 showed](dynamics-development.md) · [Its plan](dynamics.md) · [How far ahead it sees](reach.md) · [Decision record](../research/decisions.md#december-21-2026--the-freeze-is-narrowed-to-e1) · [The code](../src/statseye/engine/season/matched.py) · [Tests](../tests/test_engine_season_matched.py)

**This page is the plan. It is committed before anything is counted.** What comes of it is added below, under a heading of its own, with the commit of this plan. The seasons were all looked at before, so it is development and no test.

## The question

v3.0 found a forecast with doubt about each team nearer than the frozen one in four seasons of four: 2.456 games off against 2.605. Its ranges held 85% and not 67%. But it had changed two things at once.

| | The frozen forecast | The one with doubt |
|---|---|---|
| How good a team is | exactly as rated | drawn for each simulated season, from the rating filter's doubt |
| How a game is played | from its possessions | by a margin around the difference of the two strengths |

**Which of the two made it better?** What is to be built on it depends on the answer. If it was the doubt, every sport with a rating can have it. If it was the margin, it was a fault of one model of basketball.

## What is set side by side

| | Strengths as rated | Strengths drawn |
|---|---|---|
| Possessions | `frozen`, counted before | `drawn`, new |
| A margin | `margin`, new | `doubt`, counted before |

All four are of the same ratings, the same schedule and the same luck: each game of each simulated season takes one random number, and all four read it. Nothing is fitted, and no number in any of them is new.

A fifth, `apart`, is told beside them and decides nothing. It puts the doubt into the chance of each game and then plays each game by itself. What `doubt` does better than `apart` comes from all games of a team sharing one doubt.

## What is known already

- The scores of `frozen` and `doubt`, by season. So both changes together are known to have helped. How that divides is not known.
- How the two ways of playing differ, which needs no result. Possessions make a margin spread by 15.8 points where the rating filter takes 13. So the frozen forecast is less sure of one game than the margin is, by up to 4.5 points in a hundred. v3.0 did not say so.
- One moment of 2025–26 was run to see that the two old ways come out again. Its scores were not looked at.

**What I expect**, written down so that it can be seen to be wrong: the doubt helped. The margin without it does worse than the frozen forecast, since it is surer of each game and so has narrower ranges still.

## What is counted

The same 2,760 ranges of how many games a team wins, at the same 92 moments, that v3.0 counted. The measure is the same ranked score in games, lower being nearer. The ranges of a season are averaged, and then each season counts once.

Four comparisons, and no other is called a result:

| | What is compared |
|---|---|
| doubt, by margin | `margin` less `doubt` |
| doubt, by possessions | `frozen` less `drawn` |
| margin, strengths as rated | `frozen` less `margin` |
| margin, strengths drawn | `drawn` less `doubt` |

**The rule.** The doubt *helped* if both of its comparisons are above nothing in every one of the four seasons. It *hurt* if both are below nothing in every one. Anything else *cannot be told*. The same goes for the margin.

**The luck of drawing.** The result is of 4,000 seasons drawn with seed 42, as before. It is done again with seeds 43, 44 and 45. If any of them gives another verdict, the verdict is that it cannot be told.

Told beside it, and not as results: what each change did in games, with an interval that takes the four seasons as a random sample, which they are not; how the whole gain divides, as the mean over both orders of making the two changes; how often the 80% ranges held; each of these by games left; and the ranges of teams with games nobody had listed yet apart from the others.

**What is left out:** what v3.0 left out, and nothing else. A moment at which one way is refused stops the count.

**When it is refused.** `frozen` has to give again what the kept replays say of every range, and `doubt` what v3.0 kept, to a billionth. `margin` is also played by the simulator itself at every moment and has to agree. If one range differs, nothing is counted.

> **One correction after the plan was committed as `1a1d8a1`, and before anything was counted.** The first run was refused: `doubt` did not come out again for one range, Orlando's on February 12, 2023. The simulated seasons were the same. The chances had been added up in another order, so they differed in the last bit, and that range came to nine tenths exactly, where the last bit says whether it ends at 39 wins or 40. They are now added up as the simulator does, and `margin` has to agree with it to that bit. The run told no score. Nothing else of the plan or the rule was changed.

## Can this rule tell?

It was tried on invented studies whose answer is known, before any real season: 60 studies of four seasons in each of four worlds, with 30 teams, 82 games each and 23 moments.

| The world | The doubt: right, not told, wrong | The margin: right, not told, wrong |
|---|---|---|
| Strengths are learned from results, margins spread by 13 | 100%, 0%, 0% | 0%, 98%, 2% |
| Strengths are learned from results, margins spread by 15.8 | 100%, 0%, 0% | 62%, 38%, 0% |
| Strengths are told outright and still doubted, 13 | 93%, 7%, 0% | 32%, 68%, 0% |
| Strengths are told outright and still doubted, 15.8 | 70%, 30%, 0% | 40%, 60%, 0% |

So the rule can tell of the doubt. **It is weak for the margin**: where strengths are learned and the margin is right, it all but never says so, since a surer game and a missing doubt pull against each other. "Cannot be told" of the margin will say little.

```bash
python -m statseye.engine.season.matched --worlds 60
python -m statseye.engine.season.matched --nba 2023 2024 2025 2026 \
    --plays .data/realtime/plays .archives/nba-plays-2025-26 \
    --from .archives/replays-v2.51 --code cdc6ebd2038c \
    --known .archives/dynamics-v3.0 --into .archives/matched-v3.1
```

## What follows from it

| The verdict | What it would mean |
|---|---|
| The doubt helped | A strength with its doubt is the ground to build on in other sports. It is still to be shown there, on seasons nobody has looked at |
| It hurt, or cannot be told | It is no ground to build on yet, and v3.0's gain is not to be told as one of doubt |

Whatever it is, no forecast that anybody sees is changed by it.

## What will not be claimed

- That it holds in a season nobody has looked at.
- That four seasons are many, or that the ranges of one season are trials of their own.
- Anything of who wins a game, the playoffs or the title, of another sport, or of prices.
- That these are the only things that differ between a possession and a margin. A margin is normal here, and possessions make one that is nearly so.
