# Plan 71: a better search for the settings of races (W674)

Written before any forecast on the races below was scored.

**What was found.** Plan 70 failed at two horse tracks, and that told where the search stops short. Each number was moved by itself, twice. Five rounds in place of two were better by .0070 ± .0022 in who wins after 1,000 races, on races already used, and took 2.4 times as long.

**What is new.** Each number is tried twice by itself, as a first look around. Then a bowl (a quadratic) is laid through all that was tried so far, the one that bends least of those that fit. Its lowest point near the best one is tried next. That goes on until another try promises less than .1 in log chance over all past races, 20 times at most.

**Tried on races already used** (motor racing, skiing, horses in Japan; 6 windows a history; beside the two rounds that ship; mean and standard error over histories):

| Past races | Who wins | Who is ahead of whom | Time to fit |
|---|---:|---:|---:|
| 1,000, five rounds | −.0070 ± .0022 | −.0005 ± .0002 | × 2.4 |
| 1,000, the bowl until .2 | −.0091 ± .0046 | −.0002 ± .0003 | × 1.0 |
| 1,000, the bowl until .05 | −.0098 ± .0048 | −.0002 ± .0002 | × 1.4 |
| 300, the bowl until .05 | −.0046 ± .0025 | −.0002 ± .0001 | × 1.0 |
| 60, the bowl until .05 | −.0016 ± .0014 | +.0000 ± .0001 | × 0.7 |
| 20, the bowl until .05 | −.0010 ± .0013 | −.0000 ± .0002 | × 0.6 |

.1 was taken as in between and not tried by itself.

**The test.** French horse racing, 2014 to 2017, of which nothing here was ever forecast: trotting, ridden trotting, flat and over jumps. Only formats and counts were looked at. With each horse go its rider or driver and its trainer. Between a tenth and a quarter drop out in three of the four, as trotters are put out for breaking gait and jumpers fall. 100, 300 and 1,000 past races, 100 races after, ten windows a size. A result is learned from the day after. Races from 2018 on are not touched, for later tests.

**Four ways.** The new search, the old one, Elo as tuned in plan 69, and one strength with nothing shared. The last two are told for how the model does in a new sport and are not in the rule.

**The rule.** The new search ships if, on the mean of the four over all sizes and beside the old one, the change is not above nought in who wins nor in who is ahead of whom, and the upper ends of their 95% intervals are below +.003 and +.0005.
