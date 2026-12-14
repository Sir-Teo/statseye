# One interface for every forecast

[Package](../src/statseye/engine/__init__.py) · [Runnable tour](../examples/engine_tour.py) · [Tests](../tests/test_engine_adapters.py) · [Simulation tests](../tests/test_engine_simulation.py) · [Decision record](../research/decisions.md)

StatsEye Engine v1 puts the existing models behind one question: give it
an event, a moment and something you want to know. It adds no model and
changes none. Adapters call the frozen forecasting code and lay its
probabilities out as weighted possible outcomes. It needs NumPy from the
`fit` extra and runs on CPU.

The frozen E1 comparison, its journals and the live collectors are
outside this package. Nothing here reads or writes them.

## Ask a question

The saved NBA example from the [forecast guide](forecast.md) needs the
local artifacts under `.data/models`.

```python
from json import loads
from pathlib import Path
from statseye.engine import BASKETBALL, Engine, NBAPregame, away, player

folder = Path(".data/models")
model = loads((folder / "nba-2026.json").read_text())
frame = loads((folder / "feature.json").read_text())

engine = Engine()
engine.register("nba", BASKETBALL, [NBAPregame.from_frames(model, [frame])])
game = engine.event("nba", "0022500260")  # Denver at New Orleans

future = game.forecast(as_of="pregame")
jokic = player("203999")
print(future.probability(away.wins()))            # 0.841
print(future.probability(jokic.points >= 30))
print(future.distribution(jokic.points).interval(0.8))
print(future.expected(jokic.minutes))
```

For an example with no local data, run `python examples/engine_tour.py`.
It builds a small synthetic soccer league, then asks the same match a
pregame and a halftime question.

An event's full identity is `EventKey(sport, competition, season,
event_id)`. Forecasts carry it as `future.provenance.event`, and
`engine.events(key)` returns these keys. An ID alone works while it
names one event. Where two seasons reuse an ID, the engine raises
`Ambiguous` until you pass `engine.event(key, event_id, season="2025")`
or the key itself.

## Write questions as expressions

| Expression | Meaning |
|---|---|
| `home.wins()`, `away.wins()`, `draw()` | The result |
| `home.score`, `away.score` | A team's final score. `.points` and `.goals` are the same quantity |
| `total`, `margin` | Sum of both scores, and home minus away |
| `player(id).points`, `.rebounds`, `.assists`, `.threes`, `.minutes`, `.pra` | A player statistic. `player(id).stat("name")` reaches any other |
| `player(id).plays()` | The player appears |
| `quantity >= 25`, `>`, `<=`, `<`, `==`, `!=` | A threshold event |
| `a & b`, `a \| b`, `~a` | Both, either, not |
| `a + b`, `a - b`, `2 * a` | Derived quantities |

A forecast answers with `probability(event)`, `distribution(quantity)`,
`expected(quantity)`, `given(event)` and `table(first, second)`.
A distribution has `mean`, `sd`, `quantile`, `interval`, `at_least`,
`over`, `under` and `cdf`. `future.quantities()` lists what one forecast
covers. Python's `and`, `or` and `not` cannot combine events and raise
an error.

## Which answers are consistent

A forecast holds one or more **blocks**. A block is a set of quantities
that one model component forecasts together, stored as weighted possible
outcomes. Every question inside one block is answered from the same
outcomes, so related probabilities cannot contradict each other. A
halftime score block answers `home.wins() & (total >= 3)` exactly.

Quantities in different blocks have no modelled relationship. The NBA
pregame model forecasts the winner and each player statistic separately.
Asking about both raises `Unlinked` instead of multiplying.

```python
question = away.wins() & (jokic.points >= 25)
future.probability(question)                        # raises Unlinked
future.probability(question, assume="independent")  # your stated assumption
future.table(away.wins(), jokic.points >= 25, log_odds=0.4)
```

`assume="independent"` treats blocks as independent given any quantity
they share. A player's statistics share the appearance indicator, so a
missed game sets them all to zero together. `table` accepts a log
cross-product ratio learned from earlier games with
[JointMixture](paths.md). Zero is independence. It keeps both single
probabilities fixed.

Expected values of sums need no assumption. `future.expected(a + b)` is
exact across blocks.

Conditioning follows the same rule. `future.given(event)` restricts the
forecast to the futures where the event happens. Quantities forecast
together with the event are updated exactly. The others have no
modelled relationship to it, so asking about them raises `Unlinked`.

```python
won = future.given(away.wins())
won.probability(jokic.points >= 30)                 # raises Unlinked
kept = future.given(away.wins(), assume="independent")
kept.probability(jokic.points >= 30)                # unchanged, by your assumption
```

With `assume="independent"`, separately forecast quantities keep their
probabilities, apart from changes that reach them through a quantity
they share with the event. Conditioning on a player's points sets his
appearance to certain, and his other statistics follow from that.
`quantities()` marks what a condition left unrelated.

Some quantities have only a point estimate, such as NBA minutes.
`expected` returns it and `distribution` raises `Unsupported`. Missing
quantities raise `Unsupported` with the reason. The NBA pregame model
has no score forecast, for example.

`simulated(columns, provenance, source=...)` wraps simulator draws as one
block. Every query then uses the same sampled games, and distributions
report `exact=False`. A block stores counts as signed 64-bit integers,
whatever type the simulator emits, so a margin cannot wrap around.

## Simulate whole games

`game.simulate()` draws complete games: both scores, overtime and a box
score for every listed player. All of it is one block, so a question may
span the result, the total and any players without an assumption.

```python
from research.paths.adapter import load        # the W290 sampler, unchanged
from statseye.engine import BASKETBALL, Engine, home, overtimes, player, total

engine = Engine()
engine.register("nba", BASKETBALL, [load()])
game = engine.event("nba", "0022600112")
future = game.simulate(as_of="pregame", draws=16_384, seed=290)

star = player("1629029")
question = home.wins() & (star.points >= 25) & (total >= 225)
future.probability(question)                         # 0.1456
future.given(home.wins()).expected(star.points)
future.probability(overtimes >= 1)
```

The same event, seed and draw count always return the same games and the
same `forecast_id`, whatever was asked before. Asking for more draws
keeps the earlier ones. `future.provenance.simulation` records the seed,
draw count, generator and sampling method. `draws` and `seed` default to
the simulator's own, and one request may ask for up to 65,536 draws.
`as_of` and `at` work as in `forecast`.

Each answer carries its own numerical error.

```python
future.estimate_probability(question)
# ProbabilityEstimate(probability=0.1456, standard_error=0.0028,
#                     draws=16384, successes=2385, effective_draws=16384.0, exact=False)
future.estimate_expected(total)
```

For equally weighted draws the standard error is `sqrt(p (1 - p) / n)`.
It is largest for a probability near 50%.

| Draws | Largest standard error |
|---:|---:|
| 1,024 | 1.56 points |
| 4,096 | 0.78 |
| 16,384 | 0.39 |
| 65,536 | 0.20 |

A condition leaves fewer draws. `draws` then counts only the games where
the condition held, and the error grows to match. An enumerated forecast
reports zero error and `exact=True`. After combining separately simulated
blocks the rows are no longer draws, and the error is `None`. The error
measures the sampling only. It says nothing about whether the model is
right.

A scenario draws from the same random streams as the original event.

```python
without = game.scenario(unavailable=["1629029"]).simulate(draws=16_384, seed=290)
future.compare(without).estimate_probability(home.wins())
# ChangeEstimate(before=0.3448, after=0.4682, delta=0.1234,
#                standard_error=0.0044, draws=16384, paired=True, exact=False)
```

With the same seed, draw count and generator, the change is measured
draw by draw and `paired` is true. Otherwise the two errors add.

`forecast()` on this adapter is `simulate()` with the default draws and
seed. Register it after a pregame model to keep that model as the
forecast. In [W289–292](../research/paths/README.md) simulated games
scored slightly worse than the existing game and player forecasts, and
every simulated forecast carries that warning. The scoring environment
and the other players' inputs stay fixed under a scenario. The model has
no evidence about a particular injury's causal effect.

## Choose the moment

`as_of` accepts four forms.

| Value | Decision used |
|---|---|
| `"pregame"` | The pregame model's own trained cutoff, such as 30 minutes before tip |
| `"halftime"`, `"4Q 02:00"`, `"end 3Q"`, `"60'"` | That moment of play, for a registered in-play model |
| A timestamp | The latest supported moment already reached at that time |
| `"now"` | The same rule at the current clock |

A timestamp never selects a later decision. Before the pregame cutoff it
raises `Unsupported`. Between supported moments it returns the previous
one. `game.checkpoints()` lists the moments a competition supports.

`game.known(as_of)` returns the ledger snapshot at that instant: the
schedule, visible facts and the latest scoreboard. Later facts and
revisions stay hidden, following the [time contract](engine.md).

In-play forecasts read the score from `game_state` facts published by
the schedule source. The value holds `score` keyed by participant, and
either `elapsed` regulation seconds or `period` with `seconds_left`.
Publish each update as a higher revision. The score at a moment is the
last update at or before it, and it becomes usable when the feed first
shows play at or beyond that moment. Later corrections leave that
decision unchanged.

A withdrawal voids the scoreboard. From then on the engine holds no
earlier score for the event and no decision that rested on one, until
the feed reports again. A forecast pinned before the withdrawal still
returns what was issued then.

Without a feed, pass `state=GameState(elapsed, home, away)` with a named
moment, and `at=` for the time that score was known. The provenance
records that the caller supplied the score. With a feed, `at=` bounds
what a named moment may read.

In-play models learn from finished games, each stamped with the time its
result was released. A forecast uses the games released at or before its
own cutoff. Learning later games never changes it, and its
`forecast_id` stays the same. `provenance.references` records how many
games stood behind it and the latest release among them. A supplied
score without `at=` has no cutoff, so it uses every game released so
far and says so in its assumptions.

## Run a scenario

```python
without = game.scenario(unavailable=["203999"]).forecast("pregame")
change = future.compare(without)
print(change.probability(away.wins()))   # Change(before=0.841, after=0.765)
print(change.movers(5, kind="min"))      # who absorbs the minutes
print(change.inputs())                   # model inputs that moved
coin = game.scenario(play_probability={"203999": 0.5}).forecast("pregame")
```

`unavailable` and `available` force an appearance. `play_probability`
averages the forced cases, matching `compare(..., chance=)` in
[predict](forecast.md). An adapter rejects a change its model cannot
represent. The NBA linear model has no input for a minutes limit, so
`minutes_limit` raises `Unsupported`.

A scenario forecast is marked counterfactual and carries its changes in
`provenance.scenario`. The scorecard refuses to grade it. Observations
in the ledger stay untouched. A forecast from `given(event)` is marked
the same way.

## Read where an answer came from

`future.provenance` records the sport, event, cutoff, moment, horizon,
adapter, model identifiers, snapshot and state references, assumptions,
warnings and model inputs. `future.explain()` adds the drivers a model
exposes, such as additive log-odds contributions for the NBA winner.
Correlated inputs can split or reverse contributions. Do not read them
as causal effects.

`future.forecast_id` hashes the content: provenance, outcomes and
estimates. It excludes the ledger watermark, so an unrelated later
import leaves it unchanged. The watermark stays in
`provenance.references`.

`horizon` says where a forecast ends. In-play basketball forecasts end
with regulation. `home.wins()` then needs an explicit `tie_break`, the
home side's chance after a level score, learned from earlier overtime
games.

`future.reliability(question)` returns the scored history attached to
the adapter for that kind of question, or a record with `scored: 0`.
Attach history with `track=card.track()` when building an adapter. Use
a scorecard from games released before the forecasts it will accompany.

## Replay and grade

```python
from statseye.engine import Scorecard, draw, home, result
from statseye.engine.report import save

card = engine.score("demo", [result, home.wins(), draw()])
print(card.track()["result"])
save(card, ".data/engine/scorecard.html", title="Demo league")
```

`engine.replay(key)` walks stored decisions in order through the same
`forecast` call used for a single question. `engine.score` grades them
against released outcomes. Events get the Brier score, log loss and a
calibration table. Quantities get the multi-class half Brier score, log
loss and ranked probability score. Pending results are counted and left
out. Rating adapters carry their own released results. For other
adapters pass `outcomes={event: {key: value}}` with keys such as
`RESULT`, `HOME` and `AWAY`. Key the events by `EventKey`. An ID alone
is accepted while it names one replayed event.

`replay` and `score` take a moment with `as_of="halftime"`. The engine
then lists the events from the ledger feed: each one the feed shows
reaching that moment, once the model had at least one released game.
Every forecast reads only the games released by its own cutoff, so one
call gives a walk-forward replay. A moment no registered model supports
raises `Unsupported`.

`until=` bounds what a replay or scorecard may read. Each event appears
with the decision in force at that time, so a game rescheduled later
keeps its earlier decision. Results are bounded the same way: one
released after the bound is pending, and a later correction is not
applied. Outcomes you pass yourself are taken as given.

Every score record counts its outcomes by origin under `outcomes`.
`released` came from an adapter that knows when each result arrived.
`supplied` was passed in by the caller, so the engine cannot vouch for
when it became known. The report states both counts.

`save` writes one standalone HTML page with score tables and a
calibration chart per event family. It makes no network requests and
never overwrites a file.

## Adapters in v1

| Adapter | Sports | Moments | Forecasts | Scenarios |
|---|---|---|---|---|
| `NBAPregame` | NBA | Pregame at the trained lead | Winner, appearance, five player count distributions, point estimates including minutes | Forced or uncertain appearances |
| `OnlineOutcome` | Any two-sided contest | Pregame | Result, with draws where the rules allow | None |
| `FinishLive` | Any sport with integer scores | Each moment with a fitted [Finish](finish.md) table | Both regulation scores and everything derived from them | None |
| `NBAPaths` | NBA | Pregame, 15 minutes before tip | Whole simulated games: result, scores, overtime, team totals and each listed player's box score | Forced or uncertain appearances |

`NBAPregame.from_frames` uses stored feature frames.
`NBAPregame.from_ledger` rebuilds them from a pinned ledger.
`OnlineOutcome.from_ledger` replays seasons with the [shared rating
baseline](online.md). `OnlineOutcome.replayed` accepts any
predict-then-learn model and stream. `FinishLive.learn(moment, lead,
home, away, released=...)` adds finished games with the time their
result became known. Games may be added in any order. The adapter
rebuilds the table as it stood at each forecast's cutoff. Anything a
table already holds when the adapter is built counts as known from the
start. `NBAPaths` takes stored pregame inputs and a sampler.
[research/paths/adapter.py](../research/paths/adapter.py) builds it over
the pinned W289 inputs and the W290 kernel, and needs the local archives
and a C++17 compiler.

Sport rules live in `Sport`. Basketball has four 12-minute periods and
no draws. Soccer has two 45-minute halves and draws. Each sport also
records whether grouping the rest of a game by the current lead helped
in [walk-forward tests](../research/endgame/README.md). It helped in the
NBA and hurt in soccer, so `FinishLive` groups by lead for basketball
and pools for soccer unless told otherwise.

### Add a sport or model

Define a `Sport` if the structure differs, then write an adapter. The
contract is a set of typed protocols in `statseye.engine.protocols`, at
interface version 1. Every adapter implements the first. The rest are
optional, and the engine asks for a capability before using it.

| Protocol | Members | For |
|---|---|---|
| `ForecastAdapter` | `name`, `interface`, `interventions`, `supports`, `forecast` | Every adapter |
| `PregameAdapter` | `events`, `decision` | Stored decisions the engine can list |
| `InPlayAdapter` | `checkpoints`, `ready` | Moments of play |
| `OutcomeProvider` | `outcome` | Released results, bounded in time |
| `SimulationAdapter` | `simulate` | Whole drawn games with a seed |
| `LearningAdapter` | `learn` | Observations the caller releases |

```python
from statseye.engine import INTERFACE

class MyAdapter:
    name = "my-model-v1"
    interface = INTERFACE
    interventions = frozenset()          # scenario fields the model can represent

    def supports(self, checkpoint): ...  # True for moments it forecasts from
    def forecast(self, event, *, checkpoint, known, state, scenario, at): ...
    def events(self): ...                # EventKeys with stored decisions
    def decision(self, event, at=None): ...      # cutoff of that decision
```

`engine.register` refuses an adapter that declares another interface
version, lacks a required member, or does not accept a keyword the
engine passes. `protocols.check(adapter)` runs the same test and returns
the adapter's capabilities. The version changes when a member or a
required keyword changes. What an adapter does inside is its own
business, and `learn` takes whatever its model needs.

`event` is an `EventKey`, or an ID the adapter must resolve to exactly
one event. `forecast` returns a `Future` built from `Branch` and `Block`
objects with a `Provenance`. Put quantities in one block only when the
model forecasts them jointly. A forecast for a cutoff must use only
what the model had learned by then. `ready(checkpoint, cutoff)` says
whether an in-play model had released games to forecast from.
`outcome(event, at=None)` returns the result as it stood at `at`.
`simulate` takes `draws` and `seed` as well, and must return the same
games for the same event, seed and draw count.

## Conformance

Three properties protect a historical forecast, and
`statseye.engine.conformance` checks them for any adapter. A simulator
has a fourth.

- **Later information changes nothing.** A reading bounded at a time is
  the same whether or not the ledger holds facts that became available
  afterwards. A fact counts by when it arrived, not by the time it
  describes.
- **Growth equals rebuild.** An engine fed step by step reads the same
  as one built from scratch, and still returns its earlier readings
  after it has grown.
- **A replay equals single questions.** Replaying every event at a
  moment returns what asking about each event alone returns, and the
  scorecard is the same whether or not its events are listed. The two
  take different paths through the engine.
- **A seed fixes the games.** The same event, seed and draw count return
  the same simulated games twice and in any order. Another seed draws
  different games, and the forecast records the seed and draw count.
  With `prefix=True`, twice the draws must begin with the same games.

```python
from statseye.engine.conformance import (
    batch_replay, incremental_replay, seeded_reproducibility, temporal_invariance,
)

temporal_invariance(build, facts, cutoff, key="demo",
                    moments=("pregame", "halftime"), questions=[result])
incremental_replay(grow, build, facts, cutoffs, key="demo")
batch_replay(engine, "demo", cutoff, moments=("pregame", "halftime"))
seeded_reproducibility(engine, "nba", events, draws=1024, seed=290, prefix=True)
```

`build(facts)` returns a registered engine over those facts. `grow(new)`
feeds only the new facts to one long-lived engine. A reading covers the
events with a decision, each forecast's identity, decision time and
answers, and the scorecard. Every reading applies the replay check, so
the first two helpers include the third. A failed check raises
`AssertionError` naming the values that differ. A fact is anything with
an `available_at` time. The simulator's stored games count as facts, cut
by when each was decided.

These checks compare an engine with itself. An adapter that is wrong in
the same way everywhere, or that never answers, passes them. Keep
known-answer tests and expected forecast counts beside them.

[The conformance tests](../tests/test_engine_conformance.py) run the
checks on generated soccer histories. The generator adds late results,
corrections, withdrawals, rescheduled games, updates received out of
order, duplicate messages, identical timestamps, missing updates and two
seasons that reuse event IDs. Cutoffs fall just before, on and just
after every arrival and every pregame deadline. Each history must also
produce exactly the pregame forecasts its own schedule implies, each
issued at its deadline. The same file walks every decision boundary of a
fixed league with expected counts, cuts the synthetic NBA archive at
four times, checks in-play tables against a rebuild for any order of
learning and asking, and confirms that the checks fail on four
deliberately broken engines. A new adapter should pass all three checks
before its replays are used.

[The simulation tests](../tests/test_engine_simulation.py) run a small
stand-in sampler through the seed check and the temporal checks, and
confirm that they fail on a sampler with hidden state, one that ignores
its seed, one that redraws when asked for more, and an archive whose
draws depend on its size. [An opt-in test](../tests/test_engine_archive.py)
runs the three replay checks on 128 games of the real NBA archive with
the rating adapter. Set `STATSEYE_NBA_CACHE` to run it. That archive
carries reconstructed availability times, so the test checks realistic
volume and shape. It does not check the original receipt times.

## What was verified

Run `uv run --locked pytest -q tests/test_engine.py tests/test_engine_adapters.py tests/test_engine_conformance.py tests/test_engine_simulation.py`.

- On a synthetic three-season archive, every engine answer equals
  `predict.forecast` and `predict.compare`, and the engine's Brier score
  and log loss equal the batch evaluation.
- A result correction received after a decision leaves earlier engine
  forecasts unchanged. A timestamp before a cutoff raises an error.
- Releasing later results to an in-play table, in any order, leaves an
  earlier halftime forecast and its `forecast_id` unchanged.
- Conditioning on the winner refuses questions about separately forecast
  player statistics unless independence is stated.
- Two seasons that reuse an event ID are forecast and graded apart, each
  against its own result.
- A withdrawn scoreboard is not reused at that moment or a later one.
- A scorecard bounded at a kickoff leaves that game pending and equals
  the scorecard of an adapter built at the same cutoff. A correction
  counts only from its arrival.
- A replay bounded between a rescheduled game's two decisions returns
  the first one.
- Unsigned 16-bit simulator draws of a 98–101 final give a margin of −3
  from every query.
- Generated soccer histories pass the three conformance checks for
  pregame and halftime forecasts and their scorecards.
- A simulated forecast answers a question spanning the winner, a
  player's points and the total from one set of games, and each answer
  equals a direct count over the sampler's output.
- A scenario with the same seed is compared draw by draw, and its error
  is smaller than that of two unrelated runs.
- With the local W289–290 archives, 256 draws at seed 290 through the
  engine equal the pinned W290 games exactly for 42 games spread across
  both seasons: every score, overtime count, possession count and six
  statistics for each of more than 1,200 listed players.
- With the same archives, four W290 games pass the seed check with
  1,024 draws, including the first 1,024 of 2,048. Home win probability
  equals the probability of a positive margin. Later games leave earlier
  simulations unchanged at six cutoffs around two decisions.
- The engine matches the [scenario command](paths.md) for game
  0022600112 without player 1629029: both win rates, mean scores,
  overtime rate, the paired change and its standard error.
- With the local artifacts, the engine reproduces the saved Denver
  scenario: 84.1% if Jokić plays, 76.5% if he sits, 80.3% at an even
  chance.
- With the local archives, replaying the [W20 benchmark](../research/universal/README.md)
  through the engine reproduces all six saved forecast hashes for the
  five soccer leagues and the NBA, and the saved log loss, half Brier
  and ranked probability scores within 1e-10. Soccer log loss is
  .996282 over 5,256 matches and NBA .599825 over 2,460 games.

The tests that need local archives skip in a checkout without `.data`.
Rerunning saved inputs checks the interface. It is not a fresh
replication and adds no evidence about any model.

## Limits of v1

- NBA pregame has no score distribution and no joint forecast of the
  result with player statistics. `game.simulate()` answers those
  questions from the paths simulator, which scored slightly worse than
  the pregame models on single quantities.
- The simulator covers the 1,553 archived games with paired pregame
  rosters, pregame only. Its inputs are a stored research archive built
  under historical release assumptions. The engine checks that a
  simulation is not returned before its decision time. It cannot check
  how those inputs were assembled.
- A simulated forecast holds every draw in memory, about 2 KB per draw
  for an NBA game.
- Monte Carlo error treats mixture and condition weights as fixed, and
  is not reported for combined simulated blocks.
- No adapter simulates from a moment of play yet.
- Pregame soccer is result-only. The team-specific goal models remain in
  [research](../research/teamplay/README.md).
- In-play forecasts ignore team strength and lineups after the score is
  known, as `Finish` does.
- `FinishLive` takes release times from the caller. It does not yet read
  finished games from the ledger itself, and a corrected result does not
  replace a game it has already learned.
- A scoreboard correction after a moment's decision does not reissue
  that forecast. Only a withdrawal voids it.
- Reliability history is attached by the caller. The engine does not
  compute it at forecast time.
- Only basketball and soccer rules are defined. Another two-sided sport
  needs its own `Sport` before `OnlineOutcome` or `FinishLive` can
  serve it.
