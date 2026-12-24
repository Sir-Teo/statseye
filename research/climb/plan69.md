# Plan 69: contests of many at once (W672)

Written before any forecast on the races below was scored.

**What was missing.** Everything here told of two sides. A race, a golf tournament or a ski run has many at once, and nothing could be said of it.

**What is new.** `statseye.race`. Each who takes part has a strength of their own and a share of whatever is named with them: a team, a car, a nation. All are one joint Gaussian, learned in time order, as in `statseye.skill`. `fit` finds how far apart they are and how that drifts from past races, 10 or more.

- **Two things are learned apart**: how fast each is, from the order of those who finished alone, and how likely each is to drop out.
- The order is read as a run of choices (Plackett and Luce), learned from by its slope and bend (Laplace). Later places may count for less, by how much past races say.
- What is told of a race to come has normal luck. As the order model has it, long shots would win too often.
- Where races are of several kinds (`on`), each has a part of their strength for that kind.
- Numbers known before a race (`facts`), such as the place on the grid, are weighed as they turn out to help.

**Designed on** Formula 1 from 1950 (F1DB, CC BY 4.0), IndyCar from 1946 and four golf tours of one season each (BirdieAPI sample). Against an Elo tuned on the same past races, through this study's code, on windows of 10 races:

| Change in log loss, design races | Motor racing | Golf |
|---|---:|---:|
| Who wins | −.136 [−.159, −.113] | −.086 [−.280, +.089] |
| Who is ahead of whom | −.037 [−.041, −.033] | −.031 [−.040, −.024] |
| The first three | −.0077 [−.0098, −.0056] | −.0023 [−.0051, +.0004] |

**The test.** Three sports of which nothing here was ever forecast. Only their formats and counts were looked at.

- *Stock cars*: NASCAR's Cup, second series and trucks, 1949 to 2026. With team, make and surface. Who was not running at the end dropped out. The file has no days, so races are spread evenly over a season.
- *Alpine skiing*: World Cup, men and women, 1967 to 2020. With nation, ski and event. Who missed the second run is behind all who made it, and who fell or was put out dropped out.
- *Horse racing*: Japan, 2005 to 2024, at Ohi, at Kochi and at the national tracks. Horses alone, as the file names no riders. None drops out in it.

30, 100, 300 and 1,000 past races, 100 races after each, up to ten windows a size. A result is learned from once its day is over.

**Four ways.**

1. *A race model*: `fit` as it ships, with nothing known before.
2. *Elo tuned on the past*: each against each, 30 settings and 5 scales chosen on the same past races.
3. *One strength, no more*: the same `fit`, where who dropped out comes last, nothing is shared and all races are of a kind.
4. *With what is known before*: the first with the place on the grid, or the weight a horse carries. Not in skiing.

**The losses.** The log loss of who won. The mean log loss of who was ahead of whom, over all pairs told apart; who dropped out is behind who did not. The mean log loss of being in the first three. Whole weeks are drawn anew for the 95% intervals.

**The rule.** It ships if

1. beside Elo, who wins and who is ahead of whom are both wholly below zero on the mean of the three sports;
2. beside one strength, who wins is wholly below zero on that mean;
3. no sport is wholly worse than Elo in either of the two.

What is told whatever it is: each history, each size, each loss, how often the favourite won beside the chance given, and what the numbers known before add. No prices are in these files, and nothing will be said of beating one.
