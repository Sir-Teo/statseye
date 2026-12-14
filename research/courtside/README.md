# W233–238 · NBA game prices and player points in forward testing

December 14, 2026 · [Replay design](plan.md) · [Results](replay.json) · [Forward protocol](pilot.md) · [Frozen identities](pilot.json)

The new recorder tests whether a full set of game prices improves
forecasts for individual players. It compares seven distributions
of the two teams' scores at four times before tipoff. It uses the
[shared finite-outcome update](../../docs/evidence.md), the current
[E1 forecasts](../race/README.md) and the
[W10 appearance service](../receipt/README.md). It runs independently
of both services and has no order interface.

## W233–235 · Backtest before deployment

The [earlier study](../teammates/README.md) used a historical rotation
model and personalized points estimates that have no continuously
issued counterparts. This replay uses the team and player forecasts
available to the running system. The 2026–27 sample includes 339 NBA
games, 9,965 candidate players and 7,306 appearances across eight weeks.
These games have been studied before. The replay is exploratory.

We refit E1 on the earlier training seasons and verified that its
parameters matched the running bundle. Its game inputs include team
strength updated from previously released scores. The margin has a
13-point scale, final ties are excluded and the score distribution
includes an overtime mixture. Overtime parameters and the unlisted
player distribution were frozen at the last paired game cutoff of
2025–26. T−30 winner, spread and total snapshots use the original D2
historical candles. We used all eligible thresholds up to five cents
wide and two minutes old.

| Forecast | Exact score log loss | Team RPS | Total RPS | Winner log loss |
|---|---:|---:|---:|---:|
| E1 score model | 7.72314 | 6.69518 | 10.54341 | .64549 |
| E1 with all game prices | 7.62094 | 6.39676 | 10.07942 | .60062 |
| Gaussian from game prices | 7.62997 | 6.39238 | 10.08230 | .60158 |
| Earlier W224 update | 7.61881 | 6.39493 | 10.07976 | .60047 |
| Winner midpoint | — | — | — | .60006 |

Lower is better. Team ranked probability score (RPS) fell 4.46% from
the E1 base. The exact score log loss change was −.10219 with weekly
interval [−.16731, −.04595]. Against the simple market Gaussian the
change was −.00903 with interval [−.03951, +.02866]. The latter result
does not establish that the more complex model adds value. Additional
controls balance overlapping thresholds, shift the base distribution,
apply the same update to the Gaussian, or hold winner probabilities
fixed. Paired bootstrap intervals use 20,000 draws by game and week,
with simultaneous coverage within each metric family. Choosing models
on reused data remains a source of optimism.

### Player points

Use the original T−30 conditional point probabilities, refresh
appearance probabilities at T−15, then allocate team points across
everyone including an explicit unlisted component. Absences count as
zero for unconditional scores. No prop price is used in the allocation.
The D1 opportunity distribution has a small uniform floor after
padding. W24 combines possession, matchup and tail adjustments.

| Unconditional points RPS | No team constraint | E1 base | All prices | Simple market |
|---|---:|---:|---:|---:|
| D1 | 2.332205 | 2.313169 | 2.309303 | 2.309203 |
| W24 | 2.289849 | 2.286064 | 2.282347 | 2.282270 |

For W24, all prices minus base was −.003717 with game interval
[−.006012, −.001438] and week interval [−.006139, −.002064].
Conditional RPS among appearances fell from 3.010069 to 3.004673.
The extra benefit of game prices was small compared with changing
the underlying player model. A simple market estimate performed
similarly. The historical W24 smoother updates on earlier observations.
The live version uses its frozen exported weights, pads the W19
distribution to 128 outcomes before smoothing, and keeps the archived
stint and matchup history fixed.

### One-cent point contracts

Take the D1 change from the E1 constraint to the full update, cap it
at eight cents and add it to the contemporaneous midpoint. Replay the
same one-unit limits with W170 rounded fees and positive recorded
volume. These are alternative delay scenarios on many of the same
contracts. Actual fills are unknown.

| Lead | Settlement Brier change vs midpoint | 1 minute net | 3 minute net | 5 minute net |
|---|---:|---:|---:|---:|
| T−14 | −.0001083 | $0.86 | $0.68 | −$0.10 |
| T−12 | −.0000750 | $1.42 | −$0.76 | −$2.26 |
| T−10 | −.0000508 | −$0.18 | −$3.22 | $0.21 |

Weekly Brier intervals included zero at every deadline. Each scenario
had only 9 to 20 qualifying matches. **No deadline passed the accuracy,
cost and concentration requirements.**

## W236–238 · What is running

The current macOS login session runs
`local.statseye.courtside.20261214` for NBA regular-season games
December 14 through January 10 Eastern. It stops by January 11 at
19:00 UTC. Sleep, logout, network failures and missing source records
can create permanent gaps. The job uses one numerical thread and
up to three public requests in parallel per event checkpoint.

* **T−90, T−30, T−15 and T−5** are input cutoffs. A single snapshot
  per game and family is requested in the preceding 75 seconds.
  The recorder saves raw responses, HTTP dates and local receipt
  times. It uses HTTP snapshot age as a freshness proxy. This cannot
  establish when a price last changed. Each forecast must finish in
  the last 15 seconds of the following minute. The public price feeds
  and E1 forecasts need not have been sampled simultaneously.
* **T−29** records D1 and, when the participation and E1 snapshots
  match, reconstructs W24. **T−14** records the W234 comparison
  using T−30 team distributions and T−15 participation. This isolates
  the game model from later price changes. The T−15 game forecast is a
  separate question. Missing or mismatched players prevent allocation.
* **T−14 prop prices** are held outside the player distributions.
  Record the first eligible refreshed book at each delay, including
  missing or withdrawn lines. The live evaluation is limited to
  midpoint movements and whether the displayed ask met the limit.
  Its player labels are positive-minute box outcomes. The live
  archive lacks fill, volume and authoritative payout evidence.
* Final results must be available and at least 12 hours must have
  elapsed since tip. Store the first eligible grade and its watermark.
  A changed tip, different teams or cancellation voids the record.
  Interpret `all_vs_*` as paired differences on common rows. A
  negative loss difference favors the model using all game prices.

### Verification and operation

The [input reconstruction](check.json) reproduced the original W19
hashes for six earlier games, 179 candidates and 136 one-cent point
lines. The [restart exercise](dress.json) used four mature past games
with synthetic game quotes and reconstructed participation inputs.
It recovered all 16 forecasts and grades in a temporary journal.
Neither exercise contributes prospective evidence. The December 14
preflight separately processed 691 public quotes from 11 games. It is
excluded from the forward journal.

The current [local status](../../.data/courtside/status.json) shows
missing inputs, pending decisions, quote failures and paired summaries.
The [local preflight](../../.data/courtside/preflight/status.json) has
the raw-response coverage. Both are machine-local. The journal is
`.data/courtside/forward.sqlite`. It is hash chained and verified against
the original source ledgers. Keep the ledger files and model versions
together. A local chain alone cannot prove independent timestamping.

From the project root, run these read-only checks in the existing
research environment. The replay needs the frozen E1, teamplay,
teammates, W10, W11, W17, W19 and W24 inputs and the two original
local observation and decision ledgers. Its three reports are checked
byte for byte. The synthetic tests run without the archives.

```sh
source .data/arena-env/bin/activate
python -m pytest -q research/test_courtside.py
research/courtside/replay.sh
launchctl list | grep local.statseye.courtside
cat .data/courtside/status.json
OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 python -m research.courtside.pilot
```

The last command verifies the journal and reconstructs the scorecard
without writing forecasts or contacting the feeds. The launch module
registers the bounded worker for the current session. Use it only if
the job is absent before the trial end. The recorder never replaces
earlier forecasts or backfills a missed decision.
