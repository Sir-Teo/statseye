# Home advantage and both teams’ scoring margins in college football

## Decision rule

Follow the [college football benchmark](football.md) against
[v39](v39.csv). Its college forecasts date to [v32](college_home.md).
Develop on 2017–23 and evaluate one fixed rule in 2024–26 through
December 10, 2026 UTC. Include available postseason games, keep each
Eastern date together and start scoring after two earlier results
including a win. Use automatic draws and no promotion. These seasons
have appeared in earlier historical comparisons.

Require lower game-weighted half Brier and natural log loss both with
season restarts and with continuous history from 2017. Report correct
picks with shared credit for tied favorites, each season, both directions
of adjustment and paired season intervals. Preserve Quick, Adaptive,
draws, neutral fixtures, debuts, all rating updates and other sports.
Do not retune on the evaluation games.

## Calculation

For each team sum its scoring margins from all earlier games this
season, including neutral games. Count each margin from that team's
perspective. Divide the sum by the team's game count plus two. Adding
two games at zero margin reduces the effect of short records. Add the
two teams’ estimates and divide by Adaptive's root mean square margin
available before today's games. Denote this value by M.

For a non-neutral game, take n as the shorter of the teams’ game counts
this season. Add the following shift to v39 home win log odds conditional
on a decisive outcome.

```text
clip(0.20 × M, −0.30, 0.30) × clip((n − 2) / 4, 0, 1)
```

The adjustment begins after both teams have played three games and
reaches full weight at six. Skip it without a positive scale. Keep
the draw probability. A positive sum raises the host's chance even
when the visiting team's estimate is the larger of the two. This
tests whether home advantage varies with the strength of the matchup.

## Development

We compared opponents’ prior home and away schedules, results, recent
venues, earlier forecasts and scoring margins. We varied the number of
appearances required, the transition to full weight, the margin cap
and the size of the change. Applying the full change from the first
appearance raised both losses in early games. With four or more earlier
games per team, v39 gave home teams about 58% with restarts when the
two margin estimates summed to a negative value. They won about 56%.
For positive values, home teams won about 59% against 57% expected.

The gradual adjustment at 0.20 improved both losses in every development
season under both histories and gained picks overall. A weight of 0.25
reduced pooled losses further but lost that season consistency. Capping
each earlier margin at three times the current scale made little
difference. Use raw margins and limit the final shift. Selection on
these seasons makes the development results optimistic. Margin totals
also reflect schedule strength and can be sensitive to incomplete files.

Half Brier fell from 0.180634 to 0.180095 and log loss from 0.537658 to
0.536345 across 5,892 development games with restarts. Six more picks
were correct. With continuous history, half Brier fell from 0.167207 to
0.166622 and log loss from 0.499224 to 0.497711 across 5,923 games.
Eight more picks were correct. Both histories changed forecasts for
3,690 games.

## Results on 2024–26

**Keep v39.** The trial raised half Brier and lost four correct picks
in each history. Log loss fell slightly with season restarts and rose
with continuous history. Both probability losses fell in the partial
2026 season. They rose in 2024 with both histories. In 2025, restart
log loss fell slightly and the other three comparisons worsened.

| Season | History | Games | Half Brier, v39 → trial | Log loss, v39 → trial | Picks changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| All | Restart | 2,823 | 0.1817377 → 0.1817688 | 0.5415691 → 0.5414817 | 56 | -4 |
| 2024 | Restart | 961 | 0.1844286 → 0.1845800 | 0.5476408 → 0.5481256 | 18 | -2 |
| 2025 | Restart | 953 | 0.1742029 → 0.1744851 | 0.5226283 → 0.5225998 | 23 | -1 |
| 2026 (partial) | Restart | 909 | 0.1867923 → 0.1864330 | 0.5550076 → 0.5542536 | 15 | -1 |
| All | Continuous | 2,840 | 0.1633035 → 0.1634332 | 0.4868720 → 0.4869878 | 42 | -4 |
| 2024 | Continuous | 965 | 0.1672132 → 0.1674086 | 0.4940815 → 0.4945260 | 15 | +1 |
| 2025 | Continuous | 958 | 0.1591894 → 0.1596281 | 0.4771224 → 0.4776312 | 14 | -6 |
| 2026 (partial) | Continuous | 917 | 0.1634872 → 0.1632250 | 0.4894706 → 0.4888300 | 13 | +1 |

The two histories overlap. In 20,000 paired whole-season resamples,
the 95% intervals for the half Brier change were −0.000359 to +0.000282
with restarts and −0.000262 to +0.000439 with continuous history.
For log loss the intervals were −0.000754 to +0.000485 and −0.000641
to +0.000509. Just three seasons limit what these intervals can tell
us about future performance.

### When did the adjustment help?

In 2017–23 the adjustment improved both scores on average in both
directions. In 2024–26 raising the home chance overshot the actual
win rate and increased both losses under both histories. Lowering it
improved both scores, though this group lost five correct picks with
continuous history. The model’s average chance can be well calibrated
and still pick fewer winners in close games.

| History | Home chance | Games | v39 | Trial | Hosts won | Change in half Brier | Change in log loss | Net correct |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Restart | Raised | 1,246 | 57.99% | 59.69% | 58.75% | +0.000211 | +0.000164 | −10 |
| Restart | Lowered | 537 | 57.93% | 56.64% | 56.42% | −0.000327 | −0.000839 | +6 |
| Continuous | Raised | 1,246 | 58.43% | 60.20% | 58.75% | +0.000466 | +0.000791 | +1 |
| Continuous | Lowered | 537 | 57.77% | 56.42% | 56.42% | −0.000394 | −0.001222 | −5 |

### Why did half Brier reverse?

After scoring the fixed trial, we separated the effect of the direction
of the correction from the cost of its size. Let Δ be the trial's
probability vector minus v39's, and let e be v39's vector minus the
observed outcome vector. For any fraction f of the probability change,
the difference in half Brier is exactly

```text
f × mean(e · Δ) + f² × mean(Δ · Δ / 2).
```

The first term is negative when a small move tends to correct earlier
errors. The second is always nonnegative. The table gives both terms
at the full change, with averages taken over every scored game.
The [replay](college_margins.py) checks the identity game by game.

| Seasons | History | Linear term | Squared change | Net change |
|---|---|---:|---:|---:|
| 2017–23 | Restart | −0.0007942 | +0.0002554 | −0.0005388 |
| 2017–23 | Continuous | −0.0008415 | +0.0002561 | −0.0005854 |
| 2024–26 | Restart | −0.0002458 | +0.0002769 | +0.0000311 |
| 2024–26 | Continuous | −0.0001735 | +0.0003032 | +0.0001297 |

The changes were of similar size across periods, but they aligned
much less closely with actual forecast errors in the later seasons.
For example, in continuous games where the trial raised home chances,
the linear term weakened from −0.0017441 to −0.0000798. In games
where it lowered them the term went from −0.0006568 to −0.0007324.
The overall direction still helped at small fractions, while the full
change overshot. A smaller probability adjustment would need a fresh
evaluation before adoption. This calculation does not establish a
gain in correct picks or test a smaller coefficient in log odds.

## Reproduce

Use the [pinned calendar setup](football.md#reproduce). The replay
checks both input forecasts and draw probabilities for each game
and compares the control with [v32](college_home.csv) by season and
overall. The [paired scores](college_margins.csv) include both
directions of the adjustment and every season.

```sh
python -m research.league_blend.college_margins --development
python -m research.league_blend.college_margins --check
```
