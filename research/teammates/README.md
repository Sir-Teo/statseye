# W218–232 · What can game forecasts tell us about players?

December 14, 2026 · [Shared probability API](../../docs/evidence.md) · [Replay](replay.sh)

**Keep the game-price update as a forecasting candidate.** It improved
the team score distribution and made a smaller improvement to player
points. Simpler models using the same prices were competitive. Giving
the model other players' prices hurt overall. No strategy cleared the
execution and accuracy requirements. Live models are unchanged.

These are exploratory tests on reused archives. Lower scores are
better. Log loss uses natural logarithms. Ranked probability score
(RPS) sums squared errors across count thresholds. Brier scores are
squared probability errors. The intervals use paired resampling of
whole games and of whole weeks, with 20,000 draws and simultaneous 95%
coverage within each comparison family. W218 uses the earlier 4,000
within-season weekly draws. None of these corrections accounts for
all the experiments tried across this project.

## W218–223 · Lineups and other players

[Plan](plan.md) · [Starting roles](roles.json) · [Player scores](scores.json) · [Learned weights](blend.json) · [Peer exclusion](peers.json) · [Settlement and movement](market.json)

We used pregame availability and projected starting roles. The final
box score tells us who started, without establishing what had been
confirmed before tip. The player models inherit the historical
12-hour box release assumption. The rolling fits use only labels
released at their update deadline. We changed unreleased labels and
checked that earlier forecasts stayed identical. Delay tests shift
the new updates while leaving upstream historical inputs fixed.

Across 73,525 candidates in 2024–25 and 2025–26, starter Brier fell
from .040669 at T−30 to .037963 after refreshing participation at T−15.
Refitting five expected starting slots, allowing for unlisted players,
reduced it to .037347. The additional change was −.000616 with a
weekly interval of [−.001088, −.000315]. On 51,195 appearances, the
five-stat average relative RPS improvement over W212 was just .014%.
Using actual starts in hindsight gave .462%. That comparison cannot
be deployed.

We recalibrated point distributions on prior seasons and included 1%
of the W24 law for tail support. We allocated each W70 team score
across players and a separate unlisted component. Expected points
agreed with the team to within 8e−14 across 1,553 games and 46,596
candidate players. Unconditional RPS includes absences as zero points.

| Candidate | 2025–26 | Partial 2026–27 |
|---|---:|---:|
| W202 earlier late forecast | 2.276632 | 2.284166 |
| W212 personal | 2.283335 | 2.286606 |
| W212 with team score | 2.278178 | 2.283160 |
| Projected starts with team score | 2.278018 | 2.282970 |
| Online mixture of team and player sums | 2.277902 | 2.282908 |

The learned team weight averaged 86% and 79%. Its small gains over the
fixed team constraint had intervals crossing zero. The ranking against
W202 reversed across seasons.

For each target, remove that player's complete price ladder and restore
the original forecast. Use teammate prices for the others. At each of
T−14, T−12 and T−10, direct reconstruction and perturbation checks
covered all 678 team rosters. At T−14, conditional points RPS changed
by +.009107 for 4,389 quoted appearances and −.001035 on 2,917 without
a qualifying price. The first change was harmful under both resampling
schemes. The second was uncertain. All three deadlines were worse
overall. Using the full teammate revision to forecast five-minute
price changes raised T−14 MSE from .00008460 to .00033551. Online
shrinkage came close to the unchanged midpoint.

## W224–227 · Use game prices without player props

[Game plan](gamebook.md) · [Score grid](gamebook.json) · [Players and execution](aggregate.json) · [Control plan](control.md) · [Same-clock controls](control.json)

There were 15,393 eligible winner, spread and total quotes on 339
games across eight weeks of partial 2026–27. The T−30 snapshots accept
two-sided quotes up to 120 seconds old and five cents wide. The joint
fit starts from W70 and trades off changes to the score probabilities
against deviations from these midpoints, retaining impossible scores
at zero. Reported ages come from historical candles. The archive
cannot establish real-time receipt or fills.

| Forecast | Exact score log loss | Winner log loss | Team RPS | Total RPS |
|---|---:|---:|---:|---:|
| W70 | 7.68278 | .61739 | 6.60110 | 10.49102 |
| W224 joint update | 7.61881 | .60047 | 6.39493 | 10.07976 |
| Simple market Gaussian | 7.62997 | .60158 | 6.39238 | 10.08230 |
| Shift W70 toward implied means | 7.62140 | .60131 | 6.39009 | 10.08108 |
| Raw winner midpoint | — | .60006 | — | — |

W224 reduced team RPS by 3.12% versus W70. The exact score change was
−.06396 with weekly interval [−.10682, −.02329]. The raw winner
midpoint remained slightly better on average. The winner difference
of +.00041 had a weekly interval of [−.00031, +.00097].

Applying this team update at T−15 improved W219 on 9,965 candidates
from 2.283160 to 2.280802 RPS. The change was −.002358 with intervals
[−.004510, −.000224] by game and [−.003868, −.001218] by week. On
7,306 appearances RPS fell from 3.004629 to 3.001034. Both comparisons
passed the declared test. Combining the projected starters and game
prices scored 2.280613 overall. The small difference between the two
variants needs independent data.

## W228–230 · Hold market probabilities fixed across sports

[Soccer plan](transfer.md) · [Transfer results](transfer.json) · [Exact constraints](locked.md) · [Online mixtures](locked.json)

On 5,255 soccer matches across five leagues from 2023–24 through
2025–26, start with the W205 rolling goal forecast. One fixture in
the source had no halftime scores and was excluded upstream. Every
remaining evaluation match had the required non-closing average
prices in the [pinned archive](../soccer.sha256). We normalized
inverse decimal odds separately for result and over/under 2.5 goals.
The source lacks verified quote arrival times. This is a retrospective
test of distributions.

| Soccer forecast | Exact log loss |
|---|---:|
| Prior from released scores | 2.911675 |
| Prior with four soft event estimates | 2.885573 |
| Independent Poisson inferred from prices | 2.884671 |
| Market Poisson with soft estimates | 2.882495 |
| Market Poisson matching both partitions exactly | 2.882422 |
| Adaptive mixture at those same prices | 2.881106 |
| Adaptive, four-day feedback delay | 2.881115 |

Matching home/draw/away and over/under exactly improved on the simple
Poisson reconstruction by .002249. Both intervals excluded zero. This
uses the information already in the prices. The adaptive model learned
from released exact scores, changing probabilities within the quoted
constraints. Its incremental improvement over the fixed fit was
.001316, with weekly change interval [−.002946, +.000371]. The extra
gain is uncertain. The raw three-way prices had lower result log loss
than the history-based soft forecast.

NBA has many overlapping lines. We held only the winner midpoint
fixed. W224 exact loss went from 7.618813 to 7.618403. The same
adaptive approach scored 7.619779, slightly worse. Both sports kept
the fixed probabilities within 1e−9. Altering later outcomes left
the first 2,630 soccer and 172 basketball forecasts' mixture weights
identical and changed later weights in both sports.

## W231–232 · Execution stress test

[Plan](stress.md) · [Distinct games](stress.json) · [All scenarios](aggregate.json)

At one-cent player point spreads, apply the change from W219 to W225
to the contemporaneous prop midpoint, capped at eight cents in either
direction. The W170 simulation assumes one contract, the original ask
as limit, a 7% fee factor on price times one minus price, rounded up
to a whole-cent debit, and at least one cent of estimated surplus.
All nine volume-filtered lead and delay combinations had positive
simulated net. The adjustment's settlement Brier trailed the midpoint
at two of three leads. It failed the original tests.

This follow-up was chosen after seeing those results. The 193 repeated
signals covered 77 tickers in only **21 games**. Choose one order at
the first qualifying deadline, with no retry. Twenty games qualified
at T−14 and one at T−12.

| Delay | Volume-qualified matches | Net | Excluding best three games | Mean final midpoint less cost |
|---|---:|---:|---:|---:|
| 1 minute | 7 | $1.64 | −$0.06 | −2.43¢ |
| 3 minutes | 7 | $2.22 | $0.59 | −2.67¢ |
| 5 minutes | 7 | $1.71 | −$0.29 | −2.50¢ |

Uniformly averaging the delays yielded $1.86 total simulated net,
with game interval [−$0.89, $5.46] and week interval [−$1.15, $4.59].
An extra cent per match left $1.79. No-volume-filter net averaged
$1.36 and fell to −$0.25 without the best three games. Do not add
alternative scenarios. Positive volume does not establish queue
priority, side-specific depth or actual execution. Keep this as a
research result only.

## Reproduction

The full replay uses the project research environment and local
archives from [starters](../starters/README.md),
[personal forecasts](../memory/README.md), [paired teams](../teamplay/README.md),
[late props](../lateprops/README.md), [D2 game prices](../frontier/gamebook.py)
and [soccer](../universal/README.md). A fresh checkout lacks the
cached arrays and historical market snapshots. From the repository
root the offline replay regenerates and byte-compares all 11 reports.

```sh
source .data/arena-env/bin/activate
research/teammates/replay.sh
python -m pytest -q tests/test_evidence.py tests/test_sums.py research/test_teammates.py
```

The tests use synthetic data and can run without the historical
archives. Keep the original live trials fixed. The next forward
comparison should record W224, simple market controls and W225 on
the same fresh deadlines and retain missed observations.
