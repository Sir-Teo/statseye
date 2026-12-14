# W508–564 · Which forecasts benefit from modeling opponents together?

December 14, 2026 · [Python APIs and scenarios](../../docs/opponents.md) · [Offline replay](replay.sh)

**A simple relationship between breaks conceded by the two tennis
players replicated in all seven test seasons on both tours.** Links
between team shot counts also helped in soccer. We found no reliable
improvement over opening match prices or over multiplying NBA halftime
midpoints for different players. Keep the live forecasting rules unchanged.

## W541–546 · Separate historical replication

[Protocol](replication.md) · [Pre-fit validation amendment](validation.md) · [Input hashes](history.json) · [ATP](atp.json) · [WTA](wta.json)

Predict break points faced and saved for each player, then score the
exact combination of four counts. A stronger reference than independence
already links the two counts of break points faced. The new blend can
instead learn how many break points each player conceded, meaning faced
minus saved. The individual forecasts remain unchanged. Smaller joint
log loss is better.

| Tour, 2018–24 | Matches | Independent | Link faced | Link conceded | Blend | Blend minus link faced, adjusted week interval |
|---|---:|---:|---:|---:|---:|---|
| ATP | 18,183 | 8.60546 | 8.58988 | 8.57041 | 8.57050 | [−.02466, −.01432] |
| WTA | 16,842 | 9.01730 | 8.98834 | 8.92444 | 8.92566 | [−.06962, −.05538] |

The blend improved on independence and the stronger reference in all
14 tour-seasons, with both halves, best-game removal, delay and both
intervals favorable. The blend assigned the breaks-conceded model an
average 88.5% of its weight on ATP and 91.1% on WTA. That component alone
scored slightly better than the blend. We did not test the significance
of this last difference.

These seasons were unused in model design here. The rules came from
studying the later 2026 panels. All fitted models were rebuilt within
each tour from the earlier years alone, starting with 8,406 ATP and
7,537 WTA warm-up matches in 2015–17. The historical clock uses a
forecast seven days before the listed tournament date and a result
release 28 days after it, without updates during the tournament.
The participants in later rounds may not be known then. The score
is conditional on a match occurring and the counts being recorded.
No match prices or betting results were evaluated on this archive.

The input is [Jeff Sackmann's tennis data, archived by Jackk7924](https://huggingface.co/datasets/Jackk7924/tennis-sackmann)
under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
This is a separate noncommercial research analysis. We reordered players,
filtered and grouped records and computed the two aggregate historical
reports. Those reports are shared under the same license. Raw files and
fits stay local, outside the live systems. Across warm-up and test years
we excluded 921 ATP and 1,332 WTA matches missing counts, 342 walkovers
and ten WTA records with more breaks conceded than the opponent's games
won. The last rule was added after a 180-count observation broke the
support check and before fitting. It cannot catch every source error.

## W508–520 · Workload and converted opportunities

[Study design](plan.md) · [All scores and intervals](grade.json)

Use [W443](../stages/README.md) for each side. Choose between matching
and reversed ranks of four hypothetical draws, mixing with independence
based on released pairs. This implements a discrete version of
[Baker's order-statistic construction](https://www.sciencedirect.com/science/article/pii/S0047259X08000596).
The rank control uses the existing six-bin table. The largest observed
change to any marginal was below 2 × 10⁻¹⁵.

| Joint opportunity log loss | Pairs | Independent | Four draws | Rank control |
|---|---:|---:|---:|---:|
| NBA attempts, earlier opponents | 663 | 3.59628 | 3.59473 | 3.59462 |
| NBA attempts, recent opponents | 336 | 3.66657 | 3.65522 | 3.66136 |
| NBA attempts, earlier teammates | 1,326 | 3.54921 | 3.54734 | 3.54789 |
| NBA attempts, recent teammates | 674 | 3.65229 | 3.64859 | 3.65026 |
| NFL pass attempts | 1,887 | 6.36931 | 6.36027 | 6.36437 |
| Soccer shots, original divisions | 5,255 | 5.91802 | 5.88763 | 5.89105 |
| Additional divisions, full seasons | 16,206 | 5.84544 | 5.82597 | 5.82684 |
| Additional divisions, partial season | 2,185 | 6.01611 | 5.99897 | 5.99779 |
| ATP break points faced | 2,689 | 5.55406 | 5.55347 | 5.54177 |
| WTA break points faced | 2,577 | 5.70081 | 5.69164 | 5.67836 |

All three soccer panels and WTA passed against independence. The smooth
model failed to establish superiority over the rank control on any panel.
For NFL, propagating the link through completion rates reduced total
completion RPS from 3.04658 to 3.03937. The adjusted weekly interval
for the difference was [−.01417, −.00066]. RPS sums squared forecast
errors across ordered thresholds. NBA used the players with the most
first-half minutes. Two recent games supplied only one eligible team.
They contributed teammate pairs only.

## W531–540 and W547–553 · Which link transfers?

[Four-count design](four.md) · [Results](four.json) · [Cross-tour design](breaks.md) · [Transfer and winner results](breaks.json)

The blend learns from each released pair's original forecast likelihood.
Candidates link attempts, successes or misses, and two partition both
counts at once. Representing an outcome by its rank weights lets us score
the four counts without constructing a full four-dimensional table.

Against independence, the blend passed in all three soccer panels and
both tennis panels. Only ATP and WTA passed against the stronger rank
control on attempts. The 2026 joint log losses were 8.45815 vs 8.46943
on ATP and 8.93488 vs 8.98135 on WTA. No NBA pairing passed.

The follow-up uses only the [W397 inputs](../conversion/README.md).
For each 2026 decision, transfer the dependence table learned from the
other tour's already released results. Keep local forecasts for both
players. The other tour supplies no individual parameters.

| Break difference RPS | Independent | Local table | Other tour | Other minus independent, adjusted weekly interval |
|---|---:|---:|---:|---|
| ATP | 1.42196 | 1.41814 | 1.41735 | [−.00687, −.00242] |
| WTA | 1.54694 | 1.53845 | 1.54097 | [−.00778, −.00407] |

The difference and joint break scores passed in both transfer directions.
The sum failed. Replacing the winner model's break feature with the
local table failed to improve significantly on the opening probabilities
for either tour.

## W521–530 · Match winners

[Protocol](winner.md) · [Scores, stress tests and simulated costs](winner.json)

Convert the pair into the probability of a higher count minus that of a
lower count. Reverse the sign for break points faced and conceded. Fit
a weekly update to opening prices on previously released decisive
results. Preserve the soccer draw probability. No closing prices enter
forecasts. Eligibility requires reported counts and a valid opening price.
The historical receipt times of prices are unknown.

| Brier score | Games | Opening | Price only | Independent counts | Linked counts |
|---|---:|---:|---:|---:|---:|
| ATP | 2,686 | .207150 | .207215 | .207205 | .207201 |
| WTA | 2,575 | .203152 | .203156 | .203176 | .203178 |
| Soccer, full seasons | 16,205 | .301652 | .301633 | .301659 | .301658 |
| Soccer, partial season | 2,185 | .298124 | .297974 | .297938 | .297938 |

No winner test passed. The W456 simulation at initial Bet365 prices
returned −33.22 units on 74 full-season selections after a 2% charge
on winnings. Using the lower of opening and closing gave −34.79.
The partial season had one losing selection. Tennis supplies normalized
probabilities only.

## W554–564 · NBA halftime pairs at quoted thresholds

[Design](nba.md) · [Full results](nba.json)

Choose one line per player and stat nearest the midpoint of .50, then
pair distinct players. Learn from earlier published forecasts with
released observations. Hold the two market marginals fixed. Each game
has one vote within its training stratum and one vote in evaluation.
Each row below scores the four possible combinations of payouts.

| Pool | Games | Pairs | Independent | Binary history | All player counts | Counts frozen after earlier calendar |
|---|---:|---:|---:|---:|---:|---:|
| All widths | 338 | 498,110 | 1.233862 | 1.233859 | 1.233850 | 1.233845 |
| Both within one cent | 329 | 113,394 | 1.017405 | 1.017463 | 1.017470 | 1.017458 |

All-player dependence changed tight log loss by +.000065. The adjusted
game interval was [−.000118, +.000288]. No contrast passed. Keep actual
settlements, including 31 disagreements with official thresholds among
18,826 selected all-width lines and ten among 7,768 tight lines. The
pools overlap. These are individual prices without a quoted pair price.

## Reproduction and scope

Use the research environment and pinned W340, W397, W410, W444 and
W496 inputs. Run `sh research/opponents/replay.sh` for the five
development reports. For the optional historical replication, use
`STATSEYE_OFFLINE=0 python -m research.opponents.history` for the 20
pinned public inputs once, then `sh research/opponents/replay.sh history`.
The scripts compare aggregate reports byte for byte. No live worker
or account is needed.

All studies use rolling releases, a 48-hour delay stress, both halves,
best-game removal and 20,000 paired resamples separately by game and
week. Simultaneous 95% intervals adjust for the number of comparisons
in each protocol. They do not cover selection across prior studies.
Historical clocks approximate information availability. The 2026 panels
are development sets. The seven earlier seasons test transfer across
time within the same sport, with a different archive.
