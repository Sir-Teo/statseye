# W310–322 · Can the last two minutes beat the price?

December 14, 2026 · [Interactive report](explorer.html) · [Portable feed clock](../../docs/feedclock.md) · [Original design](plan.md) · [Model specification](method.md) · [Earlier-season replication](previous.md)

**Keep the three running models unchanged.** Adding pregame strength and
a possession estimate improved the winner forecast over score and time
alone in both NBA samples. At a quoted price, the market midpoint had
lower Brier loss than the independent contextual forecast in both samples.
A small revision helped on average but failed the uncertainty and
execution checks. The strongest positive paper result vanished under two
less favorable pricing assumptions.

## W338 correction to the fourth-quarter comparison

The subsequent [halftime clock audit](../intermission/clocks.md) found
implausible timestamps for 23 games. Two appeared in the primary priced
sample, 0022600154 and 0022600155. Use the [corrected sensitivity
report](../intermission/clockcheck.json) for interpretation. The
original frozen reports and explorer below remain reproducible.

Excluding these two games leaves 162 current two-sided prices and 130
tight prices. The quarter revision loses its only one-minute match,
so there are no current matches at any delay. Full revision net becomes
−$0.44, −$0.75 and −$0.50. Current Brier is .099878 at midpoint and
.099430 for the quarter revision. The earlier primary sample and the
decision to keep the live models unchanged are unaffected.

## What was observable?

We joined the W7 schedule and payouts to [ESPN scoreboards](https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=20261020)
and [play summaries](https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event=401909088)
by Eastern day and both teams. We checked every summary ID, final header
score and payout against the game archive. For [Kalshi](https://external-api.kalshi.com/trade-api/v2/markets)
we collected one-minute candles from the scheduled start through four
hours later. The earlier sample has home contracts only. Each contract
can have two sides. The newer sample also includes the separate away
contract. The samples cover October 21, 2025 through April 12, 2026
and October 20 through December 10, 2026.

| Coverage | 2025–26 | 2026–27 partial |
|---|---:|---:|
| Schedule and summary matches | 1,229 / 1,229 | 355 / 355 |
| Plays | 596,707 | 175,637 |
| Backward timestamp steps | 5,006 | 3,167 |
| Changed start times | 8 | 1 |
| Final play disagreed with header | 10 | 13 |
| Minute candles | 189,767 | 111,055 |
| Primary decisions | 1,205 | 354 |
| Simultaneous two-sided home prices | 528 | 164 |
| At most one cent wide | 313 | 132 |

Use the longest ordered prefix with every timestamp strictly earlier
than the minute endpoint minus feed lag. Stop at a missing timestamp.
Discard the state if the last play is over 60 seconds old. At the
first visible fourth-quarter clock in (0, 120] with five seconds of
added lag, freeze the decision even if no price is available. Never
use an endpoint chosen for having a quote. Median observed clocks were
104 and 106 seconds. The previous offense was unknown 354 and 98 times.

The last play for 0022600120 reported 124–125 while the final score was
127–125. The reported plays stay as archived. Excluding conflicting
final plays and decisions already past the reported end leaves 525
and 158 priced games. No primary decisions were past that end. One
earlier game lacked a reported end and could never receive a paper
match. Across overlapping clock and lag diagnostics there were 683 and
198 decisions at or after the reported end. These remain in forecasting
coverage. All delayed matches require a known later end and a fresh,
still-live clock. The end check is a retrospective veto. It never
informs a forecast. Raw archives can contain edits invisible to this
audit. Their timestamps cannot establish historical receipt times.

[Earlier audit](previous_archive.json) · [Current audit](archive.json) · [Play manifests](previous_games.json) and [current](games.json) · [Price manifests](previous_bars.json) and [current](bars.json)

## Game time and wall time answer different questions

W311 replays the [W307 margin experiment](../endgame/README.md) with
a fixed target, the final regulation margin. Each cell is the percentage
reduction in ranked probability score relative to using only a fresh
lead at 30 seconds. Positive values favor the alternative. The clock
moves only during play.

| Information | 2024–25, 1,017 | 2025–26, 993 | 2026–27, 292 |
|---|---:|---:|---:|
| Fresh lead and previous offense | +3.17% | +4.35% | +2.61% |
| Both one game second late | +0.51% | +1.59% | −0.70% |
| Both three seconds late | −4.02% | −3.40% | −4.28% |
| Both five seconds late | −9.30% | −7.84% | −8.91% |
| Only previous offense five seconds late | −0.24% | +0.23% | +0.58% |

The [full sweep](lag.json) includes 120 and 60 seconds. Completed
possessions supply the earlier lead and prior offense. Recenter the
remaining margin for any intervening points to preserve the target.
We reproduced the zero-delay reference for every season and horizon.

[W319–320](timing.md) instead hold the actual minute fixed, starting at
the first zero-lag observation inside the final 60 game seconds. Use only
games with an admissible snapshot at every wall-time delay. Predict the
eventual winner including overtime. Lower Brier scores are better.

| Same minute | Games | Fresh | +5 s | +15 s | +30 s |
|---|---:|---:|---:|---:|---:|
| [2025–26](previous_timing.json) | 1,141 / 1,200 | .038346 | .039498 | .039472 | .039810 |
| [2026–27](timing.json) | 318 / 353 | .038982 | .038139 | .037895 | .041641 |

A five-second delay changed the lead in 127 and 33 games. At 30 seconds
it changed 550 and 152. Neither season resolved a latency difference
under both game and week intervals. The directional change at five and
fifteen seconds cautions against setting a universal wall-time cutoff.
The reports include stale-offense-only tests and a midpoint fallback
for all priced anchors with unavailable delayed states.

## Weekly forecasts and market revisions

We trained on the 5,324 valid W301 possession histories as they became
eligible. Each game receives unit total weight across 24 clock states.
Monday UTC refits admit labels 12 hours after scheduled tip. The signed
logistic terms use score and clock, then add the W66 pregame forecast
and the inferred prior offense. A structural normal control assigns half
the tie probability to each side. We inverted pending results and vendor
estimates and hid all prices. Predictions through the audit cutoff stayed
identical on 6,659 earlier and 1,957 current decisions across the grid.
[Earlier fits](previous_model.json) · [Current fits](model.json)

Brier scores for eventual home win on identical quoted games follow.
Quarter and full move the midpoint 25% and 100% toward context with an
eight-cent cap. The archived ESPN estimate is a diagnostic with unknown
publication time. One missing earlier estimate affects the all-game ESPN
comparison only. No sports model used it.

| Season and width | Score | Context | ESPN | Midpoint | Quarter | Full |
|---|---:|---:|---:|---:|---:|---:|
| 2025–26 all | .120182 | .116968 | .115555 | .115302 | .115170 | .114802 |
| 2025–26 ≤1¢ | .085224 | .081920 | .079180 | .079940 | .079984 | .080383 |
| 2026–27 all | .106531 | .099695 | .099942 | .098943 | .098386 | .099558 |
| 2026–27 ≤1¢ | .099890 | .092401 | .093331 | .092269 | .091658 | .092069 |

Quarter reduced all-price log loss from .360953 to .359081 and from
.318597 to .317256. The earlier Brier advantage reversed across January 1,
from −.000675 in 239 games to +.000316 in 289. The corresponding full-season
quarter-minus-midpoint weekly intervals were [−.001612, +.001637] and
[−.002550, +.001764] for the two samples. The newer sample has only eight
weeks. In 60 of 164 current games the away complement differed from home
midpoint. Its average absolute gap across all 164 was 0.35 cents.
Neither paired revision produced a qualifying signal.

Use 20,000 paired resamples clustered separately by game and week.
Bonferroni adjustment is within each metric and cohort. The evaluation
is exploratory across protocols, seasons, windows and samples. We chose
the replication after seeing the current season. Neither sample is an
untouched forward holdout. Promotion requires simultaneous improvement
on both losses and positive net after dropping the best game at every
delay, with both earlier season segments favorable for the replication.
[Earlier scorecard](previous_grade.json) · [Current scorecard](grade.json)

## Does any gain survive the price paid?

One contract per signal. The simulated debit rounds price plus
0.07 × price × (1 − price) up to a cent. Require a further cent of
estimated surplus. At each exact delay require the original side,
a price no worse than the original limit, positive volume and a fresh
live clock. Numbers are total simulated dollars after fees. Each delay
is an independent replay of the same signals. Never add the columns.

| Sample | Signals | 1 min | 3 min | 5 min |
|---|---:|---:|---:|---:|
| 2025–26 quarter | 11 | −1.57 | −1.22 | −1.61 |
| 2025–26 full | 229 | +0.04 | +0.03 | +3.47 |
| 2025–26 full ≤1¢ | 139 | −0.81 | −0.34 | +1.02 |
| 2026–27 quarter | 4 | +0.21 | 0.00 | 0.00 |
| 2026–27 full | 69 | −0.23 | −0.75 | −0.50 |
| 2026–27 full ≤1¢ | 51 | −0.47 | −1.44 | −0.43 |

The current quarter revision matched only once. Removing the best game
from the earlier full revision leaves −0.79, −0.93 and +2.50.
[W322](stress.md) then charged each original limit, surrendering the
$16.37 of gross improvement on the earlier 70 five-minute matches.
After recalculating fees the +$3.47 became −$13.00. Requiring the worst
recorded offer in the final minute to meet the limit and charging that
price gave −$2.91 on 45 matches. Both seasons lost at every delay under
that test for the full revision. Bars do not establish queue position,
order acceptance or fills. [Sensitivity results](stress.json)

## W321 · Actual receipt times

The [one-slate protocol](receipt.md) covers [11 fixtures and 22 contracts](trial.json)
on December 14. A separate local process in the current Mac login polls
public summaries and winner prices approximately every 30 seconds during
each game's scheduled +90 to +240 minutes. The combined window is
8:30 p.m. Eastern to 2 a.m. December 15. Sleep, logout and outages can
cause gaps. The process ends after this slate and runs a local audit.
It places no orders and makes no forecast changes.

The audit excludes the initial play backlog, measures first-seen play
age, counts revisions to prior scores, IDs and timestamps, and matches
only strictly earlier home quotes received within 60 seconds. Age includes
polling and network delay. The first measurement is pending. Local files
are under `.data/realtime/20261214`. Read status or run a partial audit
with the configured research environment.

```sh
cat .data/realtime/20261214/status.json
python -m research.realtime.receipt audit
```

## Reproduce the historical results

From the repository root use the research environment with the W7,
W66 and W301 upstream archives, plus the local raw response cache.
The replay disables downloads. It checks pinned SHA-256 hashes and
compares each regenerated report and the HTML byte for byte. Raw
responses and databases stay outside version control. The public
endpoints can change over time, so a new download may fail verification.

```sh
source .data/arena-env/bin/activate
sh research/realtime/replay.sh
python -m pytest -q tests/test_feedclock.py research/test_realtime.py
```

On a machine missing the new raw cache, the acquisition modules
`research.realtime.acquire` and `research.realtime.previous` each accept
`games` and `bars` as separate arguments. Run each stage once with
network access before attempting the offline replay. Keep the reference
manifests unchanged to surface any source revisions.
