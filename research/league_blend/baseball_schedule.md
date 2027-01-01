# Baseball season records adjusted for opponent strength

## Decision rule

Compare one fixed change to [v35](v35.csv) under the
[baseball season record benchmark](baseball_records.md). Use MLB
2004–13 and 2020–22 for development. Evaluate 2014–19 and 2023–25
separately, once restarting each season and once with continuous
history from 2004 and 2020 respectively. Withhold complete dates
including doubleheaders and start scoring after two earlier league
results including a win. The evaluation years have informed earlier
studies. They cannot provide a fresh test of future performance.

Require lower game-weighted half Brier and natural log loss in all
four comparisons. Preserve every favorite, including ties, so that
correct picks remain unchanged overall and after [swings in form](swing.md).
Preserve draw probabilities, Quick, Adaptive, all learning, debuts and
other sports. Report swing games separately. Resample whole seasons
20,000 times for paired uncertainty intervals.

## Calculation fixed before evaluation

Count games this season at full weight and the immediately preceding
season at one third weight, as in [v25](baseball_records.md). Give
each game a value from the team's perspective.

- Start with +1 for a win, −1 for a loss or zero for a tie.
- Add the signed run margin divided by the league margin scale
  available before today's games. Use that same scale for all past games.
- Subtract 0.16 at home or add 0.16 away. Leave neutral games alone.

Divide the weighted sum by 60 plus the weighted game count to get
each team's initial rating. Revisit the same games once and add the
opponent's initial rating to each game value. Use the same weights
and denominator. A team that played stronger opponents receives a
higher rating than its unadjusted record would suggest.

Take the difference between the host's and visitor's revised ratings.
Add 0.16 unless the venue is neutral. Move v35's home win log odds
given a decisive outcome one eighth of the way toward this target.
Cap the move at 0.20 and half the original absolute log odds. Keep
v35 if either team has no record, the scale is unavailable or the set
of most likely outcomes would change.

## Development

We examined wins, raw and capped margins, signed square roots of margins
and combinations. We compared different amounts of shrinkage, omitting
the preceding season, one pass over opponents and solving the ratings
simultaneously. These choices favor the development results.

Moving one quarter of the way toward the combined target without
protecting favorites lost 14 correct picks with restarts and eight
with continuous history across both development periods. Preserving
favorites and using one eighth improved both losses in all four
comparisons even after dropping any one season. The one-quarter move
with protected favorites failed that last check for continuous history
in 2020–22. The smaller adjustment still raised half Brier slightly
after swings in that period with continuous history.

## Evaluation

**Adopt the combined adjustment in experimental Blend v36.** Both
losses fell in all four comparisons, with the smallest improvement
in 2014–19 under continuous history. The two histories overlap.
Across both periods, half Brier fell from 0.2445492 to 0.2445325 in
21,809 games with restarts and from 0.2435526 to 0.2435447 in 21,866
games with continuous history. No favorite changed, including joint
favorites. The gains measure the full adjustment. These comparisons
cannot isolate the effect of accounting for opponents.

| MLB seasons | History | Games | Half Brier, v35 → v36 | Log loss, v35 → v36 |
|---|---|---:|---:|---:|
| 2014–19 | Restart | 14,539 | 0.2444886 → 0.2444721 | 0.6826951 → 0.6826629 |
| 2014–19 | Continuous | 14,577 | 0.2435793 → 0.2435769 | 0.6807742 → 0.6807709 |
| 2023–25 | Restart | 7,270 | 0.2446706 → 0.2446533 | 0.6823715 → 0.6823350 |
| 2023–25 | Continuous | 7,289 | 0.2434991 → 0.2434804 | 0.6799077 → 0.6798702 |

Only the recent MLB comparison with restarts improved on both
measures in every season. Both intervals included zero in each
of the other three comparisons. A negative change means lower loss.

| MLB seasons | History | Seasons with lower half Brier | Paired 95% interval for half Brier change | Paired 95% interval for log loss change |
|---|---|---:|---:|---:|
| 2014–19 | Restart | 3 of 6 | −0.000048 to +0.000012 | −0.000096 to +0.000026 |
| 2014–19 | Continuous | 3 of 6 | −0.000027 to +0.000022 | −0.000054 to +0.000047 |
| 2023–25 | Restart | 3 of 3 | −0.000023 to −0.000010 | −0.000051 to −0.000019 |
| 2023–25 | Continuous | 2 of 3 | −0.000036 to +0.000002 | −0.000076 to +0.000005 |

### After a swing in form

In the 4,742 games after swings in 2014–19, both losses rose with
either history. In the corresponding 2,365 games in 2023–25, both
fell with either history. Pooled over these 7,107 games, half Brier
rose by 0.0000003 with restarts and by 0.0000087 with continuous
history. All four paired intervals included zero for both losses.
These games are subsets of the [evaluation sample](baseball_schedule.csv).

## Eight-sport benchmark

The [eight-sport comparison](v36.csv) includes the recent MLB seasons.
Baseball was the only sport whose probabilities changed. Across 33,720
games with restarts, mean half Brier fell from 0.2493860 to 0.2493823
and log loss from 0.7604947 to 0.7604869. Across 34,043 games with
continuous history, half Brier fell from 0.2458586 to 0.2458546 and
log loss from 0.7522764 to 0.7522684. Both histories kept the same
set of favorites in every game.

## Reproduction

Follow the [MLB input instructions](records.md#reproduction) and
run from the repository root.

```sh
python -m research.league_blend.baseball_schedule --development
python -m research.league_blend.baseball_schedule --check
python -m research.league_blend.sports --version v36 --check
python -m research.league_blend.sports --version v36 --generic --check
python -m research.league_blend.archive --version v36 --check
```

The [replay](baseball_schedule.py) computes each opponent's strength
from individual results and checks the [implementation](../../src/statseye/league_blend.py),
which stores season totals and opponent counts. It checks v35 scores
against [the previous baseball version](baseball_records.csv) and
verifies that no favorite changes. The [wider archive](archive.md) includes development games and both
evaluation periods.

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
