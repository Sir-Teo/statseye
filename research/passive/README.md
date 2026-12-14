# W16 · Could passive orders capture the predicted price move?

December 14, 2026 · [Design](plan.md) · [Method](method.md) · [Archive](archive.json) · [Trade checks](tape.json) · [Entry results](evaluation.json)

**No reliable profit survived the queue and exit checks.** The [W15](../impact/README.md) signal often indicated the better direction in this replay. At 100 contracts ahead, the main one-minute entry looked worth +$0.98 at the later midpoint after fees. The simulated result fell to −$1.39 after accounting for completed and missed passive exits. Letting the exit order wait longer brought this to −$0.04. Larger queues made it worse.

All amounts are totals for one contract per simulated entry. Scenarios overlap and cannot be added together. Quotes and trades are historical public observations. Every match is a counterfactual estimate. No actual orders were placed.

## What the data support

We collected 354,074 public transactions in 1,393 tight NBA home-winner markets. They cover 1,042 games in 2025–26 and 351 in the partial 2026–27 season. We compared 25 consecutive minutes per game with the separate [W7](../flow/README.md) archive. All 34,686 reported volumes agreed to a hundredth of a contract. The 139 missing minute bars had no transactions. We leave their quotes missing.

We replayed the expanding W15 movement forecasts from 30 minutes before tip and matched their original squared errors. The primary group contains the same 420 games with late availability changes. The other 973 are controls. Receipt times of archived availability reports remain uncertain. The model direction is fixed before reviewing subsequent transactions.

## What looked promising at first

Join the bid after the indicated delay and give it five minutes. The main simulation puts 100 contracts ahead and requires sufficient observed sales into or through that bid. Charge 0.0175 × price × (1 − price) per passive match, rounding total debit up to $0.0001. We also test zero maker fees and coarser rounding. Use a 0.07 multiplier for aggressive orders. See the [method and sources](method.md) for the precise assumptions.

| Delay | Eligible | Entries | T−5 midpoint after entry fee | Gain vs random direction | Hold through settlement |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 minute | 408 | 279 | +$0.98 | +$0.62 | −$14.25 |
| 3 minutes | 401 | 275 | +$0.86 | +$0.53 | −$11.83 |
| 5 minutes | 400 | 278 | +$0.84 | +$0.48 | −$9.20 |

At one minute the mark was positive in both seasons, +$0.65 and +$0.33. It remained +$0.97 on the 394 news games with complete bars. The mean advantage versus random direction was 0.149¢ per original game with a simultaneous 95% interval of 0.084¢ to 0.212¢. This difference measures **value at midpoint**. Whole-cent debit rounding turned the +$0.98 mark into −$0.83. Requiring trades strictly through the bid left only 23 entries and a −$0.11 mark.

## What happened when we included the exit

[First exit design](exit.md) · [Results](exit.json) · [Longer exits](patience.md) · [Results](patience.json)

Buying the opposite outcome locks the combined payout at $1. We counted both debits and both fees. At T−15 we first gave the second bid five minutes. In the one-minute entry case, the 154 completed pairs made $0.60. The remaining 125 cost $1.99 to close at the T−5 ask. Excluding those residual positions would change the conclusion. The following comparisons retain all 420 original games.

| Exit policy with 100 ahead | 1 minute | 3 minutes | 5 minutes |
| --- | ---: | ---: | ---: |
| Take opposite ask at T−5 | −$4.39 | −$4.46 | −$4.56 |
| Five minutes at opposite bid, then ask | −$1.39 | −$1.47 | −$1.52 |
| Ten minutes at opposite bid, then ask | −$0.62 | −$0.71 | −$0.74 |
| Rest from end of entry window, then ask | −$0.04 | −$0.21 | −$0.31 |
| Replace every minute after entry window, then ask | −$0.31 | −$0.51 | −$0.60 |

The early resting exit paired 238 of 279 entries at the one-minute delay. Its net was −0.009¢ per game with a simultaneous interval of −0.116¢ to +0.093¢. It lost $0.11 in the earlier season and gained $0.07 in the partial season. With no maker fees it gained $1.79 overall. At 10,000 ahead, even the zero-maker-fee scenario lost $0.47. Every entry delay is a separate replay. The intervals resample 31 weeks within season and adjust across the three delays or the nine longer-exit comparisons. The follow-ups used previously inspected data.

## How much queue priority matters

[Depth design](depth.md) · [Observed size and stress tests](depth.json)

| Assumed ahead on both legs | Entries | Completed pairs | Net at one-minute delay with early resting exit |
| --- | ---: | ---: | ---: |
| First | 344 | 328 | +$0.71 |
| 100 | 279 | 238 | −$0.04 |
| 1,000 | 181 | 105 | −$1.22 |
| 10,000 | 59 | 25 | −$0.77 |
| 100,000 | 23 | 7 | −$0.46 |

As a separate check we used 40 recorded snapshots of the December 13 New Orleans–Sacramento home contract from 30 to 10 minutes before tip, looking at both sides. The smallest displayed quantity was 10,167.85. The model with 100 ahead counted 67 matches across the 80 side observations. Starting behind the displayed quantity with no cancellations gave zero. No trades went through those limits. The windows overlap and the two sides share one game. These observations cannot establish a typical queue for the historical games.

**Decision.** Keep this offline. Realistic placement, cancellations and the cost of outstanding positions need independent measurement. The existing [paired recorder](../flow/paired.md) is collecting the next slate. The forward check uses the recorded receipt time and rejects stale books. The new analysis does not change live predictions.

## Reproduce

Using the W7 and W15 caches and the pinned public trade pages under the ignored directory `.data/passive/tape`, run from the project root. The CPU replay compares all six reports byte for byte. A fresh online download can see a different historical cutoff.

```sh
source .data/arena-env/bin/activate
bash research/passive/replay.sh
python -m pytest -q research
```

After the December 14 recorder window closes at 4 a.m. Eastern December 15, `STATSEYE_OFFLINE=0 python -m research.passive.depth --forward` can fetch the corresponding public transactions and write a separate `.data/passive/forward.json`. This command is guarded until that window closes. It does not reconstruct missed books or submit orders.
