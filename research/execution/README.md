# W5 · How missing observations affect simulated execution

December 13, 2026 · [Plan](plan.md) · [Full breakdown](attribution.json) · [Book comparison](depth.json) · [Sensitivity](sensitivity.md) · [Prospective protocol](pilot.md)

**The simulated reversal at five minutes depends heavily on missing minute bars.** The prices paid on contracts matched at both delays actually improved slightly. The snapshots cannot tell us whether real orders would have filled. Keep the original prospective evaluations intact and collect displayed quantities separately.

## Where the change came from

We replayed [the same two price archives](../prior/README.md) with all 6,466 contracts and ten fixed forecasting methods. For every fee and delay combination, we checked the three original quote snapshots, match counts and net totals. Here we show W4's market-adjusted roster forecast, with one contract and total debit rounded up to $0.0001. The model generated 1,050 signals. Holding the side, original ask limit and actual payout fixed, the simulated net fell from **+$11.23** on 656 matches at minute one to **−$7.26** on 523 at minute five.

| Contribution to the difference | Contracts | Net change |
| --- | ---: | ---: |
| Matched both times, price and fee changes only | 380 | +$0.3003 |
| Matched only at one minute, later bar missing or invalid | 193 | −$16.3718 |
| Matched only at one minute, later price worse than limit | 83 | +$0.2523 |
| Matched only at five minutes, earlier bar missing or invalid | 134 | −$2.5620 |
| Matched only at five minutes, earlier price worse than limit | 9 | −$0.1028 |
| Neither matched | 251 | $0 |
| **Total** | **1,050** | **−$18.4840** |

Loss of a match removes its original simulated profit or loss. The 193 missing later observations remove $16.37 of earlier net profit. Their actual later prices are unknown. This decomposition cannot identify the causal effect of waiting. The two groups that change because of missing observations contribute −$18.93 in total. The game-resampled simultaneous interval for the full difference is −$45.96 to +$9.54 over 20 model and fee comparisons. These intervals condition on the archived forecasts and cannot resolve measurement error.

## What prices were actually visible?

The December 13 supplementary collector covered one game with 151 snapshots and 63 player tickers. We used the latest book received in the preceding 45 seconds at every eligible full minute. For each side of each one-cent line with a displayed contract, we compared the exact delayed bar with the first qualifying later book carrying the same requested ticker within 45 seconds. Observations repeat across sides, players and time.

| Delay | Comparable checks | No usable bar | Visible at limit despite missing bar | Eligible bar but insufficient later depth |
| --- | ---: | ---: | ---: | ---: |
| 1 min | 7,062 | 3,544 | 3,518 | 40 |
| 3 min | 6,863 | 3,363 | 3,293 | 31 |
| 5 min | 6,674 | 3,213 | 3,098 | 31 |

At one minute, using a recent quote reduced missed visible opportunities from 3,524 to six, while increasing apparent matches without confirming depth from 40 to 66. Book and candle timestamps differ. These counts are descriptive and cannot be extrapolated to other games or used to reconstruct historical fills.

## Sensitivity of the W4 simulation

| Alternative measurement rule | 1 min | 3 min | 5 min |
| --- | ---: | ---: | ---: |
| Original exact-minute close | +$11.23 | +$2.51 | −$7.26 |
| Least favorable quote in that minute, same limit | +$11.91 | −$2.07 | −$9.63 |
| Also require volume of at least one on the exact-minute close test | −$0.13 | −$4.31 | +$2.52 |
| First bar with up to one extra minute of sampling lag | +$15.13 | +$6.60 | Unavailable |
| Most recent quote at most 120 seconds old | +$10.01 | +$14.62 | +$9.13 |

The last row is an **assumption about continuity**, selected after inspecting the one-game coverage. Carrying forward a price can invent liquidity. An invalid observed bar clears the old price. We never skip a worse price. The earlier archive still lost $2.47 at five minutes under this assumption, while the recent archive gained $11.60. Neither the volume nor the intraminute extreme can be known before the minute ends. These are retrospective stress tests. More adverse prices can raise aggregate returns if they remove losing matches.

## December 14 measurement

The temporary worker reads only matched pre-deadline [W4](../rotation/pilot.md) and E1 decisions. At 15, 30, 60, 180 and 300 seconds after the T−30 cutoff it makes one public order-book request per batch. It reserves the request before retrieval. Missing, late or stale responses remain misses. The evaluator checks both the response time and HTTP Date and sums visible opposite-side quantities up to the original limit. It tests size one and reports visible capacity at 10 and 100. Net is withheld for any method with unsettled matches. No orders are sent.

The local status, grade and hash-checked raw records are in `.data/execution/status.json`, `.data/execution/grade.json` and `.data/execution/dec14/`. The worker is idle outside its measurement windows. It ends by 4 a.m. Eastern on December 15 and requires the current login session, an awake computer, network access, the main collector and both prediction workers. It has no persistent login item. Stop early with `launchctl bootout gui/$(id -u)/local.statseye.depth.20261214`.

The offline replay requires the W3 and W4 archives and the original December 13 depth data. It verifies the two reports byte for byte without writing any prospective records.

```sh
source .data/arena-env/bin/activate
bash research/execution/replay.sh
python -m pytest -q research
```
