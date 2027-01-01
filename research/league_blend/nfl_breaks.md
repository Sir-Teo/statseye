# American football confidence after short and long breaks

## Decision rule

Compare one fixed adjustment against [v39](v39.csv), which uses
[v33](nfl_experience.md) for American football. Use the pinned NFL
regular seasons from 1999–2014 for development. Require lower
game-weighted half Brier and natural log loss in 2015–25 with each
of the three histories below. These seasons have appeared in earlier
studies. Keep the rule fixed after development.

* Restart every season and score after two earlier results.
* Restart in 2015, 2017 and every second season thereafter and score
  after 20 earlier results in the block.
* Carry history from 1999 and score after two earlier results.

Require a prior decisive result, use automatic draws and withhold the
whole date. Preserve all favorites including ties, draw probabilities,
Quick, Adaptive, the original rating updates, each team's first game
this season and all other sports. Report seasons, early games and
paired intervals from 20,000 whole-season resamples.

Repeat the [partial 2026 check](nfl_experience.md) separately using
only that season through December 10, once starting after two results
and once after 20. Also check the 133 postseason games from 2015–25
as a separate sample under each history. Learn all earlier regular
season and playoff dates in each block for this check. The postseason
games are outside the regular-season benchmark but share teams and
training data with it. Keep both checks separate from selection.

## Calculation

For each team count days since its last recorded game this season.
Require both gaps to be between four and 16 days inclusive. Assign
−1 for four to six days, zero for seven to ten and +1 for 11 to 16.
Dates cannot establish how much rest the players actually had.

Let z be v39's log home win odds given a decisive game. Add 0.10
times the host's value minus the visitor's value, clipped to ±0.15
and then multiplied by the smaller of one and |z| / 0.40. Keep
the draw probability. Skip games with draw probability at least
one third or a difference between win probabilities of at most
10⁻¹⁵. The shift cannot remove more than 37.5% of the original
absolute log odds. The same calculation applies at neutral sites.

## Development

We compared calendar gaps, recent venues, results, opponent records,
earlier forecasts and margins. In games with exactly one team coming
off an 11–16 day break and the other on a shorter eligible gap, the
team with the longer break won 52.81% against 49.06% expected with
restarts. When only one team had a gap of four to six days, its
opponent won 47.28% against 45.83% expected. These groups overlap.

We varied the long-break threshold from ten through 13 days and
the step from 0.05 through 0.15. The 11-day threshold and 0.10 step
reduced both losses under each history in 1999–2006 and again in
2007–14. The larger step gave bigger pooled improvements but helped
both scores in fewer season and history combinations. Gains were
smaller in the final four seasons. These comparisons favor the chosen
rule and make the development gains optimistic.

| Development | Games | Changed | Half Brier, v39 → trial | Log loss, v39 → trial |
|---|---:|---:|---:|---:|
| Restart | 3,857 | 931 | 0.220263 → 0.220015 | 0.638518 → 0.637953 |
| Two seasons | 3,830 | 911 | 0.218757 → 0.218523 | 0.635223 → 0.634641 |
| Continuous | 4,058 | 931 | 0.218166 → 0.217955 | 0.632919 → 0.632398 |

## Regular-season results

**Keep v39.** Half Brier increased in each 2015–25 comparison.
Log loss also increased with restarts and two-season blocks and
fell slightly with continuous history. The adjustment preserved
every favorite and draw probability. The same games recur across
histories, so the rows should be read separately.

| History | Games | Changed | Half Brier, v39 → trial | Log loss, v39 → trial | Correct |
|---|---:|---:|---:|---:|---:|
| Restart | 2,763 | 675 | 0.2283303 → 0.2284311 | 0.6632742 → 0.6634562 | 1,701 |
| Two seasons | 2,712 | 658 | 0.2268943 → 0.2269284 | 0.6632798 → 0.6633144 | 1,701 |
| Continuous | 2,895 | 675 | 0.2248133 → 0.2248193 | 0.6586668 → 0.6586466 | 1,849 |

The [annual results](nfl_breaks.csv) show lower half Brier in eight
of eleven seasons with continuous history, but the increases in
the other three outweighed those gains. The paired 95% intervals
for both losses include zero under each history.

| History | Seasons with lower half Brier | Half Brier change | Log loss change |
|---|---:|---:|---:|
| Restart | 5 | −0.000145 to +0.000340 | −0.000377 to +0.000710 |
| Two seasons | 6 | −0.000242 to +0.000326 | −0.000579 to +0.000678 |
| Continuous | 8 | −0.000223 to +0.000251 | −0.000570 to +0.000552 |

With restarts, both losses fell for games with 2–19 or 20–99 earlier
league results but rose after 100. The two-season comparison showed
the same split at 100. In the full restart sample, the slope of
half Brier at v39 toward the trial probabilities was +0.00001810.
Half Brier is convex in probabilities, so averaging the two forecasts
at any positive trial weight would still fail that comparison. This
calculation applies only to averages of the two forecasts.

### Partial 2026

Both losses fell in the partial season. The previous benchmark's
second row uses only the 2026 data with a 20-game minimum, despite
its label of continuous in the file. It carries no earlier seasons.

| Minimum earlier results | Games | Changed | Half Brier, v39 → trial | Log loss, v39 → trial |
|---|---:|---:|---:|---:|
| 2 | 192 | 55 | 0.232768 → 0.231560 | 0.685484 → 0.682841 |
| 20 | 163 | 51 | 0.227444 → 0.226023 | 0.678712 → 0.675578 |

## Separate playoff check

The [postseason replay](nfl_postseason.py) verifies the same schedule
pin and includes the playoffs in training only for this separate
comparison. It evaluates all 133 playoff games in the 2015–25 seasons
under each history. The postseason rows of the schedule do not enter
the main comparison.

| History | Games | Changed | Half Brier, v39 → trial | Log loss, v39 → trial | Correct |
|---|---:|---:|---:|---:|---:|
| Restart | 133 | 42 | 0.217453 → 0.215818 | 0.627488 → 0.623800 | 86 |
| Two seasons | 133 | 42 | 0.217203 → 0.215447 | 0.626697 → 0.622827 | 86 |
| Continuous | 133 | 42 | 0.217033 → 0.215741 | 0.625024 → 0.622190 | 87 |

A follow-up [breakdown by round](nfl_postseason.csv) found that
39 of the 42 changes came in divisional games. Three came in the
wild-card round. None came in conference championships or Super Bowls.
The table splits the 44 divisional games by whether the host had a
wild-card game. The replay applies these labels after forecasting.

| Divisional host | Games | Changed | Half Brier with restarts | Half Brier with two seasons | Half Brier with continuous history |
|---|---:|---:|---:|---:|---:|
| Had a bye | 32 | 32 | 0.183414 → 0.179195 | 0.181545 → 0.176770 | 0.188901 → 0.185691 |
| Played wild-card round | 12 | 7 | 0.236979 → 0.231636 | 0.244416 → 0.239037 | 0.247607 → 0.242739 |

Both losses fell in each group under each history. Because the team
with the longer break may also have qualified for a bye on the basis
of its performance, these few games cannot isolate a causal effect
of rest. The playoff results do not justify a separate adjustment.

## Reproduce

Use the [local inputs](sports.md#reproduce). The [trial](nfl_breaks.py)
checks the control for each history, season and early-game group
against the [v33 replay](nfl_experience.csv). The regular-season
totals for restart and continuous history also have to match v39.
The playoff replay checks round counts, disjoint dates, scoring
coverage and all aggregate scores.

```sh
python -m research.league_blend.nfl_breaks --development
python -m research.league_blend.nfl_breaks --check
python -m research.league_blend.nfl_postseason --check
```
