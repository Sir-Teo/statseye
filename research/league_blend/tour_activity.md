# Tennis confidence and recent activity

## Decision rule

Use the [tennis confidence benchmark](tour_breaks.md) against
[v38](v38.csv). The earlier comparison showed overconfidence
with continuous history. Use 2025 ATP and WTA scores to develop
one rule. Fix it before the 2026 replay, then leave it unchanged.
Both seasons have appeared in earlier studies.

Require lower match-weighted half Brier and natural log loss across
the two tours combined with a season restart and separately with
history from 2025. Preserve every favorite including ties, both
input forecasts, draws, earlier rating updates, first appearances,
non-neutral fixtures and all other sports. Score after two prior
results including a win and withhold every match on the current UTC
date. Report each tour, paired weekly intervals and a replay with
a reporting delay of three calendar days. Inspect the predicted
and actual win rates of favorites in both activity groups.

## Calculation

For each returning player, check whether the player has a recorded
result in the four preceding calendar days, including day four.
Allow this window to cross seasons. Count a win, loss or draw.
Use the date played, even when the result was reported later.

In a neutral match between two returning players, let z be the
v38 log odds of the first player winning given a decisive outcome.

* If both players played recently, increase the magnitude of z by
  0.10 times the smaller of one and |z| / 0.30.
* If neither played recently, reduce the magnitude of z by
  0.15 times the same factor.
* If exactly one played recently, make no adjustment.

Keep the draw probability and divide the remaining probability
using the new odds. Skip the change if the draw probability reaches
one third or the two win probabilities differ by at most 10⁻¹⁵.
The change cannot remove more than half of the original gap in
log odds. Dates alone cannot establish a tournament round or the
reason for a break.

## Development

We compared forecast confidence by player experience, time since
the last appearance, activity of both players, earlier opponents
and agreement between the input models. The 2025 favorites were
underestimated when both players had played recently and
overestimated when neither had. Both patterns appeared on each
tour in the first 180 days and again in the remaining matches.

We tried windows from two to seven days and varied the size and
taper of the shift. The four-day split reduced both losses in each
activity group. A 0.15 increase for two active players gave a larger
pooled loss reduction. We chose 0.10 for this group because the
larger increase overshot the observed average across the two groups
when both players had ten or more appearances. Across those 2,121
matches, favorites won 63.60% against 63.39% expected by v38, 63.60%
by the chosen rule and 64.16% with the larger increase. Selection on
these games makes the development results optimistic.

In 5,865 development matches, half Brier fell from 0.224520 to
0.223668 and log loss from 0.639513 to 0.637643. The average
forecast across all 4,027 changed matches moved very little.
The two groups moved in opposite directions.

| 2025 activity | Changed matches | Favorite chance, v38 | Trial | Favorites won |
|---|---:|---:|---:|---:|
| Both active | 2,457 | 63.11% | 64.84% | 66.02% |
| Neither active | 1,570 | 63.02% | 60.28% | 59.36% |

## 2026 evaluation

**Adopt the fixed rule in experimental Blend v39.** Across the two
tours combined, half Brier and log loss fell under both histories.
Every favorite stayed the same, including ties. Pick accuracy remained
63.26% with restarts and 64.93% with continuous history. The gains
are small and uncertain. The normal next-day replay improved on the
ATP tour with restarts and on the WTA tour with continuous history.
In the other two comparisons both losses rose slightly.

The [paired scores](tour_activity.csv) count a match once per replay.
The two histories largely cover the same matches. The delay is the
time between playing a match and making its result available.

| Delay | History | Tour | Matches | Changed forecasts | Half Brier, v38 → v39 | Log loss, v38 → v39 |
|---|---|---|---:|---:|---:|---:|
| 1 day | Restart | ATP | 2,808 | 1,942 | 0.2268972 → 0.2266794 | 0.6452244 → 0.6447159 |
| 1 day | Restart | WTA | 2,702 | 1,896 | 0.2179379 → 0.2179732 | 0.6237278 → 0.6237489 |
| 1 day | Restart | Both | 5,510 | 3,838 | 0.2225037 → 0.2224100 | 0.6346829 → 0.6344341 |
| 1 day | Continuous | ATP | 2,810 | 2,142 | 0.2197263 → 0.2197860 | 0.6299319 → 0.6300184 |
| 1 day | Continuous | WTA | 2,705 | 2,097 | 0.2127249 → 0.2123681 | 0.6119771 → 0.6112459 |
| 1 day | Continuous | Both | 5,515 | 4,239 | 0.2162923 → 0.2161477 | 0.6211254 → 0.6208109 |
| 3 days | Restart | ATP | 2,798 | 1,873 | 0.2278672 → 0.2271767 | 0.6476970 → 0.6458395 |
| 3 days | Restart | WTA | 2,686 | 1,837 | 0.2193973 → 0.2198119 | 0.6268665 → 0.6278690 |
| 3 days | Restart | Both | 5,484 | 3,710 | 0.2237187 → 0.2235695 | 0.6374945 → 0.6370378 |
| 3 days | Continuous | ATP | 2,810 | 2,135 | 0.2207934 → 0.2196160 | 0.6325307 → 0.6293026 |
| 3 days | Continuous | WTA | 2,705 | 2,120 | 0.2144777 → 0.2144677 | 0.6158246 → 0.6156983 |
| 3 days | Continuous | Both | 5,515 | 4,255 | 0.2176957 → 0.2170909 | 0.6243367 → 0.6226300 |

### Where confidence changed

With next-day scores and continuous history, v38 gave favorites
65.96% across the 4,239 changed forecasts. V39 lowered this to 65.66%.
Favorites won 64.02%, so the forecasts remained overconfident.
With restarts the average fell from 63.41% to 63.28% and favorites
won 63.16%.

| History | Activity | Changed matches | Favorite chance, v38 | v39 | Favorites won | Change in half Brier | Change in log loss |
|---|---|---:|---:|---:|---:|---:|---:|
| Restart | Both | 2,263 | 63.43% | 65.10% | 63.54% | +0.000091 | +0.000167 |
| Restart | Neither | 1,575 | 63.38% | 60.66% | 62.60% | −0.000458 | −0.001110 |
| Continuous | Both | 2,306 | 66.47% | 68.19% | 65.48% | +0.000471 | +0.001205 |
| Continuous | Neither | 1,933 | 65.35% | 62.63% | 62.29% | −0.000974 | −0.002334 |

Reducing confidence when neither player had played recently accounted
for the gain. Increasing confidence when both had played recently hurt
both scores under both histories. This reverses the 2025 finding.
With three-day reporting, fewer players appeared active. The same
split persisted. For example, with continuous history half Brier rose
by 0.000724 in the 940 matches with two active players and fell by
0.001211 in the 3,315 with neither active. Removing the increase after
seeing these outcomes would require fresh evaluation.

### Matches completed without retirement

As a follow-up, we excluded 140 retirements from scoring in each
replay after making the forecasts. Both losses still fell across
the two tours in all four comparisons. Earlier results and model
updates stayed fixed.

| Delay | History | Matches | Half Brier, v38 → v39 | Log loss, v38 → v39 |
|---|---|---:|---:|---:|
| 1 day | Restart | 5,370 | 0.2208120 → 0.2206720 | 0.6309143 → 0.6305482 |
| 1 day | Continuous | 5,375 | 0.2140978 → 0.2139546 | 0.6160487 → 0.6157124 |
| 3 days | Restart | 5,344 | 0.2219941 → 0.2219105 | 0.6336247 → 0.6333527 |
| 3 days | Continuous | 5,375 | 0.2154081 → 0.2148675 | 0.6189222 → 0.6174481 |

### Uncertainty

We resampled whole weeks 20,000 times, keeping forecasts for the
same matches paired. Negative differences favor v39. The 95%
intervals for the standard replay include zero for both scores.

| Delay | History | Weeks | Half Brier difference | Log loss difference |
|---|---|---:|---:|---:|
| 1 day | Restart | 49 | −0.000499 to +0.000313 | −0.001166 to +0.000685 |
| 1 day | Continuous | 49 | −0.000687 to +0.000412 | −0.001561 to +0.000967 |
| 3 days | Restart | 48 | −0.000629 to +0.000331 | −0.001574 to +0.000660 |
| 3 days | Continuous | 49 | −0.001194 to −0.000003 | −0.003139 to −0.000268 |

## Wider checks and reproduction

In the [eight-sport replay](v39.csv) only tennis changed. Across
33,720 matches with restarts half Brier fell from 0.2492730 to
0.2492577 and log loss from 0.7602258 to 0.7601852. Across 34,043
matches with continuous history half Brier fell from 0.2458294 to
0.2458060 and log loss from 0.7522236 to 0.7521726. The
[433-season archive](archive.md) excludes tennis.

Use the [local inputs](sports.md#reproduce) and [pinned tennis
scores](../universal/tennis.md). The [replay](tour_activity.py)
checks the [previous comparison](tour_breaks.csv) and [v38](v38.csv).
It tracks each player’s last match date independently and compares
each forecast with the implementation to within 10⁻¹², including
in the delayed replay.

```sh
python -m research.league_blend.tour_activity --development
python -m research.league_blend.tour_activity --check --workers 4
python -m research.league_blend.sports --version v39 --check --workers 4
python -m research.league_blend.sports --version v39 --generic --check --workers 4
python -m research.league_blend.archive --version v39 --check --workers 4
```
