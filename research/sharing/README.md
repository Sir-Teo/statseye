# W250–260 · How much should leagues share?

December 14, 2026 · [Model API](../../docs/sharing.md) · [Original design](plan.md) · [Later dates](archive.json) · [Results](evaluate.json)

**Keep full-history fits local.** Partial pooling with a guard for
locally constant inputs looks promising for sparse NFL and NHL
histories. It did little for NBA. Predicting final payouts from price
changes proved much harder. No strategy passed the execution tests.
The live observers and forecasts are unchanged.

## W250–254 · Freeze the models and try three more days

The [preceding experiment](../crossclock/README.md) compared local
and pooled fits on 825 games. This study adds a common coefficient
vector, with league-specific slopes pulled toward it. Each league
keeps its own means and scales. Compare sharing all 46 slopes, six
signed price changes alone, stronger regularization with a zero common
vector, local training, complete pooling, own-line history and the
unchanged price. See the [model](../../src/statseye/sharing.py),
[training counts and hashes](freeze.json) and [exported fits](coefficients.json).
The exports reproduce the original W252 experiment before the
support guard. They are research artifacts.

Train weekly on released five-minute midpoint changes from October
20 to December 10 Eastern, after a two-week warmup. Use the original
12-hour embargo after scheduled start. Freeze a separate fit at
18:00 UTC December 11 before collecting additional total candles.
The later period contains December 11–13 Eastern, including the NBA
Cup final. Other scores and prior research on related markets were
already available. This is a retrospective test.

We matched all 945 contracts to game outcomes using ESPN's
[NBA](https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=20261211)
and [NFL](https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates=20261213)
scoreboards and the [NHL schedule](https://api-web.nhle.com/v1/schedule/2026-12-08).
The [archive](archive.py) reads public Kalshi candles and checks each
payout. Dates and scheduled start times may reflect retrospective
corrections.

### Five-minute price prediction

Each percentage is a reduction in mean squared error against carrying
the current midpoint. Positive is better. Each row is the later period
with current inputs and all available training history.

| League | Games | Scored / issued | Local | Share all | Share movement | Complete pooling |
|---|---:|---:|---:|---:|---:|---:|
| NBA | 15 | 4,122 / 4,909 | 10.21% | 10.18% | 10.17% | 8.26% |
| NFL | 13 | 2,300 / 2,713 | 2.54% | 2.55% | 2.52% | 2.15% |
| NHL | 21 | 1,767 / 2,034 | 1.40% | 1.50% | 1.43% | −0.52% |

The 8,189 scored rows come from only 49 games. Missing five-minute
targets are excluded from movement scoring. Quotes can persist through
two absent minutes and clear immediately on a one-sided observation.
Both input delays also have one-cent, exact-target, game-balanced and
settlement diagnostics. Neither sharing approach passed the full
comparison against carry, local and its matched penalty control.
Neither generated a qualifying simulated order in W254.

The replay checks earlier forecasts after changing hidden labels.
For all 9,656 current and 9,483 delayed decisions on the later dates it
discards later bars and scores, rebuilds the features and compares
forecasts to within 1e−12. It also compares incremental exports to a
fresh refit on eligible rows. These checks cannot verify vendor latency.

## W255–257 · When the new league has little history

[Partition design](sensitivity.md) · [Replication](sensitivity.json) · [Guard design](support.md) · [Guard results](support.json)

The first hash partition retained 29 NBA, five NFL and 30 NHL
training games at the freeze. Repeat with each of ten disjoint
partitions for the target league only. Other leagues retain all
eligible rows. Average squared errors across fits on each question
before resampling. All fits face the same test games.

**Failure found.** On one NFL partition the earliest fit had only
one game. A feature for wide quotes never varied locally. Borrowing
a standardized slope and dividing it by the local scale floor gave
an outsized effect later. At zero delay the worst partition error
fell from .08713 to .05122 cents squared after holding every locally
constant feature at its training value. With a one-minute delay it
fell from .13525 to .05968. The [guard](../../src/statseye_lab/support.py)
uses only released training examples. A separate variant clips
all columns to observed extrema.

| League | Earlier, current | Earlier, delayed | Later, current | Later, delayed |
|---|---:|---:|---:|---:|
| NBA | 5/10 | 3/10 | 3/10 | 1/10 |
| NFL | 10/10 | 10/10 | 10/10 | 10/10 |
| NHL | 10/10 | 10/10 | 9/10 | 10/10 |

Counts show how often guarded sharing beat local fitting across
training samples. The samples share outcomes. Guarded sharing
reduced earlier average error versus sparse local fits by 1.57%
in NFL and 1.30% in NHL at zero delay. Later reductions were
1.02% and 0.43%, with game intervals spanning zero. The guard
did not alter NFL or NHL rows in the later comparison. The
earlier sparse-history failure motivated the guard, so it still
needs validation on new instances of unsupported variation.

## W258–260 · Actual payout at the total line

[Design](settlement.md) · [Training](outcomes.py) · [Outcome and order results](settlement.json)

For each game estimate a single signed adjustment from pregame
changes. The target uses actual over/under payouts. Scale the
adjustment by 4q(1−q) at midpoint q and cap it at eight cents.
Project the resulting probabilities onto a nonincreasing curve.
The [projection](../../src/statseye_lab/survival.py) is also evaluated
alone. Each game has equal weight. Refit at each decision using
only scheduled results released after 24 or 72 hours. The later
comparison uses a fixed December 11 cutoff. Two earlier NHL games
had no eligible T−30 lines.

Changes below are shared model Brier loss minus midpoint at T−30
with a 24-hour embargo. Negative favors the model.

| League | Earlier games | Change | Earlier game interval | Later change |
|---|---:|---:|---:|---:|
| NBA | 213 | −.000213 | [−.000974, +.000616] | +.000391 |
| NFL | 60 | −.000458 | [−.001381, +.000251] | −.001297 |
| NHL | 228 | −.000229 | [−.000998, +.000425] | +.001448 |

At T−10 the earlier shared estimates worsened all three averages.
For NBA at T−30 the shared model issued six simulated orders and
three met the one-minute price and volume proxy, losing 1.59
units of full payout. For NHL at T−10 the corresponding net was
+.43 at one minute, −.04 at three and −.51 at five. These are
alternative delay scenarios. Each requires one cent of expected
surplus after the rounded W247 debit and keeps the original side
and limit. Candle volume cannot establish a fill. There were no
real orders.

Tests use 20,000 paired game and week resamples with simultaneous
95% intervals within each comparison family. The earlier movement
sample covers five evaluation weeks. The later period supports
game resampling only. These adjustments do not cover all past
experiments or remove the effects of design changes after inspection.

## Offline reproduction

From the project root with the existing research environment, upstream
[cross-sport caches](../crossclock/README.md) and captured responses
in `.data/sharing`, run

```sh
source .data/arena-env/bin/activate
research/sharing/replay.sh
```

The script regenerates and checks the six JSON reports and frozen
coefficients byte for byte on the tested environment. The ignored
raw caches are required for offline replay. A fresh clone has the
reports and coefficients. No live service is required.
