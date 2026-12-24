# NBA season ranges with the doubt kept

December 24, 2026 · [Plan](plan.md) · [Results](results.json) · [Code](evaluate.py) · [Decision](../decisions.md)

**The option passed all three parts of its rule. This is development and confirms nothing:** the four seasons were looked at before, and the option was tried because of what they showed. The plan and the code were pushed at `2a1f6a5` before the count, which was made once: 2,760 ranges of how many games a team wins, at 92 moments of the NBA seasons 2023 to 2026.

| How the season is played out | Score, in games | Ranges state | Ranges held | Width |
|---|---:|---:|---:|---:|
| **frozen**: what the app told then | 2.605 | 87% | 67% | 6.8 |
| **doubted**: the option | **2.479** | 85% | **81%** | 10.2 |
| margin: no doubt, a normal margin | 2.607 | 87% | 66% | 6.7 |
| margin and doubt | 2.456 | 85% | 85% | 11.0 |

The score is how far a spread of wins was from what came: lower is nearer. Each season counts once.

## The rule

| | Asked for | Came |
|---|---|---|
| Nearer than frozen | in each of four seasons | in 4 of 4 |
| Held beside stated | within 5 points | 81.4% beside 85.5%, 4.1 apart |
| Log loss of single games | no more than .001 worse | .0007 worse, .6172 beside .6165 |

The earlier count is reproduced: frozen .0003 below it, margin and doubt .0004 above.

## Each season

| Season | Score, frozen | Score, doubted | Held, frozen | Held, doubted |
|---|---:|---:|---:|---:|
| 2023 | 2.424 | 2.303 | 70% | 86% |
| 2024 | 2.484 | 2.377 | 69% | 84% |
| 2025 | 2.784 | 2.634 | 65% | 79% |
| 2026 | 2.727 | 2.601 | 63% | 76% |

## By how many listed games were left

| Games left | Ranges | Held, frozen | Held, doubted | Doubted states |
|---|---:|---:|---:|---:|
| 61 or more | 452 | 52% | 80% | 83% |
| 41 to 60 | 789 | 58% | 76% | 83% |
| 21 to 40 | 792 | 66% | 79% | 85% |
| 11 to 20 | 358 | 81% | 87% | 87% |
| 1 to 10 | 369 | 94% | 95% | 94% |

## What it shows, and what it does not

- **It is the doubt that helps, and not the other way of playing a game.** An earlier count had changed both at once. A normal margin without the doubt is as far off as the frozen forecast (2.607 beside 2.605).
- **The ranges are still somewhat too narrow.** They held 79% in 2025 and 76% in 2026, where they stated 85%. The earlier the season, the more so.
- **Playing by margins with the doubt was a little nearer still** (2.456). It was not a candidate, and the app's pages need possessions.
- **The title is told no better.** Its log loss was 2.004 beside 1.967, worse in two seasons and better in two. Four champions decide nothing.
- **Single games are told a hair worse** (.0007), as chances move a little toward even. With under 20 games left there is no gain in the ranges' score.
- **Games nobody had listed yet:** 472 ranges are of teams with such games. Without them it is also nearer in each of the four seasons, 2.140 beside 2.227 over all those ranges.
- Four seasons are four, and teams of one season share its games, so no error is given. A season nobody has looked at was not asked, and 2026–27 was not read.

After this count the owner [made the option the default](../decisions.md) for the NBA seasons of the app. It is `places.unsure` in code. The frozen forecast is `places.learned`, and `--exact` tells it.
