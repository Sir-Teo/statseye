# W323–337 · What transfers between football competitions?

December 14, 2026 · [Interactive fourth quarter](scenario.html) · [Training API](../../docs/checkpoints.md) · [Feed timing](../../docs/feedclock.md)

**An NFL model carried useful information into college football without
training on any college game.** In the last two minutes of 2,786 games
it cut Brier loss 13.2% and log loss 14.4% compared with its NFL score
and time control. The field model beat the simpler NFL context model
too. It did not establish superiority over a college field model, and
the published college estimate still led. No NFL price revision passed
the forecast and simulated execution criteria. Keep the live NBA models
unchanged.

## The strongest result came from an independent competition

[Transfer design](college.md) · [Coverage](college.json) · [Season results and fitted coefficients](transport.json)

We chose the two-minute question after seeing the NFL results. Before
downloading the college test years, we fixed the test and inspected
only 2023 college data. We fit the three NFL models on 3,793 games with
results released by August 1, 2024. Without changing the coefficients,
we supplied a pregame home advantage of two points, or zero at neutral
sites, and no history of college teams. Each team gets half credit for
a tie. The model estimates expected home credit.

Each row below uses the first eligible fourth-quarter down with at
most 120 seconds left. The score model uses only the current margin
and clock. Context adds possession and prior strength. Field adds
territory, down, distance, previous timeout differential, venue and
interactions with time and critical leads. Lower loss is better.

| College games | N | NFL score Brier | NFL context | NFL field | NFL score log | NFL field log |
|---|---:|---:|---:|---:|---:|---:|
| 2024 | 930 | .063253 | .055589 | .052813 | .201797 | .168806 |
| 2025 | 946 | .062573 | .060027 | .059142 | .202940 | .182712 |
| 2026 through Dec 10 UTC | 910 | .067141 | .061751 | .055373 | .214743 | .178201 |
| Combined | 2,786 | .064292 | .059109 | .055798 | .206414 | .176597 |
| Lead of eight or less | 941 | .186860 | .171369 | .161912 | .569842 | .497002 |

For field minus score the Brier difference was −.008494. The
simultaneous 95% intervals were [−.013007, −.004041] by game and
[−.012967, −.004365] by week. The log loss intervals were
[−.043956, −.015699] and [−.043930, −.016332]. Field also improved on
context by .003311 Brier and .013799 log loss. Both intervals for each
metric excluded zero. The planned gate required favorable point
estimates in each test season and both sets of intervals below zero.

The local field model trained annually on prior college seasons scored
.056112 Brier and .175960 log loss. The estimates versus NFL field were
inconclusive. The archived college home probability scored .053732
and .165682. Its historical publication time and training sample are
unknown. The separate rolling-rating fit improved the earlier
900-second forecasts more than the 120-second ones. Reversing
unreleased scores preserved 4,138 predictions through the audit cutoff,
including 39 pending states at 12 hours and 60 at 60 hours.

## How we built the comparison

[NFL design](plan.md) · [Specification](method.md) · [NFL state audit](states.json) · [Source hashes](data.json) · [College source hashes](campus.json)

* **NFL** uses the [pinned schedule](https://github.com/nflverse/nfldata/blob/02e2990f15c75345801e7640fffc857a3363799b/data/games.csv)
  and [nflverse play archives](https://github.com/nflverse/nflverse-data/releases/tag/pbp).
  We matched all 4,557 completed games from 2010 through December 10,
  2026 by ID, teams and score, including 14 ties. We checked all 183,138
  eligible pre-play leads against the previous scoreboard. We retained
  file order despite 109 play-ID reversals. The current play type,
  outcome and timeout count do not enter the features. The two public
  controls are the archived home probabilities with and without spread
  information. See the [published model description](https://opensourcefootball.com/posts/2020-09-28-nflfastr-ep-wp-and-cp-models/index.html).
* **College** uses [sportsdataverse ESPN schedules](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_cfb_schedules)
  and [play archives](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_cfb_pbp).
  We matched game ID, team IDs and final scores. Of 8,929 listings,
  161 failed the completed-game or date filter, 135 lacked fourth-quarter
  rows and two lacked a usable state. The remaining 8,631 games supplied
  371,670 eligible states. The source play ordinal sets order. The
  previous scoreboard agreed with every retained starting margin. Of
  2,816 matched games in 2024–26, 30 had no eligible down in the final
  two minutes. [Source field definitions](https://github.com/sportsdataverse/cfbfastR-cfb-data/blob/main/DATASETS.md)
* **Both** use eligible downs 1–4 and positive fourth-quarter time.
  Fit one shared logistic model across eight game-clock windows,
  deduplicating the same row and weighting each game's snapshots to
  sum to one. Compare predictions within each horizon separately.
  Bootstrap 20,000 times by game and by week, adjusting for the planned
  comparison family within each metric and cohort. These intervals do
  not cover all past experiments or model choices. Historical archives
  can contain corrections.

## NFL walk-forward evaluation

[12-hour feedback](model.json) · [60-hour feedback](delayed.json) · [All forecast tests](grade.json)

The first ten seasons warmed up the ratings and models. We refit the
logistic models on 145 Mondays using released games. The independent
context and field models use a rolling rating based on prior scores.
The spread alternative uses historical pregame spreads with uncertain
availability. The boosted tree reference refits annually. Changes to
pending and future labels left the 972 checked earlier predictions
per model within 0.000001, even with 323 pending rows. The audit
checks selected weeks. The 60-hour replay gave nearly identical losses.

| First state, 1,887 games | Score | Context | Field | Boosted | Field + spread | Public | Public + spread |
|---|---:|---:|---:|---:|---:|---:|---:|
| 900 seconds, Brier | .131805 | .128273 | .125520 | .125551 | .122282 | .127977 | .121059 |
| **300 seconds, Brier** | .098286 | .094090 | .094209 | .094613 | .092612 | .094453 | .091046 |
| 120 seconds, Brier | .088078 | .078740 | .073771 | .075749 | .073394 | .073635 | .071881 |
| **300 seconds, log** | .311113 | .300238 | .297465 | .297201 | .294015 | .294965 | .285989 |

At the NFL primary five-minute horizon, only the published spread-aware
forecast passed both metrics and all period checks against score alone.
A separate transfer test used 3,022 NBA histories released before
September 1, 2024, mapping 900 football seconds to 120 basketball seconds
and halving margins. On 764 later NFL games, its five-minute Brier
was .09458, versus .09682 score-only, .09371 local context and .09176
local field. The evidence favors sharing infrastructure while keeping
sport-specific state.

## Could those probabilities beat actual prices?

[Quote coverage](prices.json) · [Market scorecards and execution sensitivities](market.json)

We applied the [same ordered feed clock](../realtime/README.md) to
reported pre-play timestamps. At each minute we used only states
strictly earlier than the minute minus five seconds and at most
60 seconds old. The down stream stops at its first missing timestamp.
There were 195 timestamp reversals and 2,071 missing timestamps across
all NFL seasons. Of 1,887 test games, 1,876 had a five-minute decision.
Only 1,451 had a usable state at the same minute for all four delays.
Within that subset, no lead changed at 30 seconds of added lag. The
comparison misses many uninterrupted scoring transitions and cannot
establish a safe live delay.

We found [Kalshi](https://external-api.kalshi.com/trade-api/v2/markets)
winner markets for 475 of 479 schedules in 2025 and partial 2026.
Four lacked exact matches. We checked all payouts, including two at
half credit. The archive contains 55,398 one-minute candles. Freeze
the first five-minute decision before checking prices. On the 310
priced games, quarter revision moved midpoint 25% toward the independent
field estimate with an eight-cent cap. Both tied games stay in forecast
grading and separate split-settlement execution diagnostics.

| Cohort | N | Midpoint Brier | Quarter | Full |
|---|---:|---:|---:|---:|
| 2025 | 185 | .151667 | .152201 | .155130 |
| Partial 2026 | 125 | .142161 | .140637 | .139121 |
| Both | 310 | .147834 | .147538 | .148674 |
| At most one cent wide | 229 | .145868 | .146352 | .149500 |

Quarter versus midpoint was inconclusive, with weekly Brier interval
[−.002448, +.001769]. Log loss rose from .454655 to .455168. Require
a further cent of estimated surplus after the simulated single-contract
debit, rounded up to a cent after adding 0.07 × price × (1 − price).
Match only at the exact later minute with positive volume, the same
side, a price at the limit or better and a fresh state. A subsequent
Q4 down is a retrospective execution veto, never a forecast input.

| Simulated dollars on 24 quarter signals | 1 min | 3 min | 5 min |
|---|---:|---:|---:|
| Matches | 8 | 11 | 11 |
| Net at minute close | +0.94 | +1.25 | +0.33 |
| Remove best match | +0.19 | +0.52 | −0.40 |
| Charge the original limit | +0.57 | +0.74 | −0.65 |
| Require and charge worst recorded offer | −0.30 | +2.14 | −0.58 |

The 177 full signals produced −1.33, −0.32 and +1.03 at minute close.
Never add delays together. Each replays the same signals. These bars
cannot establish actual fills, latency or queue position.

## Can the offense run out the clock?

[Follow-up plan](budget.md) · [Additional input audit](resources.json) · [Results](budget.json) · [Frozen models](frozen.json)

We added flexible scoring bands, late-field interactions and an estimate
of how much time the offense might consume before fourth down, based on
down and remaining defensive timeouts. We evaluated this exploratory
extension on the same 2024–26 games, using rolling ratings in each
competition. Seven test games lacked a college spread. Those forecasts
fell back to the sports rating.

| Final two minutes | Flexible score | Original field | Expanded field | Time budget | With spread | Published |
|---|---:|---:|---:|---:|---:|---:|
| NFL, 764 | .086635 | .071317 | .071188 | .070991 | .071191 | .070968 |
| NFL weights on college, 2,786 | .062861 | .055715 | .055819 | .055563 | .054880 | .053732 |
| College weights, 2,786 | .063274 | .056085 | .056421 | .056337 | .055491 | .053732 |

The transfer model improved on the flexible score control. Its incremental
gains over the original field model remain unresolved. The scenario tool
therefore uses original field as the headline. Changes in the interactive
forecast are associations, with no guarantee that every hypothetical
combination is well represented in the historical sample.

## Verification

Use the research environment with NumPy, SciPy, DuckDB, scikit-learn,
Node and the pinned W313 basketball training cache. From the repository
root, the following commands rebuild the reports with one CPU thread,
no downloads and no changes to live workers.

```sh
source .data/arena-env/bin/activate
sh research/field/replay.sh
python -m pytest -q tests/test_checkpoints.py research/test_field.py
```

The final run took about 46 seconds here. The raw files stay in the
ignored local cache. When missing, the modules `research.field.data`,
`research.field.prices` and `research.field.campus` retrieve public
archives. Compare regenerated manifests before proceeding. Changing
upstream releases or moving markets between archive endpoints can break
the exact replay. The scenario HTML works offline on its own. Its
[validation](scenario.json) checks five scalar implementations against
Python on 10,702 state selections across three horizons.
