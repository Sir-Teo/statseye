# Recent wins in basketball and rest in baseball

## Decision rule

Compare each adjustment separately against the [v6 forecasts](opponents.md).
Require lower game-weighted half Brier and log loss both with season restarts
and continuous histories, in both the standard evaluation and the transfer
sample for that sport. Inspect picks and individual leagues. Retain the
existing probabilities in a sport if either check fails. No further tuning
on the evaluation or transfer games. These are retrospective checks of
already studied histories, including seasons in the [archive](release.md).

| Sport | Development | Standard evaluation | Transfer |
|---|---|---|---|
| Basketball | NBA 1990–2004 and 2017–22 | NBA 2023–26 | NBA 2005–15 and WNBA 2012–26 pooled |
| Baseball | MLB 2004–13 and 2020–22 | MLB 2023–25 | MLB 2014–19 |

NBA labels use the season end year. Continuous histories begin with the
corresponding development block, except the WNBA starts in 2012. Exclude
the current date from every forecast. Hold draws and both input models fixed.

* Basketball uses win and loss counts to distinguish repeated wins from
  occasional large margins. For each returning team use wins minus losses
  in its last 60 games divided by games plus two. A draw contributes zero.
  If a date straddles the boundary, use its mean per game for that date.
  Let d be the home record minus the away record. Before applying rest,
  add 0.15 × (d − 0.30 × z) to conditional winner log odds z, limited to
  ±0.20. Skip the adjustment if either side is new. The subtraction accounts
  for strength already reflected in the model.
* Baseball uses the existing rest comparison with a smaller shift. If one
  side played yesterday and the other last played two to nine days ago,
  add 0.04 to conditional log odds for the rested side.

Development explored several record lengths, capped and rescaled margins,
recent workload and venue. A weekly workload effect looked weaker in recent
baseball. A one-day difference in game counts was more consistent. Use
the existing rest rule to avoid inferring rest from a missing history.

## Basketball results

**Keep the record adjustment for basketball.** Both losses fell in recent
NBA seasons, the earlier NBA block and the WNBA, in both histories. The
change in most likely winners was small and mixed. The WNBA lost two
correct picks under either history. Tied favorites split credit.

| History | Games | Half Brier, v6 → v7 | Log loss, v6 → v7 | Change in correct picks |
|---|---:|---:|---:|---:|
| Restart, NBA 2023–26 | 4,912 | 0.213745 → 0.213606 | 0.615542 → 0.615168 | +4 |
| Continuous, NBA 2023–26 | 4,920 | 0.211932 → 0.211862 | 0.611675 → 0.611507 | −1 |
| Restart, NBA 2005–15 | 13,253 | 0.207546 → 0.207311 | 0.601378 → 0.600853 | +4 |
| Continuous, NBA 2005–15 | 13,289 | 0.205152 → 0.205039 | 0.595932 → 0.595708 | +1 |
| Restart, WNBA 2012–26 | 3,212 | 0.214133 → 0.213779 | 0.616596 → 0.615764 | −2 |
| Continuous, WNBA 2012–26 | 3,262 | 0.211930 → 0.211859 | 0.611971 → 0.611882 | −2 |
| Restart, pooled transfer | 16,465 | 0.208831 → 0.208573 | 0.604347 → 0.603762 | +2 |
| Continuous, pooled transfer | 16,551 | 0.206488 → 0.206383 | 0.599093 → 0.598896 | −1 |

The recent NBA result is sensitive to the season. Half Brier fell in three
of four seasons with restarts and only one with continuous history. The
continuous 95% interval for the difference ranged from −0.000313 to
+0.000081, resampling whole seasons 20,000 times with both forecasts paired.
Four seasons give limited information about uncertainty. In the older NBA
block, half Brier fell in all 11 seasons with restarts and nine with continuous
history. In the WNBA it fell in 10 and 11 of 15 seasons respectively.

In the broader [433-season replay](archive.md), the basketball change
also improved both losses. It gained 25 correct picks over 68,029 restart
games but lost 42 over 68,431 continuous games. These samples overlap the
ones above. The evidence for better winner selection is mixed.

The [eight-sport benchmark](sports.py) includes the recent NBA games.
The seven other sports were unchanged. Half Brier fell from 0.2497141 to
0.2496939 over 33,720 restart games and from 0.2460834 to 0.2460734 over
34,043 continuous games. Log loss fell from 0.7614731 to 0.7614187 and
from 0.7528164 to 0.7527920 respectively. Both paired intervals across sports
include zero because only one sport changed. The histories overlap.

## Baseball results

**Keep the existing baseball model.** Despite a small improvement in the
transfer period and eight more correct picks in the recent continuous
history, both losses rose in the standard evaluation under both histories.

| History | Games | Half Brier, v6 → trial | Log loss, v6 → trial | Change in correct picks |
|---|---:|---:|---:|---:|
| Restart, MLB 2023–25 | 7,270 | 0.244761 → 0.244801 | 0.682562 → 0.682642 | −2 |
| Continuous, MLB 2023–25 | 7,289 | 0.243601 → 0.243642 | 0.680118 → 0.680199 | +8 |
| Restart, MLB 2014–19 | 14,539 | 0.244554 → 0.244546 | 0.682827 → 0.682811 | +6 |
| Continuous, MLB 2014–19 | 14,577 | 0.243628 → 0.243622 | 0.680873 → 0.680861 | −1 |

## Reproduction

Use the [local archives](README.md#comparison-protocol), including the
[registered WNBA and earlier NBA files](../owned/plan.md), and the same
[recent inputs as v6](opponents.md). Run from the repository root with
the compiled filters. Compare [v6](v6.csv) and [v7](v7.csv) separately.

```sh
python -m research.league_blend.records --workers 4
python -m research.league_blend.sports --version v6 --check --workers 4
python -m research.league_blend.sports --version v7 --check --by-league --workers 4
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
