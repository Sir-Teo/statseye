# The doubt, or the other way of playing a game (v3.1, in development)

[What v3.0 showed](dynamics-development.md) · [Its plan](dynamics.md) · [How far ahead it sees](reach.md) · [Decision record](../research/decisions.md#december-21-2026--the-freeze-is-narrowed-to-e1) · [The code](../src/statseye/engine/season/matched.py) · [Tests](../tests/test_engine_season_matched.py)

**The doubt made it better, and the margin did not.** [What came of it](#what-came-of-it) is at the end. Everything before that is the plan, as it was committed in `1a1d8a1` before anything was counted, with one correction marked where it stands. The seasons were all looked at before, so it is development and no test.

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

## What came of it

Counted once, on December 21, 2026, by commit `61102a0`: 2,760 ranges, 4,000 seasons drawn at each of 92 moments. Every range that was counted before came out again.

**The doubt helped. Of the margin it cannot be told.**

| | Score | Said to hold | Held | Width |
|---|---|---|---|---|
| `frozen`: possessions, strengths as rated | 2.605 | 87% | 67% | 6.8 |
| `drawn`: possessions, strengths drawn | 2.479 | 85% | 81% | 10.2 |
| `margin`: a margin, strengths as rated | 2.607 | 87% | 66% | 6.7 |
| `doubt`: a margin, strengths drawn | 2.456 | 85% | 85% | 11.0 |
| `apart`: the doubt in each game by itself | 2.596 | 87% | 67% | 6.7 |

What each change did, in games. Above nothing is nearer:

| | 2022–23 | 2023–24 | 2024–25 | 2025–26 | Mean | If the seasons were a sample, 95% |
|---|---|---|---|---|---|---|
| **doubt, by margin** | +0.154 | +0.127 | +0.171 | +0.149 | **+0.150** | +0.122 to +0.179 |
| **doubt, by possessions** | +0.121 | +0.107 | +0.150 | +0.126 | **+0.126** | +0.097 to +0.155 |
| margin, strengths as rated | −0.071 | −0.007 | +0.017 | +0.053 | −0.002 | −0.085 to +0.081 |
| margin, strengths drawn | −0.038 | +0.013 | +0.038 | +0.075 | +0.022 | −0.053 to +0.097 |
| both at once | +0.083 | +0.120 | +0.188 | +0.201 | +0.148 | +0.059 to +0.237 |

Over both orders of making the two changes, the doubt has 0.138 of the 0.148 and the margin 0.010. The seeds 43, 44 and 45 give the same verdicts, and no effect moves by more than 0.002.

### How to read it

- **It is that a team's games share one doubt.** This was told beside the verdict and is no verdict itself. Of the 0.150 the doubt gives by margin, 0.140 comes from there. Making each game a little less sure, and playing it by itself, gives 0.010 and leaves the ranges as they were: they hold 67%. If a team is better than its rating, it is so in all its games. That cannot be put into a list of chances for single games.
- **It works with the frozen forecast's own games.** `drawn` keeps the possessions and has most of the gain. Its ranges hold 81% and say 85%.
- **It matters far from the end.** With 41 to 60 games left the ranges held 58% as they are, 76% with the doubt by possessions and 81% by margin. With ten or fewer left all five are alike.
- **What I expected was half wrong.** I wrote that the margin without the doubt would do worse than the frozen forecast. It does as well, 2.607 beside 2.605: nearer in two seasons and further off in two.
- **It is larger where games were not listed yet.** There the doubt gives 0.35 by margin and 0.32 by possessions. Where every game was listed it gives 0.106 and 0.085, and is above nothing in all four seasons.

### Checked by other code

The four main ways were worked out again by a script that uses none of `matched.py`: a rating filter written anew, exact sums in place of drawn seasons where strengths are as rated, another random generator, and another way to add up the score. The wins at the end were read from the raw game logs, and all 2,760 agree. It gives +0.152 and +0.128 for the doubt, and −0.002 and +0.022 for the margin. No season's score differs by more than 0.007. Two things it did share: the schedule was read through the same clock, and the chance of a game by possessions came from the same model. A fault in either would not show here. `apart` was not worked out again.

### What it does not show

- **That it holds in a season nobody has looked at, or in another sport.** The plan says so, and nothing here changes it.
- **That the margin makes no difference.** The rule was known to be weak for it.
- **That 85% is right by more than luck.** The ranges with doubt by margin held 82% to 89% from season to season.
- **That the doubt is of the right size.** It is what the rating filter takes it to be, and no other was tried.

### What is decided

Nothing is changed, and no page tells another forecast. By the plan, a strength with its doubt is the ground to build on in other sports, where it is still to be shown. [There is a plan for that](unseen.md).
