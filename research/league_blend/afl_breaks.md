# Time between games in Australian football

## Decision rule

Use the [AFL benchmark](afl.md) against v22 with automatic draws and
promotion off. Develop on 2008–17, fix the rule, then score 2018–24
with season restarts and with history from 2008. Require lower
game-weighted half Brier and natural log loss and no loss of correct
picks under each history. Split credit for tied favorites. Keep Quick,
Adaptive, draw probabilities, learning, first appearances and other
sports unchanged. Start after at least two earlier results including a
win. Predict each whole date before learning any results from it.

The [earlier break trial](strength.md) used a fixed shift of 0.25 for
12–18 days against 5–9. It raised both evaluation log losses. The
current comparison includes shorter breaks and varies the shift by
elapsed time. Report games inside and outside that earlier rule
separately. These historical seasons have been used before. Keep the
rule fixed regardless of the results.

## Calculation

Use days since each team's last result in this season. Skip the
adjustment if either date is missing or more than 18 days earlier.
For each team count the days beyond eight, up to five extra days.
Add 0.025 times the away count minus the home count to the home team's
log odds of winning conditional on a decisive result. A team returning
after 13–18 days against a team last seen seven days ago receives the
maximum penalty of 0.125. Elapsed time alone cannot distinguish byes,
postponements and missing results.

## Development

Among 125 decisive games with one team last seen 12–18 days earlier
and the other less than 12 days earlier in the same season, the team
on the longer break won 46 (36.8%). Its mean predicted chance given a
decisive result was 46.7% with restarts and 45.6% with continuous
history. The narrower 5–9 day comparison from the earlier study
covered 115 games, including any draws.

We compared short weeks, longer gaps, the timing of the last four
matches and whether the previous game was close or away. We varied
the break threshold and penalty. A gradual penalty after eight days
lowered both probability losses in eight of ten development seasons
under each history and gained picks overall. Selection on these
seasons can exaggerate the benefit.

| History | Games | Affected | Half Brier, v22 → trial | Log loss, v22 → trial | Correct picks gained |
| --- | ---: | ---: | ---: | ---: | ---: |
| Restart | 1,875 | 325 | 0.203266 → 0.202915 | 0.627480 → 0.626568 | +1 |
| Continuous | 1,900 | 325 | 0.196234 → 0.195917 | 0.607175 → 0.606308 | +5 |

## Evaluation

**Keep the current Australian football forecast.** The trial gained
one correct pick under each history but raised log loss in both.
Half Brier rose with restarts and fell with continuous history. The
two histories cover many of the same games.

| History | Games | Half Brier, v22 → trial | Log loss, v22 → trial | Picks changed | Correct picks, v22 → trial |
| --- | ---: | ---: | ---: | ---: | ---: |
| Restart | 1,345 | 0.216761 → 0.216781 | 0.657018 → 0.657209 | 9 | 872 → 873 |
| Continuous | 1,359 | 0.211550 → 0.211518 | 0.643699 → 0.643708 | 5 | 901 → 902 |

Half Brier fell in five of seven seasons with restarts and six with
continuous history. Log loss fell in three and four seasons respectively.
The largest increase in both losses came in 2019 under each history.
Resampling seven whole seasons 20,000 times with the forecasts paired
gave middle 95% intervals of −0.000184 to +0.000295 for the half Brier
change with restarts and −0.000245 to +0.000239 with continuous history.
The log loss and correct pick intervals also included zero.

The development pattern for 12–18 days against fewer than 12 disappeared.
Teams on the longer break won 40 of 81 decisive games (49.4%). The
unchanged model expected 48.8% with restarts and 49.3% with continuous
history. In this sample, there was little average overconfidence to
correct.

### Which games changed the result?

Of the 276 affected games, 74 met the [previous break criteria](strength.md).
In those games the gradual penalty reduced both losses relative to v22.
For games outside the previous criteria, both losses fell in the 210
affected development games and rose in the 202 affected evaluation games.
The increase erased the log loss gains in both histories. This split
does not establish that a smaller adjustment restricted to the original
74 games would generalize.

| History | Break criteria | Games | Change in half Brier | Change in log loss | Correct picks gained |
| --- | --- | ---: | ---: | ---: | ---: |
| Restart | Previous | 74 | −0.001347 | −0.000564 | 0 |
| Restart | Additional | 202 | +0.000633 | +0.001484 | +1 |
| Continuous | Previous | 74 | −0.001104 | −0.001210 | +1 |
| Continuous | Additional | 202 | +0.000191 | +0.000503 | 0 |

## Reproduce

Use the [local AFL inputs](sports.md#reproduce). The [paired replay](afl_breaks.py)
fits both forecasts independently. It checks the original counts and
scores against the [earlier AFL comparison](rare_draws.csv), then
verifies the [season and break results](afl_breaks.csv). The intervening
tennis and soccer changes left the AFL baseline unchanged.

```sh
python -m research.league_blend.afl_breaks --development
python -m research.league_blend.afl_breaks --check
```
