# W3 · Prior-season NBA exchange challenge

[Protocol](plan.md) · [Contract selection](selection.json) · [Additional W4 comparison](extension.md)

The [historical exchange API](https://docs.kalshi.com/getting_started/historical_data) provides a separate set of previous-season quotes. This challenges the model on a new price sample. The NBA outcomes were used for earlier sports experiments. The model designs were developed on data from a later calendar season. This is a retrospective test of transfer across seasons.

## Result

**The improvement to the sports model carried over. The cost-based strategy failed the prior-season test.** [Full report](results.json) · [Pooled diagnostic](pooled.json)

Of 14,212 selected contracts, 7,718 had a valid two-sided quote no more than 120 seconds old. Of these, 1,225 had a spread up to one cent. After initialization, 1,213 were eligible for execution. All settled, including four nonparticipants. The remaining 1,209 player outcomes came from 469 games across 18 evaluation weeks. No graded basketball outcome in this tight sample disagreed with its payout.

Lower Brier is better. These results keep the main four-week archive and the additional 18-week archive separate. The pooled column weights individual questions equally. The historical archive has four stats and uses model-selected thresholds. The newer archive includes PRA and uses price-selected thresholds. The samples differ in products, liquidity and coverage.

| Method | Prior season | Recent season | Pooled |
| --- | ---: | ---: | ---: |
| D1 independent | 0.247388 | 0.243523 | 0.244251 |
| W2 independent | 0.245913 | 0.242916 | 0.243480 |
| W4 roster blend | 0.245433 | 0.241874 | 0.242544 |
| Market midpoint | 0.243460 | 0.239168 | 0.239976 |
| W1 midpoint correction | 0.243601 | 0.238757 | 0.239670 |
| W4 roster blend with midpoint correction and player history | 0.243370 | 0.238628 | 0.239521 |
| W2 nested cost rule | 0.243985 | 0.238814 | 0.239788 |

The W4 correction improved on midpoint in 10 of 18 prior-season weeks. The game-resampled 95% difference interval of −0.001559 to +0.001319 includes zero. At widths up to five cents the correction trailed midpoint, 0.240702 versus 0.240099 on 5,168 graded questions. The nested cost rule chose abstention in 14 weeks and lost money over the remaining four.

### Execution after estimated costs

Each entry is simulated net on one-contract limits using [W2 assumptions](../dynamic/README.md). Each column has its own set of delayed matches. Never sum columns. Rounding affects eligibility. The strategies share outcomes, and matches cannot prove fills.

| Prior-season strategy | Rounding | 1 min | 3 min | 5 min |
| --- | --- | ---: | ---: | ---: |
| W2 nested cost | Whole cent | −$0.75 | −$1.51 | −$5.59 |
| W2 nested cost | Fine | −$0.53 | −$1.49 | −$5.78 |
| W4 lag correction | Whole cent | +$0.62 | +$1.73 | −$6.19 |
| W4 lag correction | Fine | −$1.25 | −$1.15 | −$8.33 |

### Combined sensitivity check

The [post-hoc comparison](pooled.py) contains 6,418 scored tight lines and 6,466 economic contracts across 630 games and 22 weeks. The four recent weeks account for 81% of the scored lines. We resampled games and separately weeks within each archive, 20,000 times. Both model selection and training are held fixed. We adjusted intervals over 14 forecast comparisons and separately 60 execution comparisons. This adjustment does not cover the full research history.

* W4's independent Brier was 0.001707 lower than D1, a 0.70% reduction. The simultaneous game interval for the difference was −0.003072 to −0.000379. The corresponding week interval was −0.002349 to −0.000914.
* W4 with market correction and player history averaged 0.000455 lower Brier than midpoint. The unadjusted game interval was −0.001101 to +0.000189 and the week interval was −0.000882 to +0.000056.
* Three of ten strategies finished positive in all six pooled fee and delay settings. None of the 60 simultaneous net intervals had a positive lower bound under either resampling method. W4 with lags returned +$11.23 at one minute and −$7.26 at five minutes under fine rounding. There is no evidence strong enough here to promote a trading strategy.

## Coverage and timing

We read 80,606 market definitions, matched date and both teams against the 2025–26 regular season, required a known player on the pregame roster, and dropped markets opened too late. Of 66,994 remaining definitions, the deterministic choice closest to the W2 pregame forecast gave 14,212 tickers across 1,002 games. We selected strikes before querying price histories. The selected counts are 4,733 points, 3,780 rebounds, 2,953 assists and 2,746 made threes. The combined PRA series returned no contracts.

Only two-sided bars with a closing price in (0, 1) and age up to 120 seconds qualify. An invalid latest bar cannot be replaced by a better earlier price. Economic simulation requires the same ticker and side at the exact one-, three- or five-minute delay. Bars cannot establish a real fill. Training outcomes are released 12 hours past tip and inner selection uses a longer 36-hour delay. The W2 rules, all variant scores and the W4 companion are separate from the live experiments. Missing injury revisions and incomplete joint-component signals receive no adjustment. The pregame sports profiles retain their own historical injury information.

## Offline replication

The configured local W1, W2 and W4 archives are required. All raw market histories, normalized selections and forecasts remain local. Retrieval is sequential and resumable from the compressed response cache. The first five commands below build the inputs. The final command compares offline results with the saved reports. Reacquiring exchange metadata after additional seasons migrate into the historical service may require a new sample and pins.

```sh
source .data/arena-env/bin/activate
python -m research.prior.archive
python -m research.prior.select
python -m research.prior.prepare
python -m research.prior.rotation
python -m research.prior.candles
bash research/prior/replay.sh
```

Do not start a second collector or run the replay against a partial cache. The evaluator requires every selected ticker before it scores the tests.
