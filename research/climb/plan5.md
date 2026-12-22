# W595 · Who is missing, and what the box score says

December 22, 2026. Written after tuning on development games and before any held-out game was scored with these inputs. Committed locally on a branch before the count. It is not pushed.

W594 improved tennis and left the NBA and NFL where they were. This round asked what those two miss.

## What was learned on development games

- **Box scores alone add nothing.** Weighed against the closing line, a box score tells .33 of the NBA gap where the margin tells .27, and .25 against .20 in the NFL. As one more measurement for the filter it gained .0002 and .0001 over an equal search. The filter reads past closing lines, and the market had already read the box scores.
- **Absences were underrated in the NBA.** What the filter missed moved with the minutes ruled out (t = −23). The rotation gives a missing star's minutes to team-mates whose ratings lie too near his. The size of the loss is now a factor of its own.
- **Part of the gap is out of reach.** In 12% of NBA games a player's status changed after the cutoff, 30 minutes before the start. Those games hold about 30% of what is left between the filter and the price.

## Candidates, each beside an equal search with nothing added

| Study | Added | Objective | Equal search | Gain, first and second half |
|---|---|---:|---:|---:|
| `nba-both` | Points and minutes ruled out, the largest loss, little left to play for late in a season, past prices in `recall`, the box score | .58847 | .58953 | .0009, .0012 |
| `nfl-both` | Players ruled out weighed by snaps, starter, coach, week off, past prices in `recall`, the box score | .65269 | .65378 | .0004, .0018 |
| `soccer-moved` | Past prices in `recall`, beside line-ups | .97759 | .97777 with line-ups | .0003, .0001. Not taken |

About ten combinations were tried, and both that are taken pass the bar of .001 narrowly. The held-out count decides.

## The count

- **NBA:** 2017–18 to 2022–23 and part of 2026–27. Earlier models were scored on all but one of these seasons, so this is a **reused** hold-out. **2021–22 was only ever a warm-up and has never been scored.** It is also told by itself.
- **NFL:** regular seasons 2001 to 2014 and 2026 to week 15, reused. Snap counts start in 2013 and injury reports in 2009, so before that only the other additions are at work. 2013, 2014 and 2026 are also told by themselves.
- **Primary, one for each sport:** log loss less that of the shipped settings, whole weeks resampled, intervals adjusted for two. A gain is claimed, and a preset ships, only for an interval wholly below zero. Whatever comes out is reported.

[sixth.py](sixth.py) scores it once.

**Result:** [results6.json](results6.json). Neither gain is claimed and neither preset ships. NBA −.0004 [−.0023, +.0015] on 7,412 games, NFL −.0010 [−.0021, +.0000] on 3,770, where the upper end is just above zero.
