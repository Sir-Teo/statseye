# W618 · A start that knows how sports differ

December 22, 2026. Written after the design was chosen on sports already used, and before any result in the five new histories was scored. Until now only counts and the largest margin of each were looked at.

## What W617 left

`statseye.adapt.fit` keeps its start under 1,000 games, because on so few a free search did harm. But college football had .047 to gain at 1,000 already. Its numbers are not strange: they lie where unequal sports lie. A new sport should not have to look everywhere, only along the ways in which sports differ.

## The design

Eleven sports were each fitted freely on up to 6,000 games at a time. How their numbers vary together about the usual start gives four directions that hold nearly all of it. A new sport moves along those, and a step as long as the usual difference between sports costs what a normal prior says, times two for care.

Each sport was judged with itself left out, on 217 windows. Mean change over the sports from the start, in ten-thousandths, with the worst sport in brackets:

| Games to learn from | 100 | 200 | 400 | 1,000 | 2,500 | 6,000 |
|---|---:|---:|---:|---:|---:|---:|
| W617, as shipped | 0 (0) | 0 (0) | 0 (0) | −81 (−6) | −128 (−6) | −212 (−16) |
| About the mean sport | −51 (+96) | −63 (+68) | −93 (+45) | −129 (+19) | −237 (+21) | −235 (−15) |
| **About the usual start, at twice the cost** | −49 (−2) | −53 (+15) | −87 (+14) | −125 (−1) | −232 (+9) | −234 (−17) |

The last is chosen for its worst cases. It also tries 60 settings and not 160. Tennis was a design sport, but the directions that ship are worked out without it, as its archives are for research only.

## The test, once

| Sport | History | Licence |
|---|---|---|
| Australian football | akareen/AFL-Data-Analysis, 1960 to March 2025 | MIT, as the repository states; scores from AFL Tables |
| Women's college basketball | sportsdataverse, 2000 to 2026 | CC BY 4.0, as the repository states |
| Women's football between nations | martj42, 1956 to 2026 | Unlicense |
| Men's one-day cricket between nations, won or lost only | Cricsheet, 2002 to 2026 | ODC-By 1.0 |
| Women's T20 cricket between nations, won or lost only | Cricsheet, 2009 to 2026 | ODC-By 1.0 |

95 windows of 100 to 6,000 games, each counted on up to 2,000 games after it. A sport's change is the mean over the sizes it has, each counting alike, and the mean is over the sports. Whole weeks are resampled over all windows of a sport.

**It replaces the W617 search only if** all three hold, beside `fit` as it ships today:

1. the mean change has a 95% interval wholly below zero;
2. no sport has one wholly above zero;
3. no sport is worse than the plain start by .002 or more on windows under 1,000 games, where today nothing can go wrong.
