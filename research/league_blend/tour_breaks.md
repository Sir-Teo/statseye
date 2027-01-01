# Tennis opponents who played during a player's break

## Decision rule

Use the [tennis confidence benchmark](tour_field.md) against
[v37](v37.csv). Develop on 2025 ATP and WTA matches. Freeze one
rule before scoring the 2026 matches. Require lower match-weighted
half Brier and natural log loss across both tours combined, first
with a season restart and separately with history from 2025.
Keep every favorite including ties, Quick, Adaptive, draws, learning,
first appearances, non-neutral matches and other sports unchanged.

Withhold the entire UTC date. Start scoring after two earlier results
including a win. Report both tours, paired weekly intervals and a
replay requiring three calendar days before using a result. These
are retrospective comparisons on previously studied matches. Do
not retune on the evaluation games.

## Calculation

Before each match day, label a player as active if they played on
one of the three preceding calendar days, including day three.
A player with no earlier matches counts as inactive.

For each player, look at matches in the preceding 365 days in which
the player was inactive at the start of that day. Count how often
their opponent was active then. Divide by the number of those
matches plus two. Include first appearances in these historical
counts. A later result cannot change a past label.

For neutral matches between returning players with a draw probability
below one third, let z be the first player's log odds of winning
given a decisive result. For the two rates R1 and R2 use the shift

```text
clip(0.30 × (R1 − R2), −0.15, 0.15) × min(1, |z| / 0.30)
```

Add the shift to z and redistribute only the decisive probability.
The shift is at most half the distance to even odds. Leave gaps of
10⁻¹⁵ or less between win probabilities unchanged so that rounding
cannot turn a narrow advantage into a tie. A change in
the frequency of these matchups can reflect the tournament schedule,
entry rules or incomplete records. The model uses scores and dates
alone and cannot tell why a player did not play.

## Development

We compared all earlier matches with those following breaks, the
reverse matchup, wins and losses separately, inactivity cutoffs
from two to seven days, lookbacks of 60, 180 and 365 days, offsets
and weights. The three-day cutoff with the full year of available
history lowered half Brier on both tours in the first 180 days and
again in the remaining matches. The gains were larger early. A 0.50
weight gave a larger pooled gain but overshot the win rate later
in the season. At 0.30 the player receiving the increase in those
later matches won 60.59% against 59.32% expected by v37 and 60.55%
by the trial. Selection among alternatives makes these gains optimistic.

Across 5,865 development matches, half Brier fell from 0.225134
to 0.224520 and log loss from 0.640889 to 0.639513. Of the 3,729
matches with a changed forecast, the player who received a higher
probability won 2,278 times. The original forecasts expected 2,175
of those wins and the trial expected 2,223.

## Evaluation

**Adopt the adjustment in experimental Blend v38.** Both probability
losses fell on the pooled tours under both standard histories. The
gains were larger with restarts. With continuous history the ATP
log loss rose slightly. No favorite changed and the two histories
overlap.

The [paired scores](tour_breaks.csv) compare v37 with v38. The
standard replay uses results through the preceding UTC date.
The delayed replay requires at least three calendar days between
a result and the forecast. This can also delay the first eligible
forecast after a restart.

| Delay | History | Tour | Matches | Changed forecasts | Half Brier, v37 → v38 | Log loss, v37 → v38 |
|---|---|---|---:|---:|---:|---:|
| 1 day | Restart | ATP | 2,808 | 1,983 | 0.2274170 → 0.2268972 | 0.6462795 → 0.6452244 |
| 1 day | Restart | WTA | 2,702 | 1,789 | 0.2186842 → 0.2179379 | 0.6257231 → 0.6237278 |
| 1 day | Restart | Both | 5,510 | 3,772 | 0.2231346 → 0.2225037 | 0.6361991 → 0.6346829 |
| 1 day | Continuous | ATP | 2,810 | 2,422 | 0.2197911 → 0.2197263 | 0.6297901 → 0.6299319 |
| 1 day | Continuous | WTA | 2,705 | 2,259 | 0.2129258 → 0.2127249 | 0.6125640 → 0.6119771 |
| 1 day | Continuous | Both | 5,515 | 4,681 | 0.2164238 → 0.2162923 | 0.6213411 → 0.6211254 |
| 3 days | Restart | ATP | 2,798 | 1,920 | 0.2282703 → 0.2278672 | 0.6484397 → 0.6476970 |
| 3 days | Restart | WTA | 2,686 | 1,739 | 0.2200074 → 0.2193973 | 0.6285245 → 0.6268665 |
| 3 days | Restart | Both | 5,484 | 3,659 | 0.2242232 → 0.2237187 | 0.6386855 → 0.6374945 |
| 3 days | Continuous | ATP | 2,810 | 2,413 | 0.2207030 → 0.2207934 | 0.6319569 → 0.6325307 |
| 3 days | Continuous | WTA | 2,705 | 2,235 | 0.2145077 → 0.2144777 | 0.6159149 → 0.6158246 |
| 3 days | Continuous | Both | 5,515 | 4,648 | 0.2176644 → 0.2176957 | 0.6240886 → 0.6243367 |

## Confidence and uncertainty

On the 3,772 changed forecasts with restarts, the mean probability
of the favorite rose from 64.33% to 65.13%. Favorites won 64.87%.
On the 4,681 changed forecasts with continuous history, the mean
rose from 66.58% to 67.37%, although favorites won only 65.33%.
The improvement in individual probability scores thus came with
more overconfidence in the average continuous forecast.

With a three-day delay, both losses fell with restarts and rose
with continuous history. The WTA gains with continuous history
were too small to offset the ATP setback. A file with missing or
late scores may give a different indication of recent activity.

The table shows the middle 95% of changes in loss, v38 minus v37,
from 20,000 resamples of whole calendar weeks. Each draw keeps
both tours and both forecasts together, weighting matches equally.
The intervals for continuous history include zero. The archives
cover only one evaluation season.

| Delay | History | Weeks | Half Brier change | Log loss change |
|---|---|---:|---:|---:|
| 1 day | Restart | 49 | −0.000981 to −0.000273 | −0.002382 to −0.000639 |
| 1 day | Continuous | 49 | −0.000527 to +0.000282 | −0.001236 to +0.000831 |
| 3 days | Restart | 48 | −0.000867 to −0.000141 | −0.002099 to −0.000292 |
| 3 days | Continuous | 49 | −0.000364 to +0.000438 | −0.000825 to +0.001339 |

## Other sports and reproduction

In the [eight-sport comparison](v38.csv), the other seven sports
kept identical forecasts. Across 33,720 matches with season restarts
half Brier fell from 0.2493761 to 0.2492730 and log loss fell from
0.7604736 to 0.7602258. Across 34,043 matches with continuous history
half Brier fell from 0.2458508 to 0.2458294 and log loss fell from
0.7522585 to 0.7522236. The [433-season archive](archive.md)
excludes tennis.

Use the [local inputs](sports.md#reproduce) and [pinned tennis
scores](../universal/tennis.md). The [replay](tour_breaks.py)
checks the [earlier tennis scores](tour_losses.csv) and [v37](v37.csv).
It independently reconstructs the activity labels from past dates
and compares each forecast with v38 to within 10⁻¹², including in
the delayed replay.

```sh
python -m research.league_blend.tour_breaks --development
python -m research.league_blend.tour_breaks --check --workers 4
python -m research.league_blend.sports --version v38 --check --workers 4
python -m research.league_blend.sports --version v38 --generic --check --workers 4
python -m research.league_blend.archive --version v38 --check --workers 4
```
