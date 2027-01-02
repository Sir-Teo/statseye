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
- More than seven were not tried. Chances of a title were not scored. The other leagues of the site have no older seasons at their sources, and the
  cups are learned from three seasons as before.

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
