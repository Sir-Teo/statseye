# Plan: are the play-off chances of the NFL right as often as told?

Written on 2 January 2027, before any of this was scored. The rules for who is level are in `tools/playoffs.py`. They gave the right sides and pairs for all 48 conferences from 2002
to 2025. The chances come from the engine as it is, with nothing set for this, so there is nothing to choose and no half to develop on.

**What is told, once:** all 22 seasons from 2003 to 2025 but 2022, in which a game was never played. Each is played out 10,000 times from the results up to five, ten and
fourteen weeks after its first game, learned from that season and the two before, as the site does it. For making the play-offs, winning the division, the first seed and
the Super Bowl it is told how often each happened by the chance told. The half Brier score stands beside that of the same chance for
all: 12 or 14 of 32, 1 of 4, 1 of 16 and 1 of 32. Making the play-offs is also set beside "who would be in if it ended today".

It goes on the site whatever it says, unless a chance to make the play-offs scores worse than the same chance for all. Then only the seeds of today would be shown.
