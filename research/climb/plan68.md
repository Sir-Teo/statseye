# Plan 68: a pair is told by the strength of each of its two (W671)

Written before any forecast on the games below was scored.

**What was looked at.** In sports of pairs, partners change. `statseye.adapt.fit` took every new pair for a stranger, also where both of it had played many matches with others. In beach volleyball 5 to 17% of the times a pair turns up it is for the first time, and in the American tour both of six in ten such pairs are known. W649 dropped a strength of each person learned from results, as it gave .0003 at best. That was in team sports, where a club stays and one more or less says little. In pairs it had never been asked.

**What changes.** Where every side that is seen again had the same people, a side is nothing but its people. Each has then a strength of their own, and a side is the sum of them over the root of how many they are, which leaves the spread between sides as it was. All else is the same filter: how far apart people are, how they drift, where one who is new begins, and how often each was seen. Totals go by the same people.

- It is not chosen by how well it does, so it costs no second search. It is read off the names: every game names its people, no side ever had others, at least 50 of the times a side was seen it had been seen before, and some have two or more. In 145,000 stretches of 20 to 400 games out of 29 groups of team sports it never came out so. At 20 such times it did once.
- The user gives the names in `Contest.people`, as for clubs, and nothing else. `settings.each` tells that it is so.

**Tried on used games** and left out: a part of the strength left to the pair itself (no clear gain, and worse the larger it was from 1,000 games on), people further apart than pairs are, a newcomer who begins nearer the level of the partner (−.0003), and four other weights of how often each was seen (none better).

**On used games**, the beach volleyball of W670, 101,400 forecasts through this study's code:

| Change in the log loss of who won | |
|---|---:|
| All | −.0169 [−.0189, −.0150] |
| Where a pair is new | −.0293 [−.0339, −.0248] |
| Where both pairs are known | −.0098 [−.0112, −.0084] |
| After 100, 400, 1,000 and 2,500 games | −.0110, −.0125, −.0201, −.0239 |
| Beside names of pairs alone, with nobody named | −.0501 [−.0556, −.0445] |

Beating a margin −.0070 [−.0082, −.0059], beating a total −.0035 [−.0044, −.0028].

**The test.** Two sports of pairs of which nothing here was ever forecast.

- *Tennis doubles, men*, the main tour, 2000 to 2009 and 2010 to 2020, matches of up to three sets that were played to the end. From Jeff Sackmann's archive (CC BY-NC-SA 4.0), for private research. All of a tournament carry its first day and none learns from another of the same one. They are out one week later, or two for Masters, the four large ones and any other of level G or M.
- *Badminton*, men, women and mixed, the World Tour from 2018 to March 2021. The file is given to the public domain by who made it, from the pages of the federation. **It has a fault:** the second pair of every match has one of its two twice. The other is taken to be whom that one played with as the first pair in the same tournament (about half of them), or else on the nearest day, and where there is none the match is left out (4 to 5%). So some partners are wrong. That was seen and settled from the names alone.

100, 400, 1,000 and 2,500 past games, up to 600 games after each and up to twelve windows a size. The margin is in sets, the total in games or points. There is no exact score to tell.

**Three ways**, all with `fit` as it is: names of pairs alone; people named, as it ships today, which counts how often each was seen; and each of the two.

**The losses.** The log loss of who won; the mean log loss of beating nine margins, and nine totals. Whole weeks are drawn anew for the 95% intervals.

**The rule.** It ships if, against what ships today with the same names given,

1. who wins is wholly below zero on the mean of the two sports, and in tennis by itself, whose names are whole;
2. beating a total is not wholly above zero on that mean;
3. no history is both wholly worse and worse by more than .005 in who wins.

What is told whatever it is: each history, each size, where a pair is new and where both are known.
