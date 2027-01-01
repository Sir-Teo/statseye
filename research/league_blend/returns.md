# Tennis after a long gap in recorded matches

## Decision rule

Use the [tennis schedule benchmark](opponents.md#decision-rule).
Develop on the archived 2025 ATP and WTA matches only. Evaluate both
tours together on 2026 matches, first with histories restarting in
2026 and then with history from 2025. Adopt the rule only if both
game-weighted half Brier and natural log loss fall in **each** history
against the tennis setting introduced in [v8](confidence.md) and
unchanged through v13. Report both tours, the number of changed picks
and the change in correct picks, splitting credit among tied favorites.
This adjustment can switch the favorite.

Score after two earlier results including a win. Withhold all results
for the current UTC date. Check the controls against [v9](v9.csv).
Keep Quick, Adaptive, draw probabilities, all learning and other sports
unchanged. Repeat with a three-day reporting delay, and resample whole
weeks with both tours together as in the [opponent study](opponents.md).
These are diagnostics. The 2026 matches have been used in previous
work, so the comparison is retrospective. Do not tune on these results.

## Calculation

In neutral tennis matches, require a previous appearance by **each**
player this season. If exactly one has gone more than 60 days since
their last recorded result, subtract 0.30 from that player's decisive
win log odds after all existing adjustments. Otherwise make no change.
Use only results available at the forecast date. No gap crosses a
season boundary. Absence from this file may reflect missing events,
including matches played elsewhere. It says nothing about why the player
has been absent.

## Development

We checked gaps of different lengths, previous opponents, ratings and
win records. Short gaps gave mixed signals across tours. The existing
60-day activity window separated a small group of players who won less
often than predicted on both tours. In 90 ATP matches with exactly one
such returning player, they won 30 times against a forecast of 42.9%.
In 108 WTA matches, they also won 30 times against a forecast of 36.4%.
This pattern appeared in both the 61–90 and longer gaps. We explored
penalties between 0.10 and 0.40. The larger adjustments helped more
in development. We used the existing 0.30 activity cap given the small
sample. This choice and the gap comparisons make development results
optimistic.

## 2026 results

**Keep the existing tennis setting.** Across both tours, both probability
losses rose and correct picks fell with either history. Of 222 affected
matches, the returning player won 80 (36.0%). With season restarts the
mean forecast moved from 38.1% to 31.8%. With continuous history the
mean moved from 35.7% to 29.9%. Earlier results already accounted for
most of the difference from an even match in this sample.

| History | Tour | Games | Half Brier, current → trial | Log loss, current → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| Restart | ATP | 2,808 | 0.227771 → 0.227764 | 0.647119 → 0.647095 | 10 | 0 |
| Restart | WTA | 2,702 | 0.219294 → 0.219393 | 0.627212 → 0.627514 | 9 | −5 |
| Restart | Both | 5,510 | 0.223614 → 0.223659 | 0.637357 → 0.637493 | 19 | −5 |
| Continuous | ATP | 2,810 | 0.220001 → 0.220067 | 0.630262 → 0.630438 | 7 | −1 |
| Continuous | WTA | 2,705 | 0.213399 → 0.213646 | 0.613681 → 0.614301 | 5 | −5 |
| Continuous | Both | 5,515 | 0.216763 → 0.216918 | 0.622129 → 0.622523 | 12 | −6 |

Resampling 49 calendar weeks 20,000 times gave paired 95% intervals for
the change in half Brier of −0.000441 to +0.000440 with restarts and
−0.000280 to +0.000522 with continuous history. The histories overlap.
These intervals span both improvement and deterioration.

With a three-day reporting delay, 313 matches qualified because some
recent results were unavailable. Both losses fell with restarts and rose
with continuous history. Correct picks rose by two and one respectively.
See the [full scores](returns.csv), including the affected matches only.

## Reproduce

Use the [local tour archives](sports.md#reproduce). The [replay](returns.py)
fits each version independently and verifies the control, coverage,
changes in log odds and pooled pick counts. The check also verifies
the saved score rows and both decisions.

```sh
python -m research.league_blend.returns --development
python -m research.league_blend.returns --check --workers 4
```
