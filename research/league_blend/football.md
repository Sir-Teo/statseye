# Reassessing earlier opponents in American football

## Decision rule

Compare with the v5 American football Blend on the same games. Use the
[existing NFL split](sports.py), developing on 1999–2014 and evaluating
2015–25. Separately test a new college setting on the [college calendar](../field/college.md),
developing on 2017–23 and evaluating 2024–26 through December 10, 2026 UTC.
Use only final scores, the scheduled home side, neutral indicator, team IDs,
season and date. Group college kickoffs by Eastern date, including postseason,
and release each date together before the following date. The college sample
uses the schedule independently of play-by-play availability.

For each setting require lower game-weighted half Brier and natural log loss
under both season restarts and continuous history before offering the change.
Decide separately for each competition. Keep draw probabilities, Quick and
Adaptive identical. Use the same initial history requirement as the eight-sport
test, two earlier games including a win. Report fractional top picks, including
any decline, and paired variation by season. No further fitting to evaluation
scores. These archives have been used in previous studies. This is a
retrospective check, with no prospective or market claim.

## Fixed calculation

Accumulate each team's margins less a venue allowance of 0.15 times the
pre-date root mean square margin. Clip the raw margins to 2.5 times that scale
(3 for college) once available. After each full date, update all teams together
four times. A team's rating is the sum of its adjusted margins, its opponents'
latest ratings once per matchup, and its prior times the penalty, divided by its
game count plus the penalty. Fix each team's prior for the season at 60% of its
previous rating with a penalty of six games, or 85% and two games for college.

In the NFL trial, average the v5 decisive log odds with twice the rating gap
divided by scale plus 0.30 at home, clipping the rating estimate to ±4. For
college use 2.5 times the gap, with weight 0.50 + 0.20s, where s is 400 divided
by 400 plus the number of games in earlier seasons. Add the following terms
in college only, capping their sum at ±2.

- For non-neutral hosts, (0.15 + 0.55s) times exp(−games this season / 200).
- The log ratio of appearances after adding one to each count, clipped to ±2
  and multiplied by 0.30 + 0.30s.
- The difference in home minus road counts, each divided by appearances plus
  five, multiplied by 0.70 + 0.30s. Neutral games count as appearances only.

The college setting assumes uneven schedules and comparable coverage to the
archive. Some teams appear almost exclusively as visitors. These signals can
be misleading with a partial file. Penalties, carry, clipping, mixing weights,
recency and schedule effects were explored on development data.

## Results

**Only the college setting passed.** The new `college-football` option
reduced both probability losses in each pooled history. The NFL trial
worsened both losses with continuous history and lost picks under both
histories. It remains in the research script. This study left the
`american-football` setting unchanged. A [later study](openings.md)
tested extra weight on the existing margin estimate in short histories.

| Evaluation | Games | Half Brier, v5 → trial | Log loss, v5 → trial | Top picks, v5 → trial | Change in credit |
|---|---:|---:|---:|---:|---:|
| College, season restarts | 2,823 | 0.191150 → 0.183663 | 0.564708 → 0.547045 | 71.79% → 72.19% | +11.5 |
| College, continuous | 2,840 | 0.164246 → 0.164178 | 0.490510 → 0.488777 | 74.79% → 74.89% | +3 |
| NFL, season restarts | 2,763 | 0.228489 → 0.228242 | 0.663760 → 0.663045 | 61.67% → 61.45% | −6 |
| NFL, continuous | 2,895 | 0.224834 → 0.225289 | 0.658725 → 0.659601 | 63.87% → 63.25% | −18 |

Quick and Adaptive averaged 0.188308 and 0.200967 half Brier on the
college restarts. With continuous history, **Quick had the lowest half
Brier** at 0.163959, followed by the college trial and Adaptive at 0.172989.
The college trial had the lowest log loss and highest pick accuracy in
both comparisons. Each history includes many of the same games. Keep
them separate from one another and from the eight-sport benchmark.

| College season | Restart games | Δ half Brier | Δ log loss | Δ picks | Continuous games | Δ half Brier | Δ log loss | Δ picks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2024 | 961 | −0.008480 | −0.020162 | +10.5 | 965 | +0.000482 | −0.000617 | −3 |
| 2025 | 953 | −0.005534 | −0.012509 | −6 | 958 | −0.000714 | −0.002135 | +7 |
| 2026, partial | 909 | −0.008483 | −0.020424 | +7 | 917 | +0.000026 | −0.002486 | −1 |

Resampling whole seasons 20,000 times, the paired 95% intervals for change
in college half Brier were −0.008483 to −0.005534 with restarts and
−0.000714 to +0.000482 with continuous history. Both pick intervals include
zero. With three seasons the intervals mainly show sensitivity to the mix
of years. The 2025 season accounts for all of the continuous half Brier gain.

## Which part helped?

Recompute the decisive odds on the same pregame inputs with one change
disabled at a time. Neither addition affects the subsequent calibration
updates. “Rating only” retains the new opponent rating and its blend weight.
“Schedule only” adds the venue and appearance terms directly to v5.

| College model | Restart half Brier | Restart log loss | Continuous half Brier | Continuous log loss |
|---|---:|---:|---:|---:|
| v5 | 0.191150 | 0.564708 | 0.164246 | 0.490510 |
| Rating only | 0.191495 | 0.565552 | 0.164471 | 0.491831 |
| Schedule only | 0.187121 | 0.554535 | 0.164529 | 0.489525 |
| Both | 0.183663 | 0.547045 | 0.164178 | 0.488777 |

The schedule terms helped on their own with restarts. The rating alone
increased both losses under both histories. Combining them gave the lowest
losses among these four versions. The schedule alone had slightly more
correct picks with continuous history (75.00% versus 74.89%). These are
diagnostics on the same games.

## Reproduce

Use the NFL archive from the [eight-sport comparison](sports.md#reproduce)
and the [pinned](../field/campus.json) `calendar_YEAR.parquet` files in
`.data/field/college`. The [replay](football.py) verifies the local checksums
and prints aggregate scores. No play files are needed.

```sh
python -m research.league_blend.football --development
python -m research.league_blend.football --check
python -m research.league_blend.sports --version v5 --check --workers 4
```

College schedules from [SportsDataverse](https://github.com/sportsdataverse/sportsdataverse-data)
(ESPN college football schedules, CC BY 4.0 for SportsDataverse's own work).
Underlying provider terms apply separately. The replay converts kickoff times
to calendar dates, filters completed games and summarizes forecast errors.
