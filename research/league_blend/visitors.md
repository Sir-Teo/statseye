# College football visitors with little history

**Keep the current college model.** With season restarts, the adjustment
improved probability scores and cost one correct pick. With continuous
history, half Brier rose slightly. The same teams can look new every
season when the file starts over.

## Decision rule

Use the [college football benchmark](football.md), including regular
and postseason games on the pinned calendars. Develop on 2017–23.
Evaluate 2024–26 through December 10, 2026 UTC. Group games by Eastern
date. Score from two earlier results including a win. Withhold the
whole current date until its predictions have been made.

Compare one rule to the college setting introduced in v6 and unchanged
through v13. Require lower game-weighted half Brier and natural log
loss in each of two histories, restarting each season and continuing
from 2017. Report correct picks with credit shared among tied favorites,
season-level variation, and results for the affected games. Keep Quick,
Adaptive, draw probabilities, neutral sites and all other sports
unchanged. Use the [previous college replay](venues.csv) to check
coverage and control scores. These seasons have been used for earlier
comparisons. Do not tune the rule on evaluation results.

## Calculation

Use the count of previous appearances anywhere in the current file,
including earlier seasons. On a non-neutral field, if the visitor has
no earlier results, add 0.40 to the host's conditional win log odds.
When the visitor has one to three results, require at least eight
more appearances by the host and use 0.30, 0.20 or 0.10 respectively.
Keep the total schedule term within ±2. Apply no correction otherwise.
Do not change opponent ratings or any learning updates.

## Development

We compared earlier opponent strengths, margins, win records, exposure,
calibration and home effects. Early forecasts repeatedly underestimated
hosts when the visitor had never appeared in the file.
With restarts, hosts won 84.5% of 818 such non-neutral games. The model
predicted 75.2% (75.4% conditional on a decisive result). Results varied
by season, including an overestimate in 2020. A general increase in
home advantage hurt forecasts for teams
with longer records. With continuous history only 28 such games followed
the first development season. In another 284 games the visitor had one
to three appearances and the host had at least eight more. Hosts won
94.0% compared with an estimated 91.0%. The uneven coverage of visiting
teams in this calendar may explain part of this effect.

Both losses fell in six of seven development seasons with restarts
and all seven with continuous history. The first year of both replays
uses exactly the same data.

## Results

Lower losses are better. Each row compares the current setting with
the adjustment. The two histories share games and are scored separately.
See the [season and visitor breakdowns](visitors.csv).

| History | Games | Half Brier | Log loss | Correct picks |
|---|---:|---:|---:|---:|
| Restart | 2,823 | 0.1836632 → 0.1816725 | 0.5470447 → 0.5414313 | 72.19% → 72.16% |
| Continuous | 2,840 | 0.1641775 → 0.1641822 | 0.4887773 → 0.4887076 | 74.89% → 74.89% |

With restarts, visitors had no earlier games in 404 of the 417
eligible fixtures. Hosts won 362 of those 404 games (89.6%). The
mean home win probability rose from 76.1% to 82.4%. Both losses
fell in all three seasons. The only changed pick was a miss in 2026.

With continuous history, just 33 games qualified. Only ten involved
a visitor with no earlier games. Hosts won nine of the ten, and the
average forecast rose from 91.5% to 93.9%. Half Brier rose from
0.0610 to 0.0683 in those ten games, outweighing the improvement
from 0.0401 to 0.0375 in the other 23. Both losses fell in 2024
and 2025 and rose in 2026. No picks changed.

Resampling whole seasons 20,000 times, keeping forecasts paired, gives
95% intervals for the change in half Brier of −0.002773 to −0.001543
with restarts and −0.000020 to +0.000054 with continuous history.
With only three evaluation seasons these intervals describe the
observed variation. They provide little evidence about future seasons.

## Reproduce

Use the [pinned calendars and source terms](football.md#reproduce).
The [replay](visitors.py) checks the previous college scores, both
histories, all reported score rows, the season of the changed pick
and the decision.

```sh
python -m research.league_blend.visitors --development
python -m research.league_blend.visitors --check
```

Schedules from [SportsDataverse](https://github.com/sportsdataverse/sportsdataverse-data)
via ESPN. SportsDataverse's own work is licensed under CC BY 4.0.
Underlying provider terms apply separately. The replay groups completed
games by Eastern date and reports aggregate forecast errors.
