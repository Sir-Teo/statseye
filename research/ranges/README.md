# Season ranges and strength in play, on real games

December 24, 2026 · [Plan](plan.md) · [Results](results.json) · [Files](files.sha256) · [Decision](../decisions.md)

**Knowing who plays makes a forecast at halftime better: it passed. Ranges of a season put right for the filter's
doubt were no nearer to what they state than as the filter tells them: that did not pass.** The plan, the leagues
and the code were pushed at `2db31c7` before a result was fetched, and the count was made once.

## Strength in play: passed

Log loss of the result from halftime, smaller is better. Intervals are 97.5% ones, by weeks.

| League | Games | Table alone | With strength | Difference |
|---|---:|---:|---:|---|
| 3. Liga, soccer, 2011 to 2020 | 3,793 | .8538 | .8452 | −.0085 [−.0127, −.0045] |
| VFL, Australian football, 1949 to 1959 | 1,200 | .5306 | .4892 | −.0413 [−.0553, −.0270] |
| Mean of the two | | | | **−.0249 [−.0323, −.0175]** |

It was better in both. These are two leagues, the fewest the plan takes. The three others had a halftime score in
86 to 94% of a season's games, under the 95% asked for, and were left out before the count. Nothing here compares it with a
price or with any other model, and no moment but halftime was asked.

## Ranges of a season: not passed

The share of teams, in percent, whose points at the end lay in a range that was to hold 80%, beside the share the
range itself stated. `Times` is how many times as unsure strengths were taken to be.

| League | Seasons | Times | Stated as told | Held as told | Stated put right | Held put right |
|---|---:|---:|---:|---:|---:|---:|
| 3. Liga | 10 | 1.14 | 82.3 | 79.2 | 82.3 | 81.2 |
| Segunda Division | 3 | 1.09 | 82.0 | 84.1 | 82.0 | 86.4 |
| Serie B | 3 | 1.10 | 82.4 | 83.3 | 82.3 | 85.7 |
| Ligue 2 | 2 | 1.09 | 82.3 | 82.5 | 82.3 | 83.8 |
| NHL | 15 | 1.06 | 82.4 | 87.8 | 82.4 | 87.8 |
| VFL | 11 | 2.11 | 87.7 | 79.9 | 87.7 | 84.1 |
| Volleyball, men | 3 | 1.19 | 90.3 | 92.6 | 90.2 | 92.6 |
| Volleyball, women | 3 | 1.76 | 89.2 | 84.3 | 89.6 | 84.3 |
| All together | 50 | 1.36 | 84.2 | 82.6 | 84.2 | 84.5 |

Put right, ranges were nearer by −0.05 points, [−0.74, +0.97], averaged over leagues. No sport was worse by over 3 points.

- **The ranges were good as told**: over 50 seasons of eight leagues they stated 84% and held 83%. There was little to put
  right, and on invented leagues there had been more. The ranked probability score is the same to three figures (3.847), and so nearly is the
  loss of the title chance (1.320 and 1.317).
- In the VFL, where the doubt found was largest, the ranges held 80% as told and 84% put right, of 88% stated. That is
  one league of eight looked at afterwards, and no claim.
- The test could have missed a gain. The plan said so beforehand: it passed in one of six invented sets.
- This says nothing of the app's NBA seasons, which come from another model and were not asked.

## What was changed between the plan and the count

How files are read, and nothing else: one 3. Liga game without a day was given the commonest day of its round, and
Bari, Avellino and Ascoli, each under two names in Serie B, were joined. No score had been looked at. All 74 league
seasons were whole, so none was left out.

## What follows

No default and no forecast shown to users changes. `FinishLive(before=...)` stays an option, now with evidence from
real games. `statseye.doubt` stays an option that has not been shown to help on real games. `play_out` works it out
when it is given none, as before: it did no harm here, and `wider=Wider(1.0, 0.0, 0.0, 0)` leaves it out.

The data are from OpenLigaDB (ODbL), openfootball (CC0), NHLData and volleystat on CRAN (CC0) and
AFL-Data-Analysis (MIT). No file is kept in the repository.
