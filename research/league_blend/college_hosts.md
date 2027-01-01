# Home games played by earlier college football opponents

## Decision rule

Use the [college football benchmark](football.md) against v50, whose
college forecast dates to [v32](college_home.md). Develop on 2017–23
and freeze one rule for 2024–26 through December 10, 2026 UTC.
Include available postseason games. Keep each Eastern date together
and score after at least two earlier games including a win. Use
automatic draws and no promotion. These seasons have appeared in
earlier historical trials.

Require strictly lower game-weighted half Brier and natural log loss
with season restarts and continuous history from 2017. Track correct
picks with shared credit for tied favorites, the effect by season and
the direction of the change. Keep Quick, Adaptive, draw probability,
learning, other sports, neutral fixtures and each team's first game
of the season unchanged.

## Fixed rule

For each of a team's n earlier games this season, count how many
non-neutral games that opponent has hosted against anyone else this
season, up to the day before the forecast. Include repeat opponents
once per meeting. Divide the sum by n + 2. Subtract the visitor's value
from the host's, multiply by 0.25 and limit the result to ±0.25.
Add it to the final home win log odds conditional on a decisive game.

## Development

College schedules vary in how often teams host. Earlier opponents
that also play at home may represent a stronger schedule than teams
recorded mostly as visitors. We compared venue counts, venue balance,
results, margins, restrictions to particular meetings and different
weights. The count of home games against other teams gave consistent
results across years. We chose a weight that also gained correct
picks with both histories. Selection makes the development gains
optimistic.

| History | Games | Half Brier, v50 → trial | Log loss, v50 → trial | Net correct |
|---|---:|---:|---:|---:|
| Restart | 5,892 | 0.180634 → 0.180382 | 0.537658 → 0.536871 | +4 |
| Continuous | 5,923 | 0.167207 → 0.167071 | 0.499224 → 0.498739 | +1 |

Half Brier fell in six of seven seasons under both histories. Log
loss fell in six seasons with restarts and all seven with continuous
history.

## Results on 2024–26

**Keep v50.** Both losses fell and correct picks increased in each
season with restarts. With continuous history, half Brier rose all
three seasons. The small overall improvement in continuous log loss
came from 2024 alone. All three lost picks came from the partial
2026 season.

| History | Games | Half Brier, v50 → trial | Log loss, v50 → trial | Picks changed | Net correct |
|---|---:|---:|---:|---:|---:|
| Restart | 2,823 | 0.181738 → 0.181439 | 0.541569 → 0.540478 | 47 | +5 |
| Continuous | 2,840 | 0.163304 → 0.163417 | 0.486872 → 0.486831 | 41 | −3 |

In 20,000 paired whole-season resamples, the 95% intervals for the
half Brier change were −0.000406 to −0.000127 with restarts and
+0.000017 to +0.000258 with continuous history. For log loss the
intervals were −0.001592 to −0.000634 and −0.000548 to +0.000278.
The two histories overlap and only three seasons contribute to these
intervals. They describe this sample and give little evidence about
future seasons.

## Why did the two histories disagree?

The trial changed the same 1,840 games by the same amount in
decisive log odds. The 17 extra games in continuous history all
retained their original forecasts. In both directions, continuous
history already put the group's mean home probability closer to
the observed frequency. The adjustment then overshot that frequency.

| Home chance | Games | Hosts won | Restart, v50 → trial | Continuous, v50 → trial | Net correct, restart / continuous |
|---|---:|---:|---:|---:|---:|
| Raised | 864 | 61.69% | 59.13% → 60.58% | 60.68% → 61.96% | −2 / +1 |
| Lowered | 976 | 57.38% | 59.00% → 57.52% | 58.15% → 56.75% | +7 / −4 |

The [replay](college_hosts.py) also measures this overlap game by
game. For each game let e be the baseline probability vector minus
the observed result vector, and d the trial vector minus the baseline.
The trial's change in half Brier is e · d + ½ d · d.
Compare the same fixtures under both histories. First replace the
baseline error e with its continuous value while holding the restart
change d fixed. Then replace d in the linear term and finally in
the squared term.

| Change in trial effect per shared game | 2017–23 | 2024–26 |
|---|---:|---:|
| Baseline error | +0.0001293 | +0.0003532 |
| Probability change in the linear term | −0.0000016 | +0.0000783 |
| Squared change | −0.0000128 | −0.0000181 |
| Total difference, continuous minus restart | +0.0001149 | +0.0004135 |

On the 2,823 shared evaluation games the baseline difference alone
exceeded the restart improvement of 0.0002991. With earlier seasons
available, v50 had already moved substantially in the direction
suggested by opponents' home counts. This decomposition depends on
the order of substitution. It does not identify which part of the
baseline produced that change.

## Reproduce

Use the [pinned calendar setup](football.md#reproduce). The replay
verifies Quick, Adaptive and draw probabilities game by game and
compares the baseline with [v32](college_home.csv) for each season
and history. The [paired results](college_hosts.csv) include both
directions of the change and all season scores.

```sh
python -m research.league_blend.college_hosts --development
python -m research.league_blend.college_hosts --check
```
