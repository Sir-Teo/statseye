# Australian football margins and narrow wins

## Decision rule

Follow the [AFL comparison](afl.md) against v21. The changes in v20
and v21 apply only to tennis. Use 2008–17 for development, then score
2018–24 with the rule fixed. Require lower game-weighted half Brier and
log loss with season restarts and separately with history from 2008.
Require identical top picks including ties. Preserve Quick, Adaptive,
draws, first appearances, all learning and other sports.

Use automatic draws without promotion. Start scoring after two results
including a win and withhold each full date. Report seasons and resample
whole seasons together for both forecasts. The evaluation games appeared
in earlier studies. This comparison is retrospective.

## Calculation

Take the last 15 appearances for each team in the available history.
Carry them across seasons in continuous history. Use a proportional
share of the entire boundary date if it contains more games than needed.
Let S be the root mean square margin used by Adaptive before the current
date. For each earlier game, use the margin from the team's perspective.

```text
m = clip(margin / S, −2.5, 2.5) − 0.15 × venue
r = m − clip(m / 0.10, −1, 1)
```

Venue is +1 at home, −1 away and zero on neutral ground. The first
line follows the home adjustment in Blend's margin rating. The second
compares margin with a win or loss after accounting for venue, giving
partial credit close to zero. A team with many narrow wins can have a
negative sum even if its overall record is good.

Divide the sum of r by the number of appearances plus five. Let D be
the home estimate minus the away estimate. For v21's home win log odds
z conditional on a decisive result, add the following shift.

```text
0.15 × clip(D, −1, 1) × min(1, |z| / 0.30)
```

Skip the adjustment without a scale or previous games for both teams,
or with draw probability at least one third. This leaves draws unchanged
and limits the shift to half the absolute starting log odds.

## Development

Comparing teams against their common opponents helped with restarts
but was less promising when carrying history across seasons. We also
examined margin variability, previous home and away performances, and
the difference between margins and win records. We varied the window,
margin cap, venue correction and how much credit to give close games.
The result was sensitive to the treatment of narrow wins. We used
15 games and the existing margin rating's home adjustment. The shift
tapers near even odds because the full adjustment cost correct picks
with restarts in development.

Both losses fell in eight of ten seasons with restarts. With continuous
history each loss fell in six seasons. Choosing the rule on these data
can overstate the expected benefit.

| History | Games | Half Brier, v21 → trial | Log loss, v21 → trial |
| --- | ---: | ---: | ---: |
| Restart | 1,875 | 0.203266 → 0.203184 | 0.627480 → 0.627249 |
| Continuous | 1,900 | 0.196234 → 0.196149 | 0.607175 → 0.606983 |

## 2018–24 results

**Keep the current Australian football forecast.** The trial lowered
both losses with restarts and raised both with continuous history.
It changed 1,294 restart forecasts and all 1,359 continuous forecasts.
Every favorite stayed the same.

| History | Games | Half Brier, v21 → trial | Log loss, v21 → trial | Correct |
| --- | ---: | ---: | ---: | ---: |
| Restart | 1,345 | 0.216761 → 0.216664 | 0.657018 → 0.656773 | 64.83% |
| Continuous | 1,359 | 0.211550 → 0.211563 | 0.643699 → 0.643736 | 66.30% |

Both losses fell in 2018, 2021, 2022 and 2023 and rose in 2019, 2020
and 2024 under each history. In 20,000 paired resamples of seven
seasons, the middle 95% of half Brier differences ran from −0.000310
to +0.000123 with restarts and from −0.000101 to +0.000161 with
continuous history. Both log loss intervals also included zero.

## When Adaptive led Blend

The [eight-sport comparison](error_parts.md) found that Adaptive
beat Blend on both probability scores and correct picks for the AFL
with continuous history. This breakdown compares the two original
forecasts by games already played in the current season. It counts
only earlier dates, even if several matches share a date. Negative
loss differences favor Blend. Positive pick differences favor Blend.

| History | Earlier games this season | Games | Δ half Brier | Δ log loss | Δ correct picks |
| --- | --- | ---: | ---: | ---: | ---: |
| Restart | 0–19 | 133 | −0.007969 | −0.139105 | +3 |
| Restart | 20–99 | 555 | +0.001318 | −0.049484 | −1 |
| Restart | 100+ | 657 | +0.000296 | −0.042872 | 0 |
| Continuous | 0–19 | 147 | +0.001742 | +0.004065 | −2 |
| Continuous | 20–99 | 555 | +0.000154 | +0.000565 | −1 |
| Continuous | 100+ | 657 | −0.000078 | −0.000071 | −1 |

With restarts Adaptive assigned zero probability to five actual draws.
This explains the large log loss differences despite smaller half Brier
differences. Neither forecast did this with continuous history. In that
history the first 147 games across seven seasons accounted for 88% of
Blend's net excess half Brier error, computed by summing the per-game
differences. Differences in home versus away win probabilities explain
almost all of the opening deficit.

The opening pattern reversed between periods. In the 206 development
games with prior seasons available and fewer than 20 earlier results
that season, Blend had lower half Brier by 0.000875 and made three
more correct picks. It led on half Brier in six of nine season openings
in 2009–17 and two of seven in 2018–24. The paired season intervals for
the opening half Brier difference included zero in both periods. This
limits the case for automatically switching models early in the season.

## Reproduce

Follow the [local setup](sports.md#reproduce). The [replay](afl_margins.py)
checks the [paired season scores](afl_margins.csv) and prior coverage
against [the draw study](rare_draws.csv). It also verifies the three
forecasts and their error components against the [earlier comparison](error_parts.csv).
The v19 and v21 AFL probabilities are identical.

```sh
python -m research.league_blend.afl_margins --development
python -m research.league_blend.afl_margins --check
python -m research.league_blend.afl --check
python -m research.league_blend.error_parts --check --workers 4
```
