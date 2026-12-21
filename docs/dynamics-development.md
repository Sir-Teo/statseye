# Strengths that move: what past seasons show (development)

[The plan](dynamics.md) · [Which questions it answers reliably](trust.md) · [How far ahead it sees](reach.md) · [The code](../src/statseye/engine/season/dynamics.py) · [Tests](../tests/test_engine_season_dynamics.py)

**Development, and no test.** These four seasons were looked at before [the plan](dynamics.md) was written, and the plan was written because of what they showed. No forecast that a view tells is changed by anything here.

The plan and the code that counts were committed as `d120abd` before this was counted. It was counted once, by that code (`63555695ba52`), with 4,000 simulated seasons and seed 42 at each of 23 moments of each season: 2,760 ranges of how many games a team wins, the same ones [the frozen forecast was counted on](trust.md).

```bash
python -m statseye.engine.season dynamics --nba 2023 2024 2025 2026 \
    --plays .data/realtime/plays .archives/nba-plays-2025-26 \
    --from .archives/replays-v2.51 --code cdc6ebd2038c --into .archives/dynamics-v3.0
```

## What it comes to

| | Ranges | Score | Said to hold | Held | Width | Nearer than frozen in |
|---|---|---|---|---|---|---|
| frozen: the forecast as it is: every strength exactly as rated, and staying there | 2,760 | 2.605 | 87% | 67% | 6.8 |  |
| doubt: each season draws the strengths from what is known of them, and they stay there | 2,760 | 2.456 | 85% | 85% | 11.0 | 4 of 4 seasons |
| moving: they are drawn, and move at the pace the rating filter itself reckons with | 2,760 | 2.472 | 85% | 89% | 13.0 | 4 of 4 seasons |
| learned: they are drawn, and move at the pace that did best in the other seasons | 2,760 | 2.457 | 85% | 86% | 11.5 | 4 of 4 seasons |

Each season counts once. The score is how far a spread of wins was from what came, in games: lower is nearer.

## Each season

| Season | Way | Score | Said | Held | Width |
|---|---|---|---|---|---|
| 2023 | frozen | 2.424 | 86% | 70% | 6.9 |
| 2023 | doubt | 2.341 | 85% | 89% | 11.4 |
| 2023 | moving | 2.359 | 85% | 93% | 13.5 |
| 2023 | learned (pace 0.5, chosen by the others) | 2.341 | 85% | 90% | 12.0 |
| 2024 | frozen | 2.484 | 87% | 69% | 6.8 |
| 2024 | doubt | 2.364 | 85% | 87% | 10.9 |
| 2024 | moving | 2.386 | 85% | 91% | 12.9 |
| 2024 | learned (pace 0.5, chosen by the others) | 2.364 | 85% | 88% | 11.5 |
| 2025 | frozen | 2.784 | 86% | 65% | 6.8 |
| 2025 | doubt | 2.596 | 85% | 82% | 10.9 |
| 2025 | moving | 2.599 | 85% | 87% | 12.9 |
| 2025 | learned (pace 0, chosen by the others) | 2.596 | 85% | 82% | 10.9 |
| 2026 | frozen | 2.727 | 87% | 63% | 6.8 |
| 2026 | doubt | 2.525 | 85% | 82% | 10.8 |
| 2026 | moving | 2.543 | 85% | 85% | 12.7 |
| 2026 | learned (pace 0.5, chosen by the others) | 2.526 | 85% | 83% | 11.4 |

## Each pace, in each season

| Season | pace 0 | pace 0.5 | pace 1 | pace 1.5 | pace 2 | pace 2.5 |
|---|---|---|---|---|---|---|
| 2023 | 2.341, held 89% | 2.341, held 90% | 2.359, held 93% | 2.405, held 95% | 2.465, held 96% | 2.529, held 97% |
| 2024 | 2.364, held 87% | 2.364, held 88% | 2.386, held 91% | 2.436, held 93% | 2.505, held 95% | 2.580, held 97% |
| 2025 | 2.596, held 82% | 2.593, held 84% | 2.599, held 87% | 2.633, held 91% | 2.689, held 93% | 2.753, held 94% |
| 2026 | 2.525, held 82% | 2.526, held 83% | 2.543, held 85% | 2.589, held 89% | 2.657, held 92% | 2.736, held 93% |

## By how many games were left

| Games left | Way | Ranges | Said | Held | Width |
|---|---|---|---|---|---|
| 61 or more | frozen | 452 | 84% | 52% | 9.9 |
| 61 or more | doubt | 452 | 82% | 85% | 19.4 |
| 61 or more | moving | 452 | 82% | 94% | 24.2 |
| 41–60 | frozen | 789 | 85% | 58% | 8.6 |
| 41–60 | doubt | 789 | 83% | 81% | 14.4 |
| 41–60 | moving | 789 | 83% | 87% | 17.5 |
| 21–40 | frozen | 792 | 86% | 66% | 6.5 |
| 21–40 | doubt | 792 | 85% | 82% | 9.3 |
| 21–40 | moving | 792 | 84% | 85% | 10.3 |
| 11–20 | frozen | 358 | 88% | 81% | 4.6 |
| 11–20 | doubt | 358 | 87% | 89% | 5.6 |
| 11–20 | moving | 358 | 87% | 89% | 5.8 |
| 1–10 | frozen | 369 | 94% | 94% | 2.2 |
| 1–10 | doubt | 369 | 94% | 95% | 2.4 |
| 1–10 | moving | 369 | 94% | 95% | 2.4 |

## How to read it

**The doubt did it, and the moving did not.**

- Drawing each team's strength from the rating filter's own doubt, with nothing fitted, was nearer than the frozen forecast in each of the four seasons: 2.46 games against 2.60 on average. Its ranges said 85% and held 85%. The frozen forecast's said 87% and held 67%.
- Most of that is far from the end. With 41 to 60 games left the frozen forecast's ranges held 58% and these 81%. With ten or fewer left the two are about the same.
- Letting the strengths move as well made nothing nearer. At the filter's own pace the ranges were wider than they had to be: they said 85% and held 89%, and the score was a little worse than with no moving in every season. Faster was worse still, in every season.
- The pace the other seasons chose was half the filter's in three seasons and none in the fourth. Judged that way, "learned" is the same as "doubt" to the second decimal. So in these seasons one number was learned, and what was learned is that it is near nothing.

So what the plan set out to try is not what helped. What helped was in the engine before this, unused by the NBA forecast: `Strengths` with an error.

## What is not claimed

- **That any of it holds in a season nobody has looked at.** That is the test [the plan](dynamics.md) describes, on games of 2026–27 that start after the plan is published. It is not run.
- **That all of it is the doubt, and none of it the other way of playing a game.** The frozen forecast plays a game by possessions. The three ways here play it by a margin around the difference of two strengths. Both start from the same ratings, but they are two things changed at once. A fourth way, the margin with no doubt, would separate them. It was not in the plan, so it was not counted after looking.
- **That the differences are beyond chance.** Four seasons are four, and the ranges of one season are not separate trials: 30 teams end where they do together. No error is given for a difference, because none that could be given here would be honest. "In 4 of 4 seasons" is a count and not a test.
- **That strengths do not move.** A step that is the same after every game, as likely up as down, is one way of moving. Teams change at trades, injuries and returns. This says only that this way added nothing here.
- Anything about who wins a game, the playoffs, the title, or any other sport. Only wins at the end of the regular season were counted.
- Anything about prices, or about the frozen E1 trial. Neither was touched or read.

## What is decided, and what is not

Nothing is changed. The frozen forecast is the one every page tells, and the words for how reliable it is are still of it.

Three things are open, and none of them is decided here:

1. Whether to publish the plan, so that the season of 2026–27 can test it.
2. Whether a forecast with the doubt in it is offered beside the frozen one. It cannot list the chance of a game the way the pages do now, since its strengths are drawn anew for each simulated season, so it would be more than a switch.
3. Whether the margin with no doubt is counted, to separate the two things above. It would be a new plan.
