# W410–430 · Do NBA halftime forecasts anticipate price changes?

December 14, 2026 · [Price metrics](../../docs/discovery.md) · [Initial plan](plan.md) · [Follow-up](retained.md) · [Live protocol](forward.md)

**A small directional signal survives in recent tight markets. There is no demonstrated profit after costs.** The most useful finding for future experiments was that one side of a quote can disappear, moving the midpoint substantially without creating a better price on the other side.

## Five minutes from halftime

[Inputs](panel.json) · [Fits and leakage checks](model.json) · [Earlier scores](earlier.json) · [Recent scores](recent.json)

We used all 3,094 earlier and 50,080 recent two-sided thresholds from the [prior season](../replication/README.md) and [recent archive](../intermission/README.md). These include points, rebounds, assists, made threes and combined points, rebounds and assists. Score the exact minute at one, three and five minutes after the original cutoff. Treat a missing quote or reported restart as zero observable movement. The estimates for a simultaneous batch share the same fit. Each label is available one minute after its endpoint. Historical clocks approximate what would have been available.

W413 fits regularized models with 75 to 131 inputs. Across all recent lines the player role model reduced five-minute mean squared error by 4.36% versus prices and adjacent thresholds, from .00128801 to .00123190 in squared probability units. On the 13,697 initial lines at most one cent wide, its advantage over the price model was inconclusive.

| Five-minute endpoint for those 13,697 | Lines | Total squared error saved vs no change |
|---|---:|---:|
| Still within one cent | 6,657 | −.3885 |
| Over one through five cents | 1,836 | −.0079 |
| Over five cents | 689 | +1.8181 |
| Unavailable | 4,515 | −.6039 |

The widest group accounts for the entire aggregate improvement. The table uses future data for diagnosis only.

## A smaller model for tight quotes

[W420–425 results](retained.json) · [Points-only checks and coefficients](freeze.json)

We then changed the target. Keep every tight start. Measure the five-minute change only while still tight at the endpoint and before the restart. Otherwise score zero. Fit on previously released tight starts, clipping training changes to five cents and predictions to one cent. Score actual changes without clipping.

| Recent model | Mean squared error × 1,000,000 |
|---|---:|
| No change | 97.7002 |
| Six quote features | 97.7104 |
| Quotes plus first-half rate discrepancy | 97.1159 |
| Quotes plus player role discrepancy | 96.3534 |
| Player role discrepancy alone | 96.3253 |

The combined model improved 1.39% over quotes. Its paired difference on that scale was −1.357 with simultaneous 95% intervals [−2.009, −.768] by game and [−2.746, −.478] by week. The difference stayed favorable across chronological halves, 48 hours of extra delay, cold start, dropping the best game and dropping the third week. There are only eight recent weeks. The single discrepancy did slightly better on average.

Of 13,697 starts across 332 games, 1,929 had nonzero retained movement. Direction was correct on 1,178 of these moves (61.1%). Knowing which lines will move is itself a prediction problem. On the earlier calendar there were only 97 tight starts and seven moves. The combined model did worse than no change there. The follow-up used already studied calendars.

## Paper execution

[All policies, games, fees and delay scenarios](costs.json) · [Separate trade checks](../halftape/README.md)

Of the 13,697 starts, 1,222 later prices moved beyond both spreads and 192 also cleared both modeled charges under ideal access. This is hindsight. The smaller model predicted an average absolute change of 0.059 cents and never cleared the one-cent surplus rule after costs. Buying every predicted direction immediately and holding to payout would have lost 0.256 cents per unit on average.

The larger W413 model generated the following results with one signal per player-game. Require the initial limit or better and positive volume on the exact entry minute, then positive volume and a two-sided quote at minute five to close. Hold remaining entries to payout. Net uses delayed asks and rounded one-unit charges. Signals at different delays overlap.

| Calendar | Entry delay | Signals | Matches | Paired exits | Net |
|---|---:|---:|---:|---:|---:|
| Earlier | 1 min | 15 | 3 | 0 | −$0.54 |
| Earlier | 3 min | 15 | 2 | 1 | −$0.14 |
| Recent | 1 min | 119 | 10 | 1 | −$1.17 |
| Recent | 3 min | 119 | 8 | 1 | −$0.54 |

The original W345 hold-to-payout comparison on 367 recent signals made $4.33 at three minutes and lost $0.55 at one minute. Neither a price match nor reported volume establishes a fill. No strategy qualified for promotion.

## December 14 local trial

W426 rebuilt inputs from game-level records for all 5,587 historical tight points lines in 375 games. It reproduced the combined predictions at all three horizons. The recent points subset got 597 of 944 moves right on 5,535 starts.

The local one-slate worker reads the [existing halftime journal](../halftime/README.md) and receipt store. It locks the parent forecast, prior quotes and frozen coefficients and writes a separate journal under `.data/discovery/20261214`. It has no order or network path. It skips late issues, uses no retroactive forecasts and rejects stale data. Keep the Mac awake, online and logged in for the upstream collectors. Automatic final checks run late in the slate through 00:15 Eastern on December 15. The job does not persist across logins.

```sh
python -m research.discovery.pilot audit
python -m research.discovery.pilot grade
```

Audit verifies existing entries against the frozen data. Grade uses only elapsed horizons. Check status.json for missed parents. One slate tests the collection process. To reproduce the seven historical reports with the local W343, W353 and workload caches, run `sh research/discovery/replay.sh` from the repository root. The replay does not launch or modify the live trial.
