# Blend is frozen at v56

[Plan](plan.md) · [Code](compare.py) · [Saved rounds](rounds) · [Blend changelog](../league_blend/changelog.md)

No new Blend versions until the review in the plan. Bug fixes are allowed. A fix that changes a
probability starts a new set of rounds, and `tests/test_freeze.py` fails until that is recorded.

**Why.** v7 already had 79% of the half Brier gain over 0.2.0 with season restarts and 66% with
continuous history. The 49 versions after it were chosen on games that had been used before, so
the past cannot say whether they help. Only games that have not been played can.

## What is needed to tell them apart

On 3,002 NFL games from 2016 to 2026, with history from 2015, v56 changed half Brier by −0.000143
(95% interval −0.000294 to +0.000009) and log loss by −0.000307 (−0.000652 to +0.000035). These
games include those v56 was developed on. A gain of that size would take about **5,700 NFL games**,
some 20 seasons, to see with 80% power. NFL rounds alone cannot settle the question by the review.
Rounds from sports with more games are needed, and even then no clear difference is likely.

## Rounds

| Saved (UTC) | Sport | Games | Results used through |
|---|---|---:|---|
| [2027-01-01 05:09](rounds/nfl-2027-01-01.json) | NFL | 31 | 2026-12-31 |

The source is the [nflverse schedule](https://github.com/nflverse/nflverse-data) (CC BY 4.0).

## Run it

```sh
python -m research.freeze.compare nfl games.csv nfl.csv
python -m research.freeze.compare issue nfl.csv --sport american-football --output research/freeze/rounds/NAME.json
python -m research.freeze.compare grade nfl.csv research/freeze/rounds/*.json
python -m research.freeze.compare power nfl.csv --sport american-football --since 2016
```

Commit and push each round before its first game. The push is the only outside evidence of when it
was saved.
