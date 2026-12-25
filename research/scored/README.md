# Scores that are played out, beside real ones

[Your own league](../../docs/own.md#sides-that-are-level) can part level sides by what they scored. For that each game to come gets a score that goes with its margin. This folder looks at whether those scores make sense.

**It is a check of sense and no claim of accuracy.** Every season here was read by earlier studies, nothing was planned beforehand, and no guess stood beside it. The files are those of [the count of 93 seasons](../owned/README.md).

```bash
python -m research.scored.check tables
python -m research.scored.check looks
```

## Finished tables

With `--level "margin, scored"` and the points that were taken away, **44 of 45 finished soccer tables are the published ones from the first place to the last.** In eight of them two sides were level on points and goal difference, and goals scored put them in the published order:

| Season | Level on points and goal difference |
|---|---|
| Premier League 2016-17 | Leicester, Stoke |
| Premier League 2020-21 | Newcastle, Wolverhampton |
| Bundesliga 2015-16 | Darmstadt, Bremen |
| Bundesliga 2019-20 | Köln, Augsburg |
| Eredivisie 2021-22 | Groningen, Go Ahead Eagles |
| League One 2012-13 | Bury, Hartlepool |
| League One 2014-15 | Fleetwood, Peterborough |
| League Two 2020-21 | Port Vale, Stevenage |

**The one that is not is Ligue 1 2023-24.** Metz and Lorient were level on 29 points and a goal difference of -23. Lorient scored 43 and Metz 35. That season Ligue 1 looked at the games between them before goals scored. They had won one each by one goal, and Metz stood first by goals scored away in those two games. That rule is not there.

Five more seasons were left out. No published table was kept for them, or it could not be matched with the results: Premier League 2012-13 and 2013-14, Bundesliga 2012-13, Ligue 1 2016-17 and 2019-20.

## The second half of past seasons

Each season was played out 1,000 times from the day half of its games were over, with nothing later known.

- **Scored a game** and **spread** are of both sides together.
- **Within 80%** is the share of sides whose sum of goals or points came inside the range that 80% of the played out seasons had.
- **Level** is how many pairs of sides ended level on points and margin, over all those seasons. Goals or points scored parted all of the real ones and nearly all of the others.

| League | Games | Scored a game, real | played out | Spread, real | played out | Within 80% | Level, real | played out |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Premier League | 1,879 | 2.75 | 2.71 | 1.62 | 1.65 | 81% | 2 | 1.3 |
| Bundesliga | 1,525 | 3.03 | 2.95 | 1.74 | 1.73 | 78% | 2 | 1.3 |
| Ligue 1 | 759 | 2.70 | 2.67 | 1.60 | 1.64 | 80% | 0 | 0.6 |
| Eredivisie | 611 | 2.90 | 2.95 | 1.64 | 1.74 | 79% | 1 | 0.4 |
| League One | 541 | 2.62 | 2.57 | 1.62 | 1.61 | 83% | 1 | 0.5 |
| League Two | 1,091 | 2.33 | 2.57 | 1.54 | 1.59 | 75% | 1 | 1.1 |
| Handball-Bundesliga | 320 | 55.77 | 55.96 | 6.50 | 6.71 | 70% | 0 | 0.1 |
| NFL | 1,286 | 45.26 | 46.24 | 13.90 | 14.05 | 67% | 3 | 2.6 |
| AFL | 973 | 163.49 | 165.01 | 31.66 | 33.15 | 77% | 0 | 0.2 |
| WNBA | 1,116 | 165.21 | 164.33 | 18.48 | 18.39 | 66% | 0 | 0.1 |
| NBA | 5,984 | 199.33 | 197.81 | 20.70 | 21.31 | 78% | 0 | 0.3 |

**What went less well.** In the NFL, the WNBA and handball the ranges are too narrow. League Two was played out with a quarter of a goal a game too many. In soccer the two scores of a real game went a little against each other (correlations of -0.16 to 0.01), and hardly so in the played out ones (-0.06 to 0.08). Big wins are played out too seldom in soccer: wins by four or more were 4.3% of games in the last five Premier League seasons counted, and 7.2% in truth. In the Bundesliga it was 5.4%, and 10.1% in truth. That comes from how margins are drawn, which this word leaves as it was. So goals can come out a little low.

Sharing the doubt about a side's scoring over its games helps a little. Without it the share within 80% was 79% for the Premier League, 74% for the Bundesliga, 62% for the NFL and 62% for the WNBA. For League Two it was 75% either way.
