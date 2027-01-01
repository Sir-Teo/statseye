# Australian football margins against shared opponents

## Decision rule

Use the [Australian football winner benchmark](afl_favorites.md)
against v46. The last change to AFL forecasts was [v29](afl_month.md).
Develop on 2008–17 and freeze one adjustment before scoring 2018–24.
Require lower game-weighted half Brier and natural log loss and at
least as much correct-pick credit with season restarts and separately
with continuous history from 2008. Split credit among tied favorites.

Use automatic draws without promotion. Require at least two earlier
results including a win. Withhold the entire UTC match date. Preserve
both input forecasts, draw probabilities, debuts, rating updates and
all other sports. Report seasons, paired intervals resampling whole
seasons and matches where the adjustment supports or opposes the
favorite. These seasons have appeared in earlier experiments. This
is a retrospective assessment. Keep the calculation fixed after
evaluation.

## Fixed calculation

For an upcoming game between H and A, find every opponent both
teams have played this season. For each such opponent, pair every
earlier H game against it with every earlier A game against it.
Give each pair weight one divided by the number of pairs for that
opponent, then discard pairs unless H and A both hosted, both
visited or both played at neutral venues. This limits the total
weight of any one opponent to one. It does not assume that teams
listed as hosts played on the same physical ground.

For each remaining pair, subtract A's margin from H's margin, divide
by the root mean square margin available before the forecast date
and clip to [−1, 1]. Skip the change without a positive scale.
Let D be the weighted sum of the clipped differences and W the
sum of retained weights. Add the following to H's log odds of a
win conditional on a decisive result.

    0.10 × D / (4 + W)

The four extra units of weight reduce the effect of a short schedule.
The change has absolute value below 0.10, can switch the favorite
and does not feed back into the ratings.

## Development

The [earlier margin study](afl_margins.md) found weaker results for
shared opponents with continuous history. We compared all pairings,
matching and opposing venue roles, home or away games alone, matches
near one another in time and recent games. We compared margins,
clipped differences, results, points scored and points allowed, with
and without subtracting the current rating difference. We examined
both halves of 2008–17 as well as individual seasons.

With matching roles, the clipped difference at 0.10 gained one
correct pick under each history. Multipliers of 0.20, 0.30 and 0.40
each lost picks under at least one history. This sensitivity and the
number of comparisons make the development gains uncertain.

In [development](afl_shared_development.csv), half Brier fell from
0.202659 to 0.202546 and log loss from 0.622706 to 0.622433 on
1,875 games with restarts. With continuous history on 1,900 games,
half Brier fell from 0.195717 to 0.195645 and log loss from 0.605324
to 0.605142. Each loss improved in eight of ten seasons in each history.

## AFL 2018–24

**Keep v46.** Both [pooled comparisons](afl_shared.csv) failed.
With restarts the trial got one of the four switched picks right
against three for v46. With continuous history both got four of
nine right. Losses also rose on the games with unchanged favorites.

| History | Games | Affected | Half Brier, v46 → trial | Log loss, v46 → trial | Correct picks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Restart | 1,345 | 955 | 0.216384 → 0.216468 | 0.653338 → 0.653562 | 879 → 877 |
| Continuous | 1,359 | 962 | 0.211274 → 0.211320 | 0.643083 → 0.643210 | 905 → 905 |

With restarts, the increase in half Brier came from the 715 games
where the rule strengthened the favorite. With continuous history
it came from the 250 games where it weakened the favorite. The
loss differences are small. Resampling whole seasons in pairs
20,000 times gave the following 95% intervals for trial minus v46.

| History | Half Brier | Log loss | Correct picks, percentage points |
| --- | ---: | ---: | ---: |
| Restart | −0.000040 to +0.000252 | −0.000051 to +0.000579 | −0.401 to +0.144 |
| Continuous | −0.000103 to +0.000231 | −0.000237 to +0.000543 | −0.629 to +0.536 |

The [log loss slopes](paired.py) at zero weight on the log-odds
change were +0.0001923 and +0.0000980 respectively. Since log loss
is convex along this path and the draw estimate is fixed, no smaller
positive multiplier would rescue the rule on these matches. The
slopes for a linear blend of the two sets of probabilities were also
positive for both losses in both histories.

## Reproduce

Use the [pinned local inputs](sports.md#reproduce). The [replay](afl_shared.py)
checks Quick and Adaptive on each game and verifies the v46 AFL
control against [the previous AFL change](afl_month.csv) by season
and overall.

```sh
python -m research.league_blend.afl_shared --development --check
python -m research.league_blend.afl_shared --check
```
