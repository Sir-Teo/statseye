# What earlier venues reveal about college football schedules

## Protocol

Use the [college football benchmark](football.md) and its existing
decision rule. Compare against the college setting introduced in v6,
unchanged through v11. Require lower game-weighted half Brier and log
loss on both restarts and continuous histories. Report correct picks,
sharing credit in ties, and season-level changes. Check Quick, Adaptive
and draw probabilities for exact agreement. Keep professional football
and the eight-sport comparison separate.

Develop on 2017–23, evaluate on 2024–26 through December 10, 2026 UTC,
including postseason games available by the cutoff. Use the same
[pinned calendars](../field/campus.json), Eastern dates and minimum
of two earlier results including a win. Withhold every game on a date
until all forecasts for the date are made. Use continuous history from
2017 or restart each season. These are previously studied games. Do
not tune further on evaluation scores.

## Calculation

College teams play very different schedules. Look at the venues of
earlier games for the team and its previous opponents. For each side
compute the following quantities.

* For this season only, count home games minus away games divided by
  games plus three. Call this H. Count neutral games divided by games
  plus one and call this N. Count each neutral appearance in both
  denominators and exclude it from the home and away counts.
* For every earlier opponent, including previous seasons, calculate
  its home games minus away games divided by games plus three over
  the whole history. Sum these rates once per meeting and divide by
  the team's total appearances plus three. Call this O. Recalculate
  the rates using results available before today's date.

Take the home side's 0.20 H + 0.60 N + O minus the visitor's equivalent,
clip the difference to ±0.40 and add it to the existing decisive log
odds. The rule also applies at neutral sites. An absent record contributes
zero. Team-specific venue history resets when the season changes. Opponent
history continues across seasons in the continuous comparison.

On development games we explored earlier opponent ratings, appearances,
win records, schedule balance, neutral games and calibration. The selected
combination improved both losses with both histories, gaining six picks
with restarts and 17 with continuous history. Venue history can reflect
which competitions and teams appear in a file. Its relationship with
strength may not hold in a different competition or with incomplete data.

## Results

**Keep the existing college forecast.** Restarting each season gained
five correct picks and improved both probability losses. With continuous
history, the trial lost one correct pick and increased both losses.
The change helped both losses in 2024 and partial 2026 under both
histories. The decline in 2025 outweighed those improvements in the
continuous comparison.

| History | Games | Half Brier, v11 → trial | Log loss, v11 → trial | Correct picks, v11 → trial |
|---|---:|---:|---:|---:|
| Restart | 2,823 | 0.183663 → 0.183428 | 0.547045 → 0.546114 | 72.19% → 72.37% |
| Continuous | 2,840 | 0.164178 → 0.164540 | 0.488777 → 0.489208 | 74.89% → 74.86% |

| Season | Restart Δ half Brier | Restart Δ picks | Continuous Δ half Brier | Continuous Δ picks |
|---|---:|---:|---:|---:|
| 2024 | −0.000538 | +6 | −0.000098 | −1 |
| 2025 | +0.000526 | −1 | +0.001305 | −6 |
| 2026, partial | −0.000713 | 0 | −0.000138 | +6 |

The paired 95% intervals for half Brier changes ran from −0.000713
to +0.000526 with restarts and −0.000138 to +0.001305 with continuous
history. These intervals resample complete seasons 20,000 times. With
only three seasons they mainly show sensitivity to the years included.
The histories overlap. See [all scores by year](venues.csv).

## Reproduce

Use the [existing setup](football.md#reproduce). The [replay](venues.py)
fits both models independently, checks the unchanged forecasts and
compares results against the snapshot.

```sh
python -m research.league_blend.venues --development
python -m research.league_blend.venues --check
```

College schedules from [SportsDataverse](https://github.com/sportsdataverse/sportsdataverse-data)
(ESPN college football schedules, CC BY 4.0 for SportsDataverse's own work).
Underlying provider terms apply separately. The replay converts kickoff times
to calendar dates, filters completed games and summarizes forecast errors.
