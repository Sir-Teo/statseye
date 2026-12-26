# One interface for every forecast

[Package](../src/statseye/engine/__init__.py) · [Runnable tour](../examples/engine_tour.py) · [Tests](../tests/test_engine_adapters.py) · [Simulation tests](../tests/test_engine_simulation.py) · [Event grammar tests](../tests/test_engine_grammar.py) · [State tests](../tests/test_engine_state.py) · [Seasons](seasons.md) · [Possessions and other units](units.md) · [Before a game and over many](context.md) · [Trajectories](trajectories.md) · [Projections kept up to date](timeline.md) · [A night on one page](dashboard.md) · [A season on one page](chronicle.md) · [Several sports on one page](explorer.md) · [Who played, and with whom](people.md) · [A workspace for scenarios](workspace.md) · [Questions in words](ask.md) · [Check the whole engine](evaluation.md) · [Can the grading fail](benchmark.md) · [Decision record](../research/decisions.md)

StatsEye Engine v1 puts the existing models behind one question: give it
an event, a moment and something you want to know. It adds no model and
changes none. Adapters call the frozen forecasting code and lay its
probabilities out as weighted possible outcomes. It needs NumPy from the
`fit` extra and runs on CPU.

It serves the NBA, soccer, the NFL and tennis. It also has a shared way
to [describe a game as a list of actions](#describe-a-game-as-actions),
from which the rules of a sport derive the score at any moment. Given a
ledger of those actions, the engine [reads the state, teaches the
in-play models and forecasts](#forecast-from-the-ledgers-actions)
without being handed a score or a release time.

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

### Only outcomes the rules allow

What is likely is the model's business. What is possible is the sport's.
Every forecast and simulation the engine returns holds only final scores
the sport's rules allow from the score the event already has. A model
that puts probability elsewhere has that part removed and the rest
rescaled, whatever adapter it came from.

```python
from statseye.engine.rules import TENNIS_RULES, BASKETBALL_RULES

TENNIS_RULES.valid_final(state, 2, 1)       # can a best-of-three match end 2-1 from here?
TENNIS_RULES.valid_result(state, -1, 2, 1)  # and the away side be its winner? No
BASKETBALL_RULES.valid_final(state, 100, 100, regulation=True)   # level, at the end of regulation

future = engine.event("atp", "m12").forecast("end 1S")
future.provenance.references["removed_by_rules"]   # the share of the model's probability removed
future.provenance.warnings                          # says so in words
```

- **The score.** `SportRules.valid_final(state, home, away)` says whether
  the event, played to its end, can finish at that score. A score is a
  whole number. In a sport of timed periods it never falls, and it is
  level only at the end of regulation or in a sport with draws. In
  tennis one side has exactly the sets that win the match, neither has
  fewer than now, and a match already won gains no set.
- **The result.** `SportRules.valid_result(state, result, home, away)`
  says whether a result, 1 for a home win, -1 for an away win and 0 for
  a draw, can go with that score. The side ahead at the end has won. A
  level final score is a draw, where the sport has draws. A score level
  at the end of regulation leaves the result to the extra periods, so
  a regulation forecast may give either side the win from it, and a
  draw where the sport has them. Without a score the result must still
  be one the sport has: no draw in basketball or tennis.
- **Whose rules.** The competition's event rules. Registered without
  any, it gets the sport's own where they are known, so tennis of three
  or of five sets is checked by tennis rules of that length whatever
  the adapter. Otherwise a sport of timed periods still gets the timed
  rules above. Only the final scores of a sport with no clock and no
  known rules go unchecked. Event rules must be of the registered
  sport's format: the same periods, clock, draws and level. Rules for
  five sets are refused for a competition of three, at registration
  and in a table. For a sport that is over once one side has won so
  many, such as volleyball or snooker, there is
  `FirstTo(sport, need)`. It says which final scores can happen and
  reads no actions, so it goes to `Contests(..., rules=)` and not to
  the registration. Rules of another format are refused there too.
- **What is removed.** Rows of a block that holds both sides' scores,
  the result, or both. A block that shares a quantity with it follows,
  as in
  `given(..., assume="independent")`. Each case of a forecast with
  several is reweighed by how much of it was possible. Simulated draws
  that cannot happen are dropped. A point estimate of a changed case
  is dropped too, since it described the forecast before.
- **What is recorded.** The share removed is in the forecast's
  references and a warning, so the forecast ID changes with it. A
  forecast that holds nothing forbidden is returned as it was, with the
  same ID. One left with no legal outcome raises `Unsupported`, as
  does one whose only legal cases carry no probability. An impossible
  outcome is removed however little it carries, and the share recorded
  stays above zero. A possible one is kept however little it carries:
  the rest is rescaled in logarithms, so a share far below what a
  number near 1 can show is not lost.
- **What it is not.** It is no model and fits nothing. It does not make
  a forecast better calibrated: the legal scores keep the proportions
  the model gave them. Nothing is removed from any forecast of the
  existing NBA, NFL and soccer models, so their saved hashes and scores
  reproduce as before. It does not check a block that holds one side's
  score alone, or a score held in one block against a result held in
  another.

`FinishLive` applies the same rule when called directly. Its tables hold
what followed in earlier games from any lead, which in tennis includes
scores a given match cannot reach: after one set lost, a table pooled
across leads still offers two more sets to the player already ahead.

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
| `Contests` | Any two-sided sport, from its past scores | Pregame | Every final score, and so the winner, margin, total and each side | None |
| [`Fields`](#races) | Races and other contests of many | Pregame | Everybody's place and who drops out, together | None |
| `FinishLive` | Any sport with integer scores | Each moment with a fitted [Finish](finish.md) table | Both regulation scores and everything derived from them | None |
| `NBAPaths` | NBA | Pregame, 15 minutes before tip | Whole simulated games: result, scores, overtime, team totals and each listed player's box score | Forced or uncertain appearances |

### Any sport from its scores

`Contests` puts the [strength filter](skill.md) behind the engine. Name the
sport, list its games, and ask:

```python
from statseye.engine import Contests, Engine, EventKey, Listed, Sport, home, total

HANDBALL = Sport("handball", "goals", draws=True, periods=(1800, 1800), period_code="H")
games = [
    Listed(EventKey("handball", "league", "2026", "g1"), at, "Reds", "Blues", (31, 28), ready),
    ...,  # a game to come has no score and no ready time
]
engine = Engine()
engine.register("handball", HANDBALL, [Contests(HANDBALL, games)])
future = engine.event("handball", "g812").forecast("pregame")
future.probability(home.wins() & (total > 55))
engine.score("handball", [home.wins(), total > 55])
```

`at` is when a game is forecast and `ready` when its score was out. A
game is told from the scores out by its own `at`, and so are the settings
of the sport: they are found from the first 20 results and again each
time a quarter more are out. A first draw released between scheduled fits
also triggers a fit for the next forecast. Games with fewer than 20 results before them
are refused. `Listed(contest=...)` takes what else was known beforehand
(`people`, `factors`, `on`, `long`), and `line`, `total_line`,
`measures` and `did` are learned from afterwards.

One table of every score answers for the winner, the margin, the total
and each side. Where the points of a side cannot be read off the results,
as when a file tells only who won, it answers for the result alone and
says so. `future.explain()` gives what each part adds to the margin.
These drivers sum to the filter's own margin, `future.raw.winner.mean`.
`future.expected(margin)` is read off the table of every score, which is
fitted to past scores by itself, so the two can differ: on 270 games of
an invented league by .3 points (root mean square) and .7 at most, where
the drivers summed to 12.4 and the table said 13.1.

The filter does not know which final scores a sport allows. In matches
of best of five sets it leaves some chance on finals such as 2-1 and 2-0:
3% to 8% between middling sides of six invented leagues, and 4% to 23%
between the best and the worst. Say how such a sport ends, and they are
taken out:

```python
from statseye.engine.rules import FirstTo

VOLLEYBALL = Sport("volleyball", "sets", draws=False, periods=(1,) * 5, period_code="S",
                   clock=False, level=False)
Contests(VOLLEYBALL, games, rules=FirstTo(VOLLEYBALL, 3))
```

Without it the forecast says so in its `provenance.assumptions`. It says
there too when no game that was out joins the two sides, straight or
through others, as with two divisions that never meet or a newcomer. How
the two compare is then not known, and the chance told is no more than
what each did in its own company.

The model is the one tested in [the filter's guide](skill.md), unchanged, and
its limits hold here too. Making the adapter replays every game, so build
the [compiled loop](skill.md) first for thousands of them.

As a check of the whole path, the scores of 12,547 [men's
internationals](https://github.com/martj42/international_results) since
2014 went through the engine in two minutes with the compiled loop. On
the last 3,000 the loss of the result was .8449. An Elo with its step,
home edge, margin weight and draw band chosen on the earlier games had
.8724, a difference of .0274 [.0179, .0370]. Over 2.5 goals was told with
.6608, against .6941 for the rate so far. This is no held-out test, since
the filter was developed on internationals among others. In ordinary
leagues, where every side plays often, such an Elo is about as good.

### Races

`Fields` puts [contests of many](race.md) behind the same calls:

```python
from statseye.engine import Engine, EventKey, Fields, Listing, entrant, field_sport

SKI = field_sport("alpine-skiing")
races = [
    Listing(EventKey("alpine-skiing", "world-cup", "2026", "r1"), at,
            {"Gus": ["team:Reds"], "Ann": ["team:Blues"], ...}, {"Ann": 1, "Gus": 2}, ready),
    ...,  # a race to come has no places and no ready time
]
engine = Engine()
engine.register("world-cup", SKI, [Fields(SKI, races)])
future = engine.event("world-cup", "r81").forecast("pregame")
future.probability(entrant("Gus").wins() | entrant("Ann").wins())
future.probability(entrant("Gus").ahead_of("Ann") & entrant("Gus").top(3))
future.distribution(entrant("Gus").place)
engine.score("world-cup", [entrant(n).wins() for n in names])
```

The race is run 8,192 times from what the filter tells, so a question may
take in several who take part, and `estimate_probability` gives the error
that comes of it. `future.raw` holds the filter's own chances, which have
none. All who drop out share the place after the last who finished. A
question about someone who is not in a race is not scored there. The
filter learns from the races that were out, first from 10 and again each
time a quarter more are out. The first released non-finish also triggers
a fit before the next forecast so the filter can estimate dropout risk.

### Who plays, after the start

By itself `FinishLive` knows the score and the moment, and not who plays.
Give it the adapter that told the game before the start:

```python
before = Contests(SOCCER, games)
live = FinishLive(SOCCER, {"halftime": Finish(12, 3, reflect=False)}, before=before)
for g in past:  # each with its event
    live.learn("halftime", lead, home_after, away_after, released=g.ready, event=g.event)
engine.register("league", SOCCER, [before, live])
```

What was expected of the two sides is set against what was expected of
the sides in the games the table is from, and each is taken to score that
many times as much in what is left. Nothing is fitted for it. Where a
table goes by the lead, it is set against the sides that had such a lead,
so a lead does not tell twice who is better. The two factors are in the
forecast's assumptions.

Over the last 150 games of invented leagues whose true chances are known,
the loss of the result was:

| League | Moment | Leagues | Table alone | With strength | True chances |
|---|---|---|---|---|---|
| Few points, 900 games | Halftime | 8 | .777 | .742 | .737 |
| Few points, 300 games | Halftime | 8 | .769 | .729 | .709 |
| Many points, 900 games | Halftime | 3 | .545 | .476 | .462 |
| Many points, 900 games | After three quarters | 3 | .413 | .382 | .375 |

These are tables pooled over leads. By the lead both were a little worse.
On real games, with the plan written first, strength lowered the loss at
halftime by .009 in ten seasons of the 3. Liga (.854 to .845) and by .041
in eleven of the VFL (.531 to .489), both clear of chance. See the
[results](../research/ranges/README.md). What the first half says of the
two sides is not used. Without `before` every forecast is as it was.

`NBAPregame.from_frames` uses stored feature frames.
`NBAPregame.from_ledger` rebuilds them from a pinned ledger.
`OnlineOutcome.from_ledger` replays seasons with the [shared rating
baseline](online.md). `OnlineOutcome.replayed` accepts any
predict-then-learn model and stream. `FinishLive.learn(moment, lead,
home, away, released=...)` adds finished games with the time their
result became known. Games may be added in any order. The adapter
rebuilds the table as it stood at each forecast's cutoff. Anything a
table already holds when the adapter is built counts as known from the
start.

A game learned with `event=` can be corrected. A higher `revision`
replaces it from its own release time on, and `retract` removes it.
Forecasts for earlier times still use the version known then.

`learn_game(rules, actions)` takes every version of a game's
[actions](#describe-a-game-as-actions) and works out the rest. The game
is released when the feed first showed regulation had ended. Each later
correction that changes a figure releases a new revision at the time the
correction arrived. Learning the same actions again adds nothing. For
actions without times of arrival, pass `released`. A time before the
last action the figures rest on arrived is refused.

`NBAPaths` takes stored pregame inputs and a sampler.
[research/paths/adapter.py](../research/paths/adapter.py) builds it over
the pinned W289 inputs and the W290 kernel, and needs the local archives
and a C++17 compiler.

Sport rules live in `Sport`. Basketball has four 12-minute periods and
no draws. Soccer has two 45-minute halves and draws. American football
has four 15-minute quarters and may end level. Tennis has no clock: its
periods are sets, its moments are the ends of sets, and its only fitted
model is pregame. Each sport also
records whether grouping the rest of a game by the current lead helped
in [walk-forward tests](../research/endgame/README.md). It helped in the
NBA and hurt in soccer, so `FinishLive` groups by lead for basketball
and pools for soccer unless told otherwise. It was not tested for the
NFL, which pools.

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
| `ActionLearner` | `learn_game` | Whole games learned from their actions, dated by the adapter |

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

## Describe a game as actions

`statseye.engine.grammar` describes any game as an ordered list of
`Action` objects. An action has a kind shared across sports: a period
starting or ending, the end of the event, a score, an attempt, a
turnover, a foul, a stoppage, a substitution or any other play. It also
has a side, points, the players involved, and the period and seconds
left. Anything specific to a sport goes in `detail`, such as a down and
distance. `groups` names larger units the action belongs to, such as a
drive, and those need not nest. `origin` says whether the source
reported the action or a translator inferred it.

An action has two names that used to be one. `sequence` is its place in
the order of the game. `key` is the source's own stable name for the
play, when it has one. A correction or a withdrawal is a higher revision
of the same key, and a correction may move the action to another place.
Without a key the sequence number is the identity, as before, and every
ledger written that way reads unchanged. A keyed action is filed in the
ledger as `key:` and its key, so a source's numeric play ID is never
taken for a sequence number.

State is never stored. The rules of a sport derive it from the actions.

```python
from statseye.engine.grammar import reduce, scoreboard, trace
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.translate import espn_basketball

actions = espn_basketball(summary, key)             # an ESPN game summary
state = reduce(BASKETBALL_RULES, actions)           # score, period, clock, phase
state = reduce(BASKETBALL_RULES, actions, cutoff=t) # as the feed stood at t

half = scoreboard(BASKETBALL_RULES, actions, "halftime")
game.forecast("halftime", state=half.state, at=half.at)
```

`reduce` returns the state after every action. `trace` yields each
action with the state after it. An action the rules do not allow raises
`Illegal`: a score in a period that has not started, a basketball game
ending level, an extra period with a lead. With `strict=False` it is
skipped and counted in `State.skipped`.

An action is corrected by a higher `revision` of the same sequence
number, and removed by one marked `withdrawn`. Each version has its own
time of arrival. A reading bounded at a cutoff uses the highest revision
that had arrived by then, so a later correction never changes state
derived for an earlier time.

A score at a named moment has two honest times, and they can differ.

| Function | Score | Time |
|---|---|---|
| `scoreboard` | As the actions describe the moment now, or at a `cutoff` | When the last action it rests on arrived, corrections and withdrawals included |
| `decision` | As the feed first showed the moment | The first arrival at which the feed showed the moment had passed |

Asking `scoreboard` again bounded at the time it returned gives the same
score. `decision` is what a forecast made during the game could have
used, and later corrections never move it. While the actions that had
arrived break the sport's rules, the feed shows nothing. With
`in_play=True` a moment first shown together with the end of regulation
is None, since a forecast from it would already know the result.

`remainder` returns the lead at a moment and what each side scored
afterwards in regulation, which is what an in-play table learns from.
`timeline` returns the same figures with the time each became known: one
entry when the feed first showed regulation had ended, and one for each
later correction that changed a figure.

Each action also records how its time of arrival is known. `basis` is
`recorded`, `reported` or `estimated`, in the ledger's own terms, and a
derived moment carries the weakest basis among the actions under it.
`effective_at` keeps the source's own time for the action and never
bounds a reading. `Action.fact(source)` stores an action as an immutable
ledger fact with its basis. `plays(view, event_id, cutoff)` reads a game
back, and `versions(view, event_id, until)` reads every version in order
of arrival. A ledger view in its default `recorded` mode leaves out
actions whose times are estimates.

| Rules | Periods | Scores | Ends level | Also tracks |
|---|---|---|---|---|
| `BASKETBALL_RULES` | Four of 12 minutes, 5-minute overtimes | 1, 2, 3 | No | |
| `FOOTBALL_RULES` | Four of 15 minutes, 15-minute overtimes | 1, 2, 3, 6 | Yes | Possession, down, distance, yard line |
| `TENNIS_RULES` | Best of three sets, no clock | 1, a point | No | Server, games by set, points in the game, tiebreaks |

Rules implement `SportRules`: `initial`, `legal`, `apply`, `terminal`,
`elapsed`, `complete`, `winner`, `valid_final` and `valid_result`. `elapsed` is progress
in the sport's own measure, seconds of regulation or sets completed.
`complete` says whether an event ran its course and did not end early,
`winner` names who won however it ended, and `valid_final` and
`valid_result` say which final scores and results can still happen, which
[bounds every forecast](#only-outcomes-the-rules-allow). [Tennis](#a-sport-without-a-clock-tennis)
is the first sport here with no clock.

Two translators produce actions. `espn_basketball` reads an ESPN game
summary and `nflverse` reads nflverse play-by-play rows. Both take
scores from each play's own scoring fields and ignore the source's
running totals, so comparing the derived score with those totals is an
independent check. Both use file order as the sequence, because the
sources' own play numbers are not always increasing. They infer period
starts the sources omit, drop a repeated end marker, and place a play
listed after its period's end marker just before it. With `keys=True`,
`espn_basketball` keys each action by the source's play ID and each
inferred action by its kind and period, so two snapshots of one game
can be matched play by play.

Neither source records when a play reached its readers. ESPN stamps each
play with a wall-clock time. The translator keeps it as `effective_at`
and uses it as an estimate of arrival, so every action is marked
`estimated` unless the caller supplies a time and a basis.

This is the first layer of a sport-independent engine. It adds no model.

## Forecast from the ledger's actions

Register a competition with its sport's event rules and the engine reads
the view's actions itself.

```python
from statseye.engine.rules import BASKETBALL_RULES

engine.register("nba", BASKETBALL, [in_play], view=view, source="espn",
                rules=BASKETBALL_RULES)
game = engine.event("nba", event_id)

game.actions(as_of=timestamp)    # the actions accepted by then, in order
game.state(as_of=timestamp)      # score, period, clock and phase, derived
future = game.forecast(as_of=timestamp)
future.probability(home.wins())
future.distribution(total)
```

Nobody passes a score, a finished game or a release time.

```text
Ledger ─▶ versioned actions ─▶ sport rules ─▶ derived state ─▶ adapter ─▶ Future
```

- **State.** `game.state` reduces the actions the ledger held at that
  instant. An action the rules do not allow is passed over and counted
  in `skipped`.
- **The moment.** A forecast from a moment of play uses the score the
  feed first showed there, and is dated then. A later correction to the
  game's own plays does not move it. `forecast(as_of=timestamp)` picks
  the latest moment the feed had shown by that time. A moment the feed
  first showed together with the end of regulation is no decision,
  because nothing was left to forecast: the game is not listed there
  and a forecast from it is refused. A source that publishes whole
  games at once therefore teaches the tables and yields no in-play
  forecasts of its own.
- **Learning.** The engine teaches every adapter with `learn_game` each
  game in the view, once. Each figure is dated by the actions it rests
  on, so a forecast uses only the games, and the corrections to them,
  that had arrived by its own time. `engine.learned(key)` reports how
  many games were learned and why any was refused. Do not also teach
  those games by hand.
- **Never its own game.** A forecast for an event leaves that event's
  own learned game out of the table, whenever it was released. The
  model keeps this rule itself, so it also holds for a score you supply.
- **A refused correction.** Each release of a game is taken whole. When
  a correction gives figures some table cannot hold, the game is
  withdrawn from every table from the correction's time on. What it
  taught before then stays, so earlier forecasts do not change, and a
  later correction back into range is learned again.
- **Listing and grading.** `engine.events`, `replay` and `score` list
  the events the actions showed reaching a moment. `score` grades
  against the regulation score the actions showed by `until`, and
  against the winner once the event had ended. An adapter that holds a
  released result for the event comes first. One that holds none, or
  does not know the event, leaves grading to the actions, so adding a
  model to a competition never turns a graded forecast into a pending
  one.
- **An action that cannot be read.** A stored action the grammar cannot
  read, such as an unknown kind, stops the reading of its own event from
  the time it arrived. What the event showed before then stays, every
  other event is read as before, and no reading bounded earlier
  changes. `game.actions` and `game.state` raise `ValueError` for that
  event while the action stands, and the audit lists it as `unread`.
  The event is read again from the time a later revision of that action
  can be read or withdraws it. What arrived for the event in between
  counts from that time, the first at which the engine could use it, so
  a moment that passed meanwhile is first shown then.
- **Time basis.** A forecast records how the time of its score is known,
  as `state_basis` in its references. A view in `recorded` mode leaves
  out actions whose times are estimates, so an archive with source
  stamps must be read in `historical` mode and says so in every
  forecast.

`actions=` names the source of the action facts when it differs from the
schedule source. A competition registered without rules keeps reading
`game_state` facts as before.

### Audit the actions first

A game whose actions break the rules, stop early or rebuild to the wrong
score still looks like a finished game to a model. `engine.audit` reads
every game in the view and says which ones to doubt.

```python
report = engine.audit("nba", finals=official_scores, periods=line_scores)
print(report)                    # games, action versions, learned, flagged per check
report.findings["score"]         # {event_id: "derived 101-99, reference 103-99"}
report.event(event_id)           # one game's findings
doubtful = report.flagged("illegal", "unfinished", "score", "periods")

engine.register("nba-clean", BASKETBALL, [in_play], view=view, source="espn",
                rules=BASKETBALL_RULES, exclude=doubtful)
```

| Check | A game is flagged when |
|---|---|
| `unread` | one of its stored actions could not be read, so it was not read while that stood |
| `illegal` | the sport's rules reject one of its actions |
| `unfinished` | its actions stop before the event ends |
| `score` | its derived final score differs from the reference in `finals` |
| `periods` | a derived period score differs from the reference in `periods` |
| `late` | a score first arrived after its own period closed |
| `order` | an action first arrived before an earlier action in the sequence |
| `hindsight` | a moment of play was first shown together with the result |
| `refused` | an in-play model could not hold its figures |
| `excluded` | it was left out at registration |

The two score checks run only against references you pass, and only for
the games named there. `late`, `order` and `hindsight` describe the
source's timing and are not errors by themselves. `until=` bounds the
actions read. Refusals describe the whole view, since the models are
taught once. `report.bases` counts action versions by how their time is
known. An excluded game is not learned from, listed, forecast in play or
graded. `game.actions` and `game.state` still read it. Choosing what to
exclude is yours: the audit does not remove anything.
`statseye.engine.audit.examine(rules, versions, moments)` runs the same
checks on one game without an engine.

### See what can be forecast and graded

`engine.coverage` counts, for each moment a model forecasts from, how
far the stored data reaches by a time. It forecasts nothing.

```python
cover = engine.coverage("nba", until=timestamp)
print(cover)
# nba by 2026-11-01T23:04:30.000000Z
#   3 games with actions, 2 finished, 0 excluded
#   halftime: 2 reached, 0 hindsight, 1 forecast, 0 graded, 1 pending
cover.moments["halftime"]["pending"]
cover.timing["halftime"]            # the events reached, by how the feed came to show them
```

| Count | Events |
|---|---|
| `reached` | the feed had shown at the moment |
| `hindsight` | of those, first shown together with the result |
| `forecast` | with a decision and a model that had something to go on |
| `graded` | of those forecast, with a result released by `until` |
| `pending` | forecast and still without a result |

`forecast`, `graded` and `pending` are the counts `events` and `score`
would return. `first` and `last` give the span of action arrivals and
`bases` how those times are known. A competition without event rules
reports its pregame moments and leaves the action counts as None.

`timing` says what the showings are worth. A score can be right and its
time still say nothing about what a forecast could have known. Each
event reached and not in hindsight is one of four, and the printed line
for a moment ends with the classes that have any, as in
`(2 observed, 1 backlog, 2 delayed)`:

| Class | The feed |
|---|---|
| `observed` | showed the event short of the moment in an earlier answer, so it was crossed while the feed was being followed |
| `backlog` | already showed the moment passed in the first thing received for the event |
| `delayed` | showed it more than two minutes after the source's own time for it, or after that long with nothing received |
| `unavailable` | has times that are not receipts, as an archive's estimates are |

`game.sighting("halftime")` gives one event's class with the receipt
before the showing, the seconds between them and the seconds from the
source's own time for the play to its receipt. A showing never moves
once made, and neither does its class. A forecast from a backlog or a
delayed showing is still made, since the score is right and the game
is worth reading, and its `provenance.warnings` says which it is. Pass
`faithful=True` to `events`, `replay` or `score` to keep only the
observed ones:

```python
engine.events("nba", "halftime", faithful=True)       # decisions a forecast could have met
engine.score("nba", questions, as_of="halftime", faithful=True)
```

Everything the archives hold is `unavailable`, so a faithful score over
them is empty. That is the point of the word: those times are
estimates, and only games followed while they were played can say how
a forecast does on what it knew when.

### Ask what a competition supports

`engine.capabilities()` says what each registered competition can be
asked, as plain data for a program to read. It forecasts nothing and
reads nothing from the ledger.

```python
engine.capabilities("nba")["competitions"]["nba"]
# {"sport": "basketball",
#  "format": {"unit": "points", "periods": [720, 720, 720, 720], "clock": True, ...},
#  "ledger": {"scope": [...], "mode": "recorded", "watermark": 812, "schedule": "feed", "actions": "feed"},
#  "adapters": [{"name": "finish-v1", "capabilities": ["in_play", "learning", "actions"], ...}],
#  "moments": {"halftime": {"model": "finish-v1", "simulator": None, "listed": True,
#                           "score": "ledger", "scenarios": []}},
#  "can": {"known": True, "actions": True, "history": True, "audit": True, "timing": True,
#          "learn_from_actions": True, "results": ["actions"]},
#  "excluded": 0}
```

| Entry | Meaning |
|---|---|
| `moments[m].model` | the model that answers `forecast` from that moment |
| `moments[m].simulator` | the model that answers `simulate`, or None when none draws whole games |
| `moments[m].listed` | whether `events`, `replay` and `score` find the events themselves |
| `moments[m].score` | `ledger` when the engine reads the score there, `supplied` when `state=` must be passed |
| `moments[m].scenarios` | the scenario changes that model represents. Any other is refused |
| `can.known` | `game.known()` |
| `can.actions`, `can.history`, `can.audit` | `game.actions()` and `state()`, `engine.history` and `merged`, `engine.audit` and `learned` |
| `can.learn_from_actions` | whether a model is taught from the ledger's finished games |
| `can.results` | where a result to grade against comes from when none is passed, in order |

A call the record says is supported is not refused for want of a
registered part. It may still have nothing to answer about: no event,
or a model with no finished game to go on yet. A moment the record
does not list is refused by every call.

## Take snapshots of a source

A source that is polled shows its whole play list each time. Between
two polls it may add plays, correct one in place, move one, drop one, or
show the same list again. `statseye.engine.intake` turns a run of such
snapshots into versioned actions, offline, in a ledger of its own.

```python
from statseye import Ledger
from statseye.engine.intake import Intake
from statseye.engine.translate import espn_basketball

with Ledger("intake-test.sqlite") as db:            # a ledger only the intake writes
    intake = Intake(db, scope, "espn")
    for received, summary in snapshots:             # each with its recorded receipt time
        actions = espn_basketball(summary, key, keys=True)
        taken = intake.take(key.event_id, actions, received=received,
                            provenance={"sha256": checksum})
        taken.status                                # taken, repeat or stale
        taken.inserted, taken.corrected, taken.moved, taken.withdrawn, taken.unchanged
    intake.taken(key.event_id)                      # every snapshot taken, and what it changed

    engine.register("nba", BASKETBALL, [in_play], view=db.view(scope),
                    source="espn", rules=BASKETBALL_RULES)
```

`take` compares the snapshot with what the ledger holds for the event
and writes only what changed, each as a new revision of the action with
that key:

| The snapshot | The ledger gets |
|---|---|
| shows a key it has not seen, or one withdrawn earlier | an insertion |
| shows a known key with other content or another source time | a correction |
| shows a known key at another place in the order | a move |
| no longer shows a key it holds | a withdrawal, unless it is a page (`complete=False`) |
| shows nothing new | no action fact, and a record that it was seen |

- **Order.** The snapshot's own order is the order. Places are numbered
  with gaps, and an action keeps its place for as long as the new order
  allows: an insertion takes a free place between its neighbours, and
  among plays that changed order the longest run still in order stays
  put. Only when no place is free between two neighbours is the event
  renumbered.
- **Pages.** With `complete=False` the snapshot is a page of a longer
  list, and what it leaves out stays where it is. A page must then say
  where anything new goes among what it leaves out. It does when it
  shows the neighbour on each side, when the new actions follow the
  last action held and the page shows that one, or when `after=` names
  the held action its first action follows. A page that does not say is
  refused and nothing is written: a guessed place could put two actions
  in one, and the rules would then pass over a score. When a page
  leaves no free place between two neighbours, the actions it left out
  are renumbered with it.
- **Three times.** `received` is when the snapshot was received. It is
  stored as each fact's `received_at` and is the time the action could
  first be used. The source's own time for a play is its
  `effective_at`, which never bounds a reading. The time the intake ran
  is kept with the batch, and as `processed_at` beside `received_at` in
  its provenance. None of the three is derived from another, and a
  forecast ID does not depend on when the intake ran.
- **No made-up receipt times.** `take` needs a receipt time and has no
  default. An archive that never recorded one stays on the translators'
  `estimated` path and is read in `historical` mode.
- **Idempotent and restartable.** Each snapshot taken leaves a record
  in the ledger. The same snapshot offered again is a `repeat` and one
  received before the last taken is `stale`: neither writes anything.
  So a run that stops can start again from its first snapshot. Two
  different snapshots of one event with the same receipt time raise
  `Conflict`. A snapshot is written in one transaction or not at all.
- **A list cut short.** A complete snapshot withdraws whatever it
  lacks, so a play list that comes back empty would withdraw the game.
  `allow=` guards against it: a function asked with the number of held
  actions the snapshot lacks and the number held. When it answers
  False, `take` raises `Shrunk` and writes nothing. The intake has no
  opinion of its own about how many is too many. The follower does.
- **The source's own scoreboard.** `board=` takes any mapping, such as
  `espn_board(summary)` gives from a summary's header. It is stored as a
  fact of kind `scoreboard` with the snapshot's receipt time, when it
  differs from the last one stored. No reading of the actions uses it.
  It is a second account of the game, kept so the two can be compared.
- **A ledger of its own.** An intake refuses a ledger that holds a batch
  some other writer made, when it opens and again inside each write.
  What it remembers as checked moves only when a write commits. A write
  rolled back, such as a repeated snapshot, used no batch number, so
  the next writer of any kind gets that number and is still checked. No
  collector calls it and it opens no collector's files.

The intake follows `statseye.prospective.capture`: one response is one
transaction, revisions are allocated inside the ledger's write lock, and
an unchanged value writes nothing. It shares that module's lookup of the
last revision. It does not call `capture` itself, which stamps each fact
with the clock at the time of writing. For a snapshot recorded earlier
that would move its availability to the day of the offline run.

## Follow a live source

The intake reconciles snapshots someone else recorded.
`statseye.engine.follow` is the live step in front of it. A poll asks a
source for a game's whole play list, reads the clock when the answer
has all arrived, keeps the bytes, and hands the snapshot to an `Intake`
with that time as its receipt time.

```python
from statseye.engine.follow import Follower, espn_games, espn_scoreboard, espn_summary, get

games = espn_games(json.loads(get(espn_scoreboard("20261215")).body))   # that day's games

with Ledger("follow-nba.sqlite") as db:                 # a ledger only this writes
    follower = Follower(Intake(db, scope, "espn"),
                        lambda body, key: espn_basketball(body, key, keys=True),
                        keep="follow-nba",              # the answers and the poll log
                        board=espn_board)               # the source's own scoreboard, kept apart
    polled = follower.poll(key, espn_summary("401910104"))
    polled.status, polled.received, polled.sha256, polled.changed
    follower.follow(key, espn_summary("401910104"), rules=BASKETBALL_RULES)
    follower.watch({key: url, other: other_url}, rules=BASKETBALL_RULES)   # several, in turn
```

`python -m statseye.engine.follow --ledger follow-nba.sqlite --keep follow-nba`
follows every NBA game of the source's current day that has started.
With `--wait` it also follows those that have not, each first asked at
its listed start.

- **A receipt time is read from the clock and from nowhere else.** It
  is the clock's time when the last byte of an answer has arrived, and
  it becomes the `received_at` of every fact that answer adds. The
  source's own `Date` header is kept in the batch's provenance as
  `served_at` and never stands in for it. A poll that gets no whole
  answer has no receipt time and writes nothing to the ledger.
- **The bytes are kept first.** With `keep=`, each answer is stored
  under its SHA-256 in `raw/` before anything is taken from it, once
  however often it is seen, and the batch's provenance names that
  SHA-256, the size and the address asked. `follower.kept(sha256)`
  returns the bytes and refuses any that are no longer what they are
  named for. An answer that is not a play list is kept and not taken.
- **Every poll leaves a line** in `polls.jsonl` beside the answers:
  when it was asked, what arrived and when, and what the intake did
  with it. A failed poll and an unreadable answer are lines too, and a
  failure says when it was given up. A line a stopped process left
  unfinished is passed over and spoils none after it.
- **The day's list is kept too.** With `--keep`, the command asks for the day's list of games when it
  begins and again when it is done, keeps each answer under its SHA-256 and writes a line in
  `days.jsonl`, failed requests included. A game the list has put off or called off is said and
  not followed, since it never ends, and `--hours` stops the night whatever is still open.
  [Live nights](nights.md) reads these lists.
- **When it stops.** A source goes on correcting plays after the end.
  A game is left when `settle` polls in a row found it over by the
  sport's rules and changed nothing. A correction starts that count
  again, and so does a poll that failed or whose answer was doubted or
  could not be read: nothing was seen, so the run is broken. A play
  list that says it is over when the rules say it is not is not
  believed. After a failed poll the wait for that game doubles each
  time up to `patience` seconds, while other games keep their own pace.
  `--settle` sets the count from the command line.
- **A list that comes back empty or cut short is doubted.** Taken as it
  stood it would withdraw every play it lacks. An answer whose play
  list lacks all of the held actions, or more than both five of them
  and a tenth of them, is kept, logged as `doubted` and not taken. The
  next whole answer is taken as usual. Each missing play is counted by
  its own ID over the doubted answers, each received later than the one
  before, and a play that shows up again starts over. An answer is taken
  as it stands once every play it lacks has been missing from three
  running, so a source that really has dropped its plays is believed,
  with the withdrawals dated at the answer that confirmed it. Three
  lists cut short in different places confirm nothing. Until every one
  is confirmed none is withdrawn, since some withdrawn and some kept
  would be a list the source never showed. A follower started again on
  the same ledger and folder counts again what the last one had
  doubted. An answer a cache repeats is counted as another answer when
  it arrives later. `few`, `share` and `confirm` set the
  three numbers. They are choices, not measurements: the largest
  number of plays withdrawn by one answer in the game on record is two.
- **Two accounts of the score.** With `board=`, each answer's own
  scoreboard is stored beside the actions when it changes, with the
  same receipt time. The actions never take its word and it never
  takes theirs.
- **A night can be taken again.** `retake(keep, follower)` reads the
  poll log and gives a follower every kept answer with the receipt
  time the log recorded, after checking each against its SHA-256.
  Over a new ledger that rebuilds the night without asking the source
  anything, by the code as it is now: with a scoreboard reader the
  night did not have, or a translator since corrected. `polls(keep)`
  and `kept(keep, sha256)` read the log and an answer on their own.
- **A writer of its own.** It imports no collector and opens no
  collector's files. It takes into a ledger that holds only intakes'
  batches, which `Intake` checks, so it cannot write into a collector's
  ledger by mistake. E1, its journals and the existing collectors are
  as they were.

Two runs against the public source are on record. On 15 December 2026
a finished game, Toronto at Charlotte, was asked for four times five
seconds apart. The first answer gave 480 actions, which reduce by the
rules to 110-99, the source's own final. The next three changed
nothing, though the fourth differed in its bytes.

That night San Antonio at Cleveland was followed while it was played,
every 20 seconds from 2:14 into the third quarter to a minute after
the end: 210 answers, none failed, 197 of them distinct. The first
held 273 actions. The other 209 added 235 more across 106 answers,
corrected 74 already taken and withdrew 6, and at every one of the 210
receipts the ledger reduced to the same score, period by period, as
that answer's play list reduced alone. The end is 117-113 to San
Antonio by quarters of 34-34, 31-25, 24-28 and 28-26, the source's own
line. What that game shows about the source is in the next section.

## How a game was collected

A ledger of followed games holds more than their scores: when each
answer arrived, what it changed, and the source's own time for every
play. `engine.feed_health` reads that back for one event. Nothing is
asked of any source and nothing is written.

```python
report = engine.feed_health("nba", "401910115", keep="follow-nba", translate=translate)
print(report)
# nba 2027 401910115 by 2026-12-16T03:51:46.000000Z
#   collected 2026-12-16T02:41:25.181818Z to 2026-12-16T03:51:45.191909Z: 210 snapshots, times recorded
#   backlog: 273 actions already there, 1574 s of play into period 3 at 67-67
#   polls: 210 asked (210 taken), 0.0% failed
#   gaps between receipts: median 20.2, p95 20.3, max 20.4 s
#   delay from the source's time to receipt, 234 plays: min 17.8, median 43.5, p95 87.7, max 577.0 s
#   after the first receipt: 235 inserted, 74 corrected, 0 moved, 6 withdrawn
#   scoreboard against actions at 210 receipts: 156 agree, 54 disagree (51 scoreboard ahead, 2 actions ahead), 11 with a different leader or tie
#   end 1Q: backlog at 2026-12-16T02:41:25.181818Z, 34-34
#   halftime: backlog at 2026-12-16T02:41:25.181818Z, 59-65
#   end 3Q: observed at 2026-12-16T03:05:55.353380Z, 87-89, 21.4 s after the source's time, 20.2 s after the receipt before
#   4Q 02:00: observed at 2026-12-16T03:39:37.403619Z, 111-112, 42.4 s after the source's time, 20.2 s after the receipt before
#   over at 2026-12-16T03:50:44.477430Z 113-117, last change 2026-12-16T03:50:44.477430Z, 0 changes after, score unchanged, watched 61 s after
#   kept answers: 210 read (197 distinct), 0 failed their checksum, 0 unreadable, 0 disagree with the ledger
#   timing-faithful: end 3Q, 4Q 02:00
#     end 1Q: already passed when collection began
#     halftime: already passed when collection began
report.to_dict()                         # the same as plain data
```

That is the real game, rebuilt from its kept answers. Denver at
Portland the same night, followed from before its first play, is pinned
up to three minutes after the half. A home turnover of the second
quarter was first shown at 05:12:44.582Z, 81 seconds after the half was
at 05:11:23.881Z. The half-time forecast, its ID and the turnovers it
could count, eight a side, are the same with and without it. The
collection slept for 4,760 seconds before that game began. It is
reported as `waiting`, and the longest gap in play was 22.9 seconds.

| Part | What it counts |
|---|---|
| `collection` | the first and last receipt, and the snapshots taken |
| `backlog` | what the first receipt already showed: its actions, and how far into the event they went |
| `polls` | the polls asked, and of those known to have come to something by then, what came of each and the share that failed. Needs `keep=` |
| `gaps` | seconds between one receipt and the next, once play was first shown |
| `waiting` | the same before play was first shown, when there was nothing yet to miss |
| `delays` | seconds from the source's own time for a play to its first receipt, over plays the source reported and stamped that arrived after the backlog |
| `changes` | insertions, corrections, moves and withdrawals after the first receipt |
| `scoreboard` | at each receipt, the score the actions give against the source's own scoreboard |
| `moments` | how the feed came to show each moment: its class, the receipt before, and the two delays |
| `final` | when the actions first showed the event over, when the list last changed, what changed in between and whether the score was revised |
| `reconstruction` | each kept answer checked against its SHA-256 and reduced on its own, against what the ledger held at that receipt. Needs `keep=` and `translate=` |
| `faithful` | the moments a forecast could have been made at in time, with the reason for each that is not |

Everything is bounded by when it arrived. Of a poll asked by the cutoff
whose answer came after it, only the asking is known: it is counted
`in_flight`, and its status, its contents and its SHA-256 are left out.
At 02:44:21.604Z ten answers had been asked for in that game and nine
had come. A failure in a log written before failures were timed is
`untimed`.

One policy says how late a showing may be and still count as observed:
`Timing(late=120.0)`, given to `register(timing=)`. Sightings,
coverage, the warnings on a forecast, faithful replays and scores, and
this report all go by it, and `capabilities` names it. Two minutes is a
choice and not a measurement. What a showing is worth is settled when it
happens: records of receipts that begin later change nothing about it.

Two things in that game could not have been learned from any number of
finished ones.

- **A play arrives well after its own time.** Half of the 234 plays
  first seen during collection were received more than 43.5 seconds
  after the source's own stamp for them, one in twenty more than 87.7
  seconds after (by linear interpolation between ranks), and one 577
  seconds after. Those seconds hold the source's delay in publishing,
  the error of its stamps, up to 20 seconds of waiting for the next
  poll, and the network. They cannot be taken apart from one game, and
  none of them is when the play happened. An archive that dates each
  play at the source's stamp would have had a forecast know every one
  of them that much too soon.
- **The source's two accounts disagree.** At 54 of the 210 receipts
  the scoreboard in the answer's header gave another score than its
  own play list reduces to, and at 11 of them it named another leader
  or a tie where the plays gave a lead. The scoreboard was the one
  ahead 51 times. The actions are what the rules can check, so the
  engine reads them. The scoreboard is kept so the gap can be
  measured, and neither is corrected to the other.

The first half of that game is a backlog. Its half-time score, 65-59,
is right, and the ledger dates it at 02:41:25Z because that is when it
was first received, well into the third quarter. `coverage` counts it
as a backlog, a forecast from it carries the warning, and a faithful
replay leaves it out.

## Read history from the actions

`engine.history` describes what happened in a competition's finished
games. Every figure comes from the state after each action, so one piece
of code serves every sport with event rules. It describes the past. It
fits no model, makes no forecast and is not scored.

```python
past = engine.history("nba", until=timestamp)
past.totals()              # games, wins, overtime, mean points, lead changes, comebacks
past.by_period()           # mean points by each side in each regulation period
past.count("lead_changes") # how often each value occurred
past.standing("halftime")  # by halftime lead: games, and how they went on to end
past.games[0]              # one game's Summary
```

One game's `Summary` holds:

| Field | Meaning |
|---|---|
| `final`, `regulation`, `periods` | scores for the event, at the end of regulation and by period |
| `scores` | scoring actions by each side |
| `lead_changes`, `ties` | times the lead changed sides, and times the score became level |
| `largest_lead`, `longest_run` | each side's biggest lead and most points without reply |
| `comeback` | the largest deficit the winner faced |
| `led` | regulation seconds with the home side ahead, the away side ahead and level |
| `at(elapsed)` | the score once that much regulation time had been played, as `scoreboard` gives it |

- **Bounded in time.** With `until`, only actions received by then
  count, corrections included, and only games those actions showed had
  ended. Later arrivals do not change an earlier reading.
- **Excluded and unfinished games** are left out of every figure.
  `past.unfinished` lists the games that had not ended.
- **`standing` is a count.** It says how the games in the ledger that
  stood at each lead went on to end. It carries no uncertainty and is no
  substitute for a model's forecast. For rates with sample sizes and
  intervals, ask with `where` and `describe`, below.
- **Several competitions.** `engine.history("nfl-2024", "nfl-2025")`
  reads competitions of one sport as one history.
- **Without an engine**, `statseye.engine.analytics.summarize(rules,
  actions)` tells one game's story and `history(rules, games)` adds up
  many.
- **Time in the lead** needs a clock on every score and covers
  regulation only. Overtime adds to the scores and not to the seconds.
- **The score at a moment** is the scoreboard's. A score timed exactly
  at a moment inside a period counts. At a period boundary the score is
  the one the period ended with. A score logged with an earlier clock
  than the action before it is placed at that action, so a game's times
  never run backwards.

## Ask questions of the past

A history answers questions put together from three parts: choose games
with `where`, split them with `group_by`, and add each group up with
`describe`. The parts live in `statseye.engine.past` and read any sport
with event rules.

```python
from statseye.engine.past import final_margin, lead, overtime_rate, win_rate

past = engine.history("nba", until=timestamp)
told = past.where(lead("4Q 02:00").between(-5, -1)).describe(
    win_rate, final_margin, overtime_rate
)
print(told)
# basketball: 200 of 1579 finished games · question 5e803dadec405254
# where lead(4Q 02:00) between -5 and -1
#   win_rate       0.315  95% 0.255 to 0.382  n=200
#   final_margin   -2.37  95% -3.01 to -1.72  n=200
#   overtime_rate  0.180  95% 0.133 to 0.239  n=200
```

```python
from statseye.engine.past import largest_lead, season

engine.history("nfl-2024", "nfl-2025").where(lead("halftime") >= 10).group_by(
    season
).describe(win_rate, largest_lead)
```

| Part | What it is | Examples |
|---|---|---|
| Field | one value per finished game, None where a game lacks it | `lead("halftime")`, `final_margin`, `season`, `overtime` |
| Condition | a field compared, to choose games | `lead("4Q 02:00") >= 10`, `season.isin(["2024", "2025"])`, `~overtime` |
| Measure | one figure for a group of games | `win_rate`, `rate(winning_margin <= 3)`, `mean(points)` |

The built-in fields:

| Field | Value for one game |
|---|---|
| `season`, `competition` | from the event's key |
| `winner` | `home`, `away` or `draw` |
| `home_win`, `away_win`, `drawn`, `overtime` | flags |
| `home_points`, `away_points`, `points` | final scores and their sum |
| `final_margin`, `winning_margin` | the home side's final margin, and the margin without its sign |
| `lead_changes`, `ties` | as in `Summary` |
| `largest_lead`, `longest_run` | the larger of the two sides' |
| `comeback`, `trailed` | the largest deficit the winner faced, and whether it was ever behind |
| `share_led` | the share of regulation the home side led |
| `lead(moment)`, `gap(moment)` | the home side's lead at a moment of regulation, with and without its sign |
| `leader(moment)` | `home`, `away` or `level` |
| `came_back(moment)` | whether the side behind at the moment went on to win |

- **Home side first.** A lead, a margin and `win_rate` count the home
  side. `lead("4Q 02:00").between(-5, -1)` is the home side behind by
  one to five. For either side, use `gap`, `leader` and `came_back`.
- **Conditions.** Compare a field with `<`, `<=`, `>`, `>=`, `==` and
  `!=`, or use `between(low, high)` and `isin(values)`. Combine
  conditions with `&`, `|` and `~`. Conditions passed together to
  `where`, or in one `where` after another, must all hold. Python's
  `-5 <= lead(m) <= -1` cannot be read and raises an error that says to
  use `between`.
- **Measures.** `rate` is the share of games in which a condition or a
  flag holds. `mean` is the mean of a number. `describe` also takes a
  field as it is: a number is described by its mean and a flag by its
  rate. `win_rate`, `away_win_rate`, `draw_rate`, `overtime_rate` and
  `comeback_rate` are ready made.
- **Groups.** `group_by` takes any fields. `field.cut(-10, 0, 10)` sorts
  a number into bands. `groups.sizes()` counts the games in each group.
- **Sample size and what is missing.** Every figure has `n`, the games
  it rests on, and `missing`, the games in its group that lack the
  value. A game a condition cannot judge is left out and counted in
  `source["unknown"]`. It is never guessed. A game without a clock on
  every score has no lead at a moment inside a period, for instance.
- **Early endings.** An event that ended early, by a retirement or a
  walkover, has no final score, as in grading. It keeps its winner
  where it has one and the score at each moment its play reached: a
  match retired in the second set still has its lead after the first.
  Every field of the final score or of the whole game lacks a value for
  it, so it is counted under `missing` and enters no mean. `totals`
  counts it among the games and for its winner, and averages only games
  that ran their course.
- **Intervals.** A rate has a Wilson interval and a mean a Student's t
  interval, at 95% unless you pass `level=`. An interval says how far a
  figure from this many games could lie from the figure of many more
  games like them, if games were drawn independently from one
  unchanging source. Games in a league are neither, so read it as a
  guide to sample size. It is not a forecast, and intervals for many
  groups are not adjusted for there being many.
- **Where the games came from.** `told.source` holds the sport, the
  bound, the finished, unfinished, chosen and unknown games, and one
  record per ledger view read: competition, season, action source,
  view mode, watermark, how the action times are known, and the events
  excluded or unreadable.
- **A question you can ask again.** `told.definition` is the question in
  plain data, with each moment in the sport's own words, and `told.id`
  names it. `Query.of(told.definition).run(past)` gives the same answer
  after a trip through JSON. The same `Query` runs on another sport's
  history. A moment typed another way, or a measure given another name,
  is the same question with the same ID.
- **Your own fields.** `field(name, function)` reads any value from a
  game's `Summary`. Its definition holds only the name, so pass the
  field again as `Query.of(definition, custom=[...])`.
- **Still a history.** `where` returns a history, so `totals`,
  `standing` and the rest read the chosen games. `past.values(field)`
  gives one field's value per game, and `told.table()` one flat record
  per group and measure. `told.figure(measure, *key)` reads one figure.
- **Bounded in time.** An answer from a history bounded at a time is the
  answer a ledger that stopped there would give.

Nothing here fits a model, makes a forecast or is scored.

## A sport without a clock: tennis

Basketball, American football and soccer are all played in timed
periods with a running score. Tennis has neither. A match is as long as
its points, and it is scored in levels: a point belongs to a game, a
game to a set, a set to the match. `statseye.engine.tennis` puts it
through the same actions, reducers, ledger, history and forecasts.

```python
from statseye.engine import TENNIS, FinishLive
from statseye.engine.grammar import reduce, scoreboard
from statseye.engine.rules import TENNIS_RULES, tennis
from statseye.engine.translate import tennis_points

actions = tennis_points("SSSS;SRSRSS;SSRRSRSS;", key, first="home")   # three games
state = reduce(TENNIS_RULES, actions)
state.home, state.away        # sets won
state.periods                 # games in each set: ((2, 1),)
state.possession              # who serves the next point
TENNIS_RULES.call(state)      # "2-1"

after_one = scoreboard(TENNIS_RULES, actions, "end 1S")     # None until the set is over
slam = tennis(5, final=10)                                  # five sets, a tiebreak to ten in the fifth

engine.register("atp", TENNIS, [FinishLive(TENNIS, {"end 1S": table})],
                view=view, source="feed", rules=TENNIS_RULES)
engine.event("atp", match).state(as_of=t)
engine.event("atp", match).forecast("end 1S").probability(home.wins())
engine.history("atp").where(completed, lead("end 1S") < 0).describe(win_rate)
```

The only scoring action is a point: a `score` worth 1 for the side that
won it, in the set it belongs to. The rules derive every game, tiebreak
and set, the end of the match and the server of each point from the
points alone. No marker says a set has ended.

| Shared state | In tennis |
|---|---|
| `home`, `away` | sets won |
| `periods` | games in each set, the one being played included |
| `period`, `phase` | the set, and `live`, `break` between sets or `final` |
| `possession` | who serves the next point, once anything has named a server |
| `clock` | always None |
| `extras` | points in the game, whether it is a tiebreak, tiebreaks played, an early end |

- **Deuce and advantage.** A game goes to four points, two clear. At
  three all the score is deuce, then advantage, as `call` reads it out.
  With `no_ad` the point after deuce wins the game.
- **Service.** The serve passes to the other side with each game. In a
  tiebreak it changes after the first point and after every two that
  follow, and whoever received the tiebreak's first point serves first
  in the next set. A point that names a server other than the one the
  rules expect is refused, so a feed's own server field checks its
  points.
- **Formats.** `TennisRules` takes the games that win a set, the points
  that win a tiebreak or None to play sets out, a different rule and
  starting score for the deciding set, a single tiebreak in place of
  the deciding set, and no-advantage games. `tennis(5, final=None)` is
  five sets with the fifth played out. `tennis(3, decider=10,
  no_ad=True)` is a common doubles format.
- **The end.** The point that wins the last set ends the match. No `end`
  action follows it. An `end` action is an early end and names its
  reason, `retired`, `walkover` or `default`, and the side that could
  not go on. A retirement or default has a winner and no final score.
  A walkover has neither, as in the saved tennis benchmark, which
  leaves walkovers pending.
- **Moments.** With no clock, progress is sets completed and the moments
  are the ends of sets: `end 1S`, `end 2S` and so on, or `after set 1`.
  A match that ran its course has its final score at every later
  moment, so a match won in two sets stands at 2-0 at `end 2S` and at
  `end 3S`. The engine lists it for a forecast only at moments with
  play still to come. A match that ended early has no score at a moment
  it did not reach.
- **Notation.** `tennis_points` reads a match written from the server's
  side: `S` the server won the point, `R` the receiver, `A` an ace, `D`
  a double fault. `;`, `.` and `/` may close a game, close a set and
  mark a change of serve in a tiebreak. They are optional and checked
  against the rules, and one written twice with no point between is
  refused. With `strict=True` every mark is required, as a source that
  writes them all should be read: a text that lost a point or a mark is
  then refused, where the points alone could still be read as some
  other match. This is the notation of a public archive of
  professional matches, [read below](#real-matches).

What the shared layers needed to take tennis in:

| Layer | Change |
|---|---|
| `Action`, `State`, ledger facts, versions and corrections, the intake | none |
| `Sport` | `clock` and `level` flags. Without a clock each period counts 1 and the moments are period ends |
| `SportRules` | `complete`, `winner`, `valid_final` and `valid_result`, which timed sports answer from the phase and the score |
| Reducers | one rule in one function: an event that ran its course has its final score at every later moment of regulation |
| Game summary | a score change is recorded when the score changes, not at every scoring action. The winner comes from the rules, with `early` for an early end |
| Results | an event that ended early gives a winner and no score |
| `FinishLive` | the final score names the winner when the sport cannot end level |
| Every forecast | only final scores the rules allow, which no timed-sport model here ever lacked |
| Questions of the past | `completed` and `ending`. An early end keeps its winner and the moments it reached, and has no final score |
| Engine, audit, coverage, scorecard, conformance checks | none |

For timed sports the reducers give what they gave before: every earlier
test passes unchanged, and both archives rebuild to the same scores.

### Real matches

A [public archive](https://github.com/ppaulojr/tennis_pointbypoint)
lists professional matches point by point in the notation above, with
each match's tournament, winner and score. The figures here are for
that mirror at commit `3d3bfc6`. It is not in this repository. Point
`STATSEYE_TENNIS_POINTS` at a checkout and
`tests/test_engine_tennis_archive.py` reads its 2015 tour-level files,
or every file with `STATSEYE_FULL_ARCHIVE=1`. The SHA-256 of each of
that commit's twenty files is listed in
[`tests/tennis_pointbypoint-3d3bfc6.sha256`](../tests/tennis_pointbypoint-3d3bfc6.sha256).
The test checks a file against the list before reading it and stops
on any other bytes, so the figures below are never compared with a
different copy. From a checkout's folder,
`shasum -a 256 -c tennis_pointbypoint-3d3bfc6.sha256` checks the same.
The list says which bytes were read. It says nothing of who may use
them: the checkout has no licence file and its README names none.

```python
from statseye.engine.translate import pointbypoint_format, tennis_points, tennis_score

rules = pointbypoint_format(row["tny_name"], row["tour"], row["draw"])   # from the listing alone
actions = tennis_points(row["pbp"], key, first="home", rules=rules, strict=True)
state = reduce(rules, actions)
tennis_score(rules.call(state))      # ((6, 7, 11), (6, 1, None), (7, 6, 3)), as the archive lists it
```

The format comes from where a match was played and never from its
points or its score: five sets in the main draw of a men's Grand Slam
and in the Davis Cup, three elsewhere, and a deciding set played out at
the Australian Open, the French Open, Wimbledon and the two cups, as
the rules stood through early 2015 where the archive ends. Each match is
read twice: by the engine, and by a second reader in the tests that
shares no code with the rules and was written from the archive's own
description of its notation.

| Matches in the archive | All | Read whole | Share |
|---|---:|---:|---:|
| Tour level, 2012 to 2015 | 23,499 | 22,974 | 97.8% |
| Challengers, 2012 to 2015 | 18,136 | 17,839 | 98.4% |
| Futures and ITF, 2012 to 2015 | 25,619 | 6,479 | 25.3% |
| All levels, 2010 and 2011 | 6,763 | 3,250 | 48.1% |
| **Every row** | **74,017** | **50,542** | **68.3%** |

- **A row is not a match.** The archive repeats itself. Its 74,017 rows
  are 73,165 distinct ones, and the 50,542 read whole are 50,425
  distinct. Among distinct rows, the same two players on the same day
  appear in 73,003 ways: 162 more rows differ from another only in the
  tournament's spelling, the points, the score or the ace flag. The
  figures here count rows, as stored. Nothing is merged: which rows are
  one match is a question of identity, which this release does not
  answer.
- **What was read is right.** All 50,542 rows read whole give the
  archive's own winner, every set score and every tiebreak score. None
  was read as some other match.
- **The two readers agree on every row**, on which they refuse as well
  as on what they read. The 23,475 not read stay unresolved. Under the
  notation as both readers take it, their points are not a match that
  ends at the listed score, and the archive says of itself that its
  scores were checked and its points were not. But two readers written
  from one description can share a wrong reading of it, so their
  agreement does not show the fault is the source's.
- **Why they are not read.** 3,567 stop before the match is over, and
  for 3,104 of those one more point gives exactly the listed score:
  the files of 2010 and 2011 mostly leave out the last point. In the
  lower-level files from 2013 on, 1,904 of 1,973 matches with no aces
  or double faults noted are read whole, and 635 of 19,643 with them
  noted. No single meaning of those two letters that was tried reads
  them, so what they mean in those files is not established here.
- **Formats.** Chosen from the listing, the 2015 tour-level files give
  1,629 of 1,710. Trying each format until one fits gives 1,645: the
  archive files 16 matches dated two days before the 2015 Australian
  Open began under its men's main draw, 11 of them over in two sets.

## Soccer: added time, extra time and kicks from the mark

Soccer has a clock, but a half runs past its set length for as long as
the referee adds, a cup tie plays on from a level score, and kicks from
the mark pick a winner without changing the score.
`statseye.engine.soccer` holds all three in the shared state.

```python
from statseye.engine.grammar import reduce, scoreboard
from statseye.engine.lineups import lineups
from statseye.engine.rules import SOCCER_RULES, soccer
from statseye.engine.translate import wyscout_cast, wyscout_format, wyscout_soccer

rules = wyscout_format(competition, match)       # a league match or a cup tie, from the listing
actions = wyscout_soccer(match, events, key, rules=rules)
state = reduce(rules, actions, strict=True)
state.home, state.away                # goals, with no kick from the mark among them
state.periods                         # goals by period
state.extras["dismissed"]             # players sent off, home then away
state.extras["kicks"]                 # kicks taken and scored, once any is taken
rules.winner(state)                   # by the score, else by the kicks

scoreboard(rules, actions, "halftime")           # or "60'" or "90'"
cup = soccer()                        # two periods of 15 minutes, then five kicks each
soccer(extra=())                      # straight to the kicks
lineups(rules, actions, starters)     # eleven a side, fewer after a sending off
```

| Shared state | In soccer |
|---|---|
| `home`, `away` | goals, an own goal counted for the side it went to |
| `period` | 1 and 2 are the halves, then each period of extra time, then the kicks |
| `clock` | seconds left of the period's set length, 0 through added time |
| `periods` | goals by period |
| `extras["dismissed"]` | players sent off so far |
| `extras["kicks"]` | each side's kicks from the mark, taken and scored |

- **Added time.** The clock counts down the set length and stands at 0
  for as long as the half goes on. A goal then counts before the half
  ends, and `scoreboard(..., "halftime")` has it. An action may carry
  the seconds actually played in `detail["second"]`.
- **Formats.** `SOCCER_RULES` is a league match: two halves, and it may
  end level. `soccer()` plays on from a level score through the whole
  of extra time and then to kicks from the mark, and cannot end level.
  The rules refuse extra time after a score that is not level, an end
  before extra time is played out, and an end while it is still level
  and kicks are to come.
- **Kicks from the mark are not goals.** A kick is an `attempt` that
  says whether it was `scored`. The match's score stays level and
  `winner` reads the kicks. They are decided as soon as one side leads
  by more than the other can still score, in the first five each and
  then kick for kick, and the rules refuse a kick after that or an end
  before it.
- **Own goals and cards.** An own goal is a `score` for the side it
  went to, names the player who put it in and says `own_goal`. A card
  is in the action's `detail`, and a red or a second yellow says
  `sent_off`. `lineups` takes that player off with nobody coming on,
  and checks an own goal against the side whose player it was.
- **Not followed.** How many substitutions a side may make, two-legged
  ties and away goals, a golden or silver goal, and a match abandoned
  or awarded.

### Real matches

The [soccer match event data set](https://doi.org/10.6084/m9.figshare.c.4415000.v5)
of Pappalardo, Cintia, Rossi, Massucco, Ferragina, Pedreschi and
Giannotti (*Scientific Data* 6:236, 2019) lists every event of 1,941
matches: the 2017/18 seasons of the top divisions of England, France,
Germany, Italy and Spain, the 2018 World Cup and the 2016 European
Championship. Its paper says it is released under CC BY 4.0, which asks
for that credit. It is not in this repository. Point
`STATSEYE_SOCCER_EVENTS` at a folder of its unpacked JSON files and
`tests/test_engine_soccer.py` reads the two cups, or all seven
competitions with `STATSEYE_FULL_ARCHIVE=1`. The SHA-256 of each of
its 18 files is listed in
[`tests/soccer_match_event_dataset.sha256`](../tests/soccer_match_event_dataset.sha256),
and the test stops on any other bytes.

The source has no period starts or ends and no end of the match, so
`wyscout_soccer` infers each where the period changes and marks it
`inferred`. Substitutions are not among its events. The match record
lists each with its minute alone, so one is placed within that minute,
after the last thing the player going off did in it, and its detail
says `placed`. The source records no time at which anything reached a
reader, and none is made up: its actions have no time of arrival.

- **Every match is a legal one.** All 1,941 reduce under `strict=True`
  by the rules of their own format, chosen from the competition and
  the round alone. The 31 knockout matches of the two cups are read as
  cup ties: 21 ended in ninety minutes, 3 in extra time and 7 on kicks
  from the mark, each exactly as far as its record says.
- **Scores.** The final score from the events is the record's in 1,940
  matches. In one, Chelsea v Manchester City on 30 September 2017, the
  events hold no goal and the record says 0-1. Nothing more is asked of
  that match. In the 1,940, the score after ninety minutes is the
  record's every time, the kicks scored are the record's in all 7, and
  the half-time score is the record's in all but 3.
- **Scorers and cards.** The 1,940 records list 74,062 players. The
  goals found for a player are the goals listed for all but 4 of them,
  a yellow card for all but 21 and a sending off for all but 3. Every
  goal names a scorer among those listed: 5,055 goals and 168 own
  goals.
- **Two fields of the record are not relied on.** The winner named
  contradicts the record's own score in 7 matches, so the winner is
  read from the scores. The own goals listed for a player agree with
  the events for all 5,211 players in the cups, but the league files
  say 2 for 7,053 players of whom 7,025 put none in.
- **Tables.** For each of the seven competitions, every side's games,
  wins, draws, losses and goals for and against, read from the actions
  through the identity registry, equal a tally of the record's scores.
  The champions' lines for France, Germany, Italy and Spain equal the
  published final tables: 93, 84, 95 and 93 points. England's is not
  compared, since the match above is one of the champions'.
- **Who was on the pitch.** Six records give one side's substitutions
  as unknown. Of the other 1,934, the lineups agree with the events in
  1,918. Each side starts with eleven and 325 sides end with fewer. In
  16 matches a player shoots, scores or loses the ball when the listed
  substitutions say he was not on the pitch, or comes on when he was:
  23 faults, listed and not repaired.
- **Minutes.** The data set has its own file of minutes played. For
  46,358 players in sound matches the lineups' minutes are within one
  of it for 45,954. Of the rest, 249 were sent off, 139 have minutes in
  the file that are below zero or longer than the match, and 16 came on
  or went off. That file is worked out from the same substitutions, so
  this checks the reading and not the facts.

## Who is who across sources

A source has its own name for a player, a team, a competition and a
game. A player changes teams, a source renames them, and two sources
tell the same game under different IDs. `statseye.engine.identity`
keeps each source's names as they came and, apart from them, the
judgments that say which names are one thing. What is one thing is
worked out when the registry is read, from what had been received by
the cutoff. So finding out tomorrow that two records are one person
changes nothing about what a reading at yesterday's cutoff says.

```python
from statseye import Ledger
from statseye.engine import Identity, Ref

registry = Identity(Ledger("identity.sqlite"))       # a ledger of its own
jo = Ref("alpha", "participant", "p7")               # alpha's name for a player
boston, lakers = Ref("alpha", "participant", "BOS"), Ref("alpha", "participant", "LAL")

with registry.write(received=told_at, by="alpha feed") as w:
    w.record(jo, name="J. Smith")                     # what the source calls it now
    w.schedule("alpha", key, home="BOS", away="NYK")  # a game and its sides, in alpha's IDs
    w.member(jo, boston, start=signed, source="alpha")
    w.appear(Ref.event("alpha", key), jo, team=boston, role="player", source="alpha")

with registry.write(received=found_at, by="review") as w:
    w.same(jo, Ref("beta", "participant", "jo-smith"),
           evidence={"checked": "same birth date and draft"}, confidence=1.0)

known = registry.at(cutoff)                           # what was known then
known.same(jo, Ref("beta", "participant", "jo-smith"))
known.teams(jo, on=game_day)                          # where they belonged on a day
known.known_as(jo)                                    # every name, with when it was received
known.explain(jo)                                     # every judgment behind it, and its evidence

merged = engine.merged(known, "alpha-nba", "beta-nba")   # two sources, each game once
merged.history.describe(win_rate)
merged.involving(jo).describe(win_rate)                  # a player's games, through a trade
merged.involving(jo, side="home")                        # by the side of the team they played for
merged.history.group_by(merged.involves(boston)).describe(win_rate)
```

| Kept | What it is |
|---|---|
| `Ref(source, kind, id)` | A source's own name for a participant, a competition or an event |
| `record` | What a source calls it, each rename a new version |
| `entity` | One participant, competition or event, with a form such as person, team or league, a label, and for a competition what it is part of |
| `same` and `apart` | A judgment that two things are one, or taking it back, with evidence, a confidence, a method and who made it |
| `member` | A participant belonging to a team between two times, as some source said |
| `appear` | A participant taking part in an event: a side of it, or a player for a team in it. A side named again takes the old one's place |
| `never_member`, `never_appeared` | Taking back a membership or an appearance stated by mistake |

- **A set of statements.** Every statement is a fact in a ledger with
  the time it was received, and none replaces another. For each thing
  said, the statement received last by the cutoff stands: a source's
  name for something, a membership, a side of a game. `same` joins two
  things without touching either: two names, a name and an entity, or
  two entities. `apart` takes back every judgment so far about the two
  and keeps the reason. Said again with less confidence, the higher
  one stands.
- **Read at a cutoff.** `registry.at(cutoff)` counts only what had been
  received by then. Memberships and appearances are stored in the
  sources' own names and resolved at reading, so a later judgment
  applies to everything said before it, from the time it was received
  and not earlier.
- **Stored in any order.** A reading depends on the statements
  received by its cutoff and on nothing else. The order they were
  stored in changes nothing. A statement stored late with an early
  receipt time is seen at that time from then on, and never hides what
  was received after it: an old export loaded today does not bring
  back an old name, an ended membership or a judgment since taken
  back.
- **Two times.** A membership has the times it held and the time it
  was received. Asked on day 3 where a player will be on day 5, the
  registry says the old team if the trade was received on day 4.
- **Confidence is a bar set when reading.** `registry.at(cutoff,
  confidence=0.9)` joins only what was judged at 0.9 or above. The
  default is 1. A doubtful link never carries a certain one further
  than it goes: the things joined at a bar are exactly those connected
  by judgments at or above it. A confidence is the grade its maker
  gave. Nothing here measures it.
- **What a thing goes by.** Its entity's ID, the first in order where
  judgments join several. With no entity it goes by the stored key of
  one of its names. A name judged the same as nothing stands for
  itself, as its own thing.
- **Named by what it knew.** A reading's `id` covers every statement
  it counted and its bar. Two readings with the same `id` say the same
  things, whenever they were taken. Pass `watermark` to read the
  registry as it stood after an earlier batch, before anything was
  stored late.
- **One history from several sources.** `engine.merged(reading, ...)`
  reads each competition up to the reading's cutoff and keeps each
  event once. Where games stand for the same event, the first named
  stands for it. Games not known to be the same are counted as two,
  which is what was known. `shared` lists the events more than one game
  stood for, two rows of one source included.
- **Sides and scores.** `facing` says how each game lists its sides
  against the first: `same`, `reversed`, or `unknown` where the
  sources' records do not say. `disagreements` lists the events whose
  games give different final scores, by game, after turning one that
  is reversed. Where the facing is unknown the scores are compared in
  either order, so 11-10 against 10-11 is not called a disagreement
  and not called an agreement either.
- **A participant's games.** `involves` is a field for `where` and
  `group_by`, and `involving` the history it chooses: a team on either
  side, or anyone who appeared. With `side`, a player is on the side of
  the team they appeared for. Where the sides or the team are not on
  record the game is left out and counted as unknown, never as no. The
  field's name carries the reading's `id`. A stored question is asked
  again by passing the field made from an equal reading to `Query.of`,
  and one made from a reading that knew something else is refused.
- **Not a matcher.** Nothing here decides that two records are the
  same. It keeps what a person or a rule decided, with the reason. The
  rows of the [tennis archive](#real-matches) are the example: stored
  one by one, then judged the same row at confidence 1, the same match
  with a field spelled differently at 0.9, and the same day and players
  with different points at 0.5. That reads as 73,165, 73,074 or 73,002
  events from 74,017 rows, by the bar.

## One participant's side of the games

The fields of [questions about the past](#ask-questions-of-the-past)
count the home side first. Most questions are about someone: how a team
does when behind at the half, how a player's teams have done since a
trade. `merged.of(participant)` turns each game to face one
participant, whichever side they had, so one question covers their home
and away games alike.

```python
merged = engine.merged(known, "nba")          # games and who is who, at one cutoff
boston = merged.of(celtics)                   # a Ref, or an entity ID

boston.describe(boston.win_rate, boston.margin, boston.points_for)
boston.where(boston.lead("halftime") < 0).describe(boston.win_rate)
boston.group_by(boston.side).describe(boston.win_rate)          # home and away
boston.where(boston.against(knicks)).describe(boston.margin)    # head to head

jo = merged.of(player)                        # a player, through a trade
jo.group_by(jo.team).describe(jo.win_rate)    # by the team they appeared for
merged.history.where(jo.won & boston.lost)    # two views in one question
merged.records()                              # every side's record, best first
```

| Field | Value for one game |
|---|---|
| `took_part` | whether they took part. Never missing |
| `side`, `at_home` | `home` or `away` as the game lists its sides, and whether it was home |
| `team` | whose side it was: themselves, or the team a player appeared for |
| `opponent` | who had the other side |
| `result` | `won`, `drew` or `lost` |
| `won`, `lost`, `drew` | flags, with `win_rate`, `loss_rate` and `draw_rate` to describe them |
| `points_for`, `points_against`, `margin` | final scores and their difference, negative for a defeat |
| `largest_lead`, `largest_deficit` | the most they led and trailed by |
| `longest_run`, `trailed`, `share_led` | their own run, whether they were ever behind, the share of regulation they led |
| `lead(moment)`, `standing(moment)` | their lead at a moment of regulation, and `ahead`, `level` or `behind` |
| `game_number`, `days_since_last` | which of their games it was by start time, and the days from the previous start |
| `previous`, `streak` | how their previous game went, and the wins in a row coming in, or losses as a negative number |

- **Whose side.** A team is on the side its game lists it on. A player
  is on the side of the team they appeared for in that game, so their
  games follow them from club to club. Both come from the
  [identity reading](#who-is-who-across-sources) the games were merged
  with: either source's name for the participant gives the same view,
  and a view made at an earlier cutoff says what was known then.
- **Not on record is not a loss.** Where a game's sides are not
  listed, or a player appeared for no team on record or for both,
  every field but `took_part` lacks a value. Each figure counts the
  game under `missing`. A game the participant took no part in has no
  value either, so a view's field can choose from the whole history.
- **Early endings.** A match that ended by a retirement keeps its
  winner, so `won` and `lost` hold. It has no margin and no points, as
  in every other question about the past.
- **Stored questions.** A field's definition names its view: the
  participant and the `id` of the identity reading. `Query.of(stored,
  custom=[merged.of(celtics)])` asks the question again and answers it
  the same when the view is made from a reading that knew the same. A
  view of what is known now, if that differs, is refused under its
  other name. A question run against games that are not the merged
  history's own is refused too.
- **Looking back.** `boston.where(boston.days_since_last < 1.5)` is
  the second night of two in a row, and `jo.group_by(jo.previous)`
  splits a player's games by how the last one went. These four fields
  order a participant's games by the start time each game's own source
  recorded, as last stated by the cutoff. They count only games in the
  same history, so a game left out of it is not seen. While any of
  their games has no start time they have no value, since that game
  cannot be placed. A streak is 0 after a draw, and unknown after a
  game whose result for them is not known.
- **Every side at once.** `merged.records()` lists each side's games,
  wins, draws, losses and points at the reading's cutoff, ordered by
  wins less losses and then by points for less points against. That
  is one plain order. It is not any competition's rule for standings:
  no points for a win, no tie-breakers, no divisions.
- **Home is what the source lists first.** In a sport with no home
  side, such as tennis, `home` is the participant the source names
  first, and `at_home` says no more than that.

These describe the past. Nothing here is a forecast, and a team's
record is not adjusted for whom it played.

`espn_cast(summary)` in `statseye.engine.translate` reads an archived
NBA game's sides and box-score players in the source's own IDs, ready
to state in a registry. Teams and athletes are numbered apart, so keep
the two kinds apart when storing them.

## Who was on the floor

Given each side's starters, the substitutions among a game's actions
say who was playing at every moment. `statseye.engine.lineups` follows
them, and from that gives each player's time on the floor, the score
while they were on it, and the same for any players together.

```python
from statseye.engine.lineups import lineups

told = lineups(BASKETBALL_RULES, actions, {"home": [...], "away": [...]})
told = engine.event("nba", "0022500001").lineups(starters, as_of=cutoff)  # from the ledger

told.on("home", 1440.0)            # the five on the floor at halftime
told.seconds()["3202"]             # game time on the floor, overtime included
told.plus_minus()["3202"]          # their side's points less the other's meanwhile
told.together("3202", "4433192")   # time and score with both on the floor
told.split("3202")                 # their side with them on the floor, and off it
told.stints                        # each side's players from one change to the next
told.faults                        # where the play list and its lineups disagree
```

- **From the actions and nothing else.** Starters come from the
  caller, in the IDs the actions use for their actors: `espn_cast`
  gives them for an archived game. A substitution names who comes on,
  then who goes off. Read at a cutoff, the lineups are the game as it
  stood then, with the corrections received by then.
- **Free throws.** A free throw counts for the players on the floor
  when the foul was called, since changes are made between the foul
  and the shots. A technical free throw counts for those on the floor
  when it is shot. Of five conventions tried against published box
  scores, this one matches by far the most players. It is a
  convention: other scorers credit a few unusual sequences
  differently.
- **Nothing is repaired.** A substitution that takes off a player who
  is not on the floor, or brings on one who is, is applied as written
  and listed in `faults`. So is a score, a shot or a turnover by a
  player the lineup does not hold, unless they were on the floor at
  the foul that led to it. `sound` says there were none. A game with
  faults has lineups that disagree with its own play list, and what
  follows the first fault should not be relied on.
- **What cannot be seen.** A play list can be wrong and agree with
  itself: a change nobody recorded, with nothing after it to give it
  away. Such a game passes as sound.

- **Soccer.** The same code follows a soccer match from its eleven
  starters a side: `wyscout_cast` gives them. A player sent off leaves
  with nobody coming on, so a side's stints only ever shrink. The
  [real matches](#real-matches-1) say how often the source's
  substitutions and its events agree.

These describe games already played. A player's plus-minus is the
score while they were on the floor and says nothing of why.

## Conformance

Three properties protect a historical forecast, and
`statseye.engine.conformance` checks them for any adapter. A simulator
has a fourth, and scores derived from actions have a fifth and a sixth.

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
- **A derived score is available when it says.** A score from
  `scoreboard` must be derived again from the actions bounded at its own
  time. A decision must be a score the feed showed at the decision's
  time, and must not move when later actions are taken away.
  `moments_hold(rules, actions, checkpoints, cutoffs)` checks both.
- **An event's own later play changes nothing.** A forecast from a
  moment of play must be the same when the ledger holds that event's
  actions only as far as the one that showed the moment.
  `own_game_hidden(build, facts, cutoff, key=..., rules=...)` rebuilds
  the ledger that way for every forecast and compares. It fails on a
  model taught the game it is forecasting, and on a moment listed
  although the feed first showed it with the result.

A competition registered with event rules is taught from its actions, so
the first two checks also cover what its models learn: a correction that
arrives after a cutoff must not change a forecast bounded there, whether
the model accepts that correction or has to refuse it.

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
draws depend on its size. [The state tests](../tests/test_engine_state.py)
run the temporal and growth checks on generated basketball leagues read
from a ledger of actions, where each game's corrections, withdrawals and
late plays land during later games. A second generator uses tables
small enough to refuse many games and corrections, and sources that
publish whole games at once. The tests confirm the checks fail on a
table that dates a correction from the game's first release, on a score
dated by the action that proved the moment alone, on a game that
teaches its own forecast, and on a refused correction that erases what
the game taught before. [An opt-in test](../tests/test_engine_archive.py)
runs the three replay checks on 128 games of the real NBA archive with
the rating adapter. Set `STATSEYE_NBA_CACHE` to run it. That archive
carries reconstructed availability times, so the test checks realistic
volume and shape. It does not check the original receipt times.

## Where forecast accuracy stands

The engine changes no model, so a forecast through it is exactly as
accurate as the frozen model behind it: the saved scores reproduce
within 1e-10. Those models do not match the market. These are the
figures already on record in the [cross-sport study](../research/universal/README.md),
in natural log loss, lower being better. Nothing here was run again or
fitted for this table.

| Competition | Scored | Scores-only baseline, as the engine reproduces it | Best rating in that study | Price reference |
|---|---:|---:|---:|---:|
| NBA | 2,460 | .599825 | .594895 | .575476 |
| NFL | 1,359 | .662787 | .658028 | .631281 |
| Five soccer leagues | 5,256 | .996282 | .976420 | .963838 |
| ATP, matches with both prices | 2,804 | | .620416 | .588432 |
| WTA, matches with both prices | 2,699 | | .609944 | .573476 |

The NBA and NFL references are probabilities inferred from archived
spreads, the soccer one normalized closing three-way odds and the
tennis one the closing price. The tennis scores-only baseline was
scored on all matches, .647923 over 2,810 for the ATP and .637384 over
2,705 for the WTA, and not on the priced ones.

The [decision record](../research/decisions.md) draws the conclusion:
the recorded market price stays the benchmark, and no model has shown a
consistent advantage after costs. Closing that gap is model work. It
waits for the E1 review, no earlier than April 12, 2027, and nothing in
the engine attempts it. What the engine adds to any model, present or
later, is of another kind: the same numbers as the model alone, no use
of anything received after a forecast's cutoff, and only outcomes the
rules allow.

## What was verified

Run `uv run --locked pytest -q tests/test_engine.py tests/test_engine_adapters.py tests/test_engine_conformance.py tests/test_engine_simulation.py tests/test_engine_grammar.py tests/test_engine_state.py tests/test_engine_analytics.py tests/test_engine_past.py tests/test_engine_intake.py tests/test_engine_tennis.py tests/test_engine_tennis_archive.py tests/test_engine_legal.py tests/test_engine_identity.py tests/test_engine_relative.py tests/test_engine_capabilities.py tests/test_engine_lineups.py tests/test_engine_soccer.py tests/test_engine_follow.py tests/test_engine_health.py tests/test_engine_timing.py`.
Set `STATSEYE_FULL_ARCHIVE=1` to rebuild every archived game. Without it
the two archive tests rebuild about one NBA game in twelve and two NFL
seasons.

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
- The same replay reproduces the saved NFL forecast hash and scores: log
  loss .662787 over 1,359 games. The [W22 tennis](../research/universal/tennis.md)
  score-only baseline reproduces for both tours: log loss .647923 over
  2,810 ATP matches and .637384 over 2,705 WTA matches. The 21 and 22
  walkovers stay pending.
- Generated basketball games with corrections, withdrawals, late
  arrivals, repeats and shuffled order reduce to the same state at a
  cutoff whether or not later actions are present.
- An in-play table that learned a game, a correction to it and a
  retraction holds exactly the games in force at each cutoff, in any
  order of learning. A forecast made before the correction arrived keeps
  its `forecast_id`.
- For generated games with corrections, withdrawals and late arrivals, a
  score from `scoreboard` is derived again from the actions bounded at
  its own time. `decision` equals a search over every arrival for the
  first time the feed showed the moment, and does not change when later
  actions are added.
- For the same games, a table taught by `learn_game` holds at every
  cutoff exactly what the actions taught by then. Learning the early
  actions first, the full set in any order, or the same set twice ends
  in the same table.
- An action read back from the ledger keeps its time basis and its
  source time. A view in `recorded` mode returns no estimated action.
- A league read from a ledger of actions forecasts with no score, game
  or release time supplied. Its halftime forecast has the same score
  distribution as one assembled by hand from the same actions.
- A correction to an earlier game, and one to the game's own first
  half, leave the halftime forecast and its `forecast_id` unchanged when
  they arrive after halftime. The correction to the earlier game reaches
  the forecast made after three quarters.
- Generated leagues of three or four games pass the temporal and growth
  checks at cutoffs beside every arrival, and each produces exactly the
  forecasts its own actions imply.
- A game whose figures a table cannot hold is reported by
  `engine.learned` and left out of every table.
- With the local play archive, 36 NBA games stored as 18,336 action
  facts give 35 halftime forecasts, each dated and scored as `decision`
  finds directly and each equal to one assembled by hand. All 35 are
  graded from derived results. Cutting the ledger mid-archive leaves the
  earlier forecasts unchanged.
- A game published in one batch has no halftime forecast of its own and
  still teaches the games after it. A ledger holding only that game
  issues none. A model asked directly about a game it has learned leaves
  that game out.
- A correction that takes a learned game beyond a table leaves every
  forecast issued before it unchanged, with the same ID. From the
  correction's time the game is gone from every table, and a correction
  back into range restores it.
- Generated leagues with small tables and batch-published games pass the
  temporal, growth and own-game checks. Putting either old behaviour
  back makes them fail.
- A game's summary gives the same score as `scoreboard` at every period
  boundary, at every time a score was timed and half a second after
  each, for generated games with corrections, withdrawals and late
  arrivals. Its final score, period scores and count of skipped actions
  equal the permissive reducer's, also when a withdrawal makes a played
  overtime illegal. A summary, a history and a coverage report bounded
  at a time equal those of a ledger that stops there. Each coverage
  count equals what `events` and `score` return.
- With the local play archives, the same analytics code summarizes
  1,579 NBA games and 4,557 NFL games. Every NBA period score, halftime
  score and regulation score equals the official line score, and time
  in the lead sums to 48 minutes in every game. Every NFL final equals
  the schedule's, with 14 draws. 69 NBA games went to overtime. In every
  game of both archives the summary equals the scoreboard two minutes,
  one minute and thirty seconds from the end of regulation and at a
  sample of its scoring times.
- A question about past games gives each figure with its sample size,
  missing count and interval. The Wilson and Student's t intervals match
  textbook values. A definition sent through JSON asks the same question
  and returns the same rows and ID, and one question runs on basketball
  and American football. On generated leagues, an answer bounded at a
  time equals the answer of a ledger that stops there and the answer
  worked out from each game's reduced state.
- On the 1,579 archived NBA games, the home side was behind by one to
  five points two minutes from the end in 200. It won 63 of them, 31.5%
  with a 95% interval of 25.5% to 38.2%, by a mean final margin of
  -2.37, and 36 went to overtime. On the 4,557 archived NFL games, the
  home side led by ten or more at halftime in 1,117, and won between
  84% and 95% of them in each of 17 seasons. Both answers equal counts
  made directly from the scoreboard and the official results.
- Registering a second adapter whose results are pending, or that does
  not know the games, leaves the scorecard, the coverage and every
  reading unchanged, whichever adapter comes first. A result an adapter
  does hold is used before the actions'.
- A stored action that cannot be read leaves every other event's state,
  and every reading bounded before it arrived, unchanged. The engine
  then reads exactly as one whose ledger never held that event's
  actions from that instant on. Generated leagues with such an action
  at a random time, in a random game or in none, pass the temporal
  check. Once a correction arrives, the event's state and learning equal
  those of a ledger that never held the unreadable revision, and every
  reading from before the correction equals one from a ledger without
  it.
- Generated games polled as growing lists, with plays corrected,
  swapped, dropped for one poll or for good, brought back and renamed,
  are taken snapshot by snapshot into one ledger, with restarts and old
  snapshots offered again. At generated cutoffs, and at the last
  receipt, that ledger reads the same as one rebuilt from only the
  snapshots received by the cutoff: the same events, states, answers
  and forecast IDs. A reader that stores each snapshot by position,
  with no keys and no reconciliation, gives the same states, answers,
  histories and coverage, and each state equals the reduction of the
  last snapshot received by then.
- Generated keyed games whose scores are later fixed, withdrawn, delayed
  and moved to other periods keep every earlier derivation: a score
  holds at the time it is dated, a decision is the first score the feed
  showed, and what a game teaches when read version by version equals
  what it teaches from scratch at every arrival.
- Each of six faults put into the code on purpose is caught: never
  withdrawing a dropped play, leaving a moved play at its old place,
  dating a score without the place an action used to hold, reading
  version by version without it, dating what waited behind an
  unreadable action by its arrival, and writing a repeated snapshot
  again.
- With the locally recorded ESPN summary responses, read on 2026-12-15:
  548 snapshots of 25 NBA games, each taken with the receipt time its
  poll logged, between 2026-12-13 and 2026-12-15. Every game was first
  seen whole, after it ended. Of the 523 later snapshots, 21 changed
  something, in 14 games: 54 plays corrected under the ID they first
  had, 5 inserted and 7 withdrawn, none moved without other change. At
  each of those receipt times the ledger holds exactly the play list
  that response showed. Offered again from the start after a restart,
  the snapshots write nothing. The test reads the stored responses and
  the poll log and writes only to a temporary ledger. Those files grow
  while the collector runs, so the counts will differ on a later day.
- With `STATSEYE_FULL_ARCHIVE=1`, all 1,584 archived NBA games load into
  one ledger as 778,757 action facts. The audit finds the five games
  whose scores do not rebuild, without being told which, the one whose
  play list stops early, and two whose halftime first appeared together
  with the result. Ten games have scores timed after their own period
  closed, and 1,557 have at least one action timed before an earlier
  one. 1,583 games are learned and 1,581 have halftime forecasts.
  Leaving out the five gives 1,579 learned and 1,576 forecasts, all
  graded.
- With the local play archive, 1,579 of 1,584 NBA games from two seasons
  rebuild from 778,757 actions to the official final score, every
  period's line score and the halftime score, with no illegal action.
  69 went to overtime. In the other five the source's scoring plays
  disagree with its own line score, or the play list stops early. The
  tests exclude those five by ID.
- In those 1,579 games, 82 scores in nine games carry a time after their
  own period's end marker. Every halftime score still holds at its own
  time. In four games the score the feed first showed at halftime
  differs from the final one.
- Halftime tables learned from derived state and from the official line
  scores of those games give the same `forecast_id`.
- With the local nflverse archive, all 4,557 scheduled NFL games from
  2010 to 2026 rebuild from 827,158 actions to the final score in the
  schedule file. After every row the derived score equals the source's
  running total. 275 went to overtime and 14 ended level.

- Tennis: on generated matches in eight formats (the tour's, five sets,
  a tiebreak to ten in the fifth, a fifth set played out, a tiebreak at
  twelve all, no tiebreaks, a doubles format and a short set), the
  rules give the same games, tiebreak points, sets, winner and server
  of every point as a separate scorer written level by level in the
  tests. Every separator that scorer writes stands where the rules end
  a game, a set or a service turn. The score after each set, the final
  score at moments a match did not reach, and comebacks, lead changes
  and runs counted in sets all match counts made from the set winners.
- A generated match arriving point by point, with points later changed
  to the other side, withdrawn or delayed, passes the same temporal
  checks as a timed game at every arrival.
- A generated season of 14 matches, one retired and one a walkover,
  goes through a ledger and the engine: states at any time, 12
  forecasts at the end of the first set whose chance of a home win
  equals a table built separately from the earlier completed matches,
  the winner graded for all 12 and set scores for 11, and no reading
  changed by points stored later. The audit rebuilds every set score
  and catches a wrong reference.
- Ten faults put into the tennis code on purpose are each caught, among
  them the serve changing at the wrong point of a tiebreak, the wrong
  server opening the set after one, a game, set or tiebreak won without
  two clear, and a retired player named the winner.
- Real matches: with a checkout of the public point-by-point archive,
  the engine and a second reader that shares no code with it agree on
  all 74,017 matches, on which they refuse as well as on what they
  read. The 50,542 read whole all give the archive's listed winner, set
  scores and tiebreak scores. Formats come from the listing alone. See
  [Real matches](#real-matches) for the figures by level and the
  reasons the rest are not read. Without the archive the same two
  readers are compared on generated matches with faults put in: a point
  lost, doubled or turned, a mark doubled, lost or moved, the end cut
  off, more written after it, and the wrong format.
- Legal outcomes: for every score a best-of-three or best-of-five match
  can stand at, the final scores the rules allow are exactly those
  reached by playing out the remaining sets every way. A table pooled
  across leads then forecasts only those, in its own proportions, and
  records the share removed. In the generated season the 12 first-set
  forecasts had held between 22% and 61% of their probability on scores
  that could not happen, a drawn match among them, and now hold none.
  A deliberately careless model is cut down the same way in basketball
  and soccer, as a forecast and as simulated draws, through linked
  blocks and several cases. With both local archives, no forecast of
  the existing models loses anything.
- A legal score with the wrong winner, a draw in a sport without one, a
  fraction of a point or of a set, and a drawn tennis match registered
  with no rules are each removed or refused. Rules of another length
  are refused at registration. A forecast whose only legal case
  carries no probability is refused, and an impossible outcome
  carrying 1e-18 or 1e-300 is removed with its share on record.
  Thirteen faults put into that code on purpose are each caught.
- Pages: a list taken in pages, each reaching back to the last action
  held or naming it, gives the same actions and state as the list taken
  whole, at every step. For generated places and pages no two actions
  ever share a place, and a page is refused only when something new
  stands at its edge beside actions it leaves out.
- An intake that had a write rolled back, by a repeated, stale or
  refused snapshot, still refuses the ledger once another writer has
  taken the batch number that write would have had.
- In a generated season of 40 matches with one retirement and one
  walkover, win rate rests on 39, final margin and total sets on 38,
  the lead after one set on 39 and after two on 38.
- Identity: in a season told by two sources, a player is traded and
  renamed, is wrongly judged to be another player and separated again
  the same day, the sources' games are matched on day 5 with one
  mistake that is taken back, and the sources' two records of the
  player are found to be one on day 7. At each cutoff the registry and
  the merged history say what was known then: five events from five
  unmatched games before day 4, six from ten once they are matched, two
  players' teams and games under one name only while the wrong
  judgment stood, the player's team and side on each side of the
  trade, and the sixth game theirs only from day 7.
- Statements stored late with early receipt times, an old name, an
  open-ended membership and a judgment since taken back, change what
  is read at their own time and nothing received after it. A reading
  pinned to the earlier batch is what it was, with the same `id`.
- For generated judgments, joined, strengthened and taken back in any
  order, a reading at any cutoff and bar equals a second calculation
  that keeps every judgment in a table and searches them. It equals
  what a registry that stopped at that cutoff says, and a reading
  pinned to the batch of that time. The same statements stored in a
  shuffled order and other batches give the same reading and the same
  `id` at every cutoff. A higher bar only splits what a lower one
  joins.
- A question about a player's games, stored as JSON, is rebuilt against
  the registry as it stood and gives the same answer to the last
  figure. After a late statement the reading has another `id` and the
  stored question is refused for it.
- A side named again replaces the old one. One source telling an event
  twice with two scores is listed as disagreeing with itself. With no
  sides on record, a player's side is unknown and not no.
- With the tennis archive, all 74,017 rows are stored as they came and
  none is lost by being judged the same as another. Twenty-seven
  faults put into the identity code and the guard's rescaling on
  purpose are each caught, six of them only after tests were added,
  except two that change nothing: the ledger already hands statements
  over in the order they were received.
- A participant's side: on 1,579 archived NBA games of two seasons,
  each of the 30 teams' wins, home wins, points for and against, and
  record when ahead at the half equal a tally kept straight from the
  games' headers and line scores. So do the games and wins of each of
  654 players for each team they appeared for, 170 of whom appeared
  for more than one. No side is missing. By default the test reads the
  first 158 of those games.
- Each field of a participant's view equals the home side's field of
  the same game told from the other end, for the score, the margin,
  the lead at three moments and the share of time in the lead. In
  generated seasons with sides left unlisted and players appearing for
  either team or neither, each view equals a tally kept by hand, and
  the teams' wins and losses each equal the number of games with sides
  on record.
- A stored question that reads two views, through `where`, `group_by`
  with a cut and three measures, rebuilds from JSON against the
  registry as it stood and gives the same answer. It is refused
  without each view, with a field of your own under a view's name, and
  with a view of a reading that knew something else.
- Seventeen of 41,501 box-score rows in that archive give no minutes
  and do not say the player sat out. They are read as not known to
  have played, and are not counted as appearances. Thirty-one faults
  put into the view, the side lookup and the cast reader on purpose
  are each caught, nine of them only after tests were added.
- Lineups: on the same 1,579 archived NBA games, everyone the box
  score gives minutes to is on the floor at some time and nobody else
  is, each side's stints hold its whole final score, and every game
  runs 48 minutes and whole extra periods. In 44 games the play list
  disagrees with itself: 106 faults, each listed with its time and
  none repaired. In the other 1,535, of 33,393 players' lines, 33,386
  are within a minute of the box score's whole minutes and 33,297
  within half. Plus-minus is the box score's for 32,704, within two
  points for 33,366, and at worst six off, where a change nobody
  recorded gives a stretch of play to the wrong player.
- Crediting free throws to the floor at the foul, and technical ones
  to the floor at the shot, matched 98.8% of players exactly on the
  first 199 games. Crediting every free throw to the floor at the
  shot matched 36%, and three other conventions between 67% and 95%.
- In generated games of one to three players a side, with changes
  between a foul and its free throws, the lineups equal those of a
  second reader that follows each player's own comings and goings and
  shares no code. Twenty-six faults put into the module on purpose are
  each caught, one only after a test was added.
- Looking back: for each of the 30 teams, the number of each game,
  the days since the one before and the run of results coming in
  equal the same worked out from the headers alone, over 3,158
  team-games of which 546 came within a day and a half of the last.
  A start time stated again moves the game in the order from when it
  was received, a draw ends a run, and an unknown result leaves it
  unknown. Ten faults put in on purpose are each caught, one only
  after a test was added.
- Each side's record in the table equals the tally from the real
  games' headers for all 30 teams, and six faults put into it on
  purpose are each caught.
- The record of what a competition supports is checked against what
  the engine does, for five registrations: with a ledger and rules,
  with neither, with a pregame model that draws games, with a model
  that holds its own results, and with rules and a model that learns
  nothing from actions. Each call the record names is answered where
  it says so and refused where it does not, a moment it does not list
  is refused, and a scenario change is refused unless the answering
  model represents it. Fourteen faults put into the record on purpose
  are each caught, two of them only after checks were added.
- A legal outcome that carries 1e-18 or 1e-300 of a forecast is kept
  and then carries all of it, and two cases that each keep a share
  below 1e-300 keep their proportion to each other.
- Twenty-four faults put into this release's code on purpose are each
  caught. One, a strict reading that did not require the serve mark in
  a tiebreak, was caught only after a test was added for it.
- Soccer matches written by hand and generated ones reduce to a tally
  kept apart from the rules: goals by period, players sent off, and
  kicks taken and scored. Generated kicks end exactly when no run of
  the kicks left could change the winner, against a search of every
  such run. The 1,941 real matches give the figures in
  [Real matches](#real-matches-1).
- Forty-seven faults were put into the soccer rules, the translator
  and the lineup changes on purpose. Forty-five were caught as they
  stood and one after a test was added. The last showed a line that
  did nothing, which was removed.
- The follower is tested against a scripted source and a clock the
  test moves. A receipt time is the clock's when an answer has all
  arrived, and no fact holds any other. A reading bounded before that
  moment has none of the answer. A failed fetch and a connection
  dropped part-way write nothing. An answer that cannot be read is
  kept and not taken. A game is left only after it has ended by the
  rules and gone quiet, and two games are asked at their own pace.
  Thirty-two faults put into it on purpose are each caught, three of
  them only after tests were added.
- Against the same scripted source: an empty play list and one cut
  short are doubted, kept and not taken, and the game stands as it
  was. One dropped play is still a withdrawal. The third such answer
  running is taken. A failed or doubted poll breaks the run of
  unchanged answers that ends a game. The scoreboard is stored when it
  changes and no action changes with it. A night's kept answers, taken
  again into a second ledger, give the same actions, versions and
  receipt times, and a kept answer that is not the bytes it is named
  for stops the retaking. Before these changes the committed follower
  took the empty list and withdrew all four actions held, and left a
  game after two unchanged answers, a failure and a third.
- Each class of showing is produced on a scripted game and told from
  the others: an answer ten seconds before the half ended and one five
  seconds after is observed, the same with nothing received for eleven
  minutes before is delayed, as is one the source showed 200 seconds
  after its own time, a first answer in the third quarter is a
  backlog, a whole game in one answer is hindsight, and a translator's
  estimated times are unavailable. A later correction to the first
  half moves neither the showing nor its class. Five followed games
  give the counts in `coverage`, the warning on each stale forecast
  and a faithful score of the one game shown in time.
- The report's figures are checked on scripted games where each is
  known: the backlog, the gaps, the delays, a scoreboard ahead of the
  plays and then behind them, a failed poll, a point taken off a
  basket after the end, and a kept answer whose bytes were changed.
  Bounded at a time, the report equals the one from a ledger that
  stopped there.
- With `STATSEYE_FOLLOWED` set to the follower's folder, the Cleveland
  game is rebuilt from its 210 kept answers, whose poll log lines are
  pinned by a SHA-256, and every figure quoted above is asserted.
- Fifty-seven faults were put into the doubting, the retaking, the
  classes of showing, the faithful replay and the report on purpose.
  Forty-six were caught as the tests stood and nine after tests were
  added. The other two change nothing that can be observed: a report
  bounds its own receipts whether or not the engine has, and a score
  that differs always differs in a period score too.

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
- History is descriptive. `standing` and the totals are counts of the
  games in the ledger, with no shrinkage and no uncertainty, and nothing
  about them has been evaluated as a forecast.
- Identity keeps judgments and makes none. It has no rule for matching
  names, no check that a person is on one team at a time, and no way to
  say two things must never be joined: taking a judgment back leaves
  them joined if others connect them through a third.
- The engine's forecasts, grading and questions of the past do not use
  identity yet. `engine.merged` and `involving` are the only places a
  reading meets the games. Fields such as a player's or a team's
  record as a group of a question are not built.
- An identity reading loads every statement received by its cutoff.
  The tennis archive's 74,017 rows take about 20 seconds to store,
  judge and read three times. Every statement is kept, so a source
  that repeats a name at every poll should be recorded when the name
  changes and not at every poll.
- A participant's view rests on what the registry was told. The
  archive tests state each game's cast as received when the archive is
  read, since the archive does not record when it was first known. A
  reading at any earlier cutoff then knows no sides, which is the
  truth about the registry and says nothing about the games.
- Lineups rest on the play list's substitutions and the starters it
  is given. A change the source did not record cannot be seen unless
  something later contradicts it, so a game can pass as sound and
  still have a stretch of play under the wrong player: ten players'
  lines in four of the archive's games differ from the box score by
  more than a minute or by four points or more with no fault to show
  for it. The free-throw convention is the one that fits best, not the
  scorers' own rule. Only basketball has been checked.
- A record seen from one side is not adjusted for opponents, rest or
  who was available, and compares nothing. Home means the side a
  source lists as home, which in tennis is only the first name.
- Two statements about one thing received at the very same time are
  put in order by their text, which is arbitrary but the same on every
  run.
- The event grammar has rules for basketball, American football, soccer
  and tennis only.
- No tennis points are in the repository. The check against real
  matches needs a checkout of the public archive and is skipped
  without one. That archive has no retirements, no receipt times and no
  doubles, so early ends, timing and doubles formats are still checked
  on generated matches only.
- 23,475 of the archive's 74,017 rows are not read and their cause is
  unresolved. Most are in the lower-level files, where what the ace
  and double-fault letters mean was not established. Nothing is
  repaired or guessed: a missing last point is counted, not added.
- The archive's rows are not distinct matches: 852 repeat another row
  exactly and at least 162 more nearly. They are counted as stored and
  not merged.
- `pointbypoint_format` knows the formats of that archive's years. It
  does not know later rule changes, and it cannot see a match the
  archive files under the wrong draw.
- The legal-outcome rule covers final scores and results. It does not
  check a block with one side's score alone, a score in one block
  against a result in another, or quantities such as player statistics
  against the score. A model whose legal outcomes are badly weighted
  stays badly weighted.
- A page is refused when its longest run of unmoved actions leaves a
  moved one at its edge, even where another choice of run would have
  placed it. Show a neighbour on each side.
- No tennis model was built or evaluated. `FinishLive` on generated
  matches shows that sets pass through the in-play interface. Its
  figures there mean nothing.
- Tennis has moments only at the ends of sets. A score inside a set,
  such as three games all, is state but not yet a moment to forecast
  from or to ask history about.
- Tennis leaves out what the rules cannot derive from points: which
  partner serves in doubles, a game or set awarded as a penalty, and a
  match suspended and resumed. A stoppage is an action that changes
  nothing.
- Questions of the past keep their names from timed sports. For tennis
  `home_points` is sets won, `largest_lead` and `comeback` count sets,
  and `period_means` gives games per set only for matches that went the
  distance.
  No model forecasts from an action list: an in-play forecast still uses
  only the score and the time played.
- A competition's actions are read from a view pinned when it was
  registered. Register again over a new view to take in later actions.
  The engine decodes every action in the view once and keeps them in
  memory, which makes listing, grading, auditing and history fast and
  cost about 0.9 GB for the 778,757 actions of the NBA archive. Each
  forecast still reads its event's snapshot from the ledger.
- Speed was profiled on samples of the NBA archive, not benchmarked.
  Reading the ledger once took listing, grading and auditing to about a
  third of their earlier time on 200 games under the profiler. Teaching
  is unchanged, since the one decode happens there. No wall-clock figure
  for the whole archive is recorded here: the runs shared the machine
  with other work.
- No collector writes action facts. The follower takes snapshots while
  a game is played, into a ledger of its own, and only when it is run:
  nothing starts it. The archived plays reach a ledger only through
  the translators, with estimated times.
- One game followed while it was played is on record, joined in its
  third quarter. What is said here about a list growing during play
  rests on that game, on generated snapshots and on a scripted source.
  Its first half is a backlog, and the follower left it a minute after
  the end, so whatever the source corrected later is not in it. One
  more poll of a finished game records that, with its own receipt
  time.
- The follower asks one address per game and takes each answer whole.
  It knows one source, ESPN's NBA summaries. `retake` takes only
  answers that arrived: a failed poll left no bytes. The source's own
  time for an answer is in the poll log from this version on. For the
  first night it is only in that night's ledger.
- A doubted answer is not taken at all, so a new play it also showed
  waits for the next whole answer and is dated then. A real withdrawal
  of many plays is dated at the third answer that showed it, later
  than it was first seen. The count of doubts is kept in memory and
  starts again with the process. Five, a tenth and three are choices
  made from one game in which no answer withdrew more than two plays.
- The scoreboard is stored when it changes and only with an answer
  that was taken. The scoreboard of a doubted or unreadable answer is
  in the kept bytes and not in the ledger.
- The classes of showing rest on a tolerance of two minutes, which is
  a choice. `observed` says the feed was being followed when the
  moment was crossed and showed it within that time. It does not say
  a forecast was made then or could have been acted on. The delay it
  is judged by is measured from the source's own stamp, which has an
  error of its own, and for a moment inside a period it is the delay
  of the first play after it. Without a record of snapshots only that
  delay is judged, since a quiet stretch of play cannot be told from a
  gap in collection.
- A forecast's warning is part of what identifies it. Forecasts from
  a backlog or a delayed showing have other IDs than they would have
  had before the warning existed. No stored forecast was one.
- `feed_health` compares a kept answer with the ledger by score,
  period scores and phase, not action by action. Its delays leave out
  the actions a translator inferred and those the first answer held.
  Without the poll log its gaps are between snapshots taken, and a
  failed poll is invisible to it.
- The figures for delay and for the scoreboard come from one game of
  one source on one night. They are a measurement of that game. No
  model was fitted to them or scored on them.
- A play the source drops and issues again under a new ID is a
  withdrawal and an insertion. Nothing links the two. Whether a
  source's IDs stay stable during play is not known from these
  recordings.
- The intake orders an event by the snapshot's own order. A translator
  that reorders plays, as `espn_basketball` does around a period's end
  marker, decides that order before the intake sees it.
- An intake checks that the ledger is its own by the writer named in
  each batch. It is a guard against a mistake, not a permission.
- Five NBA games in the archive cannot be rebuilt from their play lists.
  Four of them still look finished, so a league learns their wrong
  scores unless they are excluded. `engine.audit` finds them only when
  given reference scores. The translators repair three kinds of source
  ordering fault. A new kind would raise `Illegal`.
- Questions about the past read only what a game's actions hold: scores
  and their times. There are no teams, dates, players or kinds of play
  to choose games by yet. Rates and means are the only measures.
  Intervals treat games as independent and alike, and are not adjusted
  when many groups are described.
- An event with a stored action that cannot be read is not read from
  that action's arrival until a later revision of the same action can
  be read or withdraws it. Everything that arrived for the event in
  between is then dated at the correction, later than it arrived.
  Without a correction the event stays unread: exclude it, or store its
  actions again under another source.
- An action read without all its earlier versions is dated as if it may
  have stood anywhere before, so a score derived from such a partial
  list can be dated later than it was available. Read every version.
- An adapter's released result replaces the actions' result whole. The
  two are not merged, so a result that names only the winner leaves a
  question about the score unscored for that event.
- The audit compares scores with references you supply. It does not
  read results from the ledger's other facts, and it cannot tell whether
  an estimated time is right.
- Without event rules a model cannot tell that a game was published
  whole. It still leaves a game out of its own forecast when that game
  was learned with its event.
- The nflverse archive has no times of arrival, so NFL actions carry
  only a time the caller supplies for the whole game.
- ESPN play times are the source's own stamps, used as estimates of when
  a play arrived. Rebuilding the final score exactly says nothing about
  whether those times are right. In the one game followed while it
  was played, half the plays were received more than 43.5 seconds
  after their stamps, so an archive dated by those stamps runs ahead
  of what a forecast could have known. See
  [How a game was collected](#how-a-game-was-collected).
- NFL and tennis have pregame result models only. No in-play NFL or
  tennis table is fitted.
- Soccer events come from one data set of one season and two cups.
  Its substitutions have a minute and no second, its periods have no
  recorded start or end, and nothing in it says when an event was
  first known, so its actions cannot be read at a past cutoff. No
  in-play soccer table is taught from them: that would be a new
  learned model, which the E1 freeze holds back.
- Pregame soccer is result-only. The team-specific goal models remain in
  [research](../research/teamplay/README.md).
- By itself `FinishLive` ignores team strength and lineups after the
  score is known, as `Finish` does. With `before` it uses what that
  adapter expected of the two sides before the start, and no news of them
  since.
- Without event rules, `FinishLive` takes games and release times from
  the caller. Only a game learned with its event can be corrected.
- A scoreboard correction after a moment's decision does not reissue
  that forecast. With `game_state` facts a withdrawal voids it. With
  actions nothing does: the decision stays the score first shown.
- Reliability history is attached by the caller. The engine does not
  compute it at forecast time.
- Basketball, soccer, American football and tennis are defined. Another
  two-sided sport needs its own `Sport` before `OnlineOutcome`,
  `Contests` or `FinishLive` can serve it.
