# Tennis matches on weekends after a break

## Decision rule

Use the [tennis confidence benchmark](tour_activity.md) against
[v39](v39.csv). Develop on ATP and WTA in 2025. Freeze one calculation
before scoring 2026, then leave it fixed. Require lower match-weighted
half Brier and natural log loss across the two tours combined with a
season restart and separately with history from 2025. Keep all favorites
including ties, draw estimates, Quick, Adaptive, rating updates, first
appearances, non-neutral forecasts and other sports unchanged.

Start scoring after two earlier results including a win. Withhold every
match played on the same UTC date. Report results by tour, paired weekly
intervals and a three-day reporting delay. Also report scores excluding
retirements from evaluation only. These are retrospective comparisons
on two previously studied seasons.

## Fixed calculation

Use the [previous definition of a break](tour_breaks.md). On each
earlier match date, a player qualifies if they had no result in the
preceding three days. This includes first appearances in the historical
counts. A second match on the same date uses the same pre-date history.

For each returning player, look back 180 days including day 180.
Count qualifying matches played on Saturdays and Sundays in UTC.
Divide by all qualifying matches plus two. Let the fractions be R1
and R2. A win and a loss count equally. Use the original match date
even when scores are reported late.

In neutral matches with two returning players, use the final v39 log
odds z of the first player winning given a decisive result. Add

```text
clip(0.30 × (R1 − R2), −0.15, 0.15) × min(1, |z| / 0.30)
```

Retain the draw estimate. Skip any forecast with a draw chance of
one third or more or with a gap of at most 10⁻¹⁵ between the players'
win probabilities. The change cannot remove more than half the
distance to even log odds.

## Development

We looked at earlier opponents, match frequency on the tour, days
of the week and recent activity. A greater share of Sunday appearances
correlated with better results than forecast on both tours in both
halves of 2025. The relationship was clearer when the player had
been inactive for several days. We combined Saturday and Sunday to
reduce sensitivity to the exact day. Dates alone cannot tell us the
event, round, time zone at the venue or reason for the gap.

We explored two to seven days of inactivity, windows from 60 to 365
days, different denominators and several weights. With the 180-day
window and the weight from the earlier break study, half Brier fell
on both tours in the first 180 days and again in the remaining matches.
In an exploratory calculation we used day of year for gaps, which
miscounted matches spanning New Year. The 2025 season began on
27 December 2024. The fixed replay uses elapsed seconds throughout.
Correcting the exploratory calculation reproduced the 3,699 affected
matches and the improvement in all four groups. It also showed that
the 90-day window helped slightly on WTA in the second half, where
the first calculation had indicated a loss. We kept the 180-day rule.
The development results reflect selection among alternatives.

Across all 5,865 matches half Brier fell from 0.223668 to 0.223402 and
log loss from 0.637643 to 0.637062. Players receiving an increase won
2,154 of the 3,699 affected matches. The baseline expected 2,062 wins
and the trial expected 2,089.

## 2026 evaluation

**Keep v39.** The trial improved both scores with restarts. With
continuous history, higher losses on ATP outweighed smaller gains on
WTA. Every favorite stayed the same, including with delayed reports.

| History | Tour | Matches | Affected | Half Brier, v39 → trial | Log loss, v39 → trial |
|---|---|---:|---:|---:|---:|
| Restart | ATP | 2,808 | 1,890 | 0.2266794 → 0.2264016 | 0.6447159 → 0.6441180 |
| Restart | WTA | 2,702 | 1,848 | 0.2179732 → 0.2177690 | 0.6237489 → 0.6232540 |
| Restart | Both | 5,510 | 3,738 | 0.2224100 → 0.2221683 | 0.6344341 → 0.6338867 |
| Continuous | ATP | 2,810 | 2,244 | 0.2197860 → 0.2199004 | 0.6300184 → 0.6303670 |
| Continuous | WTA | 2,705 | 2,168 | 0.2123681 → 0.2123381 | 0.6112459 → 0.6111720 |
| Continuous | Both | 5,515 | 4,412 | 0.2161477 → 0.2161913 | 0.6208109 → 0.6209522 |
| Restart, delayed | Both | 5,484 | 3,638 | 0.2235695 → 0.2233172 | 0.6370378 → 0.6364526 |
| Continuous, delayed | Both | 5,515 | 4,361 | 0.2170909 → 0.2170660 | 0.6226300 → 0.6226246 |

In 20,000 paired resamples of 49 calendar weeks, the 95% interval for
the half Brier change was −0.000414 to −0.000062 with a restart and
−0.000133 to +0.000226 with continuous history. Omitting retirements
from scoring left both decisions unchanged on 5,370 and 5,375 matches.
With the three-day reporting delay, the continuous log loss gain was
only 0.0000054.

In the restart replay, players receiving an increase won 2,180 times.
The baseline expected 2,105 and the trial 2,133. With continuous
history, those players won 2,595 times against 2,580 expected by v39
and 2,611 by the trial. The trial raised average confidence in the
existing favorites from 67.26% to 67.56% on the affected matches,
where the favorites won 65.44%.

### Does the difference persist after the previous season expires?

We aligned the 5,510 matches scored under both histories at the
usual one-day delay. For each tour the late group starts 183 days
after its first scored date with continuous history. By then the
previous season can no longer enter either the 180-day match count
or the preceding three-day break check. Earlier ratings and eligibility
for the adjustment can still differ. The table gives changes in total
losses on the same matches.

| Period | Matches | Restart half Brier | Restart log loss | Continuous half Brier | Continuous log loss |
|---|---:|---:|---:|---:|---:|
| Early | 3,330 | −0.92013 | −1.95147 | +0.17121 | +0.67318 |
| Late | 2,180 | −0.41176 | −1.06473 | +0.06044 | +0.08574 |

The reversal persisted in the late group. Removing old matches from
the weekend count alone would leave this difference unexplained.

The [initial slopes](paired.py) for blending a fraction of the trial
probabilities into v39 were negative on both histories. With continuous
history the half Brier change for a fraction f is approximately
−0.00001745 × f + 0.00006105 × f². Even the best fraction chosen on
these games could reduce that mean loss by only about 0.00000125.
We did not select a new weight using evaluation scores.

## Reproduction

Use the [local inputs](sports.md#reproduce) and [pinned tennis
scores](../universal/tennis.md). The [replay](tour_weekends.py) checks
the [paired scores](tour_weekends.csv), the [previous comparison](tour_activity.csv),
the [v39 control](v39.csv) and both decisions.

```sh
python -m research.league_blend.tour_weekends --development
python -m research.league_blend.tour_weekends --check --workers 4
```
