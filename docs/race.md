# Races, and any contest of many

`statseye.race` forecasts contests of three or more at once: races, golf tournaments, ski runs. Two alone work as well, but for two sides with a score [the strength filter](skill.md) knows more. It needs NumPy and nothing else.

```sh
statseye race                               # an invented season
statseye race results.csv                   # date, race, name and one result column
```

The command lists up to 12 favourites and tells you when there are more starters. To [search, sort or export the entire field](gui.md#comparing-entrants), drop the file on the page of `statseye gui`.

The [engine](unified.md#races) asks races the questions it asks games, takes in several who take part at once, and grades them.

## The result column

Give one row per starter. Use the same `date` and `race` for the whole field, with each entrant under `name`. Choose exactly one result column for the file.

| Column | What to enter | Who comes first |
|---|---|---|
| `place` | Official finishing place | 1 |
| `high_score` | Points in archery, for example | Highest score |
| `low_score` | Strokes in golf or penalties | Lowest score |
| `elapsed` | Positive seconds, `M:SS` or `H:MM:SS`, with optional fractions of a second | Fastest time |

Keep scores on one scale. StatsEye compares the values exactly within each field. For example, `62.5` seconds and `1:02.50` tie. If two tie for first, the next entrant places third. If a playoff or other tiebreak settles the order, use `place` for the whole file. The model learns from places, so winning by one point counts the same as winning by ten.

A `place` can be written as a number, an ordinal such as `1st` or a tied place such as `T1`, `=1` or `1=`. Give the same place to everyone who tied. An unknown abbreviation stops the import so it cannot give the win to another entrant.

Omit anyone who did not start or mark them `DNS`. Write `DNF` for a starter who did not finish. Leave every result in a field blank to forecast it.

`statseye race` and the browser use only results from earlier calendar dates for each blank field. Even a race earlier that morning stays out. They skip a field with fewer than ten earlier completed events in its competition. Each needs at least two starters and one finisher.

With no blank fields, StatsEye forecasts a repeat of the last field a week later. To [check forecasts](gui.md#check-forecasts) against recorded winners, keep the results in the file.

For one row per race between two opponents, use [head-to-head times or scores](gui.md#scoring-a-match). That format models draws explicitly. In a field, tied winners share a win.

Keep results in the chosen column alone. The [reader](../src/statseye/finishes.py) removes scores and times once it has worked out the places. Other columns can influence a forecast, so leave out anything learned after the start, including prize money or a second copy of the result.

## Separate competitions

For distinct disciplines, give every row a `competition` label. StatsEye groups starters by competition, date and race name. The same athlete can enter both events at a meet. Keep one result column for the whole file.

```csv
date,race,competition,name,elapsed
2025-03-01,Club final,100 m freestyle,Ana Flint,0:59.13
2025-03-01,Club final,100 m freestyle,Bella May,1:00.45
2025-03-01,Club final,100 m backstroke,Ana Flint,1:05.38
2025-03-01,Club final,100 m backstroke,Bella May,1:04.72
```

In this example Ana wins freestyle and Bella wins backstroke. Try **Swimming** in the browser for a longer history. Download its file and ask for one stroke in the terminal.

```sh
statseye race swimming.csv "100 m freestyle"
```

Each competition learns from its own results. **Check forecasts** needs a completed event on a later date after the first ten. Use the exact label, including capitals. Surrounding spaces are ignored. If no labels are given, the file is one competition. If some are given, fill them in on every row.

Use `on` for conditions that should share a model within one competition, such as road and oval tracks. Use `competition` to keep the models separate.

## Non-starters and missing results

```csv
date,race,name,elapsed
2025-03-08,Final,Ana,1:02.13
2025-03-08,Final,Bea,DNF
2025-03-08,Final,Cam,DNS
2025-03-15,Final,Ana,
2025-03-15,Final,Bea,
```

Ana won on 8 March. Bea started, so her non-finish counts toward the estimate of dropping out. Cam never started and is excluded before ranking or learning. Both starters on 15 March have blank times, so that event is available for forecasting. A forecast needs at least ten earlier completed events.

If an event with a finisher includes a blank result, first check the source. Missing times and scores can change the winner. Restore the missing value, mark the correct status or remove the incomplete event. Only if every such blank is a non-finisher, use the [browser confirmation](gui.md#missing-race-or-event-results) or run

```sh
statseye race results.csv --blank-as-dnf
statseye race swimming.csv "100 m freestyle" --blank-as-dnf
```

The switch applies only to this run and the selected competition. All-blank fields stay unscored. A field with `DNF` and no finishers cannot supply a winner. If removing `DNS` entries leaves fewer than two starters, correct or omit that field. For an official place file, check any warning about an event whose best place differs from 1. The lowest listed number wins, even if a row is missing.

For Python imports, `any_race.forecasts(rows)` applies these checks. To prepare rows for lower-level readers or replay, use `finishes.checked_results(rows).places`. Both accept `blank_as_dnf=True` for the same explicit convention. The lower-level `any_race.read` and `as_places` helpers still accept partial records from callers that already know which starters finished.

## A forecast

For rows from a CSV file, [`any_race.forecasts(rows)`](../src/statseye/any_race.py) handles the dates for you. When fitting a model yourself, put only earlier results in `past`.

```python
from statseye.race import Race, Ran, fit

race = Race("r1", at, "2026", {"Ann Lee": ["team:Reds"], "Bo Diaz": ["team:Blues"], "Cy Roy": ["team:Reds"]})
past = [Ran(race, {"Bo Diaz": 1, "Ann Lee": 2}, ready=when_it_was_out), ...]   # Cy Roy did not finish

model = fit(past).model()              # 10 races are enough to begin
told = model.forecast(coming)
told.win["Ann Lee"]                    # to win
told.top(3)["Ann Lee"]                 # to be in the first three
told.ahead("Ann Lee", "Bo Diaz")       # to be ahead, where not both are out
told.rivals("Ann Lee")["Bo Diaz"]      # compare them within the full field
told.out["Ann Lee"]                    # to drop out
told.places["Ann Lee"]                 # the place to expect

model.learn(Ran(coming, places, ready))
model.strengths()                      # who is fast, from the best down
```

- **Who is not in the places dropped out.** How fast each is and how likely to drop out are learned apart, so a favourite whose engine fails is no slower for it. If those who drop out have a real place in your sport, give it.
- **Name what is shared**: a team, a car, a jockey, a nation. Someone new is then known a little by it.
- **`on=` tells what kind of race it is**, such as slalom or downhill, an oval or a road. Each then has a part of their strength for that kind.
- **`facts=` are numbers known before the race**, such as `{"grid": {"Ann Lee": 0.0, ...}}`. For places on a grid give the log. What they are worth is learned.
- The same number for two is a tie.

**You own the clock.** Learn from a race only once it was out, and ask in time order. A question teaches the model nothing, but moves it on to the time and season asked of, and that stays. Ask of a later season on a `copy.deepcopy(model)`.

**Several events at once.** At the same time and in the same season, asking about another field leaves the forecast unchanged. For example, you can ask about a 200-person open event before a smaller final. Neither start list counts as a recent result. The same rule applies when fitting settings from past events whose results were still pending.

The model keeps a joint estimate of recently active competitors. As results arrive, it can set aside older competitors to make room. A returning competitor keeps their own estimated strength and uncertainty, adjusted for elapsed time and each new season label encountered during their absence. Setting a strength aside discards its estimated relationships with other strengths. Asking for a forecast alone never causes that loss.

### Reading the probabilities

The forecast table assumes at least one entrant finishes. For example, suppose two starters each have an independent 50% chance of dropping out. Four outcomes are equally likely. One has no finishers. In the other three, each starter finishes twice. Each has a ⅔ chance of finishing and a ⅓ chance of being out. A win always counts toward a top-three finish. When several entrants drop out they share the remaining places for the average place calculation.

The [simulation engine](unified.md#races) uses the original dropout rates and can draw an event with no finisher. Its unconditional probabilities can differ from this table.

- **Up to four possible finishers.** The table uses the joint distribution of performance differences. Teammates can share uncertainty about equipment, for example. With four starters, the calculation considers each rival, each pair of rivals and all three rivals together to find how often zero, one, two or three finish ahead. A starter who is certain to drop out still shares the trailing places but has no effect on the order of finishers.
- **Five or more possible finishers.** The table approximates each starter's deviation from the field average as independent. It integrates the resulting normal distributions more finely around closely matched entrants. The independence assumption can still affect teammates with strongly shared strengths. The [engine](unified.md#races) keeps the full relationships when drawing performances and allows an event with no finishers.
- **`ahead` and `win` use different comparisons.** `ahead` uses the logistic comparison used for learning. `win` uses normal variation in performance. Even with only two starters, these estimates can differ slightly.
- **The underlying dropout rate is drawn a little towards one half.** On invented races where 15% drop out it was told 1.0 point too high on average. Where a third do it was right, and where 86% do it was 1.5 points too low. Mending that lowered the log loss by .001 at most, and was not tried on real races, so nothing was changed.

### Comparing a pair

`told.rivals("Ann Lee")` compares Ann with every other entrant in the event. Each comparison gives the same probabilities as [Compare two entrants](gui.md#comparing-entrants) and its CSV.

| Column | Meaning |
| --- | --- |
| `ahead` | Ann finishes ahead of the other entrant, including when only Ann finishes out of the two. |
| `behind` | The other entrant finishes ahead of Ann, including when Ann drops out. |
| `both_out` | Both drop out and someone else finishes. |
| `if_both` | Chance Ann finishes ahead given both finish. |
| `independent_if_both` | The same comparison under the table’s approximation for five or more possible finishers. |

The first three chances sum to one. Suppose Ann and Bo are equally fast when both finish. Ann drops out 80% of the time, Bo 60%, and a third entrant always finishes. Ann finishes ahead 16% of the time, Bo 36%, and both drop out 48%. If both finish, Ann has a 50% chance of beating Bo.

The normal speed difference includes the uncertainty of both entrants, subtracts their shared variation and adds independent luck for each. A shared team effect can cancel when comparing teammates. With five or more possible finishers, the approximate table and these direct comparisons can disagree even on which outcome is more likely. The CSV lists any shared labels under `shared`. An inapplicable conditional chance is blank in the CSV and `None` in Python.

The rival CSV lists `first_earlier_starts` and `second_earlier_starts` for the two entrants. The field CSV has `earlier starts` for each entrant. For each `(race, forecast)` in a batch’s `fields` from `any_race.forecasts`, `forecast.appearances[name]` counts starts on earlier dates in the selected results, including non-finishes.

## Look out for files that give the result away

```python
from statseye.race import doubts, whole

doubts(past)                           # [Doubt(what='ski', races=611, ahead=0.998)]
past = [whole(r) for r in past]        # keeps only what is told of everybody in a race
```

Files of results are often filled in afterwards. One of ours names the skis of many skiers who finished and of nobody who fell, and our own first count was better than it should have been for it. `doubts` lists what some lack in a race where that goes with how they did. It cannot see a column that is full and was still written afterwards.

## How good it is

Tested once on three sports it had never met, 28,100 forecasts after 30 to 1,000 past races. Change in log loss beside an Elo tuned on the same past races:

| | Who wins | Who is ahead of whom | The first three |
|---|---:|---:|---:|
| Alpine skiing | **−.324 [−.361, −.286]** | **−.054 [−.057, −.051]** | **−.019 [−.021, −.017]** |
| Stock cars | **−.158 [−.182, −.135]** | **−.030 [−.032, −.028]** | **−.005 [−.006, −.004]** |
| Horse racing, horses alone | **−.065 [−.073, −.057]** | **−.012 [−.014, −.009]** | **−.012 [−.014, −.009]** |

With the place on the grid as a fact, who wins in stock cars is told better by another .117 [.101, .133]. **Nothing is said of beating a price**, as none of these files has any. [The study](../research/climb/README.md) has the rest, and what to hold against it.

A fourth sport was tried later, French horse racing with riders and trainers named, 12,000 forecasts: who wins was better than Elo by **.089 [.080, .097]**, who is ahead of whom by .018 [.016, .020] and the first three by .016 [.015, .018]. Without the riders and trainers who wins was told no better than by Elo, so **name what is shared**.

`fit` takes up to three seconds for 300 races. For 1,000 it takes 3 to 7 with a dozen in each and 15 to 23 with 35 or more. A forecast takes a millisecond or two.
