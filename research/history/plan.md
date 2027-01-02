# Plan: how many seasons a league is learned from

Written on 2 January 2027, after the develop half was scored ([output](develop.txt)) and before the test half was.

The site learns a league from three seasons: the one that is played and the two before it. In `tools/leagues.py` it said
that more of them hardly change what is forecast. On 10,170 games of the seasons that began in 2018, 2020, 2022 and 2024, seven
seasons lowered the half Brier score by 0.00079 and five by 0.00048.

**What is scored, once:** the seasons that began in 2019, 2021, 2023 and 2025 of the same eight leagues, with the same code.
Some of these games are in the past of develop seasons, but none was scored.

**The rule.** The site learns its soccer leagues from seven seasons, as far as its sources have them, if for seven less three

1. the 95% interval of the half Brier score over all games is below 0,
2. the log loss is lower over all games, and
3. no league has an interval of the half Brier score above 0.

If seven fails and five passes the same three, it is five. Else three stay. Ice hockey, American football and the cups are not
in this test and stay as they are.
