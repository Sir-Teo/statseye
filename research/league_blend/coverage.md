# College football opponents with fewer recorded games

## Decision rule

Use the [college football benchmark](football.md) and [calendar pins](../field/campus.json).
Develop on 2017–23. Evaluate on 2024–26 through December 10, 2026 UTC,
including available postseason results. Compare with the [v16 college scores](venues.csv),
whose college setting dates to v6. Require lower game-weighted half Brier
and log loss with season restarts and continuous history from 2017.
Inspect changes in correct picks, sharing credit among tied favorites.
Use only scores, dates, teams, venue and season. Withhold each complete
Eastern date. Start scoring after at least two earlier results including
a win. Keep the rule fixed on the evaluation seasons. These games have
been used in earlier studies.

## Development

College schedules are uneven. A home win over a visitor with few other
recorded games may tell us less about the host than the model assumes.
We checked margins, win counts, venue and the number of other games
played by earlier opponents. Comparing appearance counts was useful
without conditioning on the result or size of the win. We explored
different cutoffs and adjustment sizes. The selected rule gained two
correct picks with restarts and 14 with continuous history on development
games. These gains may be optimistic.

## Fixed rule

Both teams must have played in the current season. For a team with n
earlier games this season, revisit each opponent it hosted at a non-neutral
venue. Let k be that opponent's current number of games this season,
including the meeting. Count max(0, 1 − k/n) for each such home game.
Divide the sum by n + 2. Compute both teams' values using only results
available before the forecast date. Multiply the visitor's value minus
the host's by 0.60, clip to ±0.50 and add to decisive home win log odds.
The adjustment can apply to a neutral fixture. Keep Quick, Adaptive,
draws and rating updates unchanged.

A short record can reflect a bye, game postponement or data coverage.
It does not identify the opponent's division. Missing games can bias
this estimate.

## Results

**Adopt v17 for college football.** Half Brier and log loss fell in
both pooled comparisons. With restarts, both scores improved in all
three seasons. The rule changed 23 favorites and added three correct
picks. With continuous history, 16 favorites changed with no net gain.
Half Brier rose slightly in 2025 and both losses rose in partial 2026.
[Quick](football.md#results) still had the lowest continuous half Brier
at 0.163959.

| Season | History | Games | Half Brier, v16 → v17 | Log loss, v16 → v17 | Correct picks gained |
|---|---|---:|---:|---:|---:|
| All | Restart | 2,823 | 0.1836632 → 0.1832885 | 0.5470447 → 0.5459162 | +3 |
| 2024 | Restart | 961 | 0.1870957 → 0.1864548 | 0.5547607 → 0.5529017 | +3 |
| 2025 | Restart | 953 | 0.1756025 → 0.1752192 | 0.5272279 → 0.5259947 | 0 |
| 2026 (partial) | Restart | 909 | 0.1884851 → 0.1884010 | 0.5596632 → 0.5594169 | 0 |
| All | Continuous | 2,840 | 0.1641775 → 0.1641066 | 0.4887773 → 0.4884216 | 0 |
| 2024 | Continuous | 965 | 0.1690356 → 0.1686726 | 0.4983402 → 0.4973112 | +1 |
| 2025 | Continuous | 958 | 0.1590725 → 0.1590740 | 0.4772305 → 0.4767957 | −2 |
| 2026 (partial) | Continuous | 917 | 0.1643984 → 0.1645591 | 0.4907768 → 0.4912124 | +1 |

The 95% paired intervals for the half Brier change were −0.000641 to
−0.000084 with restarts and −0.000363 to +0.000161 with continuous
history. Intervals resample whole seasons 20,000 times. Only three
seasons contribute. The two histories overlap. These retrospective
results cannot establish the effect on future games.

## Reproduction

Follow the [local archive setup](football.md#reproduce). The
[comparison](coverage.py) checks Quick, Adaptive and draw probabilities
for exact agreement and verifies the [paired results](coverage.csv)
against earlier controls. The eight-sport benchmark excludes college
football. Its v17 check requires identical probabilities to v16.

```sh
python -m research.league_blend.coverage --development
python -m research.league_blend.coverage --check
python -m research.league_blend.sports --version v17 --check --workers 4
python -m research.league_blend.sports --version v17 --generic --check --workers 4
```

College schedules from [SportsDataverse](https://github.com/sportsdataverse/sportsdataverse-data)
(ESPN college football schedules, CC BY 4.0 for SportsDataverse's own work).
Underlying provider terms apply separately. The replay converts kickoff times
to calendar dates, filters completed games and summarizes forecast errors.
