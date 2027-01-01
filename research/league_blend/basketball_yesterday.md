# Basketball visitors who played yesterday

## Decision rule

Compare with v32, whose basketball forecast dates to [v30](basketball_gaps.md).
Use the same splits and decision rule. Develop on NBA seasons ending in
1990–2004 and 2017–22. Test on NBA 2023–26 and separately on the pooled
NBA 2005–15 and WNBA 2012–26 transfer games. Restart each season and
also keep continuous histories from 2017, 1990 and 2012 respectively.
Exclude the 2026–27 NBA. These games have appeared in earlier studies.
Keep the rule fixed after development.

Require lower game-weighted half Brier and natural log loss on recent
NBA, pooled transfer and the [wider basketball archive](archive.md)
under both histories. Across recent NBA and transfer games combined,
require more correct picks under each history and no net loss in the
wider archive under either history. Give joint favorites equal credit.
The archive overlaps development and evaluation. Report transfer leagues,
[swings in form](swing.md) and changes in favorites separately.

Use at least two earlier results including a win. Use the archive's
usual 20-game minimum for continuous history there. Withhold every game
on the forecast date. Keep Quick, Adaptive, draw estimates, debuts,
training and other sports unchanged.

## Development and calculation

On non-neutral fixtures where the visitor played yesterday, the
[existing rest adjustment](sports.md) favors a host that last played
two to nine days earlier. It makes no change if both teams played
yesterday. We explored earlier venues, rest, margins, recent results
and several weights. In both development blocks, the host won more
often than expected if the visitor played at home yesterday, and less
often if the visitor played away yesterday, when the host had the rest
advantage. If both played yesterday the host also won more frequently
than expected. The records cannot establish travel distances or fatigue.

Keep the existing rest and [weekly workload](workload.md) effects.
For a non-neutral fixture, require the visitor to have played yesterday
and the host within the last nine days, all in the same season. Add
0.10 to the final decisive home win log odds if both played yesterday.
Otherwise add 0.10 if the visitor played at home yesterday and subtract
0.10 if it played away. In this second case skip a neutral or ambiguous
previous venue. Do not use the new adjustment for learning earlier
matchup gaps or form. Development gains reflect selection among rules.

Both losses fell in both development periods under each history. Across the two
periods the trial gained eight correct picks with restarts and six with
continuous history.

## Evaluation

**Keep v32.** The trial made both probability scores worse on recent NBA
and pooled transfer games under both histories. Across those two samples,
it gained 12 correct picks in 21,377 games with restarts and lost 25 in
21,471 with continuous history. The recent NBA lost five under each history.

| Sample | History | Games | Half Brier, v32 → trial | Log loss, v32 → trial | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.2131619 → 0.2131999 | 0.6141930 → 0.6142184 | 35 | −5 |
| NBA 2023–26 | Continuous | 4,920 | 0.2114875 → 0.2115094 | 0.6106233 → 0.6106395 | 41 | −5 |
| NBA 2005–15 | Restart | 13,253 | 0.2070826 → 0.2071078 | 0.6003544 → 0.6004445 | 144 | +14 |
| NBA 2005–15 | Continuous | 13,289 | 0.2048432 → 0.2048833 | 0.5953109 → 0.5954534 | 129 | −17 |
| WNBA 2012–26 | Restart | 3,212 | 0.2135635 → 0.2136598 | 0.6152582 → 0.6154594 | 11 | +3 |
| WNBA 2012–26 | Continuous | 3,262 | 0.2116251 → 0.2117285 | 0.6112739 → 0.6114875 | 9 | −3 |
| Pooled transfer | Restart | 16,465 | 0.2083469 → 0.2083860 | 0.6032618 → 0.6033736 | 155 | +17 |
| Pooled transfer | Continuous | 16,551 | 0.2061798 → 0.2062324 | 0.5984570 → 0.5986136 | 138 | −20 |

The changes are uncertain. In 20,000 paired resamples of whole league-seasons,
the 95% intervals for both losses and correct pick rates included zero
in each of the four required evaluation comparisons. The intervals for
half Brier change were −0.000291 to +0.000300 and −0.000303 to +0.000279
in the recent NBA, then −0.000121 to +0.000224 and −0.000107 to +0.000233
in pooled transfer, with restarts first.

After swings in form, both scores improved in 1,338 recent NBA games
and worsened in 4,142 transfer games under both histories. Across those
5,480 games the trial gained four correct picks with restarts and lost
nine with continuous history. These rows overlap the full samples.

### Which games explain the difference?

In 7,033 non-neutral games at least one team had played the previous day
in the same season. The [v30 matchup adjustment](basketball_gaps.md)
improved both probability scores over v29 on these games combined and
added 18 correct picks with restarts and 16 with continuous history.
The gains differed by sample. Both scores improved on the 1,461 recent
NBA games. On the 5,572 transfer games half Brier rose under both histories,
and log loss improved only with restarts.

| History on the 7,033 games | Half Brier, v29 → v32 → trial | Log loss, v29 → v32 → trial | Correct, v29 → v32 → trial |
|---|---:|---:|---:|
| Restart | 0.206982 → 0.206913 → 0.207031 | 0.600124 → 0.599943 → 0.600223 | 4,716 → 4,734 → 4,746 |
| Continuous | 0.204953 → 0.204922 → 0.205061 | 0.595197 → 0.595087 → 0.595466 | 4,761 → 4,777 → 4,752 |

The trial changed probabilities in 5,468 games. In the remaining
1,565 games only the host had played yesterday or the visitor's
schedule did not meet the rule.

| Teams that played yesterday | Games | Host wins | Restart host forecast, v32 → trial | Continuous host forecast, v32 → trial | Net correct, restart / continuous |
|---|---:|---:|---:|---:|---:|
| Both | 1,474 | 57.46% | 57.42% → 59.51% | 57.59% → 59.65% | −1 / −8 |
| Visitor only, at home | 1,633 | 64.30% | 63.60% → 65.57% | 63.90% → 65.84% | +6 / −4 |
| Visitor only, away | 2,361 | 62.01% | 63.01% → 60.99% | 62.98% → 61.00% | +7 / −13 |

When both played yesterday, v32 already tracked the observed home win
rate closely. Raising it by two percentage points accounted for most
of the increase in half Brier under each history. For visitors who
played away yesterday, half Brier fell but log loss rose slightly under
both histories. Against rested hosts, v32 still underrated the host after a visitor
home game and overrated it after a visitor road game. In both cases the
trial moved the forecast past the observed win rate. We did not select another weight from these results.

### Wider archive

| History | Games | Half Brier, v32 → trial | Log loss, v32 → trial | Favorites changed | Net correct |
|---|---:|---:|---:|---:|---:|
| Restart | 68,029 | 0.2053357 → 0.2052710 | 0.5963083 → 0.5961823 | 898 | +64 |
| Continuous | 68,431 | 0.2030883 → 0.2030920 | 0.5911447 → 0.5911890 | 799 | +1 |

With restarts the NBA through 1989 and the ABA accounted for 54 of the
64 additional correct picks. With continuous history the ABA gained 24
and the NBA and WNBA together lost 23. The 95% intervals for the accuracy
change over 98 league-seasons were +0.005 to +0.187 percentage points
with restarts and −0.074 to +0.080 with continuous history. This archive
starts the recent NBA history in 2022 and uses the 20-result minimum
for continuous history.

## Reproduction

Run from the project root with the [local study inputs](README.md).

```sh
python -m research.league_blend.basketball_yesterday --development
python -m research.league_blend.basketball_yesterday --check
python -m research.league_blend.basketball_yesterday_groups
```

The [trial](basketball_yesterday.py) checks the [evaluation](basketball_yesterday.csv),
[archive](basketball_yesterday-archive.csv), [favorite changes](basketball_yesterday-switches.csv)
and joint decision. The [group replay](basketball_yesterday_groups.py)
checks all three models against the stored league scores before grouping
games. It prints forecasts and scores in v29, v32 and trial order.
The three slopes show how half Brier and log loss initially change
when mixing in the trial probabilities, then how log loss initially
changes when scaling the log odds adjustment. All three slopes were
negative on recent NBA and pooled transfer games under both histories.
This suggests the full adjustment was too large. Smaller weights would
need a separate evaluation.
