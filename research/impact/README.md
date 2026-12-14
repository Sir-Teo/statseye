# W15 · Expected rotations, game winners and the next price move

December 14, 2026 · [Original design](plan.md) · [Game replay](results.json) · [Exchange replay](market.json) · [Movement design](movement.md) · [Movement results](movement.json) · [Later decisions](latency.md) · [Latency results](latency.json)

**The rotation forecasts helped anticipate small movements in game prices after availability changes. The moves were too small to cover the simulated entry costs.** Keep this as an offline candidate. The live models and thresholds remain frozen.

## Autoregressive game replay

Thirty minutes before each tip, estimate home margin and translate it to win probability using the same 13-point normal scale as [W6](../winners/README.md). Forecast simultaneous games together. Record forecasts before admitting any results from those games. Train from 2021–22 history, with projected rotations starting in 2022–23. Keep the partial 2026–27 season separate. Use the lagged W6 forecast as the primary benchmark. It learns earlier closing spreads and incorporates recent errors for both teams. The current game's close enters only as a later label.

| Model | Home win Brier ↓ | Log loss ↓ | Margin MAE ↓ | Distance to closing spread ↓ |
| --- | ---: | ---: | ---: | ---: |
| Sports only, W2 | 0.202263 | 0.588802 | 10.965 | 2.438 |
| Sports and rotation impact | 0.201466 | 0.586873 | 10.908 | 2.305 |
| W6 lagged | 0.199835 | 0.583287 | 10.837 | 1.674 |
| W6 plus impact with W4 minutes and rule-based availability | 0.199569 | 0.582795 | 10.810 | 1.611 |
| W6 plus impact with W9 participation and W12 minutes | 0.199439 | 0.582467 | 10.801 | 1.573 |
| Full, also learning player effects from earlier spreads | 0.199536 | 0.582758 | 10.803 | 1.557 |
| Full, new labels delayed another 48 hours | 0.199637 | 0.582969 | 10.808 | 1.566 |

Across 2,460 games in 2024–25 and 2025–26, the full forecast cut the absolute gap to the closing spread by 0.117 points, about 7%. The simultaneous 95% interval for the change was −0.160 to −0.081. The change in winner Brier was −0.000299 with interval −0.001347 to +0.000759. Matching a later price more closely is easier to establish here than predicting the winner more accurately. These intervals use 4,000 paired resamples of 51 weeks within seasons and adjust for four comparisons to W6 per metric. Earlier project work used these seasons.

| Games | Count | W6 Brier | Full Brier |
| --- | ---: | ---: | ---: |
| 2024–25 | 1,230 | 0.201044 | 0.200436 |
| 2025–26 | 1,230 | 0.198626 | 0.198635 |
| Late availability change, both seasons | 954 | 0.198389 | 0.197644 |
| Remaining games, both seasons | 1,506 | 0.200751 | 0.200734 |
| Partial 2026–27 | 355 | 0.215762 | 0.214522 |

The late-change group requires at least one [W11](../redistribution/README.md) candidate with unchanged individual status and a change of at least ten minutes in expected teammate absence between 90 and 30 minutes before tip. This group can include a first team report. It does not establish when the market learned the news.

## How the player ratings work

[Joseph Sill's regularized adjusted plus-minus research](https://www.sloansportsconference.com/research-papers/improved-nba-adjusted-using-regularization-and-out-of-sample-testing) motivated the ridge approach and forward testing. This implementation uses elapsed time, with no possession clock. The [archived NBA rotation and player tables](https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md) are pinned locally.

1. Split past games at substitutions. Each interval has five +1 home and five −1 away players. Weight the signed overlap matrix by seconds divided by 2,880. Use box plus-minus, already signed from the player's perspective, minus home advantage times signed exposure for the response cross-product. This uses the box attribution of points around stoppages. Overtime contributes additional exposure. Audit the clock, rosters, overlaps, minutes, source flags and team plus-minus sums. All 6,505 games supplied trailing minutes. Only 6,484 passed the overlap checks.
2. Each Monday UTC update the player fit with a 365-day half-life and ridge 40. Estimate projected shares from [W9](../participation/README.md) participation times [W12](../stints/README.md) conditional minutes. Normalize each team to five players. Measure expected strength and the change from each team's previous ten released boxes, including players no longer on the roster. A separate weekly ridge with penalty 4 learns player effects on earlier W6 spread errors from previously frozen share changes.
3. Fit a standardized correction to earlier forecast errors, starting after 500 usable examples with ridge penalty 200. Results and rotation histories wait until at least 12 hours after tip. Price labels also wait for archive release. Revert to the team forecast without projections for both teams or five past team games per side. This kept all 32 uncorrected games in the primary comparison. The 48-hour sensitivity delays only W15 updates. Upstream inputs stay fixed.
4. At January 12, 2026 00:00 UTC, perturb 1,013 unreleased spreads and game margins, remove their boxes and overlap data and drop future projected rosters. All 1,808 evaluation forecasts through that time, including six pending games, remained identical. The intervention changed 1,015 later forecasts. This audits the new stage with frozen upstream forecasts. Archive publication times remain approximations for real receipt times.

## Winner contracts and simulated orders

The original W6 panel and auxiliary forecasts reproduce exactly. On 1,481 games, midpoint Brier was 0.195903, the 10% blend toward the full forecast scored 0.196108 and the expanded regression scored 0.196203. On the 1,393 fresh one-cent lines, the same figures were 0.192534, 0.192707 and 0.192833. The expanding adjustment learns winner residuals using the original W6 inputs plus the change from W6 lagged to the full forecast.

| Expanded regression, one contract per signal | Signals | 1 minute | 3 minutes | 5 minutes |
| --- | ---: | ---: | ---: | ---: |
| All, cent rounding | 80 | −$0.66 | −$1.42 | −$0.61 |
| All, $0.0001 rounding | 110 | +$0.31 | −$0.44 | +$0.14 |
| Tight, cent rounding | 73 | −$0.48 | −$0.59 | −$0.44 |
| Tight, $0.0001 rounding | 103 | +$0.45 | +$0.35 | +$0.27 |

Keep the side and limit. Require a one-cent surplus after the modeled fee of 0.07 × price × (1 − price), rounding total debit up. The exact-minute and carry simulations agreed for these rows. Removing the best game erased every positive total. All signals were in 2025–26. Neither new winner rule triggered in the partial season. These are separate scenarios using archived prices. Displayed size and fills are unknown.

## Follow-up on price movement

Fit an expanding regression to the change in midpoint from 30 to 5 minutes before tip, using only previously released examples. Inputs include earlier quote changes, the model gap to midpoint, the change from the lagged forecast and its interaction with availability news. On all 1,393 tight lines, squared error fell 1.7% versus an unchanged price. Its adjusted interval includes zero. The most promising subgroup had availability news. Of 420 tight prices in that group, 238 stayed flat. The model called 123 of the other 182 moves correctly, including 90 of 137 in 2025–26 and 33 of 45 in the partial season.

The next test delayed the decision itself while holding the original player forecasts fixed. Every delay uses its own current quote and separate training history. Errors below are mean squared probability errors multiplied by one million. The W6 column uses the same earlier moves and the W6 forecast gap.

| Decision delay | Games | Correct / moved | Unchanged | W6 | Full |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0 minutes | 420 | 123 / 182 | 133.69 | 130.16 | 126.23 |
| 1 minute | 408 | 118 / 171 | 69.91 | 66.87 | 64.61 |
| 3 minutes | 401 | 105 / 150 | 54.55 | 52.55 | 50.81 |
| 5 minutes | 400 | 103 / 148 | 51.69 | 50.12 | 48.35 |

The gain persisted on 381 games observed at all four times and separately in both seasons. The pooled paired intervals exclude zero after adjusting across four delays per comparator. Subgroup discovery and reuse across the broader research program remain outside that adjustment. **Zero movement forecasts cleared the ask, cent-rounded fee and one-cent hurdle.** Following every predicted direction at the original limit and valuing matched contracts at the later midpoint averaged −2.11¢, −2.13¢ and −2.15¢ after 1, 3 and 5 minutes of execution delay. The midpoint is a valuation only. An independent test needs actual report receipt times and contemporaneous quotes, including missed observations.

## Reproduce

Use the local W6, W9 and W12 caches and their upstream artifacts. From the project root run the following on CPU. The script checks four reports byte for byte.

```sh
source .data/arena-env/bin/activate
bash research/impact/replay.sh
python -m pytest -q research
```
