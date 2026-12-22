# W592 · A second climb, and a second lock

December 21, 2026. Written after the W591 sealed games were scored and before any candidate here was scored. Not committed or pushed, so nothing outside this checkout proves the order.

W591's sealed games are spent. They choose nothing here, and are not scored again to compare candidates.

## Candidates

All are tuned on the W591 development games, with the W591 objective. The current game's price is still never an input.

1. **Passing form.** Each side gets a second part that fades with a half-life in days, beside its lasting strength. A past closing line holds both: a short injury should not mark a team for months.
2. **Tennis condition.** Minutes played in the last days, and whether the last match ended in a retirement.
3. **Totals.** The same filter over the sum of the two scores. It adds a forecast of the total in any sport that has scores, and in soccer it can move the chance of a draw from game to game.
4. **Averaging** a few filters whose settings are near the best, if one alone is not as good.

A candidate is kept for a sport only where it improves the development objective by at least 0.0002. That is a rule against clutter, not a test.

## Fresh games

No W591 or W592 candidate has been scored on these. In W591 they only warmed a filter up or were not loaded at all.

| Sport | Fresh games | Warm-up |
|---|---|---|
| NBA | 2022–23 regular season | 2021–22 |
| NFL | 2012–14 regular seasons, and all playoffs of 2001–25 | from 1999 |
| Soccer | 2020–21 in Germany, England, France, Italy and Spain | 2019–20 |
| Tennis | ATP and WTA, April to June 2025 | from January 2025 |

Earlier studies in this project scored other models on some of them, and settings tuned on later seasons are used on earlier ones. They are held out and are not a forecast of the future.

## Endpoint

One primary comparison: mean log loss of the new model less the W591 frozen model, each sport counted equally, over all fresh games. The 95% interval is from 4,000 resamples of whole weeks within league and season. A gain is claimed only if it is wholly below zero. Each sport is also reported with an interval adjusted for four, beside W21 adaptive and the closing price, whether better or worse. One command scores them, once.

## Added on December 21, during development and before the freeze

Fresh games are still unscored. What was left between the model and the closing price was measured on development games ([residual.py](residual.py)), and these candidates came from it.

5. **Little-known tennis players.** A strength shared by a country's players, how often each has played in the last 90 days, whether they have fewer than five known matches, and playing at home.
6. **NFL starters.** A quarterback who did not start the team's last game, a coach's first 16 games, and a week off.
7. **Record.** A side's share of games won this season and how its last game went, in the NBA and soccer.
8. **Opening lines of past matches**, as another measurement, in soccer and tennis. The current match's opening line is not read.
9. The NBA rotation tracker's own settings.

A search from the frozen settings with nothing added is run beside each, and the gain is counted from that.

## Chosen, before the freeze

Gains are in the development objective, less an equal search with nothing added.

| Sport | Taken | Gain | Tried and not taken |
|---|---|---:|---|
| Tennis | Country strength, recent matches, few matches, last match given up (`atp-lean`) | .0014 | Passing form, home soil and hours played, opening lines |
| NFL | Starter, coach and week off (`nfl-starters`) | .0005 | Passing form, rest alone |
| NBA | Rotation memory .16, half-life 600 minutes, prior 450, and record (`nba-rotation`) | .0003 | Passing form, record alone |
| Soccer | Nothing. The W591 settings stay | 0 | Passing form, rest, record, opening lines, draws from totals |

Averaging sixteen filters gained at most .0001 anywhere and is not taken. Soccer adds a difference of exactly zero to the primary comparison. Totals are reported beside their closing line on the fresh soccer and NFL games, with no claim attached.
