# Blend is frozen at v56

[Plan](plan.md) · [Comparison](compare.py) · [Daily rounds](matchday.py) · [Saved rounds](rounds) · [Blend changelog](../league_blend/changelog.md)

No new Blend versions until the review in the plan. Bug fixes are allowed. A fix that changes a
probability starts a new set of rounds, and `tests/test_freeze.py` fails until that is recorded.

**Why.** v7 already had 79% of the half Brier gain over 0.2.0 with season restarts and 66% with
continuous history. The 49 versions after it were chosen on games that had been used before, so
the past cannot say whether they help. Only games that have not been played can.

## What is needed to tell them apart

Change in half Brier on past games, with a 95% interval. Below zero favors the first version named.
The last column is the number of games needed to see a gain of that size with 80% power.

| League | Games | v56 against v7 | v56 against Quick | Games needed, v7 · Quick |
|---|---:|---:|---:|---:|
| NFL, 2016–2026 | 3,002 | −0.000143 (−0.000294 to +0.000009) | −0.000286 (−0.000850 to +0.000279) | 5,683 · 22,767 |
| NHL, 2022–2026 | 6,241 | +0.000045 (−0.000080 to +0.000170) | −0.000587 (−0.001051 to −0.000131) | no gain · 7,757 |
| Bundesliga, 2016–2026 | 3,186 | −0.000083 (−0.000285 to +0.000120) | −0.000055 (−0.000651 to +0.000538) | 37,972 · 649,592 |
| 2. Bundesliga, 2016–2026 | 3,204 | −0.000138 (−0.000290 to +0.000019) | −0.000596 (−0.001037 to −0.000161) | 8,428 · 3,679 |

Seasons are named by the year they start. Blend was developed on some of these games, so expect less.
By the review there will be about 1,200 more NHL games, 600 of soccer and 300 of the NFL. **No
clear difference is the likely result**, and then the simpler version stays: v7 over v56, and Quick
as the default. The rounds can still show whether a version has become worse.

## Rounds

| Saved (UTC) | League | Games | Results used through |
|---|---|---:|---|
| [2027-01-01 05:09](rounds/nfl-2027-01-01.json) | NFL | 31 | 2026-12-31 |
| [2027-01-01 22:00](rounds/nhl-2027-01-02.json) | NHL | 14 | 2026-12-31 |

Files saved since are named for the league and the day of the games. Once this is on the default
branch, [a daily workflow](../../.github/workflows/rounds.yml) saves the next day's games to the
`forecasts` branch, so that they stay out of the history of the code.

Sources: the [nflverse schedule](https://github.com/nflverse/nflverse-data) (CC BY 4.0), the NHL's
public schedule, whose terms apply, and [OpenLigaDB](https://www.openligadb.de)
([ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/)). Downloaded results are not kept in
the repository.

## Run it

```sh
python -m research.freeze.matchday fetch
python -m research.freeze.matchday save research/freeze/rounds
python -m research.freeze.matchday grade research/freeze/rounds
python -m research.freeze.compare power .data/freeze/nhl.csv --sport ice-hockey --since 2022
```

Push each round before its first game. The push is the only outside evidence of when it was saved.
To include the daily rounds in the score, check out the `forecasts` branch in another folder and name
its `rounds` folder after the first one.
