# Plan 70: a faster fit for races (W673)

Written before any forecast on the races below was scored.

**What was slow.** `statseye.race.fit` took up to 26 seconds for 1,000 races with many in each, as every setting was tried on every race in both rounds.

**What changes nothing.** Who is weighed how is worked out once a race, room for the covariance is kept, and the likeliest strengths start from where the last try found them. Settings and forecasts are the same.

**What is tested.** The first round of two looks at the last 300 races alone, and the second at all of them. Up to 300 races nothing changes. The model still learns from every race.

**Tried on races already used** (motor racing, skiing and horses, 1,000 past races, 6 windows each, change in log loss, mean and standard error over histories):

| | Who wins | Who is ahead of whom | Time |
|---|---:|---:|---|
| Settings from the last 300 alone | +.0130 ± .0080 | +.0009 ± .0008 | about 1/3 |
| Settings from the last 500 alone | +.0090 ± .0041 | +.0003 ± .0005 | about 1/2 |
| The last 100 first, then all | +.0017 ± .0024 | +.0006 ± .0007 | about 3/5 |
| The last 200 first, then all | +.0008 ± .0016 | +.0003 ± .0004 | about 2/3 |
| **The last 300 first, then all** | −.0005 ± .0018 | −.0001 ± .0002 | about 7/10 |
| Two rounds on the last 300, then all | −.0019 ± .0037 | +.0000 ± .0004 | about 4/5 |

The first two were tried on 4 windows. Holding 120 or 80 strengths jointly in place of 200 saved next to nothing.

**The test.** Horse racing at the twelve Japanese tracks not used before, 1,000 past races, 100 races after, ten windows a track. No other untouched races are at hand, so the test says nothing new of sports with teams or with many who drop out.

**The rule.** It ships if, on the mean of the tracks, the upper end of the 95% interval is below +.005 in who wins and below +.001 in who is ahead of whom.
