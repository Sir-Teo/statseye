# NFL home advantage and recent game totals

## Decision rule

Follow the [NFL benchmark](nfl_points.md) against [v43](v43.csv).
Use regular seasons 1999–2014 for development and score the fixed
rule on 2015–25. Withhold every result on the forecast date. Use
automatic draws and no promotion. Score after at least one win and
the minimum number of earlier results given below.

Require strictly lower game-weighted half Brier and natural log loss
with season restarts from two earlier results, two-season blocks from
2015 after 20 results and continuous history from 1999 after two
results. Require identical favorites including ties. Keep draws,
Quick, Adaptive, rating updates, season debuts, neutral games and other
sports unchanged. Show early samples, seasons and paired intervals
resampling whole seasons. These historical games have appeared in
previous trials. Do not retune after scoring them.

Report the partial 2026 regular season through December 10 from two
and 20 earlier results with history from that season only. Separately
score the 133 playoff games from 2015–25 under all three histories,
including earlier playoff games in training. Neither check enters
the decision.

## Calculation

Require both teams to have played this season. Take each team's
two most recent games in that season. If they include one home and
one away appearance with complete scores, subtract total points in
the away game from total points in the home game. Use both teams'
points in each game. Give a team zero if either game is missing,
neutral, has an unknown total or shares its date with another
appearance by the same team. Give zero for two games in the same role.

Add the two differences. Divide by the earlier root mean square
margin used by Adaptive to obtain D. Let z be the existing home win
log odds conditional on a decisive result. Add the following to z.

```text
clip(0.05 × D, −0.15, +0.15) × min(1, |z| / 0.40)
```

Skip the calculation without a positive scale, for draw chances of
one third or more, or when home and away probabilities are within
1e-15. The adjustment cannot remove more than 37.5% of the distance
to even odds. Higher totals in recent home games favor the host.

## Development

The [Australian football trial](afl_scoring.md) prompted a check
of recent venue differences in the NFL. Comparing only the visitor's
own scoring in the same direction raised NFL log loss in both halves
of the development period under all three histories. We examined
points for, points against, margins and totals for each side and
both sides together. We compared windows of two to 16 games.
Summing the two teams' differences in game totals over their last
two appearances lowered both losses in 1999–2006 and 2007–14 under
each history.

We tried weights of 0.025, 0.05, 0.075 and 0.10. The weight of 0.05
improved both scores more than 0.025 under each history and had
lower restart and continuous log loss than either larger weight.
For each loss, 12 of 16 seasons improved with restarts, 13 in
two-season blocks and 12 with continuous history. These games
informed selection, so the development gains are optimistic.

| Development | Games | Half Brier, v43 → trial | Log loss, v43 → trial |
|---|---:|---:|---:|
| Restart | 3,857 | 0.220263 → 0.219939 | 0.638518 → 0.637786 |
| Two-season | 3,830 | 0.218757 → 0.218382 | 0.635223 → 0.634353 |
| Continuous | 4,058 | 0.218166 → 0.217870 | 0.632919 → 0.632255 |

## Regular seasons 2015–25

**Keep v43.** Both probability losses rose under all three histories.
The trial changed probabilities in 2,170 games under each history.
It preserved every favorite.

| History | Games | Half Brier, v43 → trial | Log loss, v43 → trial | Correct |
|---|---:|---:|---:|---:|
| Restart | 2,763 | 0.228330 → 0.228552 | 0.663274 → 0.663749 | 61.56% |
| Two-season | 2,712 | 0.226894 → 0.227109 | 0.663280 → 0.663697 | 62.72% |
| Continuous | 2,895 | 0.224813 → 0.224981 | 0.658667 → 0.659009 | 63.87% |

In the [regular-season scores](nfl_venue.csv), all 205 restart games
with 2–19 previous results were unchanged. Both losses rose in every
available 20–99 and 100+ group. Omitting any one season from scoring
still left both losses higher under each history. Even a smaller
positive adjustment would raise log loss on these games. The initial
mean slopes were positive for both linear probability mixtures and
multipliers on the final log odds change, and log loss is convex
along both paths.

With 20,000 paired resamples of whole seasons, all 95% intervals for
trial minus v43 included zero. The three histories overlap.

| History | Half Brier interval | Log loss interval |
|---|---:|---:|
| Restart | −0.000174 to +0.000624 | −0.000425 to +0.001422 |
| Two-season | −0.000144 to +0.000595 | −0.000459 to +0.001342 |
| Continuous | −0.000128 to +0.000459 | −0.000450 to +0.001120 |

## Separate checks

In the partial 2026 regular season the trial raised log loss from
0.685484 to 0.690675 over 192 games after two results and from
0.678712 to 0.684826 over 163 games after 20. Half Brier rose too.

In the [playoffs](nfl_venue_postseason.csv), 99 of 133 forecasts
changed under each history. Both losses fell under all three histories
but each improved in only five of 11 seasons. Omitting the 13 playoff
games of the 2021 season from scoring reversed all six gains. This
kept those games in training. The playoff evidence is too fragile
to support a separate rule.

## Reproduce

With the [local NFL input](sports.md#reproduce), run the
[regular-season replay](nfl_venue.py) and the [playoff replay](nfl_postseason.py).
The [study tests](../test_league_blend_study.py) check the omitted
seasons against the saved tables.

```sh
python -m research.league_blend.nfl_venue --development
python -m research.league_blend.nfl_venue --check
python -m research.league_blend.nfl_postseason --venue --check
```
