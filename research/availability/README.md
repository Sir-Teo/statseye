# W261–269 · Does a listed prop tell us who will play?

December 14, 2026 · [Protocol](plan.md) · [Odds update API](../../docs/odds-update.md) · [Transfer and forward design](transfer.md)

**The strongest use case is a fallback for a missing injury report.**
In two seasons, knowing which players had markets improved participation
forecasts with the injury feed hidden. With normal injury information,
the gains were much smaller and inconsistent. We are testing the fallback
in a separate local observer. This experiment predicts positive playing
time. It cannot establish an advantage on a contract's final payout.

## W261–262 · Listing evidence

The [candidate audit](data.json) starts from all 46,640 W9 player-game
rows across 1,557 games. Match the [prior season](../prior/README.md)
and [current archive](../frontier/README.md) by event, team and player.
Admit a listing only when both its creation and opening have occurred.
Ignore eventual market status, duration and settlement. At T−30 the
older archive covers 4,798 of 36,653 players and the newer covers
4,758 of 9,987. Coverage changed materially between seasons. Keep all
unmatched candidates including games without any matched market.

Use [W9](../participation/README.md) annual forecasts as a fixed
starting point. Fit log-odds corrections on Mondays using only results
released through that boundary. The basketball correction uses prior
probability, status, role, playing history and participation frequency.
The combined model adds product indicators, listing breadth, age
and interactions. Listing-only uses a single presence indicator.
The first four weeks of the older season are for initialization.

### Injury report withheld at T−30

Lower Brier scores are better. The last column is the paired change
from W9 to combined, with a simultaneous 95% week interval.

| Season | Player-games | W9 | Basketball correction | Listing only | Combined | Change and interval |
|---|---:|---:|---:|---:|---:|---:|
| 2025–26 | 29,966 | .127320 | .127386 | .126038 | .125436 | −.001884 [−.002654, −.001130] |
| Partial 2026–27 | 9,987 | .111962 | .112045 | .109334 | .107663 | −.004299 [−.005678, −.002822] |

The [combined correction](listing.json) beat both W9 and the
basketball correction by game and week in both seasons, including
after 48 additional hours of feedback delay. Log loss also improved.
With the usual injury reports, T−30 Brier moved from .076705 to
.076369 in the older sample and from .069301 to .069217 in the newer
one. Only the older result passed both controls.

## W263–266 · Timing and downstream impact

We matched 81,478 player contracts to candidate identities and
[minute histories](../lateprops/README.md). At each deadline we use
only bars observed so far. We retain explicit one-sided clears,
carry quotes up to two missing minutes and check earlier features
after changing later bars. This panel includes only markets opened
by T−30. Later-opened markets cannot contribute to its T−15
comparison. At the earliest delayed snapshot only seven minutes are
available. All corrections start fresh with two weeks of warmup.

On 6,428 paired players in 212 games, [adding activity and changes](activity.json)
at T−32 moved Brier from .074378 to .073429. The T−30 W9 forecast
scored .068059. The early gain was about 15% of that two-minute gap.
For 158 uncertain players the respective losses were .177143, .159186
and .111569. The early model improved on players who played but
worsened on eventual absences from .144469 to .153333. The latter
groups are outcome diagnostics. They are never used to pick a model
before the game. None of the minute models passed both controls.

[Unconditional forecasts](propagate.json) multiply participation by
a fixed conditional mean. In the outage simulation that mean is
the prior ten-appearance average for each statistic. Absent players
receive zero observed minutes and points.

| Season | Minutes MAE, W9 → combined | Points MAE, W9 → combined |
|---|---:|---:|
| 2025–26 | 6.406 → 6.262 | 4.399 → 4.355 |
| Partial 2026–27 | 5.863 → 5.605 | 4.222 → 4.169 |

With injury information available we instead hold W4 minutes and W24
points fixed. Partial-season T−30 minutes MAE improved from 3.991 to
3.979 while points MAE worsened from 3.421 to 3.426.

## W267–269 · Transfer and recorded receipts

[Training only on 2025–26](transfer.json) lowered partial-season
outage Brier from .111962 to .107769. A two-hour listing delay
scored .108655. Silently losing all points listings scored .108100.
Complete loss of listings preserved the original forecast. These are
historical publication times, with no guarantee that a client had
the information then. Historical metadata may omit delisted contracts.

We [froze the observer](model.json) with all training feedback
available by December 11 at 18:00 UTC. On [December 13](check.json)
it recovered all six saved E1 snapshots and reproduced the original
W10 projection hash. Of 179 candidates, 78 had listings and 120
played. Outage Brier moved from .14289 to .13744. Normal Brier
worsened from .06298 to .06359. The [temporary-ledger rehearsal](dress.json)
reproduced the forecasts, rejected duplicate issues and checked
the maturity boundary. Neither replay is forward evidence.

The [observer](pilot.py) uses local E1 inputs and previously collected
responses only. It requires all five product series, complete pages,
verified hashes and response times within 180 seconds. On missing
evidence it records the reason and preserves W9. The live comparator
and fallback are separate from the historical weekly fit.
The last eligible T−30 forecast within three minutes of deadline is
graded after both label availability and scheduled start plus 12 hours.
The study ends January 11, 2027 at 19:00 UTC. It depends on the
logged-in machine and upstream collectors. No orders are sent.

All historical intervals use 20,000 paired game and week draws with
multiplicity adjustment within comparison families. The same players
and games recur across experiments. The partial season has only eight
calendar weeks. Stronger evidence requires the forward comparison.

## Reproduce

With the existing research environment, upstream caches and local
December 13 receipt archive, run the following from the project root.

```sh
source .data/arena-env/bin/activate
research/availability/replay.sh
```

This disables network retrieval and checks seven JSON reports plus
the frozen model byte for byte. The raw archives and live SQLite
databases stay under ignored `.data`. The replay does not start
the observer. Its local status and grades are stored in
`.data/availability/status.json` and `.data/availability/grade.json`.
