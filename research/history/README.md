# More seasons: a better forecast of soccer leagues

The site learned a league from three seasons: the one that is played and the two before it. That more "hardly change what
is forecast" was written in its code and had never been tested. So eight leagues were forecast from three, five and seven
seasons, with nothing else changed. The [plan](plan.md) was committed after the develop half and before the test half, which was scored once.

Half Brier score, lower is better:

| Seasons that began in | Games | Three | Five | Seven | Seven less three (95%) |
|---|---:|---:|---:|---:|---|
| 2018, 2020, 2022, 2024 (develop) | 10,170 | 0.30018 | 0.29971 | 0.29939 | −0.0008 (−0.0012 to −0.0004) |
| **2019, 2021, 2023, 2025 (test)** | 10,659 | 0.29989 | 0.29919 | **0.29888** | **−0.0010 (−0.0015 to −0.0006)** |

On the test half the log loss fell from 1.00360 to 1.00056. **The rule in the plan is met**, so the Bundesliga, the 2. Bundesliga, the
3. Liga, the Premier League and the Eredivisie are learned from seven seasons now.

**What this does not show**

- The gain is small, about a third of a percent of the error. The likeliest result came no more often: in 50.8% of
  games instead of 51.0%. What got better is how likely each result is told to be.
- The two second divisions in the test gained nothing: 2. Bundesliga +0.0001 and Championship +0.0004, neither told apart from zero.
- The 3. Liga was not in the test. Its season of 2022 has only 140 of 380 games at the source.
- More than seven were not tried. The other leagues of the site have no older seasons at their sources, and the
  cups are learned from three seasons as before.

## Whole seasons: better too

Some title chances moved much with this, and only single games had been scored. So 48 whole seasons of the eight leagues, from 2018 to
2025, were played out from 1 November and from 1 January, by a [plan](season-plan.md) made before any was scored. They were scored once:

| 96 forecasts of 48 seasons | Three | Seven | Seven less three (95%) |
|---|---:|---:|---|
| **Final places, ranked probability score** | 0.07776 | **0.07629** | **−0.0015 (−0.0025 to −0.0005)** |
| Title, half Brier score | 0.22499 | 0.21416 | −0.0108 (−0.0210 to −0.0014) |
| Final points of a side, mean error | 5.62 | 5.51 | −0.11 (−0.19 to −0.04) |

It held on each of the two days. Most games of these seasons were scored before, one by one, so this is no wholly new test. Seasons that were
stopped, or of which the source lacks games, are left out. The [whole output](season.txt) has both days.

## What is told of a season happens as often as told

On 23 seasons from 2014 to 2017 a wider doubt was tried and was worse by every measure, so nothing was changed. By a [plan](trust-plan.md) the same was then
told once of 50 whole seasons from 2018 to 2025, each from 1 August, 1 November, 1 January and 1 March:

| Chance to end first | Forecasts | Told | Happened |
|---|---:|---:|---:|
| 2% to 10% | 397 | 4.7% | 4.3% |
| 10% to 25% | 189 | 16.0% | 17.5% |
| 25% to 50% | 107 | 36.1% | 33.6% |
| 50% to 75% | 68 | 61.6% | 67.6% |
| 75% to 90% | 34 | 82.6% | 88.2% |
| 90% to 99% | 26 | 95.7% | 96.2% |

The 80% range of a side's points held for 84.1%, so it is a little wide. The first four and the last three are as close ([whole output](trust.txt)). Four forecasts
of one season are not four tests. Most of these seasons were scored above too, from two of the dates. Only soccer was looked at.

## The NFL: no gain

The same was asked of the NFL, with a [plan](nfl-plan.md) of its own. What looked better on the develop half was not on the test half:

| Seasons that began in | Games | Three | Seven | Seven less three (95%) |
|---|---:|---:|---:|---|
| Even years, 2010 to 2024 (develop) | 2,173 | 0.22232 | 0.22116 | −0.0012 (−0.0023 to −0.0001) |
| **Odd years, 2009 to 2025 (test)** | 2,457 | 0.21979 | 0.22020 | **+0.0004 (−0.0004 to +0.0012)** |

The log loss was lower, by 0.0052, but not so that it can be told from zero (−0.0187 to +0.0023). **The rule is not met, so the NFL is learned from
three seasons as before.** Outputs: [develop](nfl-develop.txt), [test](nfl-test.txt).

Each output is whole: [develop](develop.txt), [test](test.txt).

```bash
python -m research.history.replay fetch
python -m research.history.replay test       # three minutes with four processes
```

Data from openfootball (CC0). It goes on being edited, so a later download may give slightly other figures.
